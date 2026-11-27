"""The person at the device.

Several tests need somebody who does or reads something: change the cup, read
a measuring cylinder, press the emergency stop, pull a plug. On the device the
runner asks on the console, in German, and waits. In simulation the simulator
plays the person: every request carries what the simulated world has to do or
what the true answer is.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, Protocol

Act = Callable[[Any], None]  # gets the simulated hardware bundle
Truth = Callable[[Any], Any]


class Person(Protocol):
    name: str

    def attach(self, hw: Any) -> None:
        """A new hardware bundle is in use (after every start of the device)."""
        ...

    def tell(self, text: str) -> None:
        """Information, nothing to do."""
        ...

    def do(self, text: str, act: Act | None = None) -> None:
        """Ask for an action and wait until it is done."""
        ...

    def now(self, text: str, act: Act | None = None, delay_s: float = 0.0) -> None:
        """Ask for an action at this moment, without waiting for it.

        May be called from the control thread, so it must return at once. In
        simulation the action happens ``delay_s`` simulated seconds later.
        """
        ...

    def read(self, text: str, truth: Truth) -> float:
        """Ask for a number the person reads off."""
        ...

    def see(self, text: str, truth: Truth) -> bool:
        """Ask a yes or no question about what the person observes."""
        ...


class ConsolePerson:
    """Prompts on the console and waits for the answer."""

    def __init__(
        self,
        name: str,
        ask: Callable[[str], str] = input,
        say: Callable[[str], None] = print,
    ) -> None:
        self.name = name
        self._ask = ask
        self._say = say
        self._lock = threading.Lock()

    def attach(self, hw: Any) -> None:
        pass

    def tell(self, text: str) -> None:
        with self._lock:
            self._say(f"  {text}")

    def do(self, text: str, act: Act | None = None) -> None:
        self._ask(f"\n> {text}\n  Erledigt? Weiter mit Enter: ")

    def now(self, text: str, act: Act | None = None, delay_s: float = 0.0) -> None:
        with self._lock:
            self._say(f"\n>>> JETZT: {text}")

    def read(self, text: str, truth: Truth) -> float:
        while True:
            answer = self._ask(f"\n> {text}\n  Zahl eingeben: ").strip().replace(",", ".")
            try:
                value = float(answer)
            except ValueError:
                self._say("  Das ist keine Zahl. Bitte noch einmal.")
                continue
            if value >= 0:
                return value
            self._say("  Die Zahl darf nicht negativ sein.")

    def see(self, text: str, truth: Truth) -> bool:
        while True:
            answer = self._ask(f"\n> {text}\n  j (ja) oder n (nein): ").strip().lower()
            if answer in ("j", "ja"):
                return True
            if answer in ("n", "nein"):
                return False


class SimPerson:
    """The simulator plays the person and answers with the truth of its world."""

    def __init__(self, name: str = "Simulator", say: Callable[[str], None] | None = None) -> None:
        self.name = name
        self._say = say
        self._hw: Any = None
        self.transcript: list[str] = []

    def attach(self, hw: Any) -> None:
        self._hw = hw

    def _log(self, text: str) -> None:
        self.transcript.append(text)
        if self._say is not None:
            self._say(f"  [Simulator] {text}")

    def tell(self, text: str) -> None:
        self._log(text)

    def do(self, text: str, act: Act | None = None) -> None:
        self._log(text)
        if act is not None:
            act(self._hw)

    def now(self, text: str, act: Act | None = None, delay_s: float = 0.0) -> None:
        self._log(f"JETZT: {text}")
        if act is None:
            return
        hw = self._hw
        if delay_s > 0:
            # Virtual time only moves while the control thread waits on it, so
            # the action lands in the middle of the step that is running.
            hw.clock.call_later(delay_s, lambda: act(hw))
        else:
            act(hw)

    def read(self, text: str, truth: Truth) -> float:
        value = float(truth(self._hw))
        self._log(f"{text} {value:.2f}")
        return value

    def see(self, text: str, truth: Truth) -> bool:
        answer = bool(truth(self._hw))
        self._log(f"{text} {'ja' if answer else 'nein'}")
        return answer
