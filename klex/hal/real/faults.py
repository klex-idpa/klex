"""One fault form for every way a real driver can fail (F63)."""

from __future__ import annotations

from klex.hal.interfaces import Component, Fault, FaultKind


class DeviceError(RuntimeError):
    """The component answered, but with an error or with nonsense."""


def fault_from(component: Component, exc: BaseException, doing: str) -> Fault:
    """Sort an exception into the three fault kinds of the HAL."""
    if isinstance(exc, TimeoutError):
        kind = FaultKind.TIMEOUT
    elif isinstance(exc, ValueError | RuntimeError):
        kind = FaultKind.IO
    else:
        # A device that does not acknowledge on the bus, a bus or a library
        # that is not there: the component gives no answer at all.
        kind = FaultKind.MISSING
    return Fault(component, kind, f"{doing}: {type(exc).__name__}: {exc}")
