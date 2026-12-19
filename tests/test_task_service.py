import sqlite3
import unittest

from app.models.personal_task import (
    PersonalTask,
    TaskCounts,
    TaskFormData,
    TaskWorkspace,
)
from app.repositories.task_repository import TaskRepository
from app.services.task_service import TaskService


class TaskServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")

        self.db.executescript(
            """
            CREATE TABLE STUDENT_PROFILE (
                user_id INTEGER PRIMARY KEY
            );

            CREATE TABLE COURSE (
                course_id INTEGER PRIMARY KEY,
                course_code TEXT NOT NULL,
                title TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE PERSONAL_TASK (
                task_id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                course_id INTEGER,
                title TEXT NOT NULL,
                description TEXT,
                due_at TEXT,
                priority TEXT NOT NULL DEFAULT 'MEDIUM',
                status TEXT NOT NULL DEFAULT 'TODO',
                estimated_minutes INTEGER,
                created_at TEXT NOT NULL,
                completed_at TEXT,
                FOREIGN KEY (student_id)
                    REFERENCES STUDENT_PROFILE(user_id)
                    ON DELETE CASCADE,
                FOREIGN KEY (course_id)
                    REFERENCES COURSE(course_id)
            );

            INSERT INTO STUDENT_PROFILE (user_id)
            VALUES (1), (2);

            INSERT INTO COURSE (
                course_id, course_code, title, is_active
            )
            VALUES
                (10, 'CS101', 'Computer Science', 1),
                (11, 'OLD101', 'Inactive Course', 0);
            """
        )

        self.repository = TaskRepository()
        self.service = TaskService(self.repository)

    def tearDown(self):
        self.db.close()

    def valid_form(self, **overrides):
        data = {
            "title": "Service Test Task",
            "description": "Task description",
            "course_id": "10",
            "due_at": "2027-01-15",
            "priority": "HIGH",
            "estimated_minutes": "45",
        }
        data.update(overrides)
        return data

    def validated_form(self, *, allow_status=False, **overrides):
        data, error = self.service.validate_task_form(
            self.db,
            self.valid_form(**overrides),
            allow_status=allow_status,
        )

        self.assertIsNone(error)
        self.assertIsInstance(data, TaskFormData)

        return data

    def create_task(self, **overrides):
        form_data = self.validated_form(**overrides)

        task = self.service.create_task(
            self.db,
            1,
            form_data,
        )

        self.assertIsInstance(task, PersonalTask)
        return task

    def test_student_profile_authorization_lookup(self):
        self.assertTrue(
            self.service.has_student_profile(self.db, 1)
        )
        self.assertFalse(
            self.service.has_student_profile(self.db, 999)
        )

    def test_valid_form_normalization(self):
        form_data = self.validated_form(
            title="  Normalized Task  ",
            description="  Some notes  ",
            priority="high",
        )

        self.assertEqual(form_data.title, "Normalized Task")
        self.assertEqual(form_data.description, "Some notes")
        self.assertEqual(form_data.priority, "HIGH")
        self.assertEqual(form_data.status, "TODO")
        self.assertEqual(form_data.course_id, 10)
        self.assertEqual(form_data.estimated_minutes, 45)

    def test_optional_fields_can_be_empty(self):
        form_data = self.validated_form(
            course_id="",
            due_at="",
            estimated_minutes="",
            description="",
        )

        self.assertIsNone(form_data.course_id)
        self.assertIsNone(form_data.due_at)
        self.assertIsNone(form_data.estimated_minutes)
        self.assertIsNone(form_data.description)

    def test_validation_rejects_invalid_values(self):
        invalid_cases = [
            (
                {"title": ""},
                "Enter a task title.",
            ),
            (
                {"title": "x" * 151},
                "Task title must not exceed 150 characters.",
            ),
            (
                {"description": "x" * 3001},
                "Task notes must not exceed 3000 characters.",
            ),
            (
                {"priority": "URGENT"},
                "Select a valid task priority.",
            ),
            (
                {"course_id": "0"},
                "Select a valid course.",
            ),
            (
                {"course_id": "99999"},
                "The selected course does not exist.",
            ),
            (
                {"due_at": "not-a-date"},
                "Enter a valid due date.",
            ),
            (
                {"estimated_minutes": "abc"},
                "Estimated time must be a whole number of minutes.",
            ),
            (
                {"estimated_minutes": "1441"},
                "Estimated time must be between 1 and 1440 minutes.",
            ),
        ]

        for overrides, expected_error in invalid_cases:
            with self.subTest(overrides=overrides):
                data, error = self.service.validate_task_form(
                    self.db,
                    self.valid_form(**overrides),
                )

                self.assertIsNone(data)
                self.assertEqual(error, expected_error)

    def test_edit_form_accepts_pending_alias(self):
        data, error = self.service.validate_task_form(
            self.db,
            self.valid_form(status="PENDING"),
            allow_status=True,
        )

        self.assertIsNone(error)
        self.assertEqual(data.status, "TODO")

    def test_edit_form_rejects_invalid_status(self):
        data, error = self.service.validate_task_form(
            self.db,
            self.valid_form(status="INVALID"),
            allow_status=True,
        )

        self.assertIsNone(data)
        self.assertEqual(error, "Select a valid task status.")

    def test_workspace_filters_and_normalizes_query(self):
        self.create_task(title="Alpha Task", priority="HIGH")
        self.create_task(
            title="Beta Task",
            priority="LOW",
            due_at="2027-02-15",
        )

        workspace = self.service.get_workspace(
            self.db,
            1,
            {
                "q": "Alpha",
                "status": "PENDING",
                "priority": "high",
                "course_id": "10",
                "sort": "title_asc",
            },
        )

        self.assertIsInstance(workspace, TaskWorkspace)
        self.assertEqual(len(workspace.tasks), 1)
        self.assertEqual(workspace.tasks[0].title, "Alpha Task")
        self.assertEqual(workspace.status_filter, "TODO")
        self.assertEqual(workspace.priority_filter, "HIGH")
        self.assertEqual(workspace.selected_course_id, 10)
        self.assertEqual(workspace.sort_by, "title_asc")

        self.assertIsInstance(workspace.counts, TaskCounts)
        self.assertEqual(workspace.counts.total, 2)
        self.assertEqual(len(workspace.courses), 1)

    def test_workspace_uses_safe_defaults_for_invalid_filters(self):
        workspace = self.service.get_workspace(
            self.db,
            1,
            {
                "q": "x" * 150,
                "status": "INVALID",
                "priority": "URGENT",
                "course_id": "invalid",
                "sort": "untrusted_sql",
            },
        )

        self.assertEqual(len(workspace.search_query), 100)
        self.assertEqual(workspace.status_filter, "")
        self.assertEqual(workspace.priority_filter, "")
        self.assertIsNone(workspace.selected_course_id)
        self.assertEqual(workspace.sort_by, "due_asc")

    def test_create_task_sets_default_status_and_timestamp(self):
        task = self.create_task()

        self.assertEqual(task.status, "TODO")
        self.assertIsNone(task.completed_at)
        self.assertIsNotNone(task.created_at)
        self.assertEqual(task.student_id, 1)

        counts = self.repository.get_task_counts(self.db, 1)

        self.assertEqual(counts.total, 1)
        self.assertEqual(counts.pending, 1)

    def test_edit_completion_timestamp_rules(self):
        task = self.create_task()

        completed_form = self.validated_form(
            allow_status=True,
            status="COMPLETED",
        )

        completed = self.service.update_task(
            self.db,
            task,
            completed_form,
        )

        first_timestamp = completed.completed_at

        self.assertEqual(completed.status, "COMPLETED")
        self.assertIsNotNone(first_timestamp)

        # Saving an already completed task keeps its first timestamp.
        completed_again = self.service.update_task(
            self.db,
            completed,
            completed_form,
        )

        self.assertEqual(
            completed_again.completed_at,
            first_timestamp,
        )

        in_progress_form = self.validated_form(
            allow_status=True,
            status="IN_PROGRESS",
        )

        in_progress = self.service.update_task(
            self.db,
            completed_again,
            in_progress_form,
        )

        self.assertEqual(in_progress.status, "IN_PROGRESS")
        self.assertIsNone(in_progress.completed_at)

    def test_status_update_validation_and_alias(self):
        task = self.create_task()

        updated, error = self.service.update_task_status(
            self.db,
            task_id=task.task_id,
            student_id=1,
            raw_status="PENDING",
        )

        self.assertIsNone(error)
        self.assertEqual(updated.status, "TODO")

        invalid, error = self.service.update_task_status(
            self.db,
            task_id=task.task_id,
            student_id=1,
            raw_status="INVALID",
        )

        self.assertIsNone(invalid)
        self.assertEqual(error, "Select a valid task status.")

    def test_status_update_preserves_first_completion_timestamp(self):
        task = self.create_task()

        first, error = self.service.update_task_status(
            self.db,
            task_id=task.task_id,
            student_id=1,
            raw_status="COMPLETED",
        )

        self.assertIsNone(error)
        first_timestamp = first.completed_at
        self.assertIsNotNone(first_timestamp)

        second, error = self.service.update_task_status(
            self.db,
            task_id=task.task_id,
            student_id=1,
            raw_status="COMPLETED",
        )

        self.assertIsNone(error)
        self.assertEqual(second.completed_at, first_timestamp)

    def test_delete_task(self):
        task = self.create_task()

        deleted = self.service.delete_task(
            self.db,
            task.task_id,
            1,
        )

        self.assertTrue(deleted)

        missing = self.service.get_owned_task(
            self.db,
            task.task_id,
            1,
        )

        self.assertIsNone(missing)


if __name__ == "__main__":
    unittest.main()
