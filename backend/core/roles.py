from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    VIEWER = "VIEWER"
    DEVELOPER = "DEVELOPER"
    ADMIN = "ADMIN"

    @property
    def rank(self) -> int:
        return {"VIEWER": 1, "DEVELOPER": 2, "ADMIN": 3}[self.value]

    def at_least(self, other: Role) -> bool:
        return self.rank >= other.rank
