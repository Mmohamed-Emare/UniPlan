from dataclasses import dataclass, field
from typing import Any


class TimetableTemplateModel:
    """Support attribute and dictionary-style access in Jinja templates."""

    def __getitem__(self, key: str) -> Any:
        if not hasattr(self, key):
            raise KeyError(key)

        return getattr(self, key)


@dataclass(frozen=True, slots=True)
class TimetableSemester:
    semester_id: int
    name: str


@dataclass(frozen=True, slots=True)
class TimetableMeeting(TimetableTemplateModel):
    meeting_id: int
    section_id: int
    day_of_week: str
    start_time: str
    end_time: str
    location: str | None
    course_code: str
    course_title: str
    section_code: str


@dataclass(frozen=True, slots=True)
class TimetableSection(TimetableTemplateModel):
    section_id: int
    course_id: int
    component_id: int | None
    section_code: str
    capacity: int
    enrolled_count: int
    available_seats: int

    course_code: str | None = None
    component_code: str | None = None
    component_type: str | None = None
    component_name: str | None = None

    meetings: list[TimetableMeeting] = field(default_factory=list)
    has_meetings: bool = False
    is_selectable: bool = False


@dataclass(frozen=True, slots=True)
class TimetableComponent(TimetableTemplateModel):
    component_id: int
    course_id: int
    component_code: str
    component_type: str
    component_name: str
    is_required: bool
    display_order: int

    course_code: str
    course_title: str

    sections: list[TimetableSection] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class TimetableCourse(TimetableTemplateModel):
    course_id: int
    course_code: str
    title: str
    credits: int
    current_section_id: int | None = None

    components: list[TimetableComponent] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class TimetableOption(TimetableTemplateModel):
    timetable_id: int
    name: str
    is_selected: bool
    generation_mode: str
    generated_at: str
    section_count: int


@dataclass(frozen=True, slots=True)
class TimetableSavedSection(TimetableTemplateModel):
    section_id: int
    section_code: str
    component_id: int | None
    component_type: str | None
    component_code: str | None
    course_code: str
    course_title: str


@dataclass(frozen=True, slots=True)
class TimetableScheduleMetrics:
    class_days: int
    days: list[str]
    earliest_start: str | None
    latest_end: str | None
    total_gap_minutes: int


@dataclass(frozen=True, slots=True)
class TimetableAlternativeDetails:
    sections: list[TimetableSavedSection]
    meetings: list[TimetableMeeting]
    metrics: TimetableScheduleMetrics
    component_complete: bool


@dataclass(frozen=True, slots=True)
class TimetablePageData:
    courses: list[TimetableCourse]
    alternatives: list[TimetableOption]
    alternative_details: dict[int, TimetableAlternativeDetails]
    total_required_components: int
    can_generate: bool


@dataclass(frozen=True, slots=True)
class TimetableOperationResult:
    message: str
    category: str
    status: str = "completed"
