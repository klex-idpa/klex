from __future__ import annotations

import pytest

from klex.config import Settings
from klex.hal.sim import SimHardware, create_sim_hardware


@pytest.fixture
def settings() -> Settings:
    return Settings()


@pytest.fixture
def raw_hw(settings: Settings) -> SimHardware:
    """A simulated device straight after power-on: nothing initialised."""
    return create_sim_hardware(settings)


@pytest.fixture
def hw(raw_hw: SimHardware) -> SimHardware:
    assert raw_hw.initialise() == []
    return raw_hw
