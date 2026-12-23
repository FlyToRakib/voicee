"""Decides what each engine generates next. Live requests always go before long jobs."""

from __future__ import annotations

import asyncio
import contextlib
import heapq
import itertools
import logging
from collections.abc import Awaitable, Callable

import numpy as np

from .errors import VoiceeError

REALTIME, DIRECT, JOB = 0, 1, 2
Work = Callable[[], Awaitable[np.ndarray]]
log = logging.getLogger("voicee.scheduler")


class Scheduler:
    def __init__(self, max_waiting: int) -> None:
        self.max_waiting = max_waiting
        self._heap: list[tuple[int, int, Work, asyncio.Future]] = []
        self._order = itertools.count()
        self._wake = asyncio.Event()
        self._task: asyncio.Task | None = None

    def start(self) -> None:
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        for *_, future in self._heap:
            future.cancel()

    def waiting(self, live_only: bool = False) -> int:
        return sum(
            1 for item in self._heap if not item[3].done() and (not live_only or item[0] < JOB)
        )

    async def submit(self, work: Work, priority: int) -> np.ndarray:
        if priority < JOB and self.waiting(live_only=True) >= self.max_waiting:
            raise VoiceeError(
                429, "too_busy", "Voicee is busy right now. Try again shortly.", retry_after=1
            )
        future = asyncio.get_running_loop().create_future()
        heapq.heappush(self._heap, (priority, next(self._order), work, future))
        self._wake.set()
        # If the caller is cancelled, the future is cancelled and its work is skipped.
        return await future

    async def _run(self) -> None:
        while True:
            while not self._heap:
                self._wake.clear()
                await self._wake.wait()
            *_, work, future = heapq.heappop(self._heap)
            if future.done():
                continue
            try:
                result = await work()
            except asyncio.CancelledError:
                future.cancel()
                raise
            except Exception as error:
                if not future.done():
                    future.set_exception(error)
            else:
                if not future.done():
                    future.set_result(result)
