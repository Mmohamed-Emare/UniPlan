import sqlite3

from app.models.notification import Notification


class NotificationRepository:
    """Persistence operations for student in-app notifications."""

    NOTIFICATION_SELECT = """
        SELECT
            notification_id,
            student_id,
            title,
            message,
            notification_type,
            related_entity_type,
            related_entity_id,
            scheduled_at,
            sent_at,
            read_at,
            status,
            channel,
            created_at
        FROM NOTIFICATION
    """

    @staticmethod
    def is_available(db: sqlite3.Connection) -> bool:
        """Return whether the H-08 notification tables are available."""

        row = db.execute(
            """
            SELECT COUNT(*)
            FROM sqlite_master
            WHERE type = 'table'
              AND name IN ('NOTIFICATION', 'STUDENT_PREFERENCE')
            """
        ).fetchone()

        return int(row[0] or 0) == 2

    def get_reminders_enabled(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> bool:
        """Read the student's reminder preference (enabled by default)."""

        row = db.execute(
            """
            SELECT reminders_enabled
            FROM STUDENT_PREFERENCE
            WHERE student_id = ?
            """,
            (student_id,),
        ).fetchone()

        if row is None:
            return True

        return bool(row[0])

    def cancel_pending_notifications(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> int:
        """Cancel pending reminders when the student disables reminders."""

        try:
            cursor = db.execute(
                """
                UPDATE NOTIFICATION
                SET status = 'CANCELLED'
                WHERE student_id = ?
                  AND status = 'PENDING'
                """,
                (student_id,),
            )
            db.commit()
            return cursor.rowcount

        except sqlite3.Error:
            db.rollback()
            raise

    def list_notifications(
        self,
        db: sqlite3.Connection,
        student_id: int,
        *,
        limit: int = 100,
    ) -> list[Notification]:
        rows = db.execute(
            self.NOTIFICATION_SELECT
            + """
            WHERE student_id = ?
              AND status IN ('SENT', 'READ')
            ORDER BY
                CASE WHEN status = 'SENT' THEN 0 ELSE 1 END,
                COALESCE(sent_at, created_at) DESC,
                notification_id DESC
            LIMIT ?
            """,
            (student_id, limit),
        ).fetchall()

        return [Notification.from_row(row) for row in rows]

    def count_unread(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> int:
        row = db.execute(
            """
            SELECT COUNT(*)
            FROM NOTIFICATION
            WHERE student_id = ?
              AND status = 'SENT'
            """,
            (student_id,),
        ).fetchone()

        return int(row[0] or 0)

    def mark_as_read(
        self,
        db: sqlite3.Connection,
        *,
        notification_id: int,
        student_id: int,
        read_at: str,
    ) -> bool:
        try:
            cursor = db.execute(
                """
                UPDATE NOTIFICATION
                SET
                    status = 'READ',
                    read_at = ?
                WHERE notification_id = ?
                  AND student_id = ?
                  AND status = 'SENT'
                """,
                (read_at, notification_id, student_id),
            )
            db.commit()
            return cursor.rowcount > 0

        except sqlite3.Error:
            db.rollback()
            raise

    def mark_all_as_read(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        read_at: str,
    ) -> int:
        try:
            cursor = db.execute(
                """
                UPDATE NOTIFICATION
                SET
                    status = 'READ',
                    read_at = ?
                WHERE student_id = ?
                  AND status = 'SENT'
                """,
                (read_at, student_id),
            )
            db.commit()
            return cursor.rowcount

        except sqlite3.Error:
            db.rollback()
            raise

    def create_if_missing(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        title: str,
        message: str,
        notification_type: str,
        related_entity_type: str,
        related_entity_id: int,
        scheduled_at: str,
        created_at: str,
    ) -> bool:
        """Create one pending in-app notification per related event."""

        try:
            existing = db.execute(
                """
                SELECT 1
                FROM NOTIFICATION
                WHERE student_id = ?
                  AND notification_type = ?
                  AND related_entity_type = ?
                  AND related_entity_id = ?
                  AND status <> 'CANCELLED'
                LIMIT 1
                """,
                (
                    student_id,
                    notification_type,
                    related_entity_type,
                    related_entity_id,
                ),
            ).fetchone()

            if existing is not None:
                return False

            db.execute(
                """
                INSERT INTO NOTIFICATION (
                    student_id,
                    title,
                    message,
                    notification_type,
                    related_entity_type,
                    related_entity_id,
                    scheduled_at,
                    status,
                    channel,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', 'IN_APP', ?)
                """,
                (
                    student_id,
                    title,
                    message,
                    notification_type,
                    related_entity_type,
                    related_entity_id,
                    scheduled_at,
                    created_at,
                ),
            )
            db.commit()
            return True

        except sqlite3.Error:
            db.rollback()
            raise

    def dispatch_due_notifications(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        now: str,
    ) -> int:
        """Mark due pending notifications as delivered to the in-app center."""

        try:
            cursor = db.execute(
                """
                UPDATE NOTIFICATION
                SET
                    status = 'SENT',
                    sent_at = ?
                WHERE student_id = ?
                  AND status = 'PENDING'
                  AND (scheduled_at IS NULL OR scheduled_at <= ?)
                """,
                (now, student_id, now),
            )
            db.commit()
            return cursor.rowcount

        except sqlite3.Error:
            db.rollback()
            raise
