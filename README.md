# UniPlan
### Smart University Planner with AI Study Lab

**Course:** CSAI 203 – Introduction to Software Engineering
**Student :** Mohamed Khaled Mahboob Emera
**Current phase:** Phase 4 – Core Functionality Prototype
**Technology:** Python, Flask, SQLite, HTML, CSS, JavaScript (inline), Jinja

---

## 1. Project overview

UniPlan is a web application prototype for academic planning and student productivity. It supports selected course-planning workflows, timetable generation, assignment handling, personal academic tasks, and GPA calculations.

The application uses simulated university records. It does not connect to a live university student-information system or learning-management system, and it does not change official student records.

## 2. Phase 4 implemented scope

The current prototype implements the following ten core requirements from the project SRS:

| Requirement | Implemented functionality |
|---|---|
| FR-02 | Authentication and role-based access |
| FR-04 | Mock course catalogue management |
| FR-05 | Personal course selection |
| FR-06 | Prerequisite and section-capacity validation |
| FR-07 | Timetable option generation |
| FR-08 | Schedule Lab comparison and selection |
| FR-10 | Assignment brief management |
| FR-11 | Student assignment information |
| FR-12 | Final assignment submission and receipt |
| FR-13 | Personal academic task tracking |

**Additional capability:** GPA Calculator (FR-21), covering numeric and letter-grade entry, grade-point conversion, semester GPA, cumulative GPA, and GPA-entry management.


## 3. Technology and architecture

| Area | Technology / approach |
|---|---|
| Backend | Python and Flask |
| Frontend | HTML, CSS, inline JavaScript |
| Templates | Jinja |
| Database | SQLite |
| Application organization | Flask Blueprints / modular monolith |
| Design pattern | Model–View–Controller (MVC) |
| Version control | Git and GitHub |

The Flask application package is in `app/`. HTTP routes and controllers are organized under `app/blueprints/`. Domain models are defined under `app/models/`, database access is handled by repositories under `app/repositories/`, and application workflows and business rules are handled by services under `app/services/`. Jinja views are stored under `app/templates/`, static assets are under `app/static/`, and database schema and connection management are under `app/database/`.

## 4. Repository structure

```text
UniPlan/
├── app/                    # Flask application source package
│   ├── blueprints/         # HTTP routes and controllers
│   ├── database/           # SQLite schema and connection management
│   ├── models/             # Domain models and application data structures
│   ├── repositories/       # Database queries and persistence operations
│   ├── services/           # Business rules and application workflows
│   ├── static/             # CSS and image assets
│   ├── templates/          # Jinja views
│   ├── config.py
│   ├── extensions.py
│   └── __init__.py
├── docs/                   # SRS and design documentation
│   ├── phase-2/            # SRS baseline
│   └── phase-3/            # Design submission and supporting artifacts
├── migrations/             # Database migration scripts
├── scripts/                # Dataset, administration, and audit scripts
├── tests/                  # Manual test plan
├── run.py                  # Application entry point
├── requirements.txt
└── README.md
```

## 5. Project documents and test instructions

- [Phase 2 SRS – PDF](docs/phase-2/baseline/UniPlan_Phase2_SRS_Technology_Aligned_v1.2.pdf)
- [Phase 2 SRS – editable DOCX](docs/phase-2/baseline/UniPlan_Phase2_SRS_Technology_Aligned_v1.2.docx)
- [Phase 3 Design Document – PDF](docs/phase-3/submission/UniPlan_Phase3_Submission/UniPlan_Phase3_Design_Document.pdf)
- [Phase 3 Design Document – editable DOCX](docs/phase-3/submission/UniPlan_Phase3_Submission/UniPlan_Phase3_Design_Document.docx)
- [Phase 3 deliverables overview](docs/phase-3/README.md)
- [Phase 4 manual test plan](tests/MANUAL_TEST_PLAN.md)


## 6. Demonstration database

The application expects a prepared SQLite demonstration database at:

`app/database/uniplan_test.db`



## 7. Limitations

- Academic records and course information are simulated.
- The application is a local demonstration prototype.
- The GPA scale is a project demonstration configuration, not an official university grading policy.
- No live SIS/LMS integration or official enrollment action is provided.
- AI Study Lab processing is not part of the demonstrated Phase 4 core scope.
