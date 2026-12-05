from pathlib import Path
import sys
import sqlite3
import uuid
import tempfile


# ============================================================
# PROJECT IMPORT PATH
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[1]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


from app import create_app
from app.blueprints.admin import routes as admin_routes


# ============================================================
# CONFIGURATION
# ============================================================

SOURCE_DB = (
    PROJECT_ROOT
    / "app"
    / "database"
    / "uniplan_test.db"
)

TABLES_TO_CHECK = (
    "SEMESTER",
    "SECTION",
    "SECTION_MEETING",
    "COURSE_COMPONENT",
    "STUDENT_PLAN_SECTION",
    "TIMETABLE_SECTION",
)


# ============================================================
# DATABASE HELPERS
# ============================================================

def connect_database(path):

    connection = sqlite3.connect(str(path))

    connection.row_factory = sqlite3.Row

    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")

    return connection


def get_table_counts(path):

    connection = connect_database(path)

    try:

        counts = {}

        for table in TABLES_TO_CHECK:

            counts[table] = connection.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]

        return counts

    finally:
        connection.close()


def db_one(connection, query, parameters=()):

    return connection.execute(
        query,
        parameters
    ).fetchone()


def db_scalar(connection, query, parameters=()):

    return connection.execute(
        query,
        parameters
    ).fetchone()[0]


def assert_true(condition, message):

    if not condition:
        raise AssertionError(message)


def post(client, path, data=None):

    response = client.post(
        path,
        data=data or {},
        follow_redirects=False
    )

    if response.status_code not in (302, 303):

        print("\n========== POST REQUEST DEBUG ==========")
        print("URL:", path)
        print("Status:", response.status_code)
        print("Location:", response.headers.get("Location"))
        print(response.get_data(as_text=True)[:4000])
        print("========================================\n")

        raise AssertionError(
            f"Unexpected response for POST {path}: "
            f"{response.status_code}"
        )

    return response


def check_get_page(client, path, page_name, connection, admin_id):

    response = client.get(
        path,
        follow_redirects=False
    )

    print(f"\n========== {page_name.upper()} PAGE CHECK ==========")
    print("URL:", path)
    print("Status:", response.status_code)
    print("Redirect Location:", response.headers.get("Location"))

    if response.status_code != 200:

        admin = db_one(
            connection,
            """
            SELECT
                user_id,
                full_name,
                role,
                is_active
            FROM USER
            WHERE user_id = ?
            """,
            (admin_id,)
        )

        print("\nADMIN ACCOUNT:")
        print(dict(admin) if admin else "Admin account not found.")

        print("\nRESPONSE BODY:")
        print(response.get_data(as_text=True)[:5000])

        print("\nFOLLOWING REDIRECTS:")

        final_response = client.get(
            path,
            follow_redirects=True
        )

        print("Final Status:", final_response.status_code)

        for item in final_response.history:
            print(
                "Redirect:",
                item.status_code,
                item.headers.get("Location")
            )

        print(
            "Final Response:",
            final_response.get_data(as_text=True)[:3000]
        )

        print("==========================================\n")

        raise AssertionError(
            f"{page_name} page did not return HTTP 200. "
            f"Received HTTP {response.status_code}. "
            f"See debug output above."
        )

    print("PASS:", page_name, "page loads.")
    print("==========================================\n")

    return response


# ============================================================
# MAIN TEST
# ============================================================

