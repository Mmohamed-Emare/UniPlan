from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True, slots=True)
class Notification:
    """In-app notification owned by a student."""

    notification_id: int
    student_id: int
    title: str
    message: str
    notification_type: str
    related_entity_type: str | None
    related_entity_id: int | None
    scheduled_at: str | None
    sent_at: str | None
    read_at: str | None
    status: str
    channel: str
    created_at: str

    @classmethod
    def from_row(cls, row: Any) -> "Notification":
        related_entity_id = row["related_entity_id"]

        return cls(
            notification_id=int(row["notification_id"]),
            student_id=int(row["student_id"]),
            title=str(row["title"]),
            message=str(row["message"]),
            notification_type=str(row["notification_type"]),
            related_entity_type=row["related_entity_type"],
            related_entity_id=(
                int(related_entity_id)
                if related_entity_id is not None
                else None
            ),
            scheduled_at=row["scheduled_at"],
            sent_at=row["sent_at"],
            read_at=row["read_at"],
            status=str(row["status"]),
            channel=str(row["channel"]),
            created_at=str(row["created_at"]),
        )
