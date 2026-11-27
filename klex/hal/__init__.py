"""Hardware abstraction: interfaces, the factory and the pump calibration.

Importing this package never loads a hardware library.
"""

from klex.hal.clock import SystemClock
from klex.hal.factory import create_hardware, hardware_mode
from klex.hal.interfaces import (
    N_SENSOR_VALUES,
    SPECTRAL_WAVELENGTHS_NM,
    Actuator,
    Camera,
    Clock,
    ColourSensor,
    Component,
    Device,
    DisplayStatus,
    EmergencyStop,
    Fault,
    FaultKind,
    Hardware,
    HardwareError,
    HardwareFault,
    PumpBank,
    PumpRun,
    SafetyViolation,
    SensorReading,
    StatusDisplay,
    Stirrer,
    average_readings,
)
from klex.hal.pump_calibration import PumpCalibration

__all__ = [
    "N_SENSOR_VALUES",
    "SPECTRAL_WAVELENGTHS_NM",
    "Actuator",
    "Camera",
    "Clock",
    "ColourSensor",
    "Component",
    "Device",
    "DisplayStatus",
    "EmergencyStop",
    "Fault",
    "FaultKind",
    "Hardware",
    "HardwareError",
    "HardwareFault",
    "PumpBank",
    "PumpCalibration",
    "PumpRun",
    "SafetyViolation",
    "SensorReading",
    "StatusDisplay",
    "Stirrer",
    "SystemClock",
    "average_readings",
    "create_hardware",
    "hardware_mode",
]
