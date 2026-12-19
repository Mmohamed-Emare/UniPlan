
from contextlib import contextmanager
import sqlite3
from typing import Iterator


class AIStudyLabRepository:
    """Database operations for the AI Study Lab."""

    @contextmanager
    def transaction(
        self,
        db: sqlite3.Connection,
    ) -> Iterator[None]:
        started_transaction = not db.in_transaction

        if started_transaction:
            db.execute("BEGIN IMMEDIATE")

        try:
            yield
        except Exception:
            if started_transaction:
                db.rollback()
            raise
        else:
            if started_transaction:
                db.commit()

    # --------------------------------------------------------
    # Uploaded study materials
    # --------------------------------------------------------

    def create_upload(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        title: str,
        original_file_name: str,
        stored_file_path: str,
        file_type: str,
        extracted_text: str,
        uploaded_at: str,
    ) -> int:

        with self.transaction(db):
            cursor = db.execute(
                """
                INSERT INTO STUDY_UPLOAD (
                    student_id,
                    course_id,
                    title,
                    original_file_name,
                    stored_file_path,
                    file_type,
                    extracted_text,
                    extraction_status,
                    uploaded_at
                )
                VALUES (?, NULL, ?, ?, ?, ?, ?, 'READY', ?)
                """,
                (
                    student_id,
                    title,
                    original_file_name,
                    stored_file_path,
                    file_type,
                    extracted_text,
                    uploaded_at,
                ),
            )

            return int(cursor.lastrowid)

    def list_uploads(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                su.upload_id,
                su.title,
                su.original_file_name,
                su.file_type,
                su.extraction_status,
                su.uploaded_at,
                COUNT(DISTINCT ao.ai_output_id) AS output_count,
                (
                    SELECT latest.ai_output_id
                    FROM AI_OUTPUT latest
                    WHERE latest.upload_id = su.upload_id
                      AND latest.output_type = "QUIZ"
                    ORDER BY latest.created_at DESC, latest.ai_output_id DESC
                    LIMIT 1
                ) AS latest_quiz_id
            FROM STUDY_UPLOAD su
            LEFT JOIN AI_OUTPUT ao
                ON ao.upload_id = su.upload_id
            WHERE su.student_id = ?
            GROUP BY su.upload_id
            ORDER BY su.uploaded_at DESC, su.upload_id DESC
            """,
            (student_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    def get_owned_upload(
        self,
        db: sqlite3.Connection,
        upload_id: int,
        student_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT
                upload_id,
                student_id,
                title,
                original_file_name,
                stored_file_path,
                file_type,
                extracted_text,
                extraction_status,
                uploaded_at
            FROM STUDY_UPLOAD
            WHERE upload_id = ?
              AND student_id = ?
            LIMIT 1
            """,
            (upload_id, student_id),
        ).fetchone()

        return dict(row) if row is not None else None

    # --------------------------------------------------------
    # AI-generated quizzes
    # --------------------------------------------------------

    def create_quiz(
        self,
        db: sqlite3.Connection,
        *,
        upload_id: int,
        content_text: str,
        provider_tag: str,
        created_at: str,
        questions: list[dict],
    ) -> int:

        with self.transaction(db):
            cursor = db.execute(
                """
                INSERT INTO AI_OUTPUT (
                    upload_id,
                    output_type,
                    content_text,
                    provider_tag,
                    disclaimer_shown,
                    created_at
                )
                VALUES (?, 'QUIZ', ?, ?, 1, ?)
                """,
                (
                    upload_id,
                    content_text,
                    provider_tag,
                    created_at,
                ),
            )

            ai_output_id = int(cursor.lastrowid)

            for position, question in enumerate(questions, start=1):
                question_cursor = db.execute(
                    """
                    INSERT INTO QUIZ_QUESTION (
                        ai_output_id,
                        question_type,
                        question_text,
                        reference_answer,
                        explanation,
                        display_order
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ai_output_id,
                        question["question_type"],
                        question["question_text"],
                        question["reference_answer"],
                        question["explanation"],
                        position,
                    ),
                )

                question_id = int(question_cursor.lastrowid)

                for option in question["options"]:
                    db.execute(
                        """
                        INSERT INTO QUIZ_OPTION (
                            question_id,
                            option_label,
                            option_text,
                            is_correct
                        )
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            question_id,
                            option["option_label"],
                            option["option_text"],
                            int(option["is_correct"]),
                        ),
                    )

            return ai_output_id

    def get_owned_quiz(
        self,
        db: sqlite3.Connection,
        ai_output_id: int,
        student_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT
                ao.ai_output_id,
                ao.upload_id,
                ao.content_text,
                ao.provider_tag,
                ao.disclaimer_shown,
                ao.created_at,
                su.student_id,
                su.title AS upload_title
            FROM AI_OUTPUT ao
            JOIN STUDY_UPLOAD su
                ON su.upload_id = ao.upload_id
            WHERE ao.ai_output_id = ?
              AND su.student_id = ?
              AND ao.output_type = 'QUIZ'
            LIMIT 1
            """,
            (ai_output_id, student_id),
        ).fetchone()

        return dict(row) if row is not None else None

    def list_quiz_questions(
        self,
        db: sqlite3.Connection,
        ai_output_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                q.question_id,
                q.ai_output_id,
                q.question_type,
                q.question_text,
                q.reference_answer,
                q.explanation,
                q.display_order,
                o.option_id,
                o.option_label,
                o.option_text,
                o.is_correct
            FROM QUIZ_QUESTION q
            LEFT JOIN QUIZ_OPTION o
                ON o.question_id = q.question_id
            WHERE q.ai_output_id = ?
            ORDER BY q.display_order, o.option_label
            """,
            (ai_output_id,),
        ).fetchall()

        questions = []
        current_question = None

        for row in rows:
            question_id = row["question_id"]

            if (
                current_question is None
                or current_question["question_id"] != question_id
            ):
                current_question = {
                    "question_id": question_id,
                    "ai_output_id": row["ai_output_id"],
                    "question_type": row["question_type"],
                    "question_text": row["question_text"],
                    "reference_answer": row["reference_answer"],
                    "explanation": row["explanation"],
                    "display_order": row["display_order"],
                    "options": [],
                }
                questions.append(current_question)

            if row["option_id"] is not None:
                current_question["options"].append(
                    {
                        "option_id": row["option_id"],
                        "option_label": row["option_label"],
                        "option_text": row["option_text"],
                        "is_correct": bool(row["is_correct"]),
                    }
                )

        return questions

    # --------------------------------------------------------
    # Quiz attempts
    # --------------------------------------------------------

    def create_attempt(
        self,
        db: sqlite3.Connection,
        *,
        student_id: int,
        ai_output_id: int,
        started_at: str,
    ) -> int | None:

        with self.transaction(db):
            cursor = db.execute(
                """
                INSERT INTO QUIZ_ATTEMPT (
                    student_id,
                    ai_output_id,
                    started_at,
                    submitted_at,
                    score_percent
                )
                SELECT ?, ao.ai_output_id, ?, NULL, NULL
                FROM AI_OUTPUT ao
                JOIN STUDY_UPLOAD su
                    ON su.upload_id = ao.upload_id
                WHERE ao.ai_output_id = ?
                  AND su.student_id = ?
                  AND ao.output_type = 'QUIZ'
                """,
                (
                    student_id,
                    started_at,
                    ai_output_id,
                    student_id,
                ),
            )

            if cursor.rowcount != 1:
                return None

            return int(cursor.lastrowid)

    def get_owned_attempt(
        self,
        db: sqlite3.Connection,
        attempt_id: int,
        student_id: int,
    ) -> dict | None:

        row = db.execute(
            """
            SELECT
                a.attempt_id,
                a.student_id,
                a.ai_output_id,
                a.started_at,
                a.submitted_at,
                a.score_percent,
                su.title AS upload_title
            FROM QUIZ_ATTEMPT a
            JOIN AI_OUTPUT ao
                ON ao.ai_output_id = a.ai_output_id
            JOIN STUDY_UPLOAD su
                ON su.upload_id = ao.upload_id
            WHERE a.attempt_id = ?
              AND a.student_id = ?
              AND su.student_id = ?
              AND ao.output_type = 'QUIZ'
            LIMIT 1
            """,
            (
                attempt_id,
                student_id,
                student_id,
            ),
        ).fetchone()

        return dict(row) if row is not None else None

    def submit_attempt(
        self,
        db: sqlite3.Connection,
        *,
        attempt_id: int,
        student_id: int,
        submitted_at: str,
        score_percent: float,
        answers: list[dict],
    ) -> bool:

        with self.transaction(db):
            cursor = db.execute(
                """
                UPDATE QUIZ_ATTEMPT
                SET submitted_at = ?,
                    score_percent = ?
                WHERE attempt_id = ?
                  AND student_id = ?
                  AND submitted_at IS NULL
                """,
                (
                    submitted_at,
                    score_percent,
                    attempt_id,
                    student_id,
                ),
            )

            if cursor.rowcount != 1:
                return False

            for answer in answers:
                answer_cursor = db.execute(
                    """
                    INSERT INTO QUIZ_ANSWER (
                        attempt_id,
                        question_id,
                        selected_option_id,
                        short_answer_text,
                        is_correct
                    )
                    SELECT ?, q.question_id, o.option_id, NULL, ?
                    FROM QUIZ_QUESTION q
                    JOIN QUIZ_OPTION o
                        ON o.question_id = q.question_id
                    JOIN QUIZ_ATTEMPT a
                        ON a.ai_output_id = q.ai_output_id
                    WHERE a.attempt_id = ?
                      AND a.student_id = ?
                      AND q.question_id = ?
                      AND o.option_id = ?
                    """,
                    (
                        attempt_id,
                        int(answer["is_correct"]),
                        attempt_id,
                        student_id,
                        answer["question_id"],
                        answer["selected_option_id"],
                    ),
                )

                if answer_cursor.rowcount != 1:
                    raise ValueError(
                        "An answer does not belong to this quiz."
                    )

        return True

    def list_attempt_answers(
        self,
        db: sqlite3.Connection,
        attempt_id: int,
    ) -> list[dict]:

        rows = db.execute(
            """
            SELECT
                question_id,
                selected_option_id,
                short_answer_text,
                is_correct
            FROM QUIZ_ANSWER
            WHERE attempt_id = ?
            ORDER BY answer_id
            """,
            (attempt_id,),
        ).fetchall()

        return [dict(row) for row in rows]


    # --------------------------------------------------------
    # Student authorization
    # --------------------------------------------------------

    def has_student_profile(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ) -> bool:

        row = db.execute(
            """
            SELECT 1
            FROM STUDENT_PROFILE
            WHERE user_id = ?
            LIMIT 1
            """,
            (student_id,),
        ).fetchone()

        return row is not None