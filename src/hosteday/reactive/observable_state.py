"""Reactive state container with immediate replay on subscribe."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Generic, TypeVar

T = TypeVar("T")
_CLOSE_SENTINEL = object()


class ObservableState(Generic[T]):
    """Async state holder equivalent to Kotlin ``StateFlow`` and Dart replay streams."""

    def __init__(self, initial: T, *, distinct_until_changed: bool = False) -> None:
        self._value: T = initial
        self._distinct: bool = distinct_until_changed
        self._subscribers: set[asyncio.Queue[T | object]] = set()
        self._closed: bool = False

    @property
    def value(self) -> T:
        return self._value

    @property
    def is_closed(self) -> bool:
        return self._closed

    def emit(self, value: T) -> None:
        """Updates the current value and notifies all active subscribers."""
        if self._closed:
            return
        if self._distinct and value == self._value:
            return
        self._value = value
        for queue in list(self._subscribers):
            queue.put_nowait(value)

    async def stream(self, *, replay_current: bool = True) -> AsyncIterator[T]:
        """Yields the current value immediately (when ``replay_current`` is True), then live updates."""
        queue: asyncio.Queue[T | object] = asyncio.Queue()
        if replay_current:
            queue.put_nowait(self._value)
        if self._closed:
            if replay_current:
                yield self._value
            return

        self._subscribers.add(queue)
        try:
            while True:
                item = await queue.get()
                if item is _CLOSE_SENTINEL:
                    break
                yield item  # type: ignore[misc]
        finally:
            self._subscribers.discard(queue)

    async def close(self) -> None:
        """Closes the state stream and completes all active subscriber iterators."""
        if self._closed:
            return
        self._closed = True
        for queue in list(self._subscribers):
            queue.put_nowait(_CLOSE_SENTINEL)
        self._subscribers.clear()
