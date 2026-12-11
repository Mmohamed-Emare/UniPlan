import sqlite3

from app.models.course_administration import (
    AdminCourseCatalogPage,
    AdminCourseComponentsPage,
    AdminCoursePrerequisitesPage,
    CourseAdminOperationResult,
)
from app.repositories.course_administration_repository import (
    CourseAdministrationRepository,
)


class _CourseOperationRejected(Exception):
    """Rolls back a transaction when a business rule rejects an operation."""

    def __init__(self, status: str, message: str | None = None):
        self.status = status
        self.message = message
        super().__init__(status)


class CourseAdministrationService:
    """Contains the business rules for Admin course management."""

    SPECIAL_DEPARTMENTS = {
        "Faculty Requirements",
        "University Requirements",
    }

    COMPONENT_TYPES = {
        "LECTURE",
        "LAB",
        "TUTORIAL",
    }

    PAGE_SIZE = 20

    def __init__(
        self,
        course_repository: CourseAdministrationRepository,
    ):
        self.course_repository = course_repository

    @staticmethod
    def _text(value) -> str:
        return (value or "").strip()

    @staticmethod
    def _optional_int(value) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    # --------------------------------------------------------
    # Course catalogue
    # --------------------------------------------------------

    def get_catalog_page(
        self,
        db: sqlite3.Connection,
        query_params,
    ) -> AdminCourseCatalogPage:
        repository = self.course_repository

        search_query = self._text(
            query_params.get("q", "")
        )

        status_filter = self._text(
            query_params.get("status", "ALL")
        ).upper()

        if status_filter not in {"ALL", "ACTIVE", "INACTIVE"}:
            status_filter = "ALL"

        total_courses, active_courses = (
            repository.get_course_counts(db)
        )
        inactive_courses = total_courses - active_courses

        filtered_count = repository.count_filtered_courses(
            db,
            search_query,
            status_filter,
        )

        page = max(
            1,
            self._optional_int(query_params.get("page")) or 1,
        )

        total_pages = max(
            1,
            (filtered_count + self.PAGE_SIZE - 1) // self.PAGE_SIZE,
        )

        page = min(page, total_pages)
        offset = (page - 1) * self.PAGE_SIZE

        courses = repository.list_catalog_courses(
            db,
            search_query=search_query,
            status_filter=status_filter,
            limit=self.PAGE_SIZE,
            offset=offset,
        )

        departments = repository.list_departments(db)
        editing_course = None

        edit_id = self._optional_int(
            query_params.get("edit_id")
        )

        if edit_id is not None:
            row = repository.get_course_for_edit(db, edit_id)

            if row is not None:
                editing_course = row

                if editing_course["department_id"] is not None:
                    editing_course["department_choice"] = (
                        f"D:{editing_course['department_id']}"
                    )
                elif editing_course["department"] in (
                    self.SPECIAL_DEPARTMENTS
                ):
                    editing_course["department_choice"] = (
                        f"S:{editing_course['department']}"
                    )
                else:
                    # Preserve legacy department labels without relinking.
                    editing_course["department_choice"] = (
                        f"L:{editing_course['department']}"
                    )

        return AdminCourseCatalogPage(
            courses=courses,
            departments=departments,
            editing_course=editing_course,
            search_query=search_query,
            status_filter=status_filter,
            total_courses=total_courses,
            active_courses=active_courses,
            inactive_courses=inactive_courses,
            filtered_count=filtered_count,
            page=page,
            total_pages=total_pages,
        )

    def _validate_course_form(
        self,
        *,
        course_code,
        title,
        credits,
        updating: bool,
    ) -> tuple[dict | None, str | None]:
        course_code = " ".join(
            self._text(course_code).upper().split()
        )
        title = self._text(title)
        credits = self._optional_int(credits)

        if not course_code or len(course_code) > 40:
            if updating:
                return None, "Enter a valid course code."
            return None, (
                "Enter a valid course code "
                "(maximum 40 characters)."
            )

        if any(
            not (character.isalnum() or character in " -")
            for character in course_code
        ):
            return None, (
                "The course code contains unsupported characters."
            )

        if not title or len(title) > 200:
            if updating:
                return None, "Enter a valid course title."
            return None, (
                "Enter a valid course title "
                "(maximum 200 characters)."
            )

        if credits is None or credits <= 0:
            return None, (
                "Course credits must be a positive whole number."
            )

        return {
            "course_code": course_code,
            "title": title,
            "credits": credits,
        }, None

    def _resolve_department(
        self,
        db: sqlite3.Connection,
        choice: str,
        existing: dict | None = None,
    ) -> tuple[str | None, int | None, str | None]:
        choice = self._text(choice)
        repository = self.course_repository

        if choice.startswith("D:"):
            department_id = self._optional_int(choice[2:])

            if department_id is None:
                return None, None, "Select a valid department."

            department = repository.get_department(
                db,
                department_id,
            )

            if department is None:
                return (
                    None,
                    None,
                    "The selected department does not exist.",
                )

            if not department["is_active"]:
                same_existing_department = (
                    existing is not None
                    and existing["department_id"] == department_id
                )

                if not same_existing_department:
                    return (
                        None,
                        None,
                        "The selected department is inactive.",
                    )

            return (
                department["department_name"],
                department_id,
                None,
            )

        if choice.startswith("S:"):
            label = choice[2:]

            if label not in self.SPECIAL_DEPARTMENTS:
                return (
                    None,
                    None,
                    "Invalid academic requirement category.",
                )

            return label, None, None

        if choice.startswith("L:") and existing is not None:
            legacy_label = choice[2:]

            if (
                existing["department_id"] is None
                and existing["department"] == legacy_label
            ):
                return legacy_label, None, None

        return None, None, "Select a valid department."

    def create_course(
        self,
        db: sqlite3.Connection,
        form,
    ) -> CourseAdminOperationResult:
        course_data, error = self._validate_course_form(
            course_code=form.get("course_code", ""),
            title=form.get("title", ""),
            credits=form.get("credits"),
            updating=False,
        )

        if error:
            return CourseAdminOperationResult(
                "rejected",
                message=error,
            )

        repository = self.course_repository

        try:
            with repository.transaction(db):
                department, department_id, department_error = (
                    self._resolve_department(
                        db,
                        form.get("department_choice", ""),
                    )
                )

                if department_error:
                    raise _CourseOperationRejected(
                        "rejected",
                        department_error,
                    )

                if repository.course_code_exists(
                    db,
                    course_data["course_code"],
                ):
                    raise _CourseOperationRejected(
                        "duplicate",
                        "A course with this code already exists.",
                    )

                repository.insert_course(
                    db,
                    course_code=course_data["course_code"],
                    title=course_data["title"],
                    credits=course_data["credits"],
                    department=department,
                    department_id=department_id,
                )

        except _CourseOperationRejected as error:
            return CourseAdminOperationResult(
                error.status,
                message=error.message,
            )

        except sqlite3.IntegrityError:
            return CourseAdminOperationResult(
                "integrity_error",
                message=(
                    "The course could not be created. "
                    "Check for duplicate values."
                ),
            )

        return CourseAdminOperationResult(
            "created",
            course_code=course_data["course_code"],
        )

    def update_course(
        self,
        db: sqlite3.Connection,
        course_id: int,
        form,
    ) -> CourseAdminOperationResult:
        course_data, error = self._validate_course_form(
            course_code=form.get("course_code", ""),
            title=form.get("title", ""),
            credits=form.get("credits"),
            updating=True,
        )

        if error:
            return CourseAdminOperationResult(
                "rejected",
                message=error,
            )

        repository = self.course_repository

        try:
            with repository.transaction(db):
                existing = repository.get_course_for_edit(
                    db,
                    course_id,
                )

                if existing is None:
                    raise _CourseOperationRejected("not_found")

                department, department_id, department_error = (
                    self._resolve_department(
                        db,
                        form.get("department_choice", ""),
                        existing=existing,
                    )
                )

                if department_error:
                    raise _CourseOperationRejected(
                        "rejected",
                        department_error,
                    )

                if repository.course_code_exists(
                    db,
                    course_data["course_code"],
                    exclude_course_id=course_id,
                ):
                    raise _CourseOperationRejected(
                        "duplicate",
                        "Another course already uses this code.",
                    )

                repository.update_course(
                    db,
                    course_id=course_id,
                    course_code=course_data["course_code"],
                    title=course_data["title"],
                    credits=course_data["credits"],
                    department=department,
                    department_id=department_id,
                )

        except _CourseOperationRejected as error:
            return CourseAdminOperationResult(
                error.status,
                message=error.message,
            )

        except sqlite3.IntegrityError:
            return CourseAdminOperationResult(
                "integrity_error",
                message=(
                    "The course update was rejected "
                    "by a database constraint."
                ),
            )

        return CourseAdminOperationResult(
            "updated",
            course_code=course_data["course_code"],
        )

    def toggle_course_status(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> CourseAdminOperationResult:
        repository = self.course_repository

        try:
            with repository.transaction(db):
                course = repository.get_course_status(
                    db,
                    course_id,
                )

                if course is None:
                    raise _CourseOperationRejected("not_found")

                new_status = not bool(course["is_active"])

                repository.update_course_status(
                    db,
                    course_id,
                    new_status,
                )

        except _CourseOperationRejected as error:
            return CourseAdminOperationResult(error.status)

        return CourseAdminOperationResult(
            "updated",
            course_code=course["course_code"],
            is_active=new_status,
        )

    # --------------------------------------------------------
    # Course components
    # --------------------------------------------------------

    def _read_component_form(
        self,
        form,
    ) -> tuple[dict | None, str | None]:
        component_code = " ".join(
            self._text(form.get("component_code", "")).upper().split()
        )

        component_name = self._text(
            form.get("component_name", "")
        )

        component_type = self._text(
            form.get("component_type", "")
        ).upper()

        display_order = self._optional_int(
            form.get("display_order")
        )

        is_required = (
            1 if form.get("is_required") == "1" else 0
        )

        if not component_code or len(component_code) > 30:
            return None, (
                "Enter a valid component code "
                "(maximum 30 characters)."
            )

        if any(
            not (
                character.isalnum()
                or character in " -_"
            )
            for character in component_code
        ):
            return None, (
                "The component code contains unsupported characters."
            )

        if not component_name or len(component_name) > 150:
            return None, (
                "Enter a valid component name "
                "(maximum 150 characters)."
            )

        if component_type not in self.COMPONENT_TYPES:
            return None, "Select a valid component type."

        if display_order is None or display_order <= 0:
            return None, (
                "Display order must be a positive whole number."
            )

        return {
            "component_code": component_code,
            "component_name": component_name,
            "component_type": component_type,
            "display_order": display_order,
            "is_required": is_required,
        }, None

    def get_components_page(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> AdminCourseComponentsPage | None:
        repository = self.course_repository

        course = repository.get_basic_course(db, course_id)

        if course is None:
            return None

        components = repository.list_course_components(
            db,
            course_id,
        )

        total_components = len(components)

        required_components = sum(
            1
            for component in components
            if component["is_required"]
        )

        total_linked_sections = sum(
            component["linked_section_count"]
            for component in components
        )

        return AdminCourseComponentsPage(
            course=course,
            components=components,
            total_components=total_components,
            required_components=required_components,
            total_linked_sections=total_linked_sections,
        )

    def create_course_component(
        self,
        db: sqlite3.Connection,
        course_id: int,
        form,
    ) -> CourseAdminOperationResult:
        form_data, error = self._read_component_form(form)

        if error:
            return CourseAdminOperationResult(
                "rejected",
                message=error,
            )

        repository = self.course_repository

        try:
            with repository.transaction(db):
                course = repository.get_basic_course(
                    db,
                    course_id,
                )

                if course is None:
                    raise _CourseOperationRejected("not_found")

                if repository.component_code_exists(
                    db,
                    course_id,
                    form_data["component_code"],
                ):
                    raise _CourseOperationRejected(
                        "duplicate",
                        (
                            "This component code already exists "
                            "for this course."
                        ),
                    )

                repository.insert_component(
                    db,
                    course_id,
                    form_data,
                )

        except _CourseOperationRejected as error:
            return CourseAdminOperationResult(
                error.status,
                message=error.message,
            )

        except sqlite3.IntegrityError:
            return CourseAdminOperationResult(
                "integrity_error",
                message=(
                    "The component could not be created because "
                    "of a database constraint."
                ),
            )

        return CourseAdminOperationResult(
            "created",
            course_code=course["course_code"],
            component_code=form_data["component_code"],
        )

    def update_course_component(
        self,
        db: sqlite3.Connection,
        course_id: int,
        component_id: int,
        form,
    ) -> CourseAdminOperationResult:
        form_data, error = self._read_component_form(form)

        if error:
            return CourseAdminOperationResult(
                "rejected",
                message=error,
            )

        repository = self.course_repository

        try:
            with repository.transaction(db):
                existing = repository.get_component(
                    db,
                    course_id,
                    component_id,
                )

                if existing is None:
                    raise _CourseOperationRejected(
                        "not_found",
                        "The selected course component was not found.",
                    )

                linked_sections = repository.count_linked_sections(
                    db,
                    component_id,
                )

                if linked_sections > 0 and (
                    form_data["component_type"]
                    != existing["component_type"]
                    or form_data["is_required"]
                    != existing["is_required"]
                ):
                    raise _CourseOperationRejected(
                        "linked_protected",
                        (
                            "Component type and required status cannot "
                            "be changed while sections are linked "
                            "to this component."
                        ),
                    )

                if repository.component_code_exists(
                    db,
                    course_id,
                    form_data["component_code"],
                    exclude_component_id=component_id,
                ):
                    raise _CourseOperationRejected(
                        "duplicate",
                        (
                            "Another component in this course "
                            "already uses this code."
                        ),
                    )

                repository.update_component(
                    db,
                    course_id,
                    component_id,
                    form_data,
                )

        except _CourseOperationRejected as error:
            return CourseAdminOperationResult(
                error.status,
                message=error.message,
            )

        except sqlite3.IntegrityError:
            return CourseAdminOperationResult(
                "integrity_error",
                message=(
                    "The component update was rejected "
                    "by a database constraint."
                ),
            )

        return CourseAdminOperationResult(
            "updated",
            component_code=form_data["component_code"],
        )

    # --------------------------------------------------------
    # Course prerequisites
    # --------------------------------------------------------

    def get_prerequisites_page(
        self,
        db: sqlite3.Connection,
        course_id: int,
    ) -> AdminCoursePrerequisitesPage | None:
        repository = self.course_repository

        course = repository.get_basic_course(db, course_id)

        if course is None:
            return None

        prerequisites = repository.list_prerequisites(
            db,
            course_id,
        )

        available_courses = (
            repository.list_available_prerequisite_courses(
                db,
                course_id,
            )
        )

        total_prerequisites = len(prerequisites)

        active_prerequisites = sum(
            1
            for prerequisite in prerequisites
            if prerequisite["is_active"]
        )

        return AdminCoursePrerequisitesPage(
            course=course,
            prerequisites=prerequisites,
            available_courses=available_courses,
            total_prerequisites=total_prerequisites,
            active_prerequisites=active_prerequisites,
            inactive_prerequisites=(
                total_prerequisites - active_prerequisites
            ),
        )

    @staticmethod
    def _would_create_prerequisite_cycle(
        edges: list[dict],
        course_id: int,
        prerequisite_course_id: int,
    ) -> bool:
        graph = {}

        for edge in edges:
            graph.setdefault(
                edge["course_id"],
                [],
            ).append(edge["prerequisite_course_id"])

        pending = [prerequisite_course_id]
        visited = set()

        while pending:
            current_course_id = pending.pop()

            if current_course_id == course_id:
                return True

            if current_course_id in visited:
                continue

            visited.add(current_course_id)
            pending.extend(graph.get(current_course_id, []))

        return False

    def create_course_prerequisite(
        self,
        db: sqlite3.Connection,
        course_id: int,
        prerequisite_course_id,
    ) -> CourseAdminOperationResult:
        prerequisite_course_id = self._optional_int(
            prerequisite_course_id
        )

        if prerequisite_course_id is None or prerequisite_course_id <= 0:
            return CourseAdminOperationResult(
                "rejected",
                message="Select a valid prerequisite course.",
            )

        if prerequisite_course_id == course_id:
            return CourseAdminOperationResult(
                "rejected",
                message=(
                    "A course cannot be a prerequisite of itself."
                ),
            )

        repository = self.course_repository

        try:
            with repository.transaction(db):
                course = repository.get_basic_course(
                    db,
                    course_id,
                )

                prerequisite = repository.get_basic_course(
                    db,
                    prerequisite_course_id,
                )

                if course is None or prerequisite is None:
                    raise _CourseOperationRejected(
                        "not_found",
                        (
                            "The selected course or prerequisite "
                            "was not found."
                        ),
                    )

                if repository.prerequisite_exists(
                    db,
                    course_id,
                    prerequisite_course_id,
                ):
                    raise _CourseOperationRejected(
                        "duplicate",
                        (
                            "This prerequisite relationship "
                            "already exists."
                        ),
                    )

                edges = repository.list_prerequisite_edges(db)

                if self._would_create_prerequisite_cycle(
                    edges,
                    course_id,
                    prerequisite_course_id,
                ):
                    raise _CourseOperationRejected(
                        "cycle",
                        (
                            "This relationship would create a "
                            "prerequisite cycle. The relationship "
                            "was not added."
                        ),
                    )

                repository.insert_prerequisite(
                    db,
                    course_id,
                    prerequisite_course_id,
                )

        except _CourseOperationRejected as error:
            return CourseAdminOperationResult(
                error.status,
                message=error.message,
            )

        except sqlite3.IntegrityError:
            return CourseAdminOperationResult(
                "integrity_error",
                message=(
                    "The prerequisite relationship was rejected "
                    "by a database constraint."
                ),
            )

        return CourseAdminOperationResult(
            "created",
            course_code=course["course_code"],
            prerequisite_code=prerequisite["course_code"],
        )

    def remove_course_prerequisite(
        self,
        db: sqlite3.Connection,
        course_id: int,
        prerequisite_course_id: int,
    ) -> CourseAdminOperationResult:
        repository = self.course_repository

        try:
            with repository.transaction(db):
                relationship = (
                    repository.get_prerequisite_relationship(
                        db,
                        course_id,
                        prerequisite_course_id,
                    )
                )

                if relationship is None:
                    raise _CourseOperationRejected(
                        "not_found",
                        (
                            "The selected prerequisite relationship "
                            "was not found."
                        ),
                    )

                repository.delete_prerequisite(
                    db,
                    course_id,
                    prerequisite_course_id,
                )

        except _CourseOperationRejected as error:
            return CourseAdminOperationResult(
                error.status,
                message=error.message,
            )

        return CourseAdminOperationResult(
            "removed",
            course_code=relationship["course_code"],
            prerequisite_code=relationship["prerequisite_code"],
        )
