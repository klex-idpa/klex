"""Simulator only: the hands of the user at the virtual device.

On the real device a person presses the emergency stop, lays an object into
the photo box, swaps the cup and reads a measuring cup. In the simulator
nobody can, so the dashboard gets a panel that does it. Everything here acts
on the virtual world (``hw.world``), never on the hardware interfaces: those
belong to the controller alone. The routes exist only when the hardware
bundle is a simulated one.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from klex.color.lab import Lab
from klex.control import Controller
from klex.hal.interfaces import Component, FaultKind
from klex.hal.sim import CardScene, ObjectScene, SimHardware

# A wooden toy block with four painted faces: what the photo box sees at start.
DEMO_OBJECT = ("#c2553a", "#e8b84a", "#2f6f8f", "#6c9a6a")
_SHARES = (0.4, 0.3, 0.2, 0.1)

# Share of the frame one strip of the colour fan covers at the patch place.
PATCH_COVERAGE = 0.3
# Brighter than the camera can record: the "bad" strip for the demo.
OVEREXPOSED = "#ffffff"

# Commands before which the user would put a fresh, empty cup in place.
_FRESH_CUP = {"start_mix", "start_data_capture", "confirm_cup_change", "run_pump_calibration"}


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EstopBody(_Body):
    pressed: StrictBool


class SceneBody(_Body):
    kind: Literal["object", "card", "empty", "patch", "overexposed"]
    colours: Annotated[list[str], Field(min_length=1, max_length=5)] | None = None
    patch: StrictInt | None = None  # index in the reference list, for kind "patch"


class MishapBody(_Body):
    kind: Literal["flat", "patch"] | None = None


class SensorBody(_Body):
    patch: StrictInt | None = None


class FaultBody(_Body):
    component: Component
    # STUCK cannot be injected, it follows from a jammed output (/sim/jam).
    kind: Literal["missing", "timeout", "io"] | None = None


class JamBody(_Body):
    component: Literal["pumps", "stirrer"]
    jammed: StrictBool


class AssistBody(_Body):
    enabled: StrictBool


class SimDesk:
    def __init__(self, hw: SimHardware, controller: Controller) -> None:
        self.world = hw.world
        self.controller = controller
        # With the helper on, the panel does what the dashboard asks the user
        # to do (fresh cup, card into the box, patch under the sensor), so a
        # run can be shown without touching the panel.
        self.assist = True
        self._scene = "empty"
        self._object: tuple[str, ...] = DEMO_OBJECT
        self._patch: int | None = None
        self._scene_patch: int | None = None
        # What goes wrong at the next step the helper prepares, once: "flat"
        # (the box is not empty for the flat frame) or "patch" (the strip is
        # overexposed). So the hints can be shown with the helper switched on.
        self.mishap: str | None = None
        self.set_scene("object")

    # State ------------------------------------------------------------------

    def snapshot(self) -> dict[str, Any]:
        world = self.world
        cup = world.cup_volumes()
        patch = None if self._patch is None else self.controller.card.patches[self._patch].name
        return {
            "assist": self.assist,
            "speed": world.config.speed,
            "estop_pressed": world.estop_pressed(),
            "cup_ml": list(cup),
            "cup_total_ml": float(sum(cup)),
            "cup_hex": world.true_lab().to_hex() if sum(cup) > 0 else None,
            "scene": self._scene,
            "scene_patch": self._scene_patch,
            "mishap": self.mishap,
            "object_colours": list(self._object),
            "under_sensor": self._patch,
            "under_sensor_name": patch,
            # Outputs the driver can no longer switch off (worst case, F63).
            "jammed": [
                component.value
                for component in (Component.PUMPS, Component.STIRRER)
                if world.output_jammed(component)
            ],
            "faults": {
                component.value: kind.value
                for component in Component
                if (kind := world.fault_of(component)) is not None
            },
        }

    # What the user does -----------------------------------------------------

    def set_scene(
        self, kind: str, colours: list[str] | None = None, patch: int | None = None
    ) -> None:
        patches = self.controller.card.patches
        if kind == "card" and self.controller.card.is_list:
            raise ValueError("a plain list of patches cannot be laid out as a card")
        if kind == "patch":
            if patch is None or not 0 <= patch < len(patches):
                raise ValueError("unknown patch")
            # One strip of the colour fan, laid where the object lies otherwise.
            self.world.scene = ObjectScene(((patches[patch].lab, 1.0),), coverage=PATCH_COVERAGE)
        elif kind == "overexposed":
            self.world.scene = ObjectScene(
                ((Lab.from_hex(OVEREXPOSED), 1.0),), coverage=PATCH_COVERAGE
            )
        elif kind == "card":
            self.world.scene = CardScene(self.controller.card)
        elif kind == "empty":
            self.world.scene = ObjectScene()
        else:
            if colours is not None:
                self._object = tuple(Lab.from_hex(c).to_hex() for c in colours)
            pairs = tuple(
                (Lab.from_hex(c), share) for c, share in zip(self._object, _SHARES, strict=False)
            )
            self.world.scene = ObjectScene(pairs)
        self._scene = kind
        self._scene_patch = patch if kind == "patch" else None

    def set_patch(self, patch: int | None) -> None:
        patches = self.controller.card.patches
        if patch is not None and not 0 <= patch < len(patches):
            raise ValueError("unknown patch")
        self.world.place_under_sensor(None if patch is None else patches[patch].lab)
        self._patch = patch

    # Helper -----------------------------------------------------------------

    def prepare(self, command: str, args: dict[str, Any]) -> None:
        """Do by hand what ``command`` expects the user to have done."""
        if not self.assist:
            return
        status = self.controller.status()
        if not status.allows(command):
            return  # the controller will refuse it; leave the world alone
        if command in _FRESH_CUP:
            self.world.empty_cup()
            self.set_patch(None)
        elif command == "capture":
            if self._scene != "object":
                self.set_scene("object")
        elif command == "capture_camera_calibration":
            if not self.controller.card.is_list:
                self.set_scene("card")
        elif command == "capture_flat_frame":
            mishap, self.mishap = self.mishap == "flat", None
            self.set_scene("object" if mishap else "empty")
        elif command == "capture_patch":
            info = status.calibration
            if info is None:
                return
            patch = args.get("patch")
            patch = info.next_patch if patch is None else patch
            if self.mishap == "patch":
                self.mishap = None
                self.set_scene("overexposed")
            elif isinstance(patch, int) and 0 <= patch < len(self.controller.card.patches):
                self.set_scene("patch", patch=patch)
        elif command == "measure_sensor_step":
            info = status.calibration
            if info is None:
                return
            if info.next_step == "patch":
                patch = args.get("patch")
                self.set_patch(info.next_patch if patch is None else patch)
            else:
                # Dark and white value are taken over the empty, white ground.
                self.world.empty_cup()
                self.set_patch(None)
        elif command in ("save_calibration", "end_session"):
            self.set_patch(None)
            if self._scene != "object":
                self.set_scene("object")


def create_sim_router(desk: SimDesk, changed) -> APIRouter:
    """Routes of the simulator panel. ``changed()`` pushes the new picture."""
    router = APIRouter(prefix="/api/sim", tags=["simulator"])

    def done() -> dict[str, Any]:
        changed()
        return desk.snapshot()

    @router.get("")
    def state() -> dict[str, Any]:
        return desk.snapshot()

    @router.post("/estop")
    def estop(body: EstopBody) -> dict[str, Any]:
        if body.pressed:
            desk.world.press_estop()
        else:
            desk.world.release_estop()
        return done()

    @router.post("/scene")
    def scene(body: SceneBody) -> dict[str, Any]:
        try:
            desk.set_scene(body.kind, body.colours, body.patch)
        except ValueError:
            raise HTTPException(422, "Die Farbe oder das Farbfeld ist ungültig.") from None
        return done()

    @router.post("/cup")
    def cup() -> dict[str, Any]:
        desk.world.empty_cup()
        return done()

    @router.post("/sensor")
    def sensor(body: SensorBody) -> dict[str, Any]:
        try:
            desk.set_patch(body.patch)
        except ValueError:
            raise HTTPException(422, "Dieses Farbfeld gibt es nicht.") from None
        return done()

    @router.post("/fault")
    def fault(body: FaultBody) -> dict[str, Any]:
        if body.kind is None:
            desk.world.clear_fault(body.component)
        else:
            desk.world.inject_fault(body.component, FaultKind(body.kind))
        return done()

    @router.post("/jam")
    def jam(body: JamBody) -> dict[str, Any]:
        component = Component(body.component)
        if body.jammed:
            desk.world.jam_output(component)
        else:
            desk.world.free_output(component)
        return done()

    @router.post("/mishap")
    def mishap(body: MishapBody) -> dict[str, Any]:
        desk.mishap = body.kind
        return done()

    @router.post("/assist")
    def assist(body: AssistBody) -> dict[str, Any]:
        desk.assist = body.enabled
        return done()

    return router
