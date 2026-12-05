# UniPlan
### Smart University Planner with AI Study Lab

**Course:** CSAI 203 – Introduction to Software Engineering

**Institution:** Zewail City of Science and Technology

**Project Type:** Individual Project (TA-approved)

**Current Deliverable:** Phase 4 – Core Functionality Prototype

**Development Stack:** Python, Flask, SQLite, HTML, CSS, JavaScript, Jinja

---

## 1. Project Overview

UniPlan is a web-based academic planning and student productivity
prototype designed to help students organize academic activities,
manage personal tasks, plan course schedules, and monitor academic
performance.

The system uses simulated university data and is intended for
academic demonstration. It does not connect to live university
systems or modify official student records.

## 2. Implemented Core Functionality

The Phase 4 prototype focuses on ten functional requirements
from the original SRS baseline.

| Requirement | Functionality |
|---|---|
| FR-02 | Authentication and Role-Based Access |
| FR-04 | Mock Course Catalogue Management |
| FR-05 | Personal Course Selection |
| FR-06 | Prerequisite and Capacity Validation |
| FR-07 | Timetable Option Generation |
| FR-08 | Schedule Lab Comparison and Selection |
| FR-10 | Assignment Brief Management |
| FR-11 | Student Assignment Information |
| FR-12 | Final Assignment Submission and Receipt |
| FR-13 | Personal Academic Task Tracking |

An additional GPA Calculator capability was implemented and tested
as FR-21, based on the Phase 3 SRS Alignment Addendum.

### Additional Implemented Capability

**GPA Calculator – FR-21**

- Numeric grade entry.
- Letter grade entry.
- Grade-point conversion.
- Semester GPA calculation.
- Cumulative GPA calculation.
- GPA entry creation, update, and removal.

### Scope Limitations

The following features are not claimed as fully implemented in
the Phase 4 core prototype:

- Complete calendar and study-session integration.
- Personalized study-plan generation.
- Missed-session recovery.
- Reminder management.
- Full AI Study Lab processing and quiz generation.

These remain outside the currently demonstrated core feature set.

## 3. Main Application Modules

- **Authentication:** Shared sign-in and role-based access.
- **Academic Management:** Course catalogue, academic records,
  prerequisites, and course offerings.
- **Course Planning:** Personal course selection and timetable
  generation.
- **GPA Calculator:** Numeric and letter-grade academic calculations.
- **Assignment Management:** Staff assignment creation and student
  final-file submission.
- **Personal Tasks:** Student-owned task creation and status tracking.
- **Administration:** Mock academic data and demo-account management.

## 4. Technology Stack

| Layer | Technology |
|---|---|
| Frontend | HTML5, CSS3, JavaScript |
| Templates | Jinja |
| Backend | Python, Flask |
| Database | SQLite |
| Architecture | Modular Monolith, MVC |
| Version Control | Git and GitHub |
| Design Diagrams | diagrams.net |

## 5. Project Structure

```text
UniPlan/
│
├── app/
│   ├── blueprints/
│   ├── database/
│   ├── models/
│   ├── services/
│   ├── static/
│   ├── templates/
│   └── __init__.py
│
├── docs/
│   ├── phase-2/
│   └── phase-3/
│
├── migrations/
├── scripts/
├── tests/
├── deployment/
│
├── run.py
├── requirements.txt
├── README.md
└── .gitignore