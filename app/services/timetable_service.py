from dataclasses import replace
from datetime import datetime, timedelta, timezone
import sqlite3

from app.models.timetable import (
    TimetableAlternativeDetails,
    TimetableOperationResult,
    TimetablePageData,
    TimetableScheduleMetrics,
)
from app.repositories.timetable_repository import TimetableRepository


class _TimetableOperationError(Exception):
    """Carry an expected business-operation failure."""

    def __init__(self, message: str, category: str = "error"):
        super().__init__(message)
        self.message = message
        self.category = category


class TimetableService:
    """
    Coordinates timetable generation, validation and management.

    Business rules and scheduling algorithms belong here.
    SQL statements and persistence remain in TimetableRepository.
    """

    def __init__(
        self,
        timetable_repository: TimetableRepository,
        max_auto_options: int = 5,
        max_search_nodes: int = 200_000,
        unselected_option_ttl_hours: int = 48,
    ):
        self.timetable_repository = timetable_repository
        self.max_auto_options = max_auto_options
        self.max_search_nodes = max_search_nodes
        self.unselected_option_ttl_hours = (
            unselected_option_ttl_hours
        )

    # --------------------------------------------------------
    # Shared lookups
    # --------------------------------------------------------

    def get_current_semester(self, db):
        return self.timetable_repository.get_current_semester(db)

    def get_student_plan(
        self,
        db,
        student_id: int,
        semester_id: int,
    ) -> int | None:

        return self.timetable_repository.get_student_plan(
            db,
            student_id,
            semester_id,
        )

    # --------------------------------------------------------
    # Expiration policy
    # --------------------------------------------------------

    def _expiration_cutoff(self) -> str:
        cutoff = (
            datetime.now(timezone.utc)
            - timedelta(hours=self.unselected_option_ttl_hours)
        )

        return cutoff.isoformat(timespec="seconds")

    def is_option_expired(self, generated_at: str | None) -> bool:
        if not generated_at:
            return False

        try:
            created = datetime.fromisoformat(
                generated_at.replace("Z", "+00:00")
            )

            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)

            age = (
                datetime.now(timezone.utc)
                - created.astimezone(timezone.utc)
            )

            return age >= timedelta(
                hours=self.unselected_option_ttl_hours
            )

        except (TypeError, ValueError):
            return False

    def cleanup_expired_options(
        self,
        db,
        plan_id: int,
    ) -> int:

        with self.timetable_repository.transaction(db):
            return (
                self.timetable_repository.delete_expired_unselected_options(
                    db,
                    plan_id,
                    self._expiration_cutoff(),
                )
            )

    # --------------------------------------------------------
    # Schedule calculations
    # --------------------------------------------------------

    @staticmethod
    def has_conflict(meetings) -> bool:
        """Return True when different sections overlap on the same day."""

        for index, first in enumerate(meetings):
            for second in meetings[index + 1:]:
                same_day = (
                    str(first.day_of_week).upper()
                    == str(second.day_of_week).upper()
                )

                overlaps = (
                    first.start_time < second.end_time
                    and first.end_time > second.start_time
                )

                if (
                    same_day
                    and overlaps
                    and first.section_id != second.section_id
                ):
                    return True

        return False

    @staticmethod
    def calculate_schedule_metrics(meetings) -> TimetableScheduleMetrics:
        day_order = {
            "SUNDAY": 1,
            "MONDAY": 2,
            "TUESDAY": 3,
            "WEDNESDAY": 4,
            "THURSDAY": 5,
            "FRIDAY": 6,
            "SATURDAY": 7,
        }

        by_day = {}

        for meeting in meetings:
            day = meeting.day_of_week.upper()
            by_day.setdefault(day, []).append(meeting)

        def to_minutes(value: str) -> int:
            hours, minutes = value.split(":", 1)
            return int(hours) * 60 + int(minutes)

        earliest = None
        latest = None
        total_gaps = 0

        for day_meetings in by_day.values():
            ordered = sorted(
                day_meetings,
                key=lambda item: item.start_time,
            )

            if not ordered:
                continue

            day_start = ordered[0].start_time
            day_end = max(
                item.end_time for item in ordered
            )

            earliest = (
                day_start
                if earliest is None
                else min(earliest, day_start)
            )

            latest = (
                day_end
                if latest is None
                else max(latest, day_end)
            )

            for previous, current in zip(
                ordered,
                ordered[1:],
            ):
                gap = (
                    to_minutes(current.start_time)
                    - to_minutes(previous.end_time)
                )

                if gap > 0:
                    total_gaps += gap

        ordered_days = sorted(
            by_day,
            key=lambda day: day_order.get(day, 99),
        )

        return TimetableScheduleMetrics(
            class_days=len(ordered_days),
            days=ordered_days,
            earliest_start=earliest,
            latest_end=latest,
            total_gap_minutes=total_gaps,
        )

    # --------------------------------------------------------
    # Prerequisite validation
    # --------------------------------------------------------

    def _validate_plan_prerequisites(
        self,
        db,
        student_id: int,
        course_ids: list[int],
    ) -> str | None:

        missing = (
            self.timetable_repository.get_missing_prerequisites(
                db,
                student_id,
                course_ids,
            )
        )

        if not missing:
            return None

        descriptions = [
            (
                f"{row['course_code']} requires "
                f"{row['prerequisite_code']}"
            )
            for row in missing
        ]

        return "Unmet prerequisites: " + "; ".join(descriptions)

    # --------------------------------------------------------
    # Component section preparation
    # --------------------------------------------------------

    def _load_component_sections(
        self,
        db,
        semester_id: int,
        component_rows,
    ):

        component_ids = [
            component.component_id
            for component in component_rows
        ]

        sections_by_component = (
            self.timetable_repository.get_component_sections(
                db,
                semester_id,
                component_ids,
            )
        )

        prepared = {}

        for component_id, sections in sections_by_component.items():
            prepared[component_id] = [
                replace(
                    section,
                    has_meetings=bool(section.meetings),
                    is_selectable=(
                        section.enrolled_count < section.capacity
                        and bool(section.meetings)
                    ),
                )
                for section in sections
            ]

        return prepared

    def _build_auto_candidates(
        self,
        component_rows,
        sections_by_component,
    ):
        groups = []
        blockers = []

        for component in component_rows:
            all_sections = sections_by_component.get(
                component.component_id,
                [],
            )

            candidates = [
                section
                for section in all_sections
                if section.is_selectable
            ]

            if not candidates:
                if not all_sections:
                    reason = "no active mapped sections"

                elif not any(
                    section.enrolled_count < section.capacity
                    for section in all_sections
                ):
                    reason = "all active sections are full"

                else:
                    reason = (
                        "available section(s) have no "
                        "meeting-time records"
                    )

                blockers.append(
                    f"{component.course_code} — "
                    f"{component.component_type} "
                    f"({component.component_code}): {reason}"
                )

                continue

            groups.append({
                "component_id": component.component_id,
                "course_id": component.course_id,
                "course_code": component.course_code,
                "component_type": component.component_type,
                "component_code": component.component_code,
                "sections": candidates,
            })

        # Try the most constrained components first.
        groups.sort(
            key=lambda group: (
                len(group["sections"]),
                group["course_code"],
                group["component_type"],
            )
        )

        return groups, blockers

    # --------------------------------------------------------
    # Automatic generation algorithm
    # --------------------------------------------------------

    def _generate_combinations(self, component_groups):
        """
        Backtracking search for conflict-free component combinations.

        The search stops after the configured option or node limit.
        """

        options = []
        visited_nodes = 0
        search_limit_reached = False

        def search(index, chosen_sections, chosen_meetings):
            nonlocal visited_nodes, search_limit_reached

            if len(options) >= self.max_auto_options:
                return

            if visited_nodes >= self.max_search_nodes:
                search_limit_reached = True
                return

            if index == len(component_groups):
                options.append(list(chosen_sections))
                return

            group = component_groups[index]

            for section in group["sections"]:
                if len(options) >= self.max_auto_options:
                    return

                visited_nodes += 1

                candidate_meetings = section.meetings

                if self.has_conflict(
                    chosen_meetings + candidate_meetings
                ):
                    continue

                chosen_sections.append(section)

                search(
                    index + 1,
                    chosen_sections,
                    chosen_meetings + candidate_meetings,
                )

                chosen_sections.pop()

                if search_limit_reached:
                    return

        search(0, [], [])

        return options, search_limit_reached

    def _generate_options_for_plan(
        self,
        db,
        student_id: int,
        semester_id: int,
        plan_id: int,
    ):
        courses = (
            self.timetable_repository.get_plan_courses(
                db,
                plan_id,
            )
        )

        if not courses:
            return (
                [],
                "Your course plan is empty. Add courses before generating a timetable.",
                False,
            )

        course_ids = [
            course.course_id for course in courses
        ]

        prerequisite_error = (
            self._validate_plan_prerequisites(
                db,
                student_id,
                course_ids,
            )
        )

        if prerequisite_error:
            return [], prerequisite_error, False

        component_rows = (
            self.timetable_repository.get_required_components(
                db,
                course_ids,
            )
        )

        components_by_course = {
            course_id: 0 for course_id in course_ids
        }

        for component in component_rows:
            components_by_course[component.course_id] += 1

        courses_without_components = [
            course.course_code
            for course in courses
            if components_by_course[course.course_id] == 0
        ]

        if courses_without_components:
            return (
                [],
                "Required component definitions are missing for: "
                + ", ".join(courses_without_components),
                False,
            )

        sections_by_component = (
            self._load_component_sections(
                db,
                semester_id,
                component_rows,
            )
        )

        groups, blockers = self._build_auto_candidates(
            component_rows,
            sections_by_component,
        )

        if blockers:
            return (
                [],
                "Timetable generation was blocked: "
                + " | ".join(blockers),
                False,
            )

        options, search_limit_reached = (
            self._generate_combinations(groups)
        )

        if not options:
            if search_limit_reached:
                return (
                    [],
                    "The timetable search limit was reached before a valid option was found.",
                    True,
                )

            return (
                [],
                (
                    "No conflict-free timetable can be generated from "
                    "the currently available sections. Try changing "
                    "your selected courses."
                ),
                False,
            )

        return options, None, search_limit_reached

    # --------------------------------------------------------
    # Saved timetable validation
    # --------------------------------------------------------

    def _validate_saved_section_rows(
        self,
        selected_rows,
        course_ids,
        semester_id,
        expected_component_ids,
    ):
        if not selected_rows:
            return (
                "This timetable contains no sections.",
                [],
            )

        actual_component_ids = []
        selected_section_ids = []

        for row in selected_rows:
            if row["course_id"] not in course_ids:
                return (
                    "This timetable contains a section outside "
                    "your current course plan.",
                    [],
                )

            if (
                row["semester_id"] != semester_id
                or not row["is_active"]
            ):
                return (
                    "A section in this timetable is no longer "
                    "active for the current semester.",
                    [],
                )

            if row["enrolled_count"] >= row["capacity"]:
                return (
                    "A section in this timetable is now full. "
                    "Generate or select another option.",
                    [],
                )

            if row["component_id"] is None:
                return (
                    "This is an older timetable with unmapped sections. "
                    "Generate a new component-complete timetable.",
                    [],
                )

            actual_component_ids.append(row["component_id"])
            selected_section_ids.append(row["section_id"])

        if len(actual_component_ids) != len(set(actual_component_ids)):
            return (
                "This timetable selects more than one section "
                "for a required component.",
                [],
            )

        if set(actual_component_ids) != expected_component_ids:
            return (
                "This timetable does not contain every required "
                "course component. Generate a complete alternative.",
                [],
            )

        return None, selected_section_ids

    def _validate_saved_timetable_meetings(
        self,
        db,
        selected_section_ids,
    ):
        meetings = self.timetable_repository.get_meetings(
            db,
            selected_section_ids,
        )

        if not meetings:
            return (
                "This timetable has no meeting-time information "
                "and cannot be activated."
            )

        sections_with_meetings = {
            meeting.section_id for meeting in meetings
        }

        if sections_with_meetings != set(selected_section_ids):
            return (
                "At least one selected section is missing "
                "meeting-time information."
            )

        if self.has_conflict(meetings):
            return (
                "This timetable now contains overlapping class meetings."
            )

        return None

    def _validate_saved_timetable(
        self,
        db,
        student_id: int,
        semester_id: int,
        plan_id: int,
        timetable_id: int,
    ) -> str | None:

        courses = self.timetable_repository.get_plan_courses(
            db,
            plan_id,
        )

        if not courses:
            return "Your course plan is empty."

        course_ids = [
            course.course_id for course in courses
        ]

        prerequisite_error = self._validate_plan_prerequisites(
            db,
            student_id,
            course_ids,
        )

        if prerequisite_error:
            return prerequisite_error

        required_components = (
            self.timetable_repository.get_required_components(
                db,
                course_ids,
            )
        )

        expected_component_ids = {
            component.component_id
            for component in required_components
        }

        if len(expected_component_ids) != len(required_components):
            return (
                "The course plan contains invalid component definitions."
            )

        selected_rows = (
            self.timetable_repository.get_saved_timetable_sections(
                db,
                timetable_id,
            )
        )

        error, selected_section_ids = (
            self._validate_saved_section_rows(
                selected_rows,
                course_ids,
                semester_id,
                expected_component_ids,
            )
        )

        if error:
            return error

        return self._validate_saved_timetable_meetings(
            db,
            selected_section_ids,
        )

    # --------------------------------------------------------
    # Schedule Lab page data
    # --------------------------------------------------------

    def _assemble_page_courses(
        self,
        courses,
        component_rows,
        sections_by_component,
    ):
        components_by_course = {
            course.course_id: []
            for course in courses
        }

        for component in component_rows:
            component_data = replace(
                component,
                sections=sections_by_component.get(
                    component.component_id,
                    [],
                ),
            )

            components_by_course.setdefault(
                component.course_id,
                [],
            ).append(component_data)

        return [
            replace(
                course,
                components=components_by_course.get(
                    course.course_id,
                    [],
                ),
            )
            for course in courses
        ]

    def _build_alternative_details(
        self,
        db,
        alternatives,
        component_rows,
    ):
        alternative_details = {}

        expected_component_ids = {
            component.component_id
            for component in component_rows
        }

        for alternative in alternatives:
            selected_sections = (
                self.timetable_repository.get_saved_timetable_details(
                    db,
                    alternative.timetable_id,
                )
            )

            section_ids = [
                section.section_id
                for section in selected_sections
            ]

            meetings = self.timetable_repository.get_meetings(
                db,
                section_ids,
            )

            selected_component_ids = [
                section.component_id
                for section in selected_sections
                if section.component_id is not None
            ]

            component_complete = (
                len(selected_component_ids) == len(component_rows)
                and len(selected_component_ids)
                == len(set(selected_component_ids))
                and set(selected_component_ids)
                == expected_component_ids
            )

            alternative_details[alternative.timetable_id] = (
                TimetableAlternativeDetails(
                    sections=selected_sections,
                    meetings=meetings,
                    metrics=self.calculate_schedule_metrics(
                        meetings
                    ),
                    component_complete=component_complete,
                )
            )

        return alternative_details

    def get_page_data(
        self,
        db,
        student_id: int,
        semester_id: int,
        plan_id: int,
    ) -> TimetablePageData:

        courses = self.timetable_repository.get_plan_courses(
            db,
            plan_id,
        )

        course_ids = [
            course.course_id for course in courses
        ]

        component_rows = (
            self.timetable_repository.get_required_components(
                db,
                course_ids,
            )
        )

        sections_by_component = self._load_component_sections(
            db,
            semester_id,
            component_rows,
        )

        courses = self._assemble_page_courses(
            courses,
            component_rows,
            sections_by_component,
        )

        alternatives = (
            self.timetable_repository.list_timetable_options(
                db,
                plan_id,
            )
        )

        alternative_details = self._build_alternative_details(
            db,
            alternatives,
            component_rows,
        )

        can_generate = (
            bool(courses)
            and len(component_rows) > 0
            and all(course.components for course in courses)
        )

        return TimetablePageData(
            courses=courses,
            alternatives=alternatives,
            alternative_details=alternative_details,
            total_required_components=len(component_rows),
            can_generate=can_generate,
        )

    # --------------------------------------------------------
    # Automatic timetable generation and persistence
    # --------------------------------------------------------

    def _save_generated_options(
        self,
        db,
        plan_id: int,
        options,
    ) -> None:

        generated_at = (
            datetime.now(timezone.utc).isoformat(
                timespec="seconds"
            )
        )

        name_timestamp = (
            datetime.now(timezone.utc).strftime(
                "%Y%m%d-%H%M%S"
            )
        )

        for index, option_sections in enumerate(
            options,
            start=1,
        ):
            timetable_id = (
                self.timetable_repository.create_timetable(
                    db,
                    plan_id=plan_id,
                    name=(
                        f"Auto Option {index} - "
                        f"{name_timestamp}"
                    ),
                    generation_mode="AUTO",
                    generated_at=generated_at,
                    is_selected=False,
                )
            )

            self.timetable_repository.add_timetable_sections(
                db,
                timetable_id,
                [
                    section.section_id
                    for section in option_sections
                ],
            )

    @staticmethod
    def _automatic_generation_result(
        options,
        search_limit_reached,
    ) -> TimetableOperationResult:

        count = len(options)

        if count < 3 and search_limit_reached:
            return TimetableOperationResult(
                message=(
                    f"Generated and saved {count} valid "
                    "timetable option(s). The search limit was "
                    "reached, so additional possible combinations "
                    "could not be confirmed."
                ),
                category="warning",
            )

        if count < 3:
            return TimetableOperationResult(
                message=(
                    f"Generated and saved {count} valid "
                    "timetable option(s). Fewer than three were "
                    "possible with the current section availability "
                    "and conflict constraints."
                ),
                category="success",
            )

        return TimetableOperationResult(
            message=(
                f"Successfully generated and saved "
                f"{count} timetable alternatives."
            ),
            category="success",
        )

    def generate_auto_options(
        self,
        db,
        student_id: int,
        semester_id: int,
        plan_id: int,
    ) -> TimetableOperationResult:

        try:
            with self.timetable_repository.transaction(db):
                self.timetable_repository.delete_expired_unselected_options(
                    db,
                    plan_id,
                    self._expiration_cutoff(),
                )

                options, error, search_limit_reached = (
                    self._generate_options_for_plan(
                        db,
                        student_id,
                        semester_id,
                        plan_id,
                    )
                )

                if error:
                    raise _TimetableOperationError(error)

                self._save_generated_options(
                    db,
                    plan_id,
                    options,
                )

            return self._automatic_generation_result(
                options,
                search_limit_reached,
            )

        except _TimetableOperationError as error:
            return TimetableOperationResult(
                message=error.message,
                category=error.category,
                status="rejected",
            )

        except sqlite3.IntegrityError:
            return TimetableOperationResult(
                message=(
                    "The generated alternatives could not be saved "
                    "because a database constraint was not satisfied."
                ),
                category="error",
                status="failed",
            )

    # --------------------------------------------------------
    # Manual timetable creation
    # --------------------------------------------------------

    def _validate_manual_selections(
        self,
        db,
        components,
        semester_id: int,
        component_selections,
    ) -> list[int]:

        selected_section_ids = []

        for component in components:
            field_name = f"component_{component.component_id}"

            raw_section_id = str(
                component_selections.get(field_name, "") or ""
            ).strip()

            try:
                section_id = int(raw_section_id)
            except (TypeError, ValueError):
                raise _TimetableOperationError(
                    f"Choose a section for "
                    f"{component.course_code} — "
                    f"{component.component_type}."
                )

            section = (
                self.timetable_repository.get_section_for_component(
                    db,
                    section_id,
                    component.course_id,
                    component.component_id,
                    semester_id,
                )
            )

            if section is None or not section["is_active"]:
                raise _TimetableOperationError(
                    "One of the selected sections is invalid or inactive."
                )

            if section["enrolled_count"] >= section["capacity"]:
                raise _TimetableOperationError(
                    f"The selected section for "
                    f"{component.course_code} — "
                    f"{component.component_type} is full."
                )

            selected_section_ids.append(section_id)

        if len(selected_section_ids) != len(set(selected_section_ids)):
            raise _TimetableOperationError(
                "A section cannot be selected more than once."
            )

        meetings = self.timetable_repository.get_meetings(
            db,
            selected_section_ids,
        )

        sections_with_meetings = {
            meeting.section_id for meeting in meetings
        }

        if sections_with_meetings != set(selected_section_ids):
            raise _TimetableOperationError(
                "Every selected component section must have "
                "meeting-time information."
            )

        if self.has_conflict(meetings):
            raise _TimetableOperationError(
                "This timetable contains overlapping meetings. "
                "Choose different sections."
            )

        return selected_section_ids

    def _persist_manual_option(
        self,
        db,
        plan_id: int,
        name: str,
        selected_section_ids: list[int],
    ) -> None:

        has_selected = (
            self.timetable_repository.has_selected_timetable(
                db,
                plan_id,
            )
        )

        timetable_id = (
            self.timetable_repository.create_timetable(
                db,
                plan_id=plan_id,
                name=name,
                generation_mode="MANUAL",
                generated_at=datetime.now(timezone.utc).isoformat(),
                is_selected=not has_selected,
            )
        )

        self.timetable_repository.add_timetable_sections(
            db,
            timetable_id,
            selected_section_ids,
        )

    def create_manual_option(
        self,
        db,
        student_id: int,
        semester_id: int,
        plan_id: int,
        name: str,
        component_selections: dict,
    ) -> TimetableOperationResult:

        name = (name or "").strip()

        if not name:
            return TimetableOperationResult(
                "Enter a name for your timetable.",
                "error",
                "rejected",
            )

        if len(name) > 80:
            return TimetableOperationResult(
                "Timetable name must be 80 characters or fewer.",
                "error",
                "rejected",
            )

        try:
            with self.timetable_repository.transaction(db):
                self.timetable_repository.delete_expired_unselected_options(
                    db,
                    plan_id,
                    self._expiration_cutoff(),
                )

                courses = self.timetable_repository.get_plan_courses(
                    db,
                    plan_id,
                )

                if not courses:
                    raise _TimetableOperationError(
                        "Your course plan is empty."
                    )

                course_ids = [
                    course.course_id for course in courses
                ]

                prerequisite_error = (
                    self._validate_plan_prerequisites(
                        db,
                        student_id,
                        course_ids,
                    )
                )

                if prerequisite_error:
                    raise _TimetableOperationError(
                        prerequisite_error
                    )

                components = (
                    self.timetable_repository.get_required_components(
                        db,
                        course_ids,
                    )
                )

                if not components:
                    raise _TimetableOperationError(
                        "No required course components are configured for this plan."
                    )

                selected_section_ids = (
                    self._validate_manual_selections(
                        db,
                        components,
                        semester_id,
                        component_selections,
                    )
                )

                self._persist_manual_option(
                    db,
                    plan_id,
                    name,
                    selected_section_ids,
                )

            return TimetableOperationResult(
                message=(
                    "Your manual timetable alternative has been saved."
                ),
                category="success",
            )

        except _TimetableOperationError as error:
            return TimetableOperationResult(
                message=error.message,
                category=error.category,
                status="rejected",
            )

        except sqlite3.IntegrityError:
            return TimetableOperationResult(
                message=(
                    "Could not save this timetable. "
                    "Please review your selections."
                ),
                category="error",
                status="failed",
            )

    # --------------------------------------------------------
    # Activate a saved timetable
    # --------------------------------------------------------

    def select_timetable(
        self,
        db,
        student_id: int,
        semester_id: int,
        plan_id: int,
        raw_timetable_id,
    ) -> TimetableOperationResult:

        try:
            timetable_id = int(raw_timetable_id)
        except (TypeError, ValueError):
            return TimetableOperationResult(
                "Invalid timetable selection.",
                "error",
                "rejected",
            )

        try:
            with self.timetable_repository.transaction(db):
                owned_timetable = (
                    self.timetable_repository.get_owned_timetable(
                        db,
                        timetable_id,
                        plan_id,
                    )
                )

                if owned_timetable is None:
                    raise _TimetableOperationError(
                        "This timetable does not belong to your course plan or has expired."
                    )

                if (
                    not owned_timetable["is_selected"]
                    and self.is_option_expired(
                        owned_timetable["generated_at"]
                    )
                ):
                    self.timetable_repository.delete_timetable(
                        db,
                        timetable_id,
                        plan_id,
                    )

                    return TimetableOperationResult(
                        message=(
                            "This timetable option expired after "
                            f"{self.unselected_option_ttl_hours} hours. "
                            "Generate new options to continue."
                        ),
                        category="warning",
                        status="expired",
                    )

                validation_error = (
                    self._validate_saved_timetable(
                        db,
                        student_id,
                        semester_id,
                        plan_id,
                        timetable_id,
                    )
                )

                if validation_error:
                    raise _TimetableOperationError(
                        validation_error
                    )

                self.timetable_repository.clear_selected_timetables(
                    db,
                    plan_id,
                )

                self.timetable_repository.select_timetable(
                    db,
                    timetable_id,
                    plan_id,
                )

                self.timetable_repository.delete_other_timetables(
                    db,
                    plan_id,
                    timetable_id,
                )

            return TimetableOperationResult(
                message=(
                    "Your active timetable has been saved. "
                    "Other alternatives were removed."
                ),
                category="success",
            )

        except _TimetableOperationError as error:
            return TimetableOperationResult(
                message=error.message,
                category=error.category,
                status="rejected",
            )

        except sqlite3.IntegrityError:
            return TimetableOperationResult(
                message=(
                    "Could not select this timetable. Please try again."
                ),
                category="error",
                status="failed",
            )
