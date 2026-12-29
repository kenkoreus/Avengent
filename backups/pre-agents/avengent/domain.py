"""Shared workflow vocabulary with no external service imports."""

from dataclasses import dataclass
from datetime import datetime, timezone

WAITING = "WAITING_SCRIPT_APPROVAL"
DECISIONS = {"approve": "SCRIPT_APPROVED", "revise": "REVISION_REQUESTED", "reject": "REJECTED"}


class InvalidAction(Exception):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Pause(Exception):
    pass


class ValidationError(ValueError):
    """Only schema-owned paths and fixed rule names are safe to log."""

    def __init__(self, path, rule):
        self.path = path
        self.rule = rule
        super().__init__(rule)


@dataclass
class Diagnostics:
    stage: str = "research"
    http_status: int | None = None
    finish_reason: str | None = None
