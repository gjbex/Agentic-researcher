"""Foreground SIGINT translation for synchronous CLI execution."""

from __future__ import annotations

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Event
from types import FrameType


class ForegroundCancellation:
    """A process-local cancellation signal observed by the active executor."""

    def __init__(self) -> None:
        self._requested = Event()

    def request(self) -> None:
        self._requested.set()

    def is_cancelled(self) -> bool:
        return self._requested.is_set()


@contextmanager
def foreground_cancellation() -> Iterator[ForegroundCancellation]:
    """Use the first SIGINT as cancellation and the second as host interruption."""
    cancellation = ForegroundCancellation()
    previous = signal.getsignal(signal.SIGINT)

    def handle_interrupt(_signum: int, _frame: FrameType | None) -> None:
        if cancellation.is_cancelled():
            signal.default_int_handler(signal.SIGINT, _frame)
        cancellation.request()

    signal.signal(signal.SIGINT, handle_interrupt)
    try:
        yield cancellation
    finally:
        signal.signal(signal.SIGINT, previous)


__all__ = ["ForegroundCancellation", "foreground_cancellation"]
