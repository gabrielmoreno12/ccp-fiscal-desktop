"""PGDAS-D transmission stopwatch.

Elapsed time is measured only with a monotonic clock so wall-clock jumps
(NTP, DST, manual adjustments) cannot produce negative or skipped values.
"""
from __future__ import annotations

import time
from typing import Callable, Iterable

PDF_PAIR = frozenset({'receipt', 'guide'})


def format_elapsed(seconds: float) -> str:
    """Format elapsed seconds as MM:SS, or HH:MM:SS from one hour onward."""
    total = max(0, int(seconds))
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if total >= 3600:
        return f'{hours:02d}:{minutes:02d}:{secs:02d}'
    return f'{minutes:02d}:{secs:02d}'


def company_pdfs_saved(archived_kinds: Iterable[str] | None) -> bool:
    """True only after both PGDAS-D PDFs of a company are confirmed on disk."""
    return set(archived_kinds or ()) == PDF_PAIR


def should_stop_after_company(*, pdfs_saved: bool, remaining_companies: int) -> bool:
    """Stop only after the last .pdf of the last company is confirmed saved."""
    return bool(pdfs_saved) and int(remaining_companies) <= 0


class TransmissionTimer:
    """Start/stop stopwatch with an injectable monotonic clock."""

    def __init__(self, clock: Callable[[], float] | None = None):
        self._clock = clock or time.monotonic
        self._origin: float | None = None
        self._frozen = 0.0
        self.running = False

    def elapsed(self) -> float:
        if self.running and self._origin is not None:
            return max(0.0, self._clock() - self._origin)
        return max(0.0, self._frozen)

    def display(self) -> str:
        return format_elapsed(self.elapsed())

    def start(self) -> bool:
        """Reset to 00:00 and start. Duplicate starts while running are ignored."""
        if self.running:
            return False
        self._origin = self._clock()
        self._frozen = 0.0
        self.running = True
        return True

    def stop(self) -> str:
        if self.running and self._origin is not None:
            self._frozen = max(0.0, self._clock() - self._origin)
            self.running = False
            self._origin = None
        elif self.running:
            self._frozen = max(0.0, self._frozen)
            self.running = False
            self._origin = None
        return self.display()


class TransmissionSession:
    """Maps the real PGDAS-D/Bridge flow onto start and exact-stop rules."""

    def __init__(self, timer: TransmissionTimer | None = None):
        self.timer = timer or TransmissionTimer()
        self.active = False

    def started(self) -> bool:
        started = self.timer.start()
        if started:
            self.active = True
        return started

    def company_archived(self, archived_kinds, remaining_companies: int, *, required=PDF_PAIR) -> bool:
        """Keep running until the last required PDF of the last company is saved."""
        if not self.active:
            return False
        if should_stop_after_company(
            pdfs_saved=set(archived_kinds or ()) == required,
            remaining_companies=remaining_companies,
        ):
            self.timer.stop()
            self.active = False
            return True
        return False

    def terminated(self) -> str:
        """Stop cleanly on cancel, error, disconnect or window close."""
        text = self.timer.stop()
        self.active = False
        return text
