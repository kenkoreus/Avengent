"""Code-defined, process-local agents. Never load modules from request data."""

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from core.logging import log

Step = Callable[[], Awaitable[bool]]


@dataclass(frozen=True)
class Agent:
    agent_id: str
    title: str
    steps: tuple[tuple[str, Step], ...]

    def __post_init__(self):
        names = [name for name, _ in self.steps]
        if not self.title.strip() or not names or len(set(names)) != len(names):
            raise ValueError("Missing or duplicate capability")
        if not all(re.fullmatch("[a-z][a-z0-9-]{0,62}", key) for key in [self.agent_id, *names]):
            raise ValueError("Invalid identifier")
        if not all(callable(step) for _, step in self.steps):
            raise TypeError("Missing handler")


class Registry:
    def __init__(self, *agents: Agent):
        self._agents = {}
        self._workers = {}
        for agent in agents:
            if agent.agent_id in self._agents:
                raise ValueError("Duplicate agent")
            self._agents[agent.agent_id] = agent

    def catalog(self):
        return [
            dict(agent_id=a.agent_id, title=a.title, capabilities=[key for key, _ in a.steps])
            for a in self._agents.values()
        ]

    def worker(self, agent_id):
        if agent_id not in self._agents:
            raise ValueError("Unknown agent")
        if agent_id not in self._workers:
            self._workers[agent_id] = Worker(self._agents[agent_id])
        return self._workers[agent_id]


class Worker:
    """One task at a time, rotating queues so a busy queue cannot starve the others."""

    def __init__(self, agent: Agent):
        self.agent = agent
        self.cursor = 0
        self.lock = asyncio.Lock()

    async def tick(self, stop=None):
        async with self.lock:
            steps = self.agent.steps
            for _ in steps:
                if stop is not None and stop.is_set():
                    break
                name, step = steps[self.cursor]
                self.cursor = (self.cursor + 1) % len(steps)
                if await step():
                    return name
        return None

    async def run(self, stop):
        delay = 1
        log("worker_started", agent=self.agent.agent_id)
        try:
            while not stop.is_set():
                try:
                    if await self.tick(stop):
                        delay = 1
                        continue
                except Exception as exc:
                    log("worker_step_failed", exc, agent=self.agent.agent_id)
                try:
                    await asyncio.wait_for(stop.wait(), timeout=delay)
                except TimeoutError:
                    delay = min(10, delay * 2)
        finally:
            log("worker_stopped", agent=self.agent.agent_id)
