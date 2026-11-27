"""With a speed factor the simulator must not turn a late host into extra time.

A busy machine wakes a sleeping thread late. At speed 200, 40 ms of lateness
would be 8 virtual seconds. These tests make the host late on purpose, without
really waiting, and compare with the same device on instant virtual time.
"""

from __future__ import annotations

import threading
import time

import pytest

from klex.hal.sim import SimClock, SimConfig, SimHardware, create_sim_hardware

SPEED = 200.0
LATENESS_S = 0.04  # real seconds every wait overshoots: 8 virtual seconds


@pytest.fixture
def late_host(monkeypatch):
    """Real time is faked: every wait returns ``LATENESS_S`` too late."""
    real = [100.0]

    def real_wait(self, seconds, cancel):
        real[0] += seconds + LATENESS_S

    monkeypatch.setattr(SimClock, "_real_now", lambda self: real[0])
    monkeypatch.setattr(SimClock, "_real_wait", real_wait)
    return real


def _device(speed: float) -> SimHardware:
    hw = create_sim_hardware(config=SimConfig(speed=speed))
    assert hw.initialise() == []
    return hw


def test_completed_run_delivers_exactly_the_requested_duration(late_host):
    reference = _device(0.0)
    reference.pumps.run(0, 10.0)
    expected = reference.world.cup_volumes()[0]

    hw = _device(SPEED)
    start = hw.clock.now()
    run = hw.pumps.run(0, 10.0)

    assert run.completed and run.actual_s == 10.0
    assert hw.world.cup_volumes()[0] == pytest.approx(expected, rel=1e-9)
    assert hw.clock.now() - start == pytest.approx(10.0, abs=1e-9)
    # The host really was late, the simulator just did not book it.
    assert (late_host[0] - 100.0) * SPEED > 11.0


def test_nothing_flows_after_the_run_however_late_the_driver_returns(late_host):
    hw = _device(SPEED)
    hw.pumps.run(1, 5.0)
    volume = hw.world.cup_volumes()[1]
    late_host[0] += 3.0  # the host stalls for three real seconds
    hw.clock.sleep(20.0)
    assert hw.world.cup_volumes()[1] == volume
    assert hw.world.pump_flowing() is None


def test_interrupted_run_books_the_time_that_really_passed(late_host):
    def run_with_stop(speed: float):
        hw = _device(speed)
        hw.clock.call_later(2.0, hw.safe_stop)
        run = hw.pumps.run(2, 10.0)
        return run, hw.world.cup_volumes()[2]

    reference_run, expected = run_with_stop(0.0)
    run, volume = run_with_stop(SPEED)

    assert not run.completed
    assert run.actual_s == pytest.approx(reference_run.actual_s) == pytest.approx(2.0)
    assert run.actual_s <= run.requested_s
    assert volume == pytest.approx(expected, rel=1e-9)


def test_stop_arriving_after_the_end_does_not_lengthen_the_run(late_host):
    # The stop comes when the run is already over in virtual time.
    hw = _device(SPEED)
    hw.clock.call_later(10.0, hw.safe_stop)
    run = hw.pumps.run(0, 10.0)
    assert run.actual_s == pytest.approx(10.0)
    assert run.actual_s <= 10.0

    reference = _device(0.0)
    reference.pumps.run(0, 10.0)
    assert hw.world.cup_volumes()[0] == pytest.approx(reference.world.cup_volumes()[0], rel=1e-9)


def test_sleeps_last_exactly_as_long_as_asked(late_host):
    hw = _device(SPEED)
    start = hw.clock.now()
    for seconds in (10.0, 3.0, 0.5, 0.0):
        before = hw.clock.now()
        assert hw.clock.sleep(seconds) is True
        assert hw.clock.now() - before == pytest.approx(seconds, abs=1e-9)
    assert hw.clock.now() - start == pytest.approx(13.5, abs=1e-9)
    assert (hw.clock.wall() - hw.clock.wall()).total_seconds() == 0.0


def test_events_fire_at_their_virtual_time(late_host):
    hw = _device(SPEED)
    start = hw.clock.now()
    seen: list[float] = []
    hw.clock.call_later(3.0, lambda: seen.append(hw.clock.now() - start))
    hw.clock.call_later(7.0, lambda: seen.append(hw.clock.now() - start))
    hw.clock.sleep(10.0)
    assert seen == pytest.approx([3.0, 7.0], abs=1e-9)


def test_stirring_and_settling_are_not_stretched(late_host):
    def stir(speed: float) -> tuple[float, float]:
        hw = _device(speed)
        hw.world.fill_cup((3.0, 1.0, 4.0, 1.0, 31.0))
        hw.pumps.run(1, 6.0)
        start = hw.clock.now()
        hw.stirrer.on()
        hw.clock.sleep(1.0)  # short on purpose: every extra second would show
        hw.stirrer.off()
        hw.clock.sleep(0.5)
        return hw.world.unmixed_share(), hw.clock.now() - start

    expected_share, _ = stir(0.0)
    share, elapsed = stir(SPEED)
    assert elapsed == pytest.approx(1.5, abs=1e-9)
    assert share == pytest.approx(expected_share, rel=1e-6)


def test_cancelled_sleep_ends_early_on_a_late_host(late_host):
    hw = _device(SPEED)
    cancel = threading.Event()
    hw.clock.call_later(3.0, cancel.set)
    start = hw.clock.now()
    assert hw.clock.sleep(10.0, cancel) is False
    assert 3.0 <= hw.clock.now() - start <= 10.0


def test_time_waits_for_the_earliest_sleeper(late_host):
    # A second, shorter sleep starts while a long one is waiting. Virtual time
    # may not pass the end of the shorter one before it has returned.
    hw = _device(SPEED)
    inner: list[float] = []

    def short_sleep() -> None:
        before = hw.clock.now()
        hw.clock.sleep(2.0)
        inner.append(hw.clock.now() - before)

    start = hw.clock.now()
    hw.clock.call_later(1.0, short_sleep)
    hw.clock.sleep(10.0)
    assert inner == pytest.approx([2.0], abs=1e-9)
    assert hw.clock.now() - start == pytest.approx(10.0, abs=1e-9)


def test_sleepers_in_two_threads_both_finish():
    # Real threads and real time: no sleep may return early, whatever the load.
    hw = _device(SPEED)
    slept: dict[str, float] = {}

    def sleeper(name: str, seconds: float) -> None:
        before = hw.clock.now()
        assert hw.clock.sleep(seconds) is True
        slept[name] = hw.clock.now() - before

    threads = [
        threading.Thread(target=sleeper, args=("short", 4.0)),
        threading.Thread(target=sleeper, args=("long", 12.0)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert slept["short"] >= 4.0 - 1e-9
    assert slept["long"] >= 12.0 - 1e-9


def test_real_speed_factor_still_takes_real_time():
    # No faked host here: the run really waits, and still doses exactly.
    reference = _device(0.0)
    reference.pumps.run(0, 10.0)

    hw = _device(SPEED)
    started = time.perf_counter()
    run = hw.pumps.run(0, 10.0)
    elapsed = time.perf_counter() - started

    assert run.completed and run.actual_s == 10.0
    assert elapsed >= 10.0 / SPEED
    assert hw.world.cup_volumes()[0] == pytest.approx(reference.world.cup_volumes()[0], rel=1e-9)
