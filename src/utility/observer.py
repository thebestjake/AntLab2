"""A minimal subject/observer implementation.

The model notifies views through these classes rather than the model being a
QObject, so the whole model layer stays free of Qt and can be unit tested on
its own.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum, auto


class Changed(Enum):
    """What changed, so observers can repaint only what they care about.

    Splitting COLORS_CHANGED from RULES_CHANGED encodes a hard rule:
    recolouring states must not reset the world, while changing the
    rules may.
    """

    TICKED = auto()          # world advanced; repaint grid + stats
    RULES_CHANGED = auto()   # ruleset replaced; world was reset
    COLORS_CHANGED = auto()  # display only; world untouched
    ANTS_CHANGED = auto()    # ants added/removed/teleported


@dataclass(frozen=True)
class Notification:
    """Payload handed to observers.

    ``step`` carries the simulation step count so a view can throttle repaints
    or display progress without asking the model again.
    """

    what: Changed
    step: int = 0


class Observer:
    """Wraps a callback, and is only ever equal to itself."""

    def __init__(self, call_back: Callable[[Notification], None]):
        self._call_back = call_back

    def update(self, notification: Notification) -> None:
        self._call_back(notification)

    @property
    def call_back(self) -> Callable[[Notification], None]:
        return self._call_back


class Subject:
    """Holds observers and broadcasts notifications to them."""

    def __init__(self) -> None:
        self._observers: list[Observer] = []

    def register_observer(self, observer: Observer) -> None:
        """Register an observer. Duplicates are ignored."""
        if observer not in self._observers:
            self._observers.append(observer)

    def register(self, call_back: Callable[[Notification], None] | Observer) -> Observer:
        """Register a bare callable, or an already-built Observer.

        Accepting both is deliberate: passing an Observer to a register() that
        only took callables would wrap it in a second Observer and fail with a
        confusing "'Observer' object is not callable" deep inside a tick.

        Returns the Observer so a caller can keep a reference, which they need
        both to unregister later and to keep the callback alive.
        """
        if isinstance(call_back, Observer):
            self.register_observer(call_back)
            return call_back
        observer = Observer(call_back)
        self.register_observer(observer)
        return observer

    def unregister_observer(self, observer: Observer) -> None:
        """Remove an observer. Missing observers are ignored."""
        if observer in self._observers:
            self._observers.remove(observer)

    def clear_observers(self) -> None:
        self._observers.clear()

    @property
    def observer_count(self) -> int:
        return len(self._observers)

    def update(self, what: Changed, step: int = 0) -> None:
        """Broadcast to every observer, in registration order.

        Iterates over a copy so an observer may unregister itself from inside
        its own callback without disturbing the loop.
        """
        notification = Notification(what=what, step=step)
        for observer in list(self._observers):
            observer.update(notification)


@dataclass
class ObserverRecorder:
    """Test helper: an Observer that records what it received."""

    received: list[Notification] = field(default_factory=list)

    def observer(self) -> Observer:
        return Observer(self._record)

    def _record(self, notification: Notification) -> None:
        self.received.append(notification)

    def whats(self) -> list[Changed]:
        return [n.what for n in self.received]
