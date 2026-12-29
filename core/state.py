"""Shared workflow vocabulary with no external service imports."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import TypedDict

WAITING = "WAITING_SCRIPT_APPROVAL"
DECISIONS = {"approve": "SCRIPT_APPROVED", "revise": "REVISION_REQUESTED", "reject": "REJECTED"}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class Diagnostics:
    stage: str = "research"
    http_status: int | None = None
    finish_reason: str | None = None


class VideoState(TypedDict):
    task_id: str
    phase: str
    version: int
    step: str
    decision: str
    failed: bool
