"""Who is performing an operation. Passed into services so business logic is framework-independent."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.enums import Role


@dataclass(frozen=True)
class Actor:
    branch_id: int
    user_id: int | None
    name: str
    role: Role | None  # None for system/camera actors
    ip: str | None = None

    @property
    def is_system(self) -> bool:
        return self.user_id is None

    @classmethod
    def system(cls, branch_id: int, label: str = "system") -> Actor:
        return cls(branch_id=branch_id, user_id=None, name=label, role=None)
