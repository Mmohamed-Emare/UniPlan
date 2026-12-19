import sqlite3
import unittest
from dataclasses import replace

from app.models.personal_task import (
    PersonalTask,
    TaskCourse,
    TaskCounts,
)
from app.repositories.task_repository import TaskRepository


class TaskRepositoryTests(unittest.TestCase):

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

    def tearDown(self):
        self.db.close()

    def make_task(
        self,
        *,
        student_id=1,
        course_id=10,
        title="Repository Test Task",
        due_at="2027-01-15",
        priority="HIGH",
        status="TODO",
        estimated_minutes=45,
        created_at="2026-12-10T12:00:00+00:00",
        description="Repository test description",
        completed_at=None,
    ):
        return PersonalTask(
            task_id=None,
            student_id=student_id,
            course_id=course_id,
            title=title,
            description=description,
            due_at=due_at,
            priority=priority,
            status=status,
            estimated_minutes=estimated_minutes,
            created_at=created_at,
            completed_at=completed_at,
        )

    def test_student_profile_and_course_lookups(self):
        self.assertTrue(
            self.repository.has_student_profile(self.db, 1)
        )
        self.assertFalse(
            self.repository.has_student_profile(self.db, 999)
        )

        self.assertTrue(
            self.repository.course_exists(self.db, 10)
        )
        self.assertFalse(
            self.repository.course_exists(self.db, 999)
        )

    def test_create_and_retrieve_task_with_ownership(self):
        created = self.repository.create_task(
            self.db,
            self.make_task(),
        )

        self.assertIsNotNone(created)
        self.assertIsInstance(created, PersonalTask)
        self.assertIsNotNone(created.task_id)
        self.assertEqual(created.student_id, 1)
        self.assertEqual(created.title, "Repository Test Task")
        self.assertEqual(created.course_code, "CS101")
        self.assertEqual(created.course_title, "Computer Science")

        owned = self.repository.get_owned_task(
            self.db,
            created.task_id,
            1,
        )

        self.assertEqual(owned, created)

        not_owned = self.repository.get_owned_task(
            self.db,
            created.task_id,
            2,
        )

        self.assertIsNone(not_owned)

    def test_list_tasks_filters_and_sorting(self):
        first = self.repository.create_task(
            self.db,
            self.make_task(
                title="Alpha Repository Task",
                due_at="2027-01-10",
                priority="HIGH",
                status="TODO",
            ),
        )

        second = self.repository.create_task(
            self.db,
            self.make_task(
                title="Beta Repository Task",
                due_at="2027-02-10",
                priority="LOW",
                status="IN_PROGRESS",
            ),
        )

        filtered = self.repository.list_tasks(
            self.db,
            1,
            search_query="Alpha",
            status_filter="TODO",
            priority_filter="HIGH",
            course_id=10,
        )

        self.assertEqual(len(filtered), 1)
        self.assertEqual(filtered[0].task_id, first.task_id)

        ascending = self.repository.list_tasks(
            self.db,
            1,
            search_query="Repository Task",
            sort_by="due_asc",
        )

        self.assertEqual(
            [task.task_id for task in ascending],
            [first.task_id, second.task_id],
        )

        descending = self.repository.list_tasks(
            self.db,
            1,
            search_query="Repository Task",
            sort_by="due_desc",
        )

        self.assertEqual(
            [task.task_id for task in descending],
            [second.task_id, first.task_id],
        )

        priority_order = self.repository.list_tasks(
            self.db,
            1,
            search_query="Repository Task",
            sort_by="priority_desc",
        )

        self.assertEqual(
            [task.task_id for task in priority_order],
            [first.task_id, second.task_id],
        )

    def test_task_counts(self):
        self.repository.create_task(
            self.db,
            self.make_task(status="TODO"),
        )
        self.repository.create_task(
            self.db,
            self.make_task(title="In progress", status="IN_PROGRESS"),
        )
        self.repository.create_task(
            self.db,
            self.make_task(title="Completed", status="COMPLETED"),
        )

        counts = self.repository.get_task_counts(self.db, 1)

        self.assertIsInstance(counts, TaskCounts)
        self.assertEqual(counts.total, 3)
        self.assertEqual(counts.pending, 1)
        self.assertEqual(counts.in_progress, 1)
        self.assertEqual(counts.completed, 1)

        empty_counts = self.repository.get_task_counts(self.db, 2)

        self.assertEqual(empty_counts.total, 0)
        self.assertEqual(empty_counts.pending, 0)

    def test_active_and_edit_course_options(self):
        active_courses = self.repository.get_active_courses(self.db)

        self.assertEqual(len(active_courses), 1)
        self.assertIsInstance(active_courses[0], TaskCourse)
        self.assertEqual(active_courses[0].course_code, "CS101")

        edit_courses = self.repository.get_edit_courses(
            self.db,
            current_course_id=11,
        )

        self.assertEqual(
            {course.course_id for course in edit_courses},
            {10, 11},
        )

    def test_update_task_and_status(self):
        created = self.repository.create_task(
            self.db,
            self.make_task(),
        )

        updated_model = replace(
            created,
            title="Updated Repository Task",
            description="Updated notes",
            priority="MEDIUM",
            status="COMPLETED",
            estimated_minutes=60,
            completed_at="2026-12-10T13:00:00+00:00",
        )

        updated = self.repository.update_task(
            self.db,
            updated_model,
        )

        self.assertEqual(updated.title, "Updated Repository Task")
        self.assertEqual(updated.description, "Updated notes")
        self.assertEqual(updated.status, "COMPLETED")
        self.assertIsNotNone(updated.completed_at)

        in_progress = self.repository.update_task_status(
            self.db,
            task_id=created.task_id,
            student_id=1,
            status="IN_PROGRESS",
            completed_at=None,
        )

        self.assertEqual(in_progress.status, "IN_PROGRESS")
        self.assertIsNone(in_progress.completed_at)

    def test_repeated_completion_preserves_original_timestamp(self):
        created = self.repository.create_task(
            self.db,
            self.make_task(),
        )

        first_timestamp = "2026-12-10T13:00:00+00:00"

        first_update = self.repository.update_task_status(
            self.db,
            task_id=created.task_id,
            student_id=1,
            status="COMPLETED",
            completed_at=first_timestamp,
        )

        self.assertEqual(
            first_update.completed_at,
            first_timestamp,
        )

        second_update = self.repository.update_task_status(
            self.db,
            task_id=created.task_id,
            student_id=1,
            status="COMPLETED",
            completed_at="2026-12-10T14:00:00+00:00",
        )

        self.assertEqual(
            second_update.completed_at,
            first_timestamp,
        )

    def test_delete_task_is_scoped_to_owner(self):
        created = self.repository.create_task(
            self.db,
            self.make_task(),
        )

        self.assertFalse(
            self.repository.delete_task(
                self.db,
                created.task_id,
                2,
            )
        )

        self.assertIsNotNone(
            self.repository.get_owned_task(
                self.db,
                created.task_id,
                1,
            )
        )

        self.assertTrue(
            self.repository.delete_task(
                self.db,
                created.task_id,
                1,
            )
        )

        self.assertIsNone(
            self.repository.get_owned_task(
                self.db,
                created.task_id,
                1,
            )
        )


if __name__ == "__main__":
    unittest.main()
