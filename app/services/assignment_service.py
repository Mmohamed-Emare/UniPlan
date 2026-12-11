from datetime import datetime, timezone
import logging
from pathlib import Path
import secrets
import sqlite3
import uuid

from werkzeug.utils import secure_filename

from app.models.assignment import (
    AdminAssignmentsPageData,
    AssignmentDetailsData,
    AssignmentOperationResult,
    AssignmentRow,
    AssignmentStaffContext,
    StaffDashboardData,
)
from app.repositories.assignment_repository import AssignmentRepository


logger = logging.getLogger(__name__)


class AssignmentService:
    """Assignment workflows, validation, and business rules."""

    MAX_ALLOWED_FILE_SIZE_MB = 50
    MAX_TITLE_LENGTH = 160
    MAX_DESCRIPTION_LENGTH = 5000
    MANAGED_STAFF_ROLES = {"TA", "INSTRUCTOR"}

    def __init__(self, assignment_repository: AssignmentRepository):
        self.assignment_repository = assignment_repository

    # --------------------------------------------------------
    # Shared helpers
    # --------------------------------------------------------

    @staticmethod
    def _allowed_extensions(value) -> set[str]:
        extensions = set()

        for item in str(value or "").split(","):
            extension = item.strip().lower().lstrip(".")

            if extension and extension.isalnum() and len(extension) <= 10:
                extensions.add(extension)

        return extensions

    @staticmethod
    def _optional_int(value) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    # --------------------------------------------------------
    # Student workspace
    # --------------------------------------------------------

    def get_student_assignments(
        self,
        db: sqlite3.Connection,
        student_id: int,
    ):
        return self.assignment_repository.list_student_assignments(
            db,
            student_id,
        )

    def get_student_assignment_details(
        self,
        db: sqlite3.Connection,
        student_id: int,
        assignment_id: int,
    ) -> AssignmentDetailsData | None:

        repository = self.assignment_repository

        assignment = repository.get_student_assignment(
            db,
            student_id,
            assignment_id,
        )

        if assignment is None:
            return None

        submissions = repository.list_student_submissions(
            db,
            assignment_id,
            student_id,
        )

        return AssignmentDetailsData(
            assignment=assignment,
            submissions=submissions,
        )

    def submit_assignment(
        self,
        db: sqlite3.Connection,
        student_id: int,
        assignment_id: int,
        uploaded_stream,
        original_filename: str | None,
        storage_directory: Path,
    ) -> AssignmentOperationResult:

        repository = self.assignment_repository

        assignment = repository.get_student_assignment(
            db,
            student_id,
            assignment_id,
        )

        if assignment is None:
            return AssignmentOperationResult("not_found")

        # Preserve the existing deadline and timezone behavior.
        try:
            due_at = datetime.fromisoformat(
                assignment.due_at.replace("Z", "+00:00")
            )

            now = (
                datetime.now(timezone.utc)
                if due_at.tzinfo is not None
                else datetime.now()
            )

            if now > due_at:
                return AssignmentOperationResult("deadline_passed")

        except (TypeError, ValueError):
            return AssignmentOperationResult("invalid_deadline")

        if uploaded_stream is None or not original_filename:
            return AssignmentOperationResult("missing_file")

        safe_filename = secure_filename(original_filename)

        if not safe_filename:
            return AssignmentOperationResult("invalid_filename")

        extension = Path(safe_filename).suffix.lower().lstrip(".")
        allowed_extensions = self._allowed_extensions(
            assignment.allowed_extensions
        )

        if not extension or extension not in allowed_extensions:
            return AssignmentOperationResult("invalid_extension")

        max_bytes = assignment.max_file_size_mb * 1024 * 1024

        file_data = uploaded_stream.read(max_bytes + 1)

        if not file_data:
            return AssignmentOperationResult("empty_file")

        if len(file_data) > max_bytes:
            return AssignmentOperationResult("file_too_large")

        stored_name = f"{uuid.uuid4().hex}.{extension}"
        stored_path = Path(storage_directory) / stored_name

        try:
            Path(storage_directory).mkdir(
                parents=True,
                exist_ok=True,
            )

            with repository.transaction(db):
                latest_version = (
                    repository.get_latest_submission_version(
                        db,
                        assignment_id,
                        student_id,
                    )
                )

                version_number = latest_version + 1

                receipt_code = (
                    "UP-"
                    + datetime.now(timezone.utc).strftime("%Y%m%d")
                    + "-"
                    + secrets.token_hex(5).upper()
                )

                with open(stored_path, "xb") as file_handle:
                    file_handle.write(file_data)

                repository.insert_submission(
                    db,
                    assignment_id=assignment_id,
                    student_id=student_id,
                    version_number=version_number,
                    original_file_name=safe_filename,
                    stored_file_name=stored_name,
                    file_extension=extension,
                    file_size_bytes=len(file_data),
                    receipt_code=receipt_code,
                    submitted_at=datetime.now(
                        timezone.utc
                    ).isoformat(),
                )

            return AssignmentOperationResult(
                status="submitted",
                version_number=version_number,
                receipt_code=receipt_code,
            )

        except sqlite3.IntegrityError:
            if stored_path.exists():
                stored_path.unlink()

            return AssignmentOperationResult("record_failed")

        except Exception:
            if stored_path.exists():
                stored_path.unlink()

            logger.exception("Assignment submission failed.")
            return AssignmentOperationResult("unexpected_error")

    # --------------------------------------------------------
    # Teaching staff workspace
    # --------------------------------------------------------

    def get_staff_dashboard(
        self,
        db: sqlite3.Connection,
        user_id: int,
    ) -> StaffDashboardData:

        repository = self.assignment_repository

        return StaffDashboardData(
            assigned_sections=repository.list_staff_sections(
                db,
                user_id,
            ),
            assignments=repository.list_staff_assignments(
                db,
                user_id,
            ),
        )

    def create_assignment(
        self,
        db: sqlite3.Connection,
        user_id: int,
        form,
    ) -> AssignmentOperationResult:

        repository = self.assignment_repository

        course_id = self._optional_int(form.get("course_id", ""))
        semester_id = self._optional_int(form.get("semester_id", ""))
        max_file_size_mb = self._optional_int(
            form.get("max_file_size_mb", "")
        )

        if (
            course_id is None
            or semester_id is None
            or max_file_size_mb is None
        ):
            return AssignmentOperationResult("invalid_selection")

        title = str(form.get("title", "")).strip()
        description = str(form.get("description", "")).strip()
        due_at_raw = str(form.get("due_at", "")).strip()
        extensions_raw = str(
            form.get("allowed_extensions", "")
        ).strip()

        if not title or len(title) > self.MAX_TITLE_LENGTH:
            return AssignmentOperationResult("invalid_title")

        if len(description) > self.MAX_DESCRIPTION_LENGTH:
            return AssignmentOperationResult("description_too_long")

        if not 1 <= max_file_size_mb <= self.MAX_ALLOWED_FILE_SIZE_MB:
            return AssignmentOperationResult("invalid_file_size")

        extensions = self._allowed_extensions(extensions_raw)

        if not extensions:
            return AssignmentOperationResult("invalid_extensions")

        try:
            due_at = datetime.fromisoformat(due_at_raw)

            if due_at <= datetime.now():
                raise ValueError

        except (TypeError, ValueError):
            return AssignmentOperationResult("invalid_due_date")

        authorized_course = repository.staff_can_manage_course(
            db,
            user_id,
            course_id,
            semester_id,
        )

        if not authorized_course:
            return AssignmentOperationResult("forbidden")

        try:
            with repository.transaction(db):
                repository.create_assignment(
                    db,
                    course_id=course_id,
                    semester_id=semester_id,
                    created_by_user_id=user_id,
                    title=title,
                    description=description or None,
                    due_at=due_at.isoformat(timespec="minutes"),
                    allowed_extensions=",".join(sorted(extensions)),
                    max_file_size_mb=max_file_size_mb,
                    created_at=datetime.now(
                        timezone.utc
                    ).isoformat(),
                )

            return AssignmentOperationResult("created")

        except sqlite3.IntegrityError:
            return AssignmentOperationResult("create_failed")

    def get_staff_assignment_details(
        self,
        db: sqlite3.Connection,
        user_id: int,
        assignment_id: int,
    ) -> AssignmentDetailsData | None:

        repository = self.assignment_repository

        assignment = repository.get_staff_assignment(
            db,
            user_id,
            assignment_id,
        )

        if assignment is None:
            return None

        submissions = repository.list_staff_assignment_submissions(
            db,
            assignment_id,
        )

        return AssignmentDetailsData(
            assignment=assignment,
            submissions=submissions,
        )

    def get_submission_download(
        self,
        db: sqlite3.Connection,
        user_id: int,
        submission_id: int,
    ):
        return self.assignment_repository.get_staff_submission_download(
            db,
            user_id,
            submission_id,
        )

    # --------------------------------------------------------
    # Admin staff assignment workspace
    # --------------------------------------------------------

    def get_admin_assignments_page(
        self,
        db: sqlite3.Connection,
        query_params,
    ) -> AdminAssignmentsPageData:

        repository = self.assignment_repository

        semesters = repository.list_semesters(db)
        current_semester_id = repository.get_current_semester_id(db)

        requested_semester_id = self._optional_int(
            query_params.get("semester_id")
        )

        available_semester_ids = {
            semester.semester_id
            for semester in semesters
        }

        if requested_semester_id in available_semester_ids:
            selected_semester_id = requested_semester_id
        elif current_semester_id is not None:
            selected_semester_id = current_semester_id
        elif semesters:
            selected_semester_id = semesters[0].semester_id
        else:
            selected_semester_id = None

        courses = []

        if selected_semester_id is not None:
            courses = repository.list_active_courses_for_semester(
                db,
                selected_semester_id,
            )

        requested_course_id = self._optional_int(
            query_params.get("course_id")
        )

        available_course_ids = {
            course.course_id
            for course in courses
        }

        selected_course_id = (
            requested_course_id
            if requested_course_id in available_course_ids
            else None
        )

        role_filter = str(
            query_params.get("role", "ALL")
        ).strip().upper()

        if role_filter not in self.MANAGED_STAFF_ROLES | {"ALL"}:
            role_filter = "ALL"

        sections = []

        if (
            selected_semester_id is not None
            and selected_course_id is not None
        ):
            sections = repository.list_active_sections_for_course(
                db,
                selected_semester_id,
                selected_course_id,
            )

        staff_users = repository.list_active_staff_users(db)

        assignments = repository.list_admin_staff_assignments(
            db,
            selected_semester_id,
            selected_course_id,
            role_filter,
        )

        total_assignments = (
            repository.count_admin_staff_assignments(db)
        )

        return AdminAssignmentsPageData(
            semesters=semesters,
            courses=courses,
            sections=sections,
            staff_users=staff_users,
            assignments=assignments,
            total_assignments=total_assignments,
            selected_semester_id=selected_semester_id,
            selected_course_id=selected_course_id,
            role_filter=role_filter,
        )

    def create_staff_assignment(
        self,
        db: sqlite3.Connection,
        form,
    ) -> AssignmentOperationResult:

        repository = self.assignment_repository

        section_id = self._optional_int(
            form.get("section_id")
        )
        user_id = self._optional_int(
            form.get("user_id")
        )
        staff_role = str(
            form.get("staff_role", "")
        ).strip().upper()
        is_primary = form.get("is_primary") == "1"

        if section_id is None or user_id is None:
            return AssignmentOperationResult("invalid_selection")

        if staff_role not in self.MANAGED_STAFF_ROLES:
            return AssignmentOperationResult("invalid_role")

        if is_primary and staff_role != "INSTRUCTOR":
            return AssignmentOperationResult("primary_must_be_instructor")

        context = None
        staff_name = None

        try:
            with repository.transaction(db):
                section = repository.get_admin_section(
                    db,
                    section_id,
                )

                if section is None or not section["is_active"]:
                    return AssignmentOperationResult("invalid_section")

                context = AssignmentStaffContext(
                    semester_id=int(section["semester_id"]),
                    course_id=int(section["course_id"]),
                    section_id=int(section["section_id"]),
                    staff_role=staff_role,
                )

                staff_user = repository.get_admin_staff_user(
                    db,
                    user_id,
                )

                if (
                    staff_user is None
                    or not staff_user["is_active"]
                ):
                    return AssignmentOperationResult(
                        "invalid_staff",
                        context=context,
                    )

                staff_name = str(staff_user["full_name"])

                if staff_user["role"] != staff_role:
                    return AssignmentOperationResult(
                        "role_mismatch",
                        context=context,
                        staff_name=staff_name,
                    )

                if repository.staff_assignment_exists(
                    db,
                    section_id,
                    user_id,
                    staff_role,
                ):
                    return AssignmentOperationResult(
                        "duplicate",
                        context=context,
                        staff_name=staff_name,
                    )

                if (
                    is_primary
                    and repository.primary_instructor_exists(
                        db,
                        section_id,
                    )
                ):
                    return AssignmentOperationResult(
                        "primary_exists",
                        context=context,
                        staff_name=staff_name,
                    )

                repository.insert_staff_assignment(
                    db,
                    section_id,
                    user_id,
                    staff_role,
                    is_primary,
                )

            return AssignmentOperationResult(
                "created",
                context=context,
                staff_name=staff_name,
            )

        except sqlite3.IntegrityError:
            return AssignmentOperationResult(
                "integrity_error",
                context=context,
                staff_name=staff_name,
            )

    def remove_staff_assignment(
        self,
        db: sqlite3.Connection,
        assignment_id: int,
    ) -> AssignmentOperationResult:

        repository = self.assignment_repository

        try:
            with repository.transaction(db):
                assignment = (
                    repository.get_admin_staff_assignment_for_removal(
                        db,
                        assignment_id,
                    )
                )

                if assignment is None:
                    return AssignmentOperationResult("not_found")

                context = AssignmentStaffContext(
                    semester_id=int(assignment["semester_id"]),
                    course_id=int(assignment["course_id"]),
                    section_id=int(assignment["section_id"]),
                    staff_role=str(assignment["staff_role"]),
                )

                result = AssignmentOperationResult(
                    "removed",
                    context=context,
                    staff_name=str(assignment["staff_name"]),
                    course_code=str(assignment["course_code"]),
                    section_code=str(assignment["section_code"]),
                )

                repository.delete_staff_assignment(
                    db,
                    assignment_id,
                )

            return result

        except sqlite3.IntegrityError:
            return AssignmentOperationResult("remove_failed")
