import unittest

from course_administration_test_support import (
    create_course_administration_db,
)
from app.repositories.course_administration_repository import (
    CourseAdministrationRepository,
)
from app.services.course_administration_service import (
    CourseAdministrationService,
)


class CourseAdministrationServiceTests(unittest.TestCase):

    def setUp(self):
        self.db = create_course_administration_db()
        self.repository = CourseAdministrationRepository()
        self.service = CourseAdministrationService(self.repository)

    def tearDown(self):
        self.db.close()

    @staticmethod
    def course_form(
        code="NEW101",
        title="New Course",
        credits="3",
        department="D:1",
    ):
        return {
            "course_code": code,
            "title": title,
            "credits": credits,
            "department_choice": department,
        }

    @staticmethod
    def component_form(
        code="SEM-01",
        name="Seminar",
        component_type="LECTURE",
        required="1",
        order="1",
    ):
        return {
            "component_code": code,
            "component_name": name,
            "component_type": component_type,
            "is_required": required,
            "display_order": order,
        }

    # Course catalogue

    def test_catalog_page_returns_course_statistics_and_departments(self):
        page = self.service.get_catalog_page(self.db, {})

        self.assertEqual(page.total_courses, 4)
        self.assertEqual(page.active_courses, 3)
        self.assertEqual(page.inactive_courses, 1)
        self.assertEqual(page.filtered_count, 4)
        self.assertEqual(len(page.courses), 4)
        self.assertEqual(len(page.departments), 2)
        self.assertEqual(page.page, 1)
        self.assertEqual(page.total_pages, 1)

    def test_catalog_page_filters_by_status_and_search(self):
        page = self.service.get_catalog_page(
            self.db,
            {
                "q": "cs10",
                "status": "active",
            },
        )

        self.assertEqual(page.status_filter, "ACTIVE")
        self.assertEqual(page.search_query, "cs10")
        self.assertEqual(page.filtered_count, 2)
        self.assertEqual(
            {row["course_code"] for row in page.courses},
            {"CS101", "CS102"},
        )

    def test_catalog_page_normalizes_invalid_status_and_page(self):
        page = self.service.get_catalog_page(
            self.db,
            {
                "status": "UNKNOWN",
                "page": "-10",
            },
        )

        self.assertEqual(page.status_filter, "ALL")
        self.assertEqual(page.page, 1)

    def test_catalog_page_preserves_legacy_department_mapping(self):
        page = self.service.get_catalog_page(
            self.db,
            {"edit_id": "3"},
        )

        self.assertEqual(
            page.editing_course["department_choice"],
            "L:Legacy Department",
        )

    def test_catalog_page_builds_linked_department_choice(self):
        page = self.service.get_catalog_page(
            self.db,
            {"edit_id": "1"},
        )

        self.assertEqual(
            page.editing_course["department_choice"],
            "D:1",
        )
        self.assertEqual(
            page.editing_course["linked_department_name"],
            "Computing",
        )

    # Course creation and update

    def test_create_course_with_department(self):
        result = self.service.create_course(
            self.db,
            self.course_form(),
        )

        self.assertEqual(result.status, "created")
        self.assertEqual(result.course_code, "NEW101")

        row = self.db.execute(
            """
            SELECT course_code, title, credits,
                   department, department_id, is_active
            FROM COURSE
            WHERE course_code = 'NEW101'
            """
        ).fetchone()

        self.assertIsNotNone(row)
        self.assertEqual(row["department"], "Computing")
        self.assertEqual(row["department_id"], 1)
        self.assertEqual(row["is_active"], 1)

    def test_create_course_with_special_requirement_category(self):
        result = self.service.create_course(
            self.db,
            self.course_form(
                code="UNI101",
                department="S:University Requirements",
            ),
        )

        self.assertEqual(result.status, "created")

        row = self.db.execute(
            """
            SELECT department, department_id
            FROM COURSE
            WHERE course_code = 'UNI101'
            """
        ).fetchone()

        self.assertEqual(
            row["department"],
            "University Requirements",
        )
        self.assertIsNone(row["department_id"])

    def test_create_course_rejects_inactive_department(self):
        result = self.service.create_course(
            self.db,
            self.course_form(department="D:2"),
        )

        self.assertEqual(result.status, "rejected")
        self.assertEqual(
            result.message,
            "The selected department is inactive.",
        )

    def test_create_course_rejects_duplicate_code_case_insensitively(self):
        result = self.service.create_course(
            self.db,
            self.course_form(code="cs101"),
        )

        self.assertEqual(result.status, "duplicate")

    def test_create_course_rejects_invalid_code_and_credits(self):
        invalid_code = self.service.create_course(
            self.db,
            self.course_form(code="CS/101"),
        )

        invalid_credits = self.service.create_course(
            self.db,
            self.course_form(code="NEW102", credits="0"),
        )

        self.assertEqual(invalid_code.status, "rejected")
        self.assertIn(
            "unsupported characters",
            invalid_code.message,
        )
        self.assertEqual(invalid_credits.status, "rejected")
        self.assertIn(
            "positive whole number",
            invalid_credits.message,
        )

    def test_update_course_preserves_legacy_department(self):
        result = self.service.update_course(
            self.db,
            3,
            self.course_form(
                code="LEG101",
                title="Updated Legacy Course",
                department="L:Legacy Department",
            ),
        )

        self.assertEqual(result.status, "updated")

        row = self.db.execute(
            """
            SELECT department, department_id, title
            FROM COURSE
            WHERE course_id = 3
            """
        ).fetchone()

        self.assertEqual(row["department"], "Legacy Department")
        self.assertIsNone(row["department_id"])
        self.assertEqual(row["title"], "Updated Legacy Course")

    def test_update_course_rejects_unrelated_legacy_department(self):
        result = self.service.update_course(
            self.db,
            1,
            self.course_form(
                department="L:Legacy Department",
            ),
        )

        self.assertEqual(result.status, "rejected")
        self.assertEqual(
            result.message,
            "Select a valid department.",
        )

    def test_update_course_allows_existing_inactive_department(self):
        self.db.execute(
            """
            UPDATE COURSE
            SET department = 'Inactive Department',
                department_id = 2
            WHERE course_id = 1
            """
        )
        self.db.commit()

        result = self.service.update_course(
            self.db,
            1,
            self.course_form(
                department="D:2",
            ),
        )

        self.assertEqual(result.status, "updated")

    def test_toggle_course_status_preserves_related_records(self):
        before_sections = self.db.execute(
            "SELECT COUNT(*) FROM SECTION WHERE course_id = 1"
        ).fetchone()[0]

        before_prerequisites = self.db.execute(
            """
            SELECT COUNT(*)
            FROM COURSE_PREREQUISITE
            WHERE prerequisite_course_id = 1
            """
        ).fetchone()[0]

        result = self.service.toggle_course_status(self.db, 1)

        self.assertEqual(result.status, "updated")
        self.assertFalse(result.is_active)

        after_sections = self.db.execute(
            "SELECT COUNT(*) FROM SECTION WHERE course_id = 1"
        ).fetchone()[0]

        after_prerequisites = self.db.execute(
            """
            SELECT COUNT(*)
            FROM COURSE_PREREQUISITE
            WHERE prerequisite_course_id = 1
            """
        ).fetchone()[0]

        self.assertEqual(before_sections, after_sections)
        self.assertEqual(before_prerequisites, after_prerequisites)

    # Components

    def test_components_page_calculates_linked_section_counts(self):
        page = self.service.get_components_page(self.db, 1)

        self.assertIsNotNone(page)
        self.assertEqual(page.total_components, 2)
        self.assertEqual(page.required_components, 2)
        self.assertEqual(page.total_linked_sections, 1)
        self.assertEqual(
            page.components[0]["linked_section_count"],
            1,
        )

    def test_components_page_returns_none_for_unknown_course(self):
        page = self.service.get_components_page(self.db, 999999)

        self.assertIsNone(page)

    def test_create_component(self):
        result = self.service.create_course_component(
            self.db,
            2,
            self.component_form(),
        )

        self.assertEqual(result.status, "created")
        self.assertEqual(result.component_code, "SEM-01")

        row = self.db.execute(
            """
            SELECT component_type, is_required
            FROM COURSE_COMPONENT
            WHERE course_id = 2
              AND component_code = 'SEM-01'
            """
        ).fetchone()

        self.assertEqual(row["component_type"], "LECTURE")
        self.assertEqual(row["is_required"], 1)

    def test_create_component_rejects_duplicate_code(self):
        result = self.service.create_course_component(
            self.db,
            1,
            self.component_form(code="lec-01"),
        )

        self.assertEqual(result.status, "duplicate")

    def test_create_component_rejects_invalid_form(self):
        result = self.service.create_course_component(
            self.db,
            1,
            self.component_form(
                code="BAD@CODE",
            ),
        )

        self.assertEqual(result.status, "rejected")
        self.assertIn("unsupported characters", result.message)

    def test_create_component_rejects_missing_course(self):
        result = self.service.create_course_component(
            self.db,
            999999,
            self.component_form(),
        )

        self.assertEqual(result.status, "not_found")

    def test_update_unlinked_component_can_change_type_and_requirement(self):
        result = self.service.update_course_component(
            self.db,
            1,
            11,
            self.component_form(
                code="LAB-UPDATED",
                name="Updated Laboratory",
                component_type="TUTORIAL",
                required="0",
                order="5",
            ),
        )

        self.assertEqual(result.status, "updated")

        row = self.db.execute(
            """
            SELECT component_type, component_name,
                   is_required, display_order
            FROM COURSE_COMPONENT
            WHERE component_id = 11
            """
        ).fetchone()

        self.assertEqual(row["component_type"], "TUTORIAL")
        self.assertEqual(row["component_name"], "Updated Laboratory")
        self.assertEqual(row["is_required"], 0)
        self.assertEqual(row["display_order"], 5)

    def test_update_linked_component_rejects_type_change(self):
        result = self.service.update_course_component(
            self.db,
            1,
            10,
            self.component_form(
                component_type="LAB",
            ),
        )

        self.assertEqual(result.status, "linked_protected")

    def test_update_linked_component_rejects_required_change(self):
        result = self.service.update_course_component(
            self.db,
            1,
            10,
            self.component_form(
                required="0",
            ),
        )

        self.assertEqual(result.status, "linked_protected")

    def test_update_linked_component_allows_non_structural_changes(self):
        result = self.service.update_course_component(
            self.db,
            1,
            10,
            self.component_form(
                code="LEC-UPDATED",
                name="Updated Lecture",
                component_type="LECTURE",
                required="1",
                order="3",
            ),
        )

        self.assertEqual(result.status, "updated")

    # Prerequisites

    def test_prerequisites_page_builds_existing_and_available_lists(self):
        page = self.service.get_prerequisites_page(self.db, 2)

        self.assertIsNotNone(page)
        self.assertEqual(page.total_prerequisites, 1)
        self.assertEqual(page.active_prerequisites, 1)
        self.assertEqual(page.inactive_prerequisites, 0)
        self.assertEqual(
            page.prerequisites[0]["prerequisite_course_id"],
            1,
        )
        self.assertNotIn(
            1,
            {row["course_id"] for row in page.available_courses},
        )

    def test_prerequisites_page_returns_none_for_unknown_course(self):
        page = self.service.get_prerequisites_page(self.db, 999999)

        self.assertIsNone(page)

    def test_create_prerequisite(self):
        result = self.service.create_course_prerequisite(
            self.db,
            3,
            "1",
        )

        self.assertEqual(result.status, "created")
        self.assertEqual(result.course_code, "LEG101")
        self.assertEqual(result.prerequisite_code, "CS101")

        exists = self.db.execute(
            """
            SELECT 1 FROM COURSE_PREREQUISITE
            WHERE course_id = 3
              AND prerequisite_course_id = 1
            """
        ).fetchone()

        self.assertIsNotNone(exists)

    def test_create_prerequisite_rejects_self_reference(self):
        result = self.service.create_course_prerequisite(
            self.db,
            1,
            "1",
        )

        self.assertEqual(result.status, "rejected")
        self.assertEqual(
            result.message,
            "A course cannot be a prerequisite of itself.",
        )

    def test_create_prerequisite_rejects_duplicate_relationship(self):
        result = self.service.create_course_prerequisite(
            self.db,
            2,
            "1",
        )

        self.assertEqual(result.status, "duplicate")

    def test_create_prerequisite_rejects_cycle(self):
        # Course 2 already requires course 1.
        # Adding course 1 -> course 2 would create a cycle.
        result = self.service.create_course_prerequisite(
            self.db,
            1,
            "2",
        )

        self.assertEqual(result.status, "cycle")

        exists = self.db.execute(
            """
            SELECT 1 FROM COURSE_PREREQUISITE
            WHERE course_id = 1
              AND prerequisite_course_id = 2
            """
        ).fetchone()

        self.assertIsNone(exists)

    def test_create_prerequisite_rejects_missing_course(self):
        result = self.service.create_course_prerequisite(
            self.db,
            1,
            "999999",
        )

        self.assertEqual(result.status, "not_found")

    def test_remove_prerequisite(self):
        result = self.service.remove_course_prerequisite(
            self.db,
            2,
            1,
        )

        self.assertEqual(result.status, "removed")
        self.assertEqual(result.prerequisite_code, "CS101")

        remaining = self.db.execute(
            """
            SELECT 1 FROM COURSE_PREREQUISITE
            WHERE course_id = 2
              AND prerequisite_course_id = 1
            """
        ).fetchone()

        self.assertIsNone(remaining)

    def test_remove_unknown_prerequisite(self):
        result = self.service.remove_course_prerequisite(
            self.db,
            2,
            3,
        )

        self.assertEqual(result.status, "not_found")


if __name__ == "__main__":
    unittest.main()
