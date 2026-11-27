"""The web server of kleX (F02): REST, live status, CSV export, dashboard files.

``create_app(controller)`` builds the FastAPI application around one started
controller. The application reads the database the controller writes and
forwards commands to the controller; it holds no device logic of its own.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Body, FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import ValidationError

from klex import __version__
from klex.api import export
from klex.api.commands import COMMANDS, InvalidArguments
from klex.api.db import CalibrationKind, CalibrationRecord, DatabaseError
from klex.api.live import Hub
from klex.api.sim import SimDesk, create_sim_router
from klex.color.training import REPORT_NAME
from klex.control import END_REASON_TEXT, PROMPT_TEXT, CommandError, Controller
from klex.control.calibration import MIN_SENSOR_PATCHES
from klex.control.status import plain

log = logging.getLogger(__name__)

# Module level on purpose: FastAPI resolves the annotations of the routes by name.
Limit = Annotated[int, Query(ge=1)]

STATIC_DIR = Path(__file__).parent / "static"

_NO_DASHBOARD = (
    "Das Dashboard ist nicht gebaut. Im Ordner dashboard/ «npm ci» und "
    "«npm run build» ausführen; die API unter /api läuft trotzdem."
)


def _error(status: int, text: str) -> HTTPException:
    return HTTPException(status_code=status, detail=text)


def _calibration_summary(record: CalibrationRecord) -> dict[str, Any]:
    """What the dashboard shows as the quality of a calibration (F53)."""
    data = record.data
    if record.kind is CalibrationKind.PUMP:
        keys = ("flow_ml_per_s", "afterflow_ml")
    else:
        keys = ("method", "n_patches", "residual_delta_e", "card")
    summary = {key: data[key] for key in keys if key in data}
    if record.kind is CalibrationKind.CAMERA:
        # Both ways give the same kind of calibration; only the note of the
        # stored record tells which one it was. No note, no claim.
        note = record.note.lower()
        if "single patches" in note:
            summary["way"] = "patches"
        elif "card frame" in note:
            summary["way"] = "card"
    return summary


def _pump_channel_dates(history: list[CalibrationRecord], channels: int) -> list[str | None]:
    """When each pump was calibrated last.

    A pump calibration is stored as a whole, with one channel renewed each
    time. The channel a record renewed is the one whose values differ from
    the record before it.
    """
    dates: list[str | None] = [None] * channels
    previous: dict[str, Any] | None = None
    for record in reversed(history):  # oldest first
        for channel in range(channels):
            try:
                now = (record.data["flow_ml_per_s"][channel], record.data["afterflow_ml"][channel])
                before = (
                    None
                    if previous is None
                    else (previous["flow_ml_per_s"][channel], previous["afterflow_ml"][channel])
                )
            except (KeyError, IndexError, TypeError):
                continue
            # The first record of all is taken as covering every channel only
            # if it came from outside the guided flow (all channels at once).
            if previous is None or now != before:
                dates[channel] = record.created_at.isoformat()
        previous = record.data
    return dates


def create_app(controller: Controller) -> FastAPI:
    settings = controller.settings
    db = controller.db
    hw = controller.hw
    api = settings.api

    desk: SimDesk | None = None
    if getattr(hw, "simulated", False) and hasattr(hw, "world"):
        desk = SimDesk(hw, controller)  # type: ignore[arg-type]

    def extras() -> dict[str, Any]:
        return {} if desk is None else {"sim": desk.snapshot()}

    hub = Hub(controller, extras)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        hub.attach()
        try:
            yield
        finally:
            hub.detach()

    # The interactive docs would load their scripts from a CDN, and the Pi has
    # no internet (F02). The machine-readable description stays available.
    app = FastAPI(
        title="kleX", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None
    )
    app.state.hub = hub
    app.state.controller = controller
    app.state.sim = desk

    # Status and commands ------------------------------------------------------

    @app.get("/api/status")
    def get_status() -> dict[str, Any]:
        return controller.status().to_dict()

    @app.get("/api/info")
    def get_info() -> dict[str, Any]:
        """What does not change while the server runs: names, limits, texts."""
        mixing = settings.mixing
        return {
            "version": __version__,
            "simulated": desk is not None,
            "channels": [
                {"index": i, "name": name, "label": label}
                for i, (name, label) in enumerate(
                    zip(settings.channels.names, settings.channels.labels, strict=True)
                )
            ],
            "limits": {
                "delta_e_limit": mixing.delta_e_limit,
                "unreachable_delta_e": mixing.unreachable_delta_e,
                "max_rounds": mixing.max_rounds,
                "max_volume_ml": mixing.max_volume_ml,
                "first_mix_ml": mixing.first_mix_ml,
                "max_total_time_s": mixing.max_total_time_s,
                "min_sensor_patches": MIN_SENSOR_PATCHES,
                "selftest_targets": settings.selftest.targets_per_run,
                "min_data_points": settings.model.min_data_points,
            },
            "heartbeat_interval_s": api.heartbeat_interval_s,
            "card": {
                "name": controller.card.name,
                # What the manufacturer stated the values for. A reference
                # for another observer is used unconverted; the dashboard says so.
                "illuminant": controller.card.illuminant,
                "observer": controller.card.observer,
                "observer_matches": controller.card.observer_matches,
                "stated_for": controller.card.stated_for,
                # A plain list of single patches (colour fan) has no grid.
                "is_list": controller.card.is_list,
                "rows": controller.card.rows,
                "columns": controller.card.columns,
                "patches": [
                    {"index": i, "name": patch.name, "lab": plain(patch.lab)}
                    for i, patch in enumerate(controller.card.patches)
                ],
            },
            "commands": sorted(COMMANDS),
            "end_reason_text": {reason.value: text for reason, text in END_REASON_TEXT.items()},
            "prompt_text": {prompt.value: text for prompt, text in PROMPT_TEXT.items()},
        }

    @app.post("/api/commands/{name}")
    def post_command(
        name: str, body: Annotated[dict[str, Any] | None, Body()] = None
    ) -> dict[str, Any]:
        spec = COMMANDS.get(name)
        if spec is None:
            raise _error(404, f"Den Befehl «{name}» gibt es nicht.")
        try:
            args = spec.args.model_validate(body or {})
        except ValidationError as exc:
            where = ", ".join(
                sorted({".".join(str(p) for p in e["loc"]) or "?" for e in exc.errors()})
            )
            raise _error(422, f"Ungültige Eingabe ({where}).") from None
        try:
            if desk is not None:
                desk.prepare(name, body or {})
            spec.call(controller, args)
        except InvalidArguments as exc:
            raise _error(422, str(exc)) from None
        except CommandError as exc:
            # Refused by the controller: nothing reached the hardware.
            raise _error(409, str(exc)) from None
        if desk is not None:
            hub.refresh_threadsafe()
        return {"ok": True, "status": controller.status().to_dict()}

    @app.post("/api/heartbeat")
    def post_heartbeat() -> dict[str, Any]:
        controller.heartbeat()
        return {"ok": True}

    @app.websocket("/api/ws")
    async def live(ws: WebSocket) -> None:
        """Pushes the whole status on every change (Q06).

        The browser sends ``{"type": "heartbeat"}`` while it is open. Each one
        is passed on, so the controller sees a sign of life as long as at
        least one dashboard is connected (F63).
        """
        await ws.accept()
        client = hub.join()

        async def push() -> None:
            while True:
                await ws.send_json(await hub.next_message(client))

        sender = asyncio.create_task(push())
        try:
            while True:
                message = await ws.receive_json()
                if isinstance(message, dict) and message.get("type") == "heartbeat":
                    controller.heartbeat()
        except (WebSocketDisconnect, json.JSONDecodeError, RuntimeError):
            pass
        finally:
            sender.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await sender
            hub.leave(client)
            with suppress(Exception):
                await ws.close()

    # Reading ------------------------------------------------------------------

    def run_dict(run, with_rounds: bool = True) -> dict[str, Any]:
        data = plain(run)
        data["end_reason_text"] = export.reason_text(run.end_reason) or None
        if with_rounds:
            data["rounds"] = [plain(r) for r in db.list_rounds(run.id)]
        return data

    @app.get("/api/runs")
    def get_runs(
        limit: Limit = 50, offset: Annotated[int, Query(ge=0)] = 0, series: str | None = None
    ) -> dict[str, Any]:
        """Newest first, each run with its rounds (F45)."""
        limit = min(limit, api.max_page_size)
        runs = db.list_runs(limit=limit, offset=offset, series=series)
        return {"runs": [run_dict(r) for r in runs], "limit": limit, "offset": offset}

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: int) -> dict[str, Any]:
        try:
            run = db.get_run(run_id)
        except DatabaseError:
            raise _error(404, f"Den Vorgang {run_id} gibt es nicht.") from None
        data = run_dict(run)
        data["events"] = [plain(e) for e in db.list_events(limit=api.max_page_size, run_id=run_id)]
        return data

    @app.get("/api/events")
    def get_events(limit: Limit = 100, kind: str | None = None) -> dict[str, Any]:
        """Newest first (F05, F61 to F63)."""
        limit = min(limit, api.max_page_size)
        return {"events": [plain(e) for e in db.list_events(limit=limit, kind=kind)]}

    @app.get("/api/data-points")
    def get_data_points(limit: Limit = 100, series: str | None = None) -> dict[str, Any]:
        """The newest data points (F51), newest first, and how many there are."""
        limit = min(limit, api.max_page_size)
        records = db.list_data_points(series)
        return {
            "total": len(records),
            "series": len({r.series for r in records}),
            "data_points": [plain(r) for r in records[::-1][:limit]],
        }

    @app.get("/api/calibrations")
    def get_calibrations() -> dict[str, Any]:
        """Per kind: the active calibration with date and quality, and the history (F53)."""
        active = controller.status().calibrated
        result: dict[str, Any] = {}
        for kind in CalibrationKind:
            history = db.list_calibrations(kind)
            in_use: datetime | None = getattr(active, kind.value)
            current = next((r for r in history if r.created_at == in_use), None)
            entry: dict[str, Any] = {
                "active_since": None if in_use is None else in_use.isoformat(),
                "active": None if current is None else _calibration_summary(current),
                # A newer record the controller could not read (other method).
                "unreadable": bool(history) and (current is None or history[0].id != current.id),
                "history": [
                    {
                        "id": r.id,
                        "created_at": r.created_at.isoformat(),
                        "note": r.note,
                        **_calibration_summary(r),
                    }
                    for r in history[: api.max_page_size]
                ],
            }
            if kind is CalibrationKind.PUMP:
                entry["channel_dates"] = _pump_channel_dates(history, len(settings.channels.names))
            result[kind.value] = entry
        return result

    @app.get("/api/model")
    def get_model() -> dict[str, Any]:
        """The model in use and the comparison of the two variants (F24, T06)."""
        report = None
        file = settings.paths.exports_dir / f"{REPORT_NAME}.json"
        if file.is_file():
            try:
                report = json.loads(file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                log.warning("could not read %s", file)
        model = controller.model
        return {
            "model": {"name": model.name, "fitted": bool(model.fitted)},
            "report": report,
            "data_points": len(db.list_data_points()),
            "min_data_points": settings.model.min_data_points,
        }

    # CSV export (F45) -----------------------------------------------------------

    def csv_response(text: str, name: str) -> Response:
        stamp = f"{hw.clock.wall():%Y%m%d-%H%M%S}"
        return Response(
            content=text.encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="klex_{name}_{stamp}.csv"'},
        )

    @app.get("/api/export/runs.csv")
    def export_runs(run_id: int | None = None) -> Response:
        try:
            text = export.runs_csv(db, settings, run_id)
        except DatabaseError:
            raise _error(404, f"Den Vorgang {run_id} gibt es nicht.") from None
        return csv_response(text, "vorgaenge" if run_id is None else f"vorgang-{run_id}")

    @app.get("/api/export/data-points.csv")
    def export_data_points() -> Response:
        return csv_response(export.data_points_csv(db, settings), "datenpunkte")

    @app.get("/api/export/events.csv")
    def export_events() -> Response:
        return csv_response(export.events_csv(db, settings), "ereignisse")

    # Simulator ------------------------------------------------------------------

    if desk is not None:
        app.include_router(create_sim_router(desk, hub.refresh_threadsafe))

    # Dashboard files ------------------------------------------------------------

    @app.get("/api/{rest:path}", include_in_schema=False)
    def unknown_api(rest: str) -> None:
        raise _error(404, "Diese Adresse gibt es nicht.")

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard(path: str) -> Response:
        index = STATIC_DIR / "index.html"
        if not index.is_file():
            return PlainTextResponse(_NO_DASHBOARD, status_code=503)
        file = (STATIC_DIR / path).resolve()
        if path and file.is_file() and file.is_relative_to(STATIC_DIR.resolve()):
            # Built files carry a hash of their content in the name.
            cache = "public, max-age=31536000, immutable" if "assets" in file.parts else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        if path.startswith("assets/"):
            raise _error(404, "Diese Datei gibt es nicht.")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app
