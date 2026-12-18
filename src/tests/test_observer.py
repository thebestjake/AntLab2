"""Tests for the subject/observer utility."""

from __future__ import annotations

import pytest

from utility.observer import Changed, Notification, Observer, ObserverRecorder, Subject


def test_register_callable_and_receive_notification():
    subject = Subject()
    recorder = ObserverRecorder()
    observer = subject.register(recorder.observer())
    assert isinstance(observer, Observer)
    assert subject.observer_count == 1

    subject.update(Changed.TICKED, step=7)
    assert recorder.received == [Notification(Changed.TICKED, 7)]


def test_register_accepts_a_bare_lambda():
    subject = Subject()
    seen: list[Changed] = []
    subject.register(lambda n: seen.append(n.what))
    subject.update(Changed.COLORS_CHANGED)
    assert seen == [Changed.COLORS_CHANGED]


def test_register_is_idempotent_for_the_same_observer():
    subject = Subject()
    observer = Observer(lambda n: None)
    subject.register(observer)
    subject.register(observer)
    subject.register_observer(observer)
    assert subject.observer_count == 1


def test_registering_an_observer_twice_does_not_double_fire():
    subject = Subject()
    recorder = ObserverRecorder()
    observer = recorder.observer()
    subject.register(observer)
    subject.register(observer)
    subject.update(Changed.TICKED)
    assert len(recorder.received) == 1


def test_update_order_is_registration_order():
    subject = Subject()
    order: list[str] = []
    subject.register(lambda n: order.append("first"))
    subject.register(lambda n: order.append("second"))
    subject.update(Changed.TICKED)
    assert order == ["first", "second"]


def test_unregister():
    subject = Subject()
    recorder = ObserverRecorder()
    observer = subject.register(recorder.observer())
    subject.unregister_observer(observer)
    subject.update(Changed.TICKED)
    assert recorder.received == []
    assert subject.observer_count == 0


def test_unregister_missing_observer_is_ignored():
    subject = Subject()
    subject.unregister_observer(Observer(lambda n: None))
    assert subject.observer_count == 0


def test_observer_may_unregister_itself_mid_broadcast():
    """The broadcast iterates a copy, so self-removal cannot corrupt the loop."""
    subject = Subject()
    calls: list[int] = []

    def self_removing(notification: Notification) -> None:
        calls.append(1)
        subject.unregister_observer(lookup)

    lookup = subject.register(self_removing)
    subject.register(lambda n: calls.append(2))

    subject.update(Changed.TICKED)
    assert calls == [1, 2]
    subject.update(Changed.TICKED)
    assert calls == [1, 2, 2]


def test_clear_observers():
    subject = Subject()
    subject.register(lambda n: None)
    subject.register(lambda n: None)
    subject.clear_observers()
    assert subject.observer_count == 0


def test_notification_is_hashable_and_comparable():
    """Frozen dataclass, so tests and views can compare events cheaply."""
    a = Notification(Changed.TICKED, 3)
    b = Notification(Changed.TICKED, 3)
    assert a == b
    assert len({a, b}) == 1


def test_step_defaults_to_zero():
    assert Notification(Changed.ANTS_CHANGED).step == 0


def test_every_changed_member_is_distinct():
    members = list(Changed)
    assert len(members) == len({m.value for m in members})
    assert {Changed.TICKED, Changed.RULES_CHANGED,
            Changed.COLORS_CHANGED, Changed.ANTS_CHANGED} == set(members)


def test_a_raising_observer_does_not_silently_drop_others():
    """Documented behaviour: an exception propagates rather than being swallowed.

    The controller/global excepthook is responsible for handling it, so the
    utility layer stays simple and errors stay visible in tests.
    """
    subject = Subject()
    seen: list[str] = []
    subject.register(lambda n: (_ for _ in ()).throw(RuntimeError("boom")))
    subject.register(lambda n: seen.append("ran"))
    with pytest.raises(RuntimeError):
        subject.update(Changed.TICKED)
    assert seen == []
