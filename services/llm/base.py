from typing import Protocol


class Provider(Protocol):
    async def generate(
        self, payload: dict, *, before_send=None, diagnostics=None
    ) -> tuple[str, int, int]: ...