def main():

    print("=" * 60)
    print("FR-04 AUTOMATED INTEGRATION TEST")
    print("=" * 60)

    assert_true(
        SOURCE_DB.exists(),
        f"Source database not found: {SOURCE_DB}"
    )

    print("\nPASS: Source database located.")

    original_counts_before = get_table_counts(SOURCE_DB)

    print("PASS: Original database counts recorded.")


    # ========================================================
    # CREATE TEMPORARY DATABASE BACKUP
    # ========================================================

    with tempfile.TemporaryDirectory(
        prefix="uniplan_fr04_test_"
    ) as temporary_directory:

        temporary_db = (
            Path(temporary_directory) / "fr04_test.db"
        )

        source_connection = sqlite3.connect(
            str(SOURCE_DB)
        )

        backup_connection = sqlite3.connect(
            str(temporary_db)
        )

        try:

            source_connection.backup(backup_connection)

            backup_connection.commit()

        finally:

            backup_connection.close()
            source_connection.close()

        print("PASS: Temporary database backup created.")


        # Use one persistent connection for all test requests.
        test_db = connect_database(temporary_db)

        original_get_db = admin_routes.get_db

        def get_temporary_db():
            return test_db

        admin_routes.get_db = get_temporary_db

        try:

            # =================================================
            # FIND ADMIN AND TEST COURSE
            # =================================================

            admin = db_one(
                test_db,
                """
                SELECT user_id, role, is_active
                FROM USER
                WHERE role = 'ADMIN'
                  AND is_active = 1
                ORDER BY user_id
                LIMIT 1
                """
            )

            assert_true(
                admin is not None,
                "No active administrator found in temporary database."
            )

            admin_id = admin["user_id"]

            print("PASS: Active admin selected.")
            print("Admin ID:", admin_id)


            course = db_one(
                test_db,
                """
                SELECT
                    c.course_id,
                    c.course_code,
                    COUNT(cc.component_id) AS component_count

                FROM COURSE c

                JOIN COURSE_COMPONENT cc
                    ON cc.course_id = c.course_id

                WHERE c.is_active = 1

                GROUP BY
                    c.course_id,
                    c.course_code

                HAVING COUNT(cc.component_id) >= 2

                ORDER BY c.course_code

                LIMIT 1
                """
            )

            assert_true(
                course is not None,
                "No active course with at least two components found."
            )

            course_id = course["course_id"]
            course_code = course["course_code"]

            components = test_db.execute(
                """
                SELECT component_id
                FROM COURSE_COMPONENT
                WHERE course_id = ?
                ORDER BY display_order, component_id
                LIMIT 2
                """,
                (course_id,)
            ).fetchall()

            assert_true(
                len(components) == 2,
                "Two course components could not be selected."
            )

            first_component_id = components[0]["component_id"]
            second_component_id = components[1]["component_id"]

            print("PASS: Test course selected:", course_code)
            print("PASS: Two course components selected.")


            # =================================================
            # FIND A SECTION PROTECTED BY STUDENT REFERENCES
            # =================================================

            referenced_section = db_one(
                test_db,
                """
                SELECT
                    s.section_id,
                    s.course_id,
                    s.is_active

                FROM SECTION s

                WHERE s.is_active = 1

                  AND (
                      EXISTS (
                          SELECT 1
                          FROM STUDENT_PLAN_SECTION ps
                          WHERE ps.section_id = s.section_id
                      )

                      OR EXISTS (
                          SELECT 1
                          FROM TIMETABLE_SECTION ts
                          WHERE ts.section_id = s.section_id
                      )
                  )

                ORDER BY s.section_id

                LIMIT 1
                """
            )

            if referenced_section is not None:
                referenced_section = dict(referenced_section)

            print(
                "Referenced section available:",
                referenced_section is not None
            )


            # =================================================
            # CONFIGURE FLASK TEST APPLICATION
            # =================================================

            app = create_app()

            app.config.update(
                TESTING=True,
                WTF_CSRF_ENABLED=False,

                # Test-only cookie settings.
                # Keep the production application configuration unchanged.
                SESSION_COOKIE_SECURE=False,
                SESSION_COOKIE_DOMAIN=None,
                SESSION_COOKIE_PATH="/",
                SESSION_COOKIE_SAMESITE="Lax",
            )

            print("Session cookie configuration:")
            print("  Secure:", app.config["SESSION_COOKIE_SECURE"])
            print("  Domain:", app.config["SESSION_COOKIE_DOMAIN"])
            print("  Path:", app.config["SESSION_COOKIE_PATH"])

            # ------------------------------------------------
            # FR-04 TEST-ONLY AUTHENTICATION ISOLATION
            # ------------------------------------------------
            # Authentication and role authorization are tested
            # separately. This integration test focuses on FR-04
            # semester, section, and meeting operations.
            #
            # Replace only the admin blueprint guard in this
            # temporary test application. Production routes.py
            # and production authorization remain unchanged.

            admin_hooks = app.before_request_funcs.get("admin", [])

            admin_guard = next(
                (
                    callback
                    for callback in admin_hooks
                    if callback.__name__ == "require_administrator"
                ),
                None
            )

            assert_true(
                admin_guard is not None,
                "Admin authorization hook was not registered."
            )

            app.before_request_funcs["admin"] = [
                (lambda: None) if callback is admin_guard else callback
                for callback in admin_hooks
            ]

            print("PASS: Test-only admin authorization isolation enabled.")

            client = app.test_client()


            # =================================================
            # 1. TEST SEMESTER PAGE
            # =================================================

            check_get_page(
                client,
                "/admin/semesters",
                "Semester Management",
                test_db,
                admin_id
            )


            # =================================================
            # 2. TEST COURSE OFFERINGS PAGE
            # =================================================

            check_get_page(
                client,
                f"/admin/courses/{course_id}/offerings",
                "Course Offerings",
                test_db,
                admin_id
            )


            # =================================================
            # 3. CREATE SEMESTER
            # =================================================

            token = uuid.uuid4().hex[:8].upper()

            semester_code = f"FR04-{token}"
            updated_semester_code = f"FR04U-{token}"

            post(
                client,
                "/admin/semesters/create",
                {
                    "code": semester_code,
                    "name": "FR04 Automated Test Semester",
                    "start_date": "2035-01-01",
                    "end_date": "2035-05-01",
                }
            )

            semester = db_one(
                test_db,
                """
                SELECT
                    semester_id,
                    code,
                    is_current
                FROM SEMESTER
                WHERE code = ?
                """,
                (semester_code,)
            )

            assert_true(
                semester is not None,
                "Semester creation failed."
            )

            semester_id = semester["semester_id"]

            print("PASS: Semester created.")


            # =================================================
            # 4. UPDATE SEMESTER
            # =================================================

            post(
                client,
                f"/admin/semesters/{semester_id}/update",
                {
                    "code": updated_semester_code,
                    "name": "FR04 Updated Test Semester",
                    "start_date": "2035-01-02",
                    "end_date": "2035-05-02",
                }
            )

            updated_semester = db_one(
                test_db,
                """
                SELECT code, name, start_date, end_date
                FROM SEMESTER
                WHERE semester_id = ?
                """,
                (semester_id,)
            )

            assert_true(
                updated_semester is not None
                and updated_semester["code"] == updated_semester_code
                and updated_semester["name"] == "FR04 Updated Test Semester",
                "Semester update failed."
            )

            print("PASS: Semester updated.")


            # =================================================
            # 5. SET CURRENT SEMESTER
            # =================================================

            post(
                client,
                f"/admin/semesters/{semester_id}/set-current"
            )

            current_count = db_scalar(
                test_db,
                """
                SELECT COUNT(*)
                FROM SEMESTER
                WHERE is_current = 1
                """
            )

            selected_semester = db_one(
                test_db,
                """
                SELECT is_current
                FROM SEMESTER
                WHERE semester_id = ?
                """,
                (semester_id,)
            )

            assert_true(
                current_count == 1
                and selected_semester["is_current"] == 1,
                "Current semester selection failed."
            )

            print("PASS: Current semester switched.")
            print("PASS: Exactly one current semester remains.")


            # =================================================
            # 6. CREATE SECTION
            # =================================================

            section_code = f"Q-{token}-01"

            post(
                client,
                f"/admin/courses/{course_id}/offerings/sections/create",
                {
                    "semester_id": str(semester_id),
                    "component_id": str(first_component_id),
                    "section_code": section_code,
                    "capacity": "30",
                }
            )

            section = db_one(
                test_db,
                """
                SELECT
                    section_id,
                    capacity,
                    enrolled_count,
                    is_active,
                    component_id

                FROM SECTION

                WHERE course_id = ?
                  AND semester_id = ?
                  AND section_code = ?
                """,
                (
                    course_id,
                    semester_id,
                    section_code
                )
            )

            assert_true(
                section is not None,
                "Section creation failed."
            )

            section_id = section["section_id"]

            assert_true(
                section["capacity"] == 30
                and section["enrolled_count"] == 0
                and section["is_active"] == 1
                and section["component_id"] == first_component_id,
                "Created section has incorrect values."
            )

            print("PASS: Section created.")


            # =================================================
            # 7. REJECT DUPLICATE SECTION CODE
            # =================================================

            post(
                client,
                f"/admin/courses/{course_id}/offerings/sections/create",
                {
                    "semester_id": str(semester_id),
                    "component_id": str(second_component_id),
                    "section_code": section_code,
                    "capacity": "25",
                }
            )

            duplicate_count = db_scalar(
                test_db,
                """
                SELECT COUNT(*)
                FROM SECTION
                WHERE course_id = ?
                  AND semester_id = ?
                  AND section_code = ?
                """,
                (
                    course_id,
                    semester_id,
                    section_code
                )
            )

            assert_true(
                duplicate_count == 1,
                "Duplicate section code was not rejected."
            )

            print(
                "PASS: Duplicate section code rejected across components."
            )


            # =================================================
            # 8. UPDATE SECTION
            # =================================================

            updated_section_code = f"Q-{token}-02"

            post(
                client,
                (
                    f"/admin/courses/{course_id}/offerings/"
                    f"sections/{section_id}/update"
                ),
                {
                    "semester_id": str(semester_id),
                    "section_code": updated_section_code,
                    "capacity": "28",
                }
            )

            updated_section = db_one(
                test_db,
                """
                SELECT section_code, capacity
                FROM SECTION
                WHERE section_id = ?
                """,
                (section_id,)
            )

            assert_true(
                updated_section is not None
                and updated_section["section_code"] == updated_section_code
                and updated_section["capacity"] == 28,
                "Section update failed."
            )

            print("PASS: Section updated.")


            # =================================================
            # 9. CREATE FIRST MEETING
            # =================================================

            meetings_url = (
                f"/admin/courses/{course_id}/offerings/"
                f"sections/{section_id}/meetings"
            )

            post(
                client,
                f"{meetings_url}/create",
                {
                    "day_of_week": "MONDAY",
                    "start_time": "09:00",
                    "end_time": "10:00",
                    "location": "FR04 Test Room A",
                }
            )

            first_meeting = db_one(
                test_db,
                """
                SELECT meeting_id, day_of_week, start_time, end_time
                FROM SECTION_MEETING
                WHERE section_id = ?
                ORDER BY meeting_id DESC
                LIMIT 1
                """,
                (section_id,)
            )

            assert_true(
                first_meeting is not None,
                "First meeting creation failed."
            )

            first_meeting_id = first_meeting["meeting_id"]

            print("PASS: First meeting created.")


            # =================================================
            # 10. REJECT OVERLAPPING MEETING
            # =================================================

            post(
                client,
                f"{meetings_url}/create",
                {
                    "day_of_week": "MONDAY",
                    "start_time": "09:30",
                    "end_time": "10:30",
                    "location": "FR04 Overlap Room",
                }
            )

            meeting_count = db_scalar(
                test_db,
                """
                SELECT COUNT(*)
                FROM SECTION_MEETING
                WHERE section_id = ?
                """,
                (section_id,)
            )

            assert_true(
                meeting_count == 1,
                "Overlapping meeting was not rejected."
            )

            print("PASS: Overlapping meeting rejected.")


            # =================================================
            # 11. CREATE SECOND NON-OVERLAPPING MEETING
            # =================================================

            post(
                client,
                f"{meetings_url}/create",
                {
                    "day_of_week": "TUESDAY",
                    "start_time": "11:00",
                    "end_time": "12:00",
                    "location": "FR04 Test Room B",
                }
            )

            meeting_rows = test_db.execute(
                """
                SELECT meeting_id
                FROM SECTION_MEETING
                WHERE section_id = ?
                ORDER BY meeting_id
                """,
                (section_id,)
            ).fetchall()

            assert_true(
                len(meeting_rows) == 2,
                "Second meeting creation failed."
            )

            second_meeting_id = meeting_rows[1]["meeting_id"]

            print("PASS: Second meeting created.")


            # =================================================
            # 12. UPDATE SECOND MEETING
            # =================================================

            post(
                client,
                f"{meetings_url}/{second_meeting_id}/update",
                {
                    "day_of_week": "WEDNESDAY",
                    "start_time": "12:00",
                    "end_time": "13:00",
                    "location": "FR04 Updated Room",
                }
            )

            updated_meeting = db_one(
                test_db,
                """
                SELECT
                    day_of_week,
                    start_time,
                    end_time,
                    location
                FROM SECTION_MEETING
                WHERE meeting_id = ?
                """,
                (second_meeting_id,)
            )

            assert_true(
                updated_meeting is not None
                and updated_meeting["day_of_week"] == "WEDNESDAY"
                and updated_meeting["start_time"] == "12:00"
                and updated_meeting["end_time"] == "13:00"
                and updated_meeting["location"] == "FR04 Updated Room",
                "Meeting update failed."
            )

            print("PASS: Meeting updated.")


            # =================================================
            # 13. REMOVE FIRST MEETING
            # =================================================

            post(
                client,
                f"{meetings_url}/{first_meeting_id}/remove"
            )

            remaining_meetings = db_scalar(
                test_db,
                """
                SELECT COUNT(*)
                FROM SECTION_MEETING
                WHERE section_id = ?
                """,
                (section_id,)
            )

            assert_true(
                remaining_meetings == 1,
                "Meeting removal failed."
            )

            print("PASS: Meeting removed.")


            # =================================================
            # 14. PROTECT LAST MEETING OF ACTIVE SECTION
            # =================================================

            post(
                client,
                f"{meetings_url}/{second_meeting_id}/remove"
            )

            remaining_meetings = db_scalar(
                test_db,
                """
                SELECT COUNT(*)
                FROM SECTION_MEETING
                WHERE section_id = ?
                """,
                (section_id,)
            )

            assert_true(
                remaining_meetings == 1,
                "Last meeting of active section was removed unexpectedly."
            )

            print("PASS: Last meeting of active section protected.")


            # =================================================
            # 15. DEACTIVATE SECTION
            # =================================================

            post(
                client,
                (
                    f"/admin/courses/{course_id}/offerings/"
                    f"sections/{section_id}/toggle-status"
                )
            )

            inactive_section = db_one(
                test_db,
                """
                SELECT is_active
                FROM SECTION
                WHERE section_id = ?
                """,
                (section_id,)
            )

            assert_true(
                inactive_section is not None
                and inactive_section["is_active"] == 0,
                "Section deactivation failed."
            )

            print("PASS: Section deactivated.")


            # =================================================
            # 16. REMOVE LAST MEETING AFTER DEACTIVATION
            # =================================================

            post(
                client,
                f"{meetings_url}/{second_meeting_id}/remove"
            )

            final_meeting_count = db_scalar(
                test_db,
                """
                SELECT COUNT(*)
                FROM SECTION_MEETING
                WHERE section_id = ?
                """,
                (section_id,)
            )

            assert_true(
                final_meeting_count == 0,
                "Last meeting could not be removed after deactivation."
            )

            print("PASS: Last meeting removed after deactivation.")


            # =================================================
            # 17. TEST REFERENCED SECTION PROTECTION
            # =================================================

            if referenced_section is not None:

                referenced_id = referenced_section["section_id"]
                referenced_course_id = referenced_section["course_id"]

                before_count = db_scalar(
                    test_db,
                    """
                    SELECT COUNT(*)
                    FROM SECTION_MEETING
                    WHERE section_id = ?
                    """,
                    (referenced_id,)
                )

                post(
                    client,
                    (
                        f"/admin/courses/{referenced_course_id}/"
                        f"offerings/sections/{referenced_id}/meetings/create"
                    ),
                    {
                        "day_of_week": "THURSDAY",
                        "start_time": "14:00",
                        "end_time": "15:00",
                        "location": "FR04 Protection Test",
                    }
                )

                after_count = db_scalar(
                    test_db,
                    """
                    SELECT COUNT(*)
                    FROM SECTION_MEETING
                    WHERE section_id = ?
                    """,
                    (referenced_id,)
                )

                assert_true(
                    before_count == after_count,
                    "A new meeting was added to a referenced section."
                )

                print(
                    "PASS: Meeting creation blocked for referenced section."
                )


                post(
                    client,
                    (
                        f"/admin/courses/{referenced_course_id}/offerings/"
                        f"sections/{referenced_id}/toggle-status"
                    )
                )

                referenced_status = db_one(
                    test_db,
                    """
                    SELECT is_active
                    FROM SECTION
                    WHERE section_id = ?
                    """,
                    (referenced_id,)
                )

                assert_true(
                    referenced_status is not None
                    and referenced_status["is_active"] == 1,
                    "A referenced active section was unexpectedly deactivated."
                )

                print(
                    "PASS: Referenced active section cannot be deactivated."
                )

            else:

                print(
                    "SKIP: No active section linked to a student plan "
                    "or timetable was found."
                )


            # =================================================
            # 18. DATABASE INTEGRITY CHECK
            # =================================================

            integrity = db_one(
                test_db,
                "PRAGMA integrity_check"
            )

            assert_true(
                integrity is not None
                and integrity[0] == "ok",
                "SQLite integrity check failed."
            )

            print("PASS: SQLite integrity_check = ok.")


            foreign_key_errors = test_db.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            assert_true(
                len(foreign_key_errors) == 0,
                (
                    "Foreign key violations found: "
                    f"{len(foreign_key_errors)}"
                )
            )

            print("PASS: Foreign key check = 0 violations.")


        finally:

            admin_routes.get_db = original_get_db
            test_db.close()


    # ========================================================
    # VERIFY ORIGINAL DATABASE WAS NOT MODIFIED
    # ========================================================

    original_counts_after = get_table_counts(SOURCE_DB)

    assert_true(
        original_counts_before == original_counts_after,
        "Original database counts changed during the test."
    )

    print("PASS: Original database counts unchanged.")


    # ========================================================
    # FINAL RESULT
    # ========================================================

    print("\n" + "=" * 60)
    print("ALL EXECUTED FR-04 TESTS PASSED.")
    print("Original database was not modified by the test.")
    print("=" * 60)


if __name__ == "__main__":
    main()