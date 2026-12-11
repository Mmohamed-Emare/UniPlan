from contextlib import contextmanager
import sqlite3

from app.models.student_profile import StudentProfile
from app.models.user import User


class UserRepository:
    """Handles persistence and retrieval of users and student profiles."""

    @contextmanager
    def transaction(self, db: sqlite3.Connection):
        """Run a multi-step user operation atomically."""

        db.execute("BEGIN IMMEDIATE")

        try:
            yield
        except Exception:
            db.rollback()
            raise
        else:
            db.commit()

    # --------------------------------------------------------
    # Authentication and registration
    # --------------------------------------------------------

    def get_by_email(
        self,
        db: sqlite3.Connection,
        email: str,
    ) -> User | None:
        row = db.execute(
            """
            SELECT
                user_id,
                email,
                password_hash,
                full_name,
                role,
                is_active,
                created_at
            FROM USER
            WHERE LOWER(email) = LOWER(?)
            LIMIT 1
            """,
            (email,),
        ).fetchone()

        return User.from_row(row) if row is not None else None

    def get_by_id(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ) -> User | None:
        row = db.execute(
            """
            SELECT
                user_id,
                email,
                password_hash,
                full_name,
                role,
                is_active,
                created_at
            FROM USER
            WHERE user_id = ?
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()

        return User.from_row(row) if row is not None else None

    def email_exists(
        self,
        db: sqlite3.Connection,
        email: str,
    ) -> bool:
        row = db.execute(
            """
            SELECT 1
            FROM USER
            WHERE LOWER(email) = LOWER(?)
            LIMIT 1
            """,
            (email,),
        ).fetchone()

        return row is not None

    def student_number_exists(
        self,
        db: sqlite3.Connection,
        student_number: str,
    ) -> bool:
        row = db.execute(
            """
            SELECT 1
            FROM STUDENT_PROFILE
            WHERE student_number = ?
            LIMIT 1
            """,
            (student_number,),
        ).fetchone()

        return row is not None

    def create_student(
        self,
        db: sqlite3.Connection,
        user: User,
        profile: StudentProfile,
    ) -> int:
        """Create USER and STUDENT_PROFILE atomically."""

        try:
            cursor = db.execute(
                """
                INSERT INTO USER (
                    email,
                    password_hash,
                    full_name,
                    role,
                    is_active,
                    created_at
                )
                VALUES (?, ?, ?, 'STUDENT', 1, ?)
                """,
                (
                    user.email,
                    user.password_hash,
                    user.full_name,
                    user.created_at,
                ),
            )

            user_id = int(cursor.lastrowid)

            db.execute(
                """
                INSERT INTO STUDENT_PROFILE (
                    user_id,
                    student_number,
                    program,
                    academic_level
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    user_id,
                    profile.student_number,
                    profile.program,
                    profile.academic_level,
                ),
            )

            db.commit()
            return user_id

        except sqlite3.Error:
            db.rollback()
            raise

    # --------------------------------------------------------
    # Admin user management
    # --------------------------------------------------------

    def list_admin_users(
        self,
        db: sqlite3.Connection,
        *,
        search_query: str,
        role_filter: str,
        status_filter: str,
    ) -> list[dict]:
        conditions = []
        parameters = []

        if search_query:
            conditions.append(
                """
                (
                    full_name LIKE ?
                    OR email LIKE ?
                    OR CAST(user_id AS TEXT) = ?
                )
                """
            )

            search_pattern = f"%{search_query}%"
            parameters.extend([
                search_pattern,
                search_pattern,
                search_query,
            ])

        if role_filter != "ALL":
            conditions.append("role = ?")
            parameters.append(role_filter)

        if status_filter == "ACTIVE":
            conditions.append("is_active = 1")
        elif status_filter == "INACTIVE":
            conditions.append("is_active = 0")

        where_clause = (
            "WHERE " + " AND ".join(conditions)
            if conditions
            else ""
        )

        rows = db.execute(
            f"""
            SELECT
                user_id,
                full_name,
                email,
                role,
                is_active,
                created_at
            FROM USER
            {where_clause}
            ORDER BY user_id DESC
            LIMIT 200
            """,
            parameters,
        ).fetchall()

        return [dict(row) for row in rows]

    def count_users(self, db: sqlite3.Connection) -> int:
        row = db.execute(
            "SELECT COUNT(*) AS total FROM USER"
        ).fetchone()

        return int(row["total"])

    def get_user_for_status_change(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ) -> dict | None:
        row = db.execute(
            """
            SELECT
                user_id,
                full_name,
                role,
                is_active
            FROM USER
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

        return dict(row) if row is not None else None

    def count_active_admins(self, db: sqlite3.Connection) -> int:
        row = db.execute(
            """
            SELECT COUNT(*) AS total
            FROM USER
            WHERE role = 'ADMIN'
              AND is_active = 1
            """
        ).fetchone()

        return int(row["total"])

    def create_staff_user(
        self,
        db: sqlite3.Connection,
        *,
        email: str,
        password_hash: str,
        full_name: str,
        role: str,
        created_at: str,
    ) -> int:
        cursor = db.execute(
            """
            INSERT INTO USER (
                email,
                password_hash,
                full_name,
                role,
                is_active,
                created_at
            )
            VALUES (?, ?, ?, ?, 1, ?)
            """,
            (
                email,
                password_hash,
                full_name,
                role,
                created_at,
            ),
        )

        return int(cursor.lastrowid)

    def update_user_status(
        self,
        db: sqlite3.Connection,
        user_id: int,
        is_active: bool,
    ) -> None:
        db.execute(
            """
            UPDATE USER
            SET is_active = ?
            WHERE user_id = ?
            """,
            (int(is_active), user_id),
        )
