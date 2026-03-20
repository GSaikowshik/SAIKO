from __future__ import annotations

import asyncio
import queue
import threading
from concurrent.futures import Future
from dataclasses import dataclass
from typing import Any, Callable

UIHandler = Callable[[dict[str, Any]], Any]


@dataclass(slots=True)
class UIEvent:
    name: str
    payload: dict[str, Any]


class GuiEventLoop:
    """
    A small event-loop bridge for GUI-style apps.

    Design:
    - UI events are queued quickly from any thread.
    - UI events are drained on the GUI/main thread via process_ui_events().
    - Async tasks run on a dedicated asyncio loop in a background thread.

    This mirrors the split-thread model used by frameworks that separate UI work
    from asynchronous/background execution.
    """

    def __init__(self, max_ui_queue_size: int = 0) -> None:
        self._ui_events: queue.Queue[UIEvent] = queue.Queue(maxsize=max_ui_queue_size)
        self._handlers: dict[str, UIHandler] = {}

        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None

        self._running = threading.Event()
        self._stopping = threading.Event()
        self._start_lock = threading.Lock()

    def start(self) -> None:
        """Start the background asyncio loop thread."""
        with self._start_lock:
            if self._running.is_set():
                return

            self._stopping.clear()
            self._loop_thread = threading.Thread(
                target=self._run_async_loop,
                name="GuiAsyncLoopThread",
                daemon=True,
            )
            self._loop_thread.start()

            while self._loop is None:
                pass

            self._running.set()

    def stop(self, timeout: float = 2.0) -> None:
        """Stop the background asyncio loop thread."""
        if not self._running.is_set():
            return

        self._stopping.set()

        if self._loop and self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)

        if self._loop_thread:
            self._loop_thread.join(timeout=timeout)

        self._loop = None
        self._loop_thread = None
        self._running.clear()

    def register_handler(self, event_name: str, handler: UIHandler) -> None:
        """Register a callback for a UI event name."""
        self._handlers[event_name] = handler

    def post_ui_event(self, event_name: str, **payload: Any) -> None:
        """Enqueue a UI event quickly without doing heavy work inline."""
        event = UIEvent(name=event_name, payload=payload)
        self._ui_events.put_nowait(event)

    def process_ui_events(self, max_events: int = 32) -> int:
        """
        Drain up to max_events from the queue.

        Call this from your GUI framework's main-thread tick/timer hook.
        Returns the number of events processed.
        """
        processed = 0

        while processed < max_events:
            try:
                event = self._ui_events.get_nowait()
            except queue.Empty:
                break

            handler = self._handlers.get(event.name)
            if handler is not None:
                try:
                    result = handler(event.payload)
                    if asyncio.iscoroutine(result):
                        self.submit_coroutine(result)
                except Exception as exc:  # pragma: no cover
                    print(f"[GuiEventLoop] handler error for '{event.name}': {exc}")

            processed += 1

        return processed

    def submit_coroutine(self, coro: Any) -> Future[Any]:
        """Run an async coroutine on the background loop."""
        if not self._running.is_set() or self._loop is None:
            raise RuntimeError("GuiEventLoop is not started")

        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def run_in_executor(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future[Any]:
        """Run a sync callable on the async loop's default executor."""

        async def _runner() -> Any:
            assert self._loop is not None
            return await self._loop.run_in_executor(None, lambda: fn(*args, **kwargs))

        return self.submit_coroutine(_runner())

    def emit_button_tap(self, button_id: str) -> None:
        """Convenience helper for a common UI event."""
        self.post_ui_event("button_tap", button_id=button_id)

    def _run_async_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop

        try:
            loop.run_forever()
        finally:
            pending = asyncio.all_tasks(loop=loop)
            for task in pending:
                task.cancel()

            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))

            loop.close()


if __name__ == "__main__":
    # Tiny demo usage.
    import time

    async def fetch_data(payload: dict[str, Any]) -> None:
        await asyncio.sleep(0.2)
        print(f"Fetched data for button: {payload['button_id']}")

    event_loop = GuiEventLoop()
    event_loop.start()

    def on_button_tap(payload: dict[str, Any]) -> Any:
        print(f"UI handled tap: {payload['button_id']}")
        return fetch_data(payload)

    event_loop.register_handler("button_tap", on_button_tap)

    event_loop.emit_button_tap("save")
    event_loop.emit_button_tap("cancel")

    for _ in range(10):
        event_loop.process_ui_events()
        time.sleep(0.05)

    event_loop.stop()
