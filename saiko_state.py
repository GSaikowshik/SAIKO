from __future__ import annotations

from threading import RLock
from typing import Any, Callable, Generic, Protocol, TypeVar
import weakref

T = TypeVar("T")
StateCallback = Callable[[T], None]


class Renderable(Protocol):
    def render(self) -> Any:
        ...


class State(Generic[T]):
    """
    Reactive state container inspired by React's useState behavior.

    - Reading `value` returns current state.
    - Setting `value` notifies listeners.
    - Dependent components can be attached and will be re-rendered on updates.
    """

    def __init__(self, initial_value: T, on_change: StateCallback[T] | None = None) -> None:
        self._value = initial_value
        self._on_change = on_change
        self._subscribers: list[StateCallback[T]] = []
        self._components: list[weakref.ReferenceType[Renderable]] = []
        self._lock = RLock()

    @property
    def value(self) -> T:
        with self._lock:
            return self._value

    @value.setter
    def value(self, new_value: T) -> None:
        self.set(new_value)

    def set(self, new_value: T, *, force_notify: bool = False) -> None:
        """
        Update state and notify dependents.

        By default, notifications are skipped when the value is unchanged.
        Set `force_notify=True` to always re-render dependents.
        """
        with self._lock:
            old_value = self._value
            changed = old_value != new_value
            if not changed and not force_notify:
                return

            self._value = new_value
            subscribers = list(self._subscribers)

        if self._on_change is not None:
            self._on_change(new_value)

        for callback in subscribers:
            callback(new_value)

        self._rerender_components()

    def update(self, updater: Callable[[T], T]) -> None:
        """Apply a function to current value and publish the new value."""
        with self._lock:
            current = self._value
        self.set(updater(current))

    def subscribe(self, callback: StateCallback[T]) -> Callable[[], None]:
        """Subscribe to state changes. Returns an unsubscribe function."""
        with self._lock:
            self._subscribers.append(callback)

        def unsubscribe() -> None:
            with self._lock:
                if callback in self._subscribers:
                    self._subscribers.remove(callback)

        return unsubscribe

    def attach_component(self, component: Renderable) -> None:
        """
        Register a component as dependent on this state.

        The component must have a render() method. A weak reference is stored,
        so components can still be garbage-collected naturally.
        """
        with self._lock:
            for component_ref in self._components:
                existing = component_ref()
                if existing is component:
                    return

            self._components.append(weakref.ref(component))

    def use(self, component: Renderable) -> T:
        """
        Mark `component` as dependent and return current value.

        This mirrors the pattern of reading state during a component render.
        """
        self.attach_component(component)
        return self.value

    def _rerender_components(self) -> None:
        live_components: list[Renderable] = []

        with self._lock:
            alive_refs: list[weakref.ReferenceType[Renderable]] = []
            for component_ref in self._components:
                component = component_ref()
                if component is not None:
                    live_components.append(component)
                    alive_refs.append(component_ref)

            self._components = alive_refs

        for component in live_components:
            component.render()


if __name__ == "__main__":
    class CounterLabel:
        def __init__(self, counter_state: State[int]) -> None:
            self.counter_state = counter_state

        def render(self) -> None:
            value = self.counter_state.use(self)
            print(f"CounterLabel render -> count: {value}")

    counter = State[int](0)
    label = CounterLabel(counter)

    label.render()
    counter.value = 1
    counter.update(lambda prev: prev + 1)
