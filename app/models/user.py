from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class User:
    """Domain representation of an application user."""

    user_id: int | None
    email: str
    password_hash: str
    full_name: str
    role: str
    is_active: bool
    created_at: str

    @classmethod
    def from_row(cls, row: Any) -> "User":
        """Convert a SQLite row into a User model."""
        return cls(
            user_id=int(row["user_id"]),
            email=str(row["email"]),
            password_hash=str(row["password_hash"]),
            full_name=str(row["full_name"]),
            role=str(row["role"]).strip().upper(),
            is_active=bool(row["is_active"]),
            created_at=str(row["created_at"]),
        )
