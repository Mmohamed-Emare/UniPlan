import sqlite3


class AIStudyLabRepository:
    """Persistence operations for AI Study Lab materials, quizzes, and attempts."""

    def has_student_profile(self, db: sqlite3.Connection, student_id: int) -> bool:
        row = db.execute(
            "SELECT 1 FROM STUDENT_PROFILE WHERE user_id = ? LIMIT 1",
            (student_id,),
        ).fetchone()
        return row is not None

    def insert_upload(
        self, db, *, student_id, title, original_file_name,
        stored_file_path, file_type, extracted_text, uploaded_at,
    ) -> int:
        cursor = db.execute(
            """
            INSERT INTO STUDY_UPLOAD (
                student_id, course_id, title, original_file_name,
                stored_file_path, file_type, extracted_text,
                extraction_status, uploaded_at
            )
            VALUES (?, NULL, ?, ?, ?, ?, ?, 'READY', ?)
            """,
            (
                student_id, title, original_file_name, stored_file_path,
                file_type, extracted_text, uploaded_at,
            ),
        )
        db.commit()
        return int(cursor.lastrowid)

    def list_uploads(self, db, student_id: int) -> list[dict]:
        rows = db.execute(
            """
            SELECT
                su.upload_id, su.title, su.original_file_name,
                su.file_type, su.extraction_status, su.uploaded_at,
                MAX(CASE WHEN ao.output_type = 'QUIZ' THEN ao.ai_output_id END)
                    AS latest_quiz_id
            FROM STUDY_UPLOAD su
            LEFT JOIN AI_OUTPUT ao ON ao.upload_id = su.upload_id
            WHERE su.student_id = ?
            GROUP BY su.upload_id
            ORDER BY su.uploaded_at DESC, su.upload_id DESC
            """,
            (student_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def get_owned_upload(self, db, upload_id: int, student_id: int) -> dict | None:
        row = db.execute(
            """
            SELECT upload_id, student_id, course_id, title,
                   original_file_name, stored_file_path, file_type,
                   extracted_text, extraction_status, uploaded_at
            FROM STUDY_UPLOAD
            WHERE upload_id = ? AND student_id = ?
            LIMIT 1
            """,
            (upload_id, student_id),
        ).fetchone()
        return dict(row) if row is not None else None

    def create_quiz(
        self, db, *, upload_id, content_text, provider_tag,
        questions, created_at,
    ) -> int:
        try:
            cursor = db.execute(
                """
                INSERT INTO AI_OUTPUT (
                    upload_id, output_type, content_text, provider_tag,
                    disclaimer_shown, created_at
                )
                VALUES (?, 'QUIZ', ?, ?, 1, ?)
                """,
                (upload_id, content_text, provider_tag, created_at),
            )
            ai_output_id = int(cursor.lastrowid)

            for index, question in enumerate(questions, start=1):
                question_cursor = db.execute(
                    """
                    INSERT INTO QUIZ_QUESTION (
                        ai_output_id, question_type, question_text,
                        reference_answer, explanation, display_order
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ai_output_id,
                        question["type"],
                        question["question"],
                        question["reference_answer"],
                        question["explanation"],
                        index,
                    ),
                )
                question_id = int(question_cursor.lastrowid)

                for option in question["options"]:
                    db.execute(
                        """
                        INSERT INTO QUIZ_OPTION (
                            question_id, option_label, option_text, is_correct
                        )
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            question_id,
                            option["label"],
                            option["text"],
                            1 if option["is_correct"] else 0,
                        ),
                    )

            db.commit()
            return ai_output_id
        except Exception:
            db.rollback()
            raise

    def get_latest_quiz_for_upload(self, db, upload_id: int, student_id: int) -> dict | None:
        row = db.execute(
            """
            SELECT ao.ai_output_id, ao.upload_id, ao.provider_tag,
                   ao.disclaimer_shown, ao.created_at
            FROM AI_OUTPUT ao
            JOIN STUDY_UPLOAD su ON su.upload_id = ao.upload_id
            WHERE ao.upload_id = ? AND su.student_id = ?
              AND ao.output_type = 'QUIZ'
            ORDER BY ao.ai_output_id DESC
            LIMIT 1
            """,
            (upload_id, student_id),
        ).fetchone()
        if row is None:
            return None
        return self.get_owned_quiz(db, int(row["ai_output_id"]), student_id)

    def get_owned_quiz(self, db, ai_output_id: int, student_id: int) -> dict | None:
        row = db.execute(
            """
            SELECT ao.ai_output_id, ao.upload_id, ao.content_text,
                   ao.provider_tag, ao.disclaimer_shown, ao.created_at,
                   su.title AS material_title, su.student_id
            FROM AI_OUTPUT ao
            JOIN STUDY_UPLOAD su ON su.upload_id = ao.upload_id
            WHERE ao.ai_output_id = ? AND su.student_id = ?
              AND ao.output_type = 'QUIZ'
            LIMIT 1
            """,
            (ai_output_id, student_id),
        ).fetchone()
        if row is None:
            return None

        quiz = dict(row)
        questions = db.execute(
            """
            SELECT question_id, ai_output_id, question_type, question_text,
                   reference_answer, explanation, display_order
            FROM QUIZ_QUESTION
            WHERE ai_output_id = ?
            ORDER BY display_order, question_id
            """,
            (ai_output_id,),
        ).fetchall()

        quiz["questions"] = []
        for question_row in questions:
            question = dict(question_row)
            options = db.execute(
                """
                SELECT option_id, question_id, option_label,
                       option_text, is_correct
                FROM QUIZ_OPTION
                WHERE question_id = ?
                ORDER BY option_id
                """,
                (question["question_id"],),
            ).fetchall()
            question["options"] = [dict(option) for option in options]
            quiz["questions"].append(question)
        return quiz

    def create_attempt(
        self, db, *, student_id, ai_output_id, submitted_at,
        score_percent, answers,
    ) -> int:
        try:
            cursor = db.execute(
                """
                INSERT INTO QUIZ_ATTEMPT (
                    student_id, ai_output_id, started_at,
                    submitted_at, score_percent
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (student_id, ai_output_id, submitted_at, submitted_at, score_percent),
            )
            attempt_id = int(cursor.lastrowid)
            for answer in answers:
                db.execute(
                    """
                    INSERT INTO QUIZ_ANSWER (
                        attempt_id, question_id, selected_option_id,
                        short_answer_text, is_correct
                    )
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        attempt_id,
                        answer["question_id"],
                        answer["selected_option_id"],
                        answer["short_answer_text"],
                        1 if answer["is_correct"] else 0,
                    ),
                )
            db.commit()
            return attempt_id
        except Exception:
            db.rollback()
            raise

    def get_owned_attempt(self, db, attempt_id: int, student_id: int) -> dict | None:
        row = db.execute(
            """
            SELECT qa.attempt_id, qa.student_id, qa.ai_output_id,
                   qa.started_at, qa.submitted_at, qa.score_percent,
                   ao.upload_id, su.title AS material_title
            FROM QUIZ_ATTEMPT qa
            JOIN AI_OUTPUT ao ON ao.ai_output_id = qa.ai_output_id
            JOIN STUDY_UPLOAD su ON su.upload_id = ao.upload_id
            WHERE qa.attempt_id = ? AND qa.student_id = ?
            LIMIT 1
            """,
            (attempt_id, student_id),
        ).fetchone()
        if row is None:
            return None

        attempt = dict(row)
        quiz = self.get_owned_quiz(
            db, int(attempt["ai_output_id"]), student_id
        )
        answer_rows = db.execute(
            """
            SELECT question_id, selected_option_id, short_answer_text, is_correct
            FROM QUIZ_ANSWER
            WHERE attempt_id = ?
            """,
            (attempt_id,),
        ).fetchall()
        answers = {int(item["question_id"]): dict(item) for item in answer_rows}

        attempt["questions"] = []
        for question in quiz["questions"] if quiz else []:
            item = dict(question)
            item["submitted_answer"] = answers.get(int(item["question_id"]))
            attempt["questions"].append(item)
        return attempt

    def list_attempts(self, db, ai_output_id: int, student_id: int) -> list[dict]:
        rows = db.execute(
            """
            SELECT qa.attempt_id, qa.submitted_at, qa.score_percent
            FROM QUIZ_ATTEMPT qa
            JOIN AI_OUTPUT ao ON ao.ai_output_id = qa.ai_output_id
            JOIN STUDY_UPLOAD su ON su.upload_id = ao.upload_id
            WHERE qa.ai_output_id = ? AND qa.student_id = ?
              AND su.student_id = ?
            ORDER BY qa.attempt_id DESC
            """,
            (ai_output_id, student_id, student_id),
        ).fetchall()
        return [dict(row) for row in rows]
