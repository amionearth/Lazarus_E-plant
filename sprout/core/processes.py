"""Inference resource governor and process health management."""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger("sprout.processes")


class HeavyInferenceGovernor:
    """Limits concurrent heavy local neural model calls on Ryzen 5 CPU."""

    def __init__(self, max_vlm: int = 1, max_llm: int = 1) -> None:
        self.vlm_sem = asyncio.Semaphore(max_vlm)
        self.llm_sem = asyncio.Semaphore(max_llm)
        self.active_vlm_count = 0
        self.active_llm_count = 0

    async def acquire_vlm(self) -> bool:
        if self.vlm_sem.locked():
            return False
        await self.vlm_sem.acquire()
        self.active_vlm_count += 1
        return True

    def release_vlm(self) -> None:
        self.active_vlm_count = max(0, self.active_vlm_count - 1)
        self.vlm_sem.release()

    async def acquire_llm(self) -> bool:
        if self.llm_sem.locked():
            return False
        await self.llm_sem.acquire()
        self.active_llm_count += 1
        return True

    def release_llm(self) -> None:
        self.active_llm_count = max(0, self.active_llm_count - 1)
        self.llm_sem.release()


governor = HeavyInferenceGovernor()
