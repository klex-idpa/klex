"""Live status for the dashboard (Q06): one message per change, to every browser.

The controller calls its listeners on the thread that caused a change. The
hub carries each status over to the event loop of the web server and keeps
only the newest one per browser, so a slow connection never holds up the
others or builds a backlog of outdated states.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from klex.control import Controller, Status

Extras = Callable[[], dict[str, Any]]


class _Client:
    def __init__(self) -> None:
        self.changed = asyncio.Event()


class Hub:
    def __init__(self, controller: Controller, extras: Extras | None = None) -> None:
        self._controller = controller
        self._extras = extras or dict
        self._loop: asyncio.AbstractEventLoop | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self._clients: set[_Client] = set()
        self._status: Status | None = None
        self._seq = 0
        self._message: dict[str, Any] = {}

    # Life cycle, called from the event loop -----------------------------------

    def attach(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._unsubscribe = self._controller.subscribe(self._from_controller)
        self._accept(self._controller.status())

    def detach(self) -> None:
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None
        self._loop = None

    # Controller side ------------------------------------------------------------

    def _from_controller(self, status: Status) -> None:
        # Any thread, must not block: only hand the status over to the loop.
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._accept, status)

    def _accept(self, status: Status) -> None:
        if self._status is not None and status.revision < self._status.revision:
            return  # overtaken on the way between the threads
        self._status = status
        self._compose()

    def _compose(self) -> None:
        if self._status is None:
            return
        self._seq += 1
        self._message = {
            "type": "status",
            "seq": self._seq,
            "clients": len(self._clients),
            "status": self._status.to_dict(),
            **self._extras(),
        }
        for client in self._clients:
            client.changed.set()

    # Browser side ---------------------------------------------------------------

    def refresh(self) -> None:
        """Send the current picture again, after something beside the status changed."""
        self._compose()

    def refresh_threadsafe(self) -> None:
        loop = self._loop
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._compose)

    @property
    def clients(self) -> int:
        return len(self._clients)

    def join(self) -> _Client:
        client = _Client()
        self._clients.add(client)
        self._compose()  # everybody learns the new number of open dashboards
        return client

    def leave(self, client: _Client) -> None:
        self._clients.discard(client)
        self._compose()

    async def next_message(self, client: _Client) -> dict[str, Any]:
        """The newest message this browser has not seen yet."""
        await client.changed.wait()
        client.changed.clear()
        return self._message
