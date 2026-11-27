"""The web server of the product on the bench, for the tests about the dashboard.

T13 and one step of T12 are about what the laptop sees. The runner holds the
hardware, so it serves the dashboard itself, with the same application the
service runs (``klex.api.app``). ``Browser`` stands in for an open dashboard:
it listens to the live status and sends the signs of life, which is all the
control layer ever notices of a browser.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from typing import Any

import uvicorn
from websockets.sync.client import connect

from klex.api.app import create_app
from klex.control import Controller

_START_TIMEOUT_S = 15.0


class Dashboard:
    """Serves the dashboard and its interface for the Controller of the bench."""

    def __init__(self, controller: Controller, host: str, port: int) -> None:
        config = uvicorn.Config(create_app(controller), host=host, port=port, log_level="warning")
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, name="klex-web", daemon=True)
        self.port = port

    def start(self) -> Dashboard:
        self._thread.start()
        deadline = time.monotonic() + _START_TIMEOUT_S
        while not self._server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("the web server did not start (port in use?)")
            time.sleep(0.02)
        # Port 0 lets the system choose; ask which one it became.
        self.port = self._server.servers[0].sockets[0].getsockname()[1]
        return self

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10.0)

    @property
    def local_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def get(self, path: str) -> tuple[int, bytes]:
        return self._request(urllib.request.Request(self.local_url + path))

    def post(self, command: str, arguments: dict[str, Any] | None = None) -> tuple[int, bytes]:
        """Send a command the way a button of the dashboard does."""
        request = urllib.request.Request(
            f"{self.local_url}/api/commands/{command}",
            data=json.dumps(arguments or {}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        return self._request(request)

    @staticmethod
    def _request(request: urllib.request.Request) -> tuple[int, bytes]:
        try:
            with urllib.request.urlopen(request, timeout=10.0) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()


class Browser:
    """A stand-in for one open dashboard."""

    def __init__(self, dashboard: Dashboard, heartbeat_interval_s: float | None) -> None:
        self._url = f"ws://127.0.0.1:{dashboard.port}/api/ws"
        self._interval = heartbeat_interval_s
        self._socket = None
        self._closed = threading.Event()
        # (arrival time on the monotonic clock, revision of the status)
        self.arrivals: list[tuple[float, int]] = []

    def open(self) -> Browser:
        closed = threading.Event()
        ready = threading.Event()
        self._closed = closed
        threading.Thread(target=self._run, args=(closed, ready), daemon=True).start()
        if not ready.wait(_START_TIMEOUT_S):
            raise RuntimeError("no connection to the live status")
        return self

    def close(self) -> None:
        """Close the tab, or lose the WLAN: from here on no sign of life."""
        self._closed.set()
        socket, self._socket = self._socket, None
        if socket is not None:
            try:
                socket.close()
            except Exception:
                return

    def _run(self, closed: threading.Event, ready: threading.Event) -> None:
        try:
            with connect(self._url) as socket:
                self._socket = socket
                if self._interval is not None:
                    self._send_heartbeat(socket)
                    threading.Thread(target=self._beat, args=(socket, closed), daemon=True).start()
                ready.set()
                while not closed.is_set():
                    revision = json.loads(socket.recv()).get("status", {}).get("revision")
                    if revision is not None:
                        self.arrivals.append((time.monotonic(), int(revision)))
        except Exception:
            # A closed connection ends the stand-in the way it ends a browser tab.
            return

    @staticmethod
    def _send_heartbeat(socket) -> None:
        socket.send(json.dumps({"type": "heartbeat"}))

    def _beat(self, socket, closed: threading.Event) -> None:
        while not closed.wait(self._interval):
            try:
                self._send_heartbeat(socket)
            except Exception:
                return
