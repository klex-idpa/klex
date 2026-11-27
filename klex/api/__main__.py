"""Start kleX: ``python -m klex.api`` (this is what the systemd unit runs, Q04).

Options::

    --host, --port   where to listen. Without them the environment variables
                     ``KLEX_HOST`` and ``KLEX_PORT`` decide, then the settings
                     group ``api``
    --demo           simulator only: start with pump, sensor and camera
                     already calibrated, so that a mix can be shown at once
"""

from __future__ import annotations

import argparse
import logging
import os
from collections.abc import Sequence

import uvicorn

from klex.api.app import create_app
from klex.api.server import build_controller
from klex.config import load_settings

ENV_HOST = "KLEX_HOST"
ENV_PORT = "KLEX_PORT"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m klex.api", description="kleX Webserver")
    parser.add_argument("--host")
    parser.add_argument("--port", type=int)
    parser.add_argument("--demo", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    settings = load_settings()
    controller = build_controller(settings, demo=args.demo)
    # After this the device is in Leerlauf and nothing moves (F06).
    controller.startup()
    try:
        uvicorn.run(
            create_app(controller),
            host=args.host or os.environ.get(ENV_HOST) or settings.api.host,
            port=args.port or int(os.environ.get(ENV_PORT) or settings.api.port),
            log_level="warning",
        )
    finally:
        # Also on Ctrl+C and on a crash of the server: actuators off.
        controller.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
