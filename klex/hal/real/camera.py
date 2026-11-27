"""Camera Module 3 with picamera2, everything fixed (F10).

What is set comes from ``klex.vision.capture`` (session S2): the controls,
the stream format and the check of the metadata. This driver adds what only
the real camera needs.

From "The Picamera2 Library" manual (Raspberry Pi Ltd):

* Format "BGR888" is "ordered [R, G, B]" in the array (section 4.2.2 and
  appendix A), "RGB888" is [B, G, R].
* Controls set before ``start()`` are "applied on the very first frame"
  (section 5.1.2).
* ``Picamera2.global_camera_info()`` lists the attached cameras.
* A capture started with ``wait=False`` returns a job; ``job.get_result``
  "accepts a timeout parameter (in seconds) ... raising a TimeoutError".

The tuning file of the sensor holds two parts that follow the picture
content and are not controls (checked in ``pisp/data/imx708.json`` of the
Raspberry Pi libcamera): ``rpi.contrast`` with ``ce_enable`` (adaptive
contrast) and ``rpi.alsc`` with ``n_iter`` (adaptive lens shading). Both are
switched off in a copy of the tuning before the camera is opened.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

import numpy as np

from klex.config import Settings
from klex.hal.interfaces import Component, Fault, FaultKind, HardwareFault, SafetyViolation
from klex.hal.real.faults import DeviceError, fault_from
from klex.vision.capture import capture_controls, check_metadata, stream_configuration

CameraBackend = Callable[[], Any]
"""Returns the ``Picamera2`` class. Replaced by a fake in tests."""


def _picamera2_class() -> Any:
    from picamera2 import Picamera2

    return Picamera2


def fix_tuning(tuning: dict[str, Any], find: Callable[[dict, str], dict]) -> list[str]:
    """Switch off the adaptive parts of a tuning. Returns what was not found."""
    missing = []
    for algorithm, key in (("rpi.contrast", "ce_enable"), ("rpi.alsc", "n_iter")):
        try:
            find(tuning, algorithm)[key] = 0
        except (KeyError, StopIteration, TypeError):
            missing.append(f"{algorithm}.{key}")
    return missing


class RealCamera:
    component = Component.CAMERA

    def __init__(self, settings: Settings, backend: CameraBackend | None = None) -> None:
        self._camera_settings = settings.camera
        self._index = settings.wiring.camera_index
        self._tuning_file = settings.wiring.camera_tuning_file
        self._timeout_s = settings.camera.timeout_s
        self._backend = backend or _picamera2_class
        self._lock = threading.RLock()
        self._camera: Any = None
        self._initialised = False
        self.tuning_not_fixed: list[str] = []

    def initialise(self) -> None:
        with self._lock:
            self._shut()
            try:
                self._open()
            except HardwareFault:
                self._shut()
                raise
            except Exception as exc:
                self._shut()
                raise HardwareFault(fault_from(self.component, exc, "initialise")) from exc
            self._initialised = True

    def _open(self) -> None:
        settings = self._camera_settings
        try:
            cls = self._backend()
            cameras = cls.global_camera_info()
        except Exception as exc:
            raise HardwareFault(
                Fault(self.component, FaultKind.MISSING, f"picamera2 not usable: {exc}")
            ) from exc
        if len(cameras) <= self._index:
            raise HardwareFault(
                Fault(self.component, FaultKind.MISSING, f"no camera at index {self._index}")
            )
        tuning = cls.load_tuning_file(self._tuning_file)
        self.tuning_not_fixed = fix_tuning(tuning, cls.find_tuning_algo)
        if self.tuning_not_fixed:
            raise DeviceError(
                f"tuning file {self._tuning_file} has no {', '.join(self.tuning_not_fixed)}: "
                "the adaptive image processing cannot be switched off"
            )
        self._camera = cls(self._index, tuning=tuning)
        config = self._camera.create_still_configuration(main=stream_configuration(settings))
        self._camera.configure(config)
        self._camera.set_controls(capture_controls(settings))
        self._camera.start()
        for _ in range(settings.settle_frames):
            self._grab()
        metadata = self._wait(self._camera.capture_metadata(wait=False))
        problems = check_metadata(metadata, settings)
        if problems:
            raise DeviceError("camera does not hold the fixed settings: " + "; ".join(problems))

    def _wait(self, job: Any) -> Any:
        return job.get_result(timeout=self._timeout_s)

    def _grab(self) -> np.ndarray:
        return self._wait(self._camera.capture_array("main", wait=False))

    def capture(self) -> np.ndarray:
        with self._lock:
            if not self._initialised:
                raise SafetyViolation("camera used before initialise()")
            try:
                frame = np.asarray(self._grab())
                if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8:
                    raise DeviceError(f"unexpected frame {frame.shape} {frame.dtype}")
            except Exception as exc:
                raise HardwareFault(fault_from(self.component, exc, "capture")) from exc
            # A copy: the array of picamera2 may point into a camera buffer.
            return np.ascontiguousarray(frame).copy()

    def metadata(self) -> dict[str, Any]:
        """What the camera reports for the next frame. For the bring-up test
        (``tools/kameratest.py``), not part of the HAL."""
        with self._lock:
            if not self._initialised:
                raise SafetyViolation("camera used before initialise()")
            try:
                return dict(self._wait(self._camera.capture_metadata(wait=False)))
            except Exception as exc:
                raise HardwareFault(fault_from(self.component, exc, "metadata")) from exc

    def check(self) -> Fault | None:
        with self._lock:
            if self._initialised:
                # A running camera proves itself by delivering a frame. Asking
                # libcamera for its camera list would not notice a dead stream.
                try:
                    self._wait(self._camera.capture_metadata(wait=False))
                except Exception as exc:
                    return fault_from(self.component, exc, "check")
                return None
            try:
                cls = self._backend()
                if len(cls.global_camera_info()) <= self._index:
                    return Fault(
                        self.component, FaultKind.MISSING, f"no camera at index {self._index}"
                    )
            except Exception as exc:
                return Fault(self.component, FaultKind.MISSING, f"picamera2 not usable: {exc}")
            return None

    def _shut(self) -> None:
        camera, self._camera = self._camera, None
        self._initialised = False
        if camera is None:
            return
        for action in (camera.stop, camera.close):
            try:
                action()
            except Exception:
                continue

    def close(self) -> None:
        with self._lock:
            self._shut()
