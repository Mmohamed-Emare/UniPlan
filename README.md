# UniPlan
### Smart University Planner with AI Study Lab

**Course:** CSAI 203 – Introduction to Software Engineering
**Student :** Mohamed Khaled Mahboob Emera
**Current phase:** Phase 5 – Final Application and Deployment (in progress)
**Technology:** Python, Flask, SQLite, HTML, CSS, JavaScript (inline), Jinja

---

## 1. Project overview

UniPlan is a web application prototype for academic planning and student productivity. It supports selected course-planning workflows, timetable generation, assignment handling, personal academic tasks, and GPA calculations.

The application uses simulated university records. It does not connect to a live university student-information system or learning-management system, and it does not change official student records.

## 2. Currently Implemented Functionality

The current prototype implements the following requirements from the project SRS:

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
| FR-14 | Personalized study-plan generation with preview and acceptance |
| FR-15 | Study-session creation, management, and progress tracking |
| FR-16 | Missed-session recovery suggestions and replacement sessions |
| FR-17 | In-app notifications and reminder management (H-08 migration) |

**Additional capability:** GPA Calculator (FR-21), covering numeric and letter-grade entry, grade-point conversion, semester GPA, cumulative GPA, and GPA-entry management.

### Study Planner

The Study Planner generates study sessions from open personal tasks while considering the student's selected timetable and existing planned sessions. Students can manage sessions, track progress, and request recovery suggestions for missed sessions. Scheduling currently uses deterministic rules and general defaults; persistent personal availability preferences are not implemented.

### Notifications (FR-17)

The in-app Notification Center supports task-deadline and planned-study-session reminders, unread counts, and mark-as-read actions. Reminder processing occurs when the student opens the Notification Center. No background scheduler or email/push delivery is configured. The feature depends on the H-08 `NOTIFICATION` and `STUDENT_PREFERENCE` tables.

### H-08 schema extension

H-08 has been approved by the TA. It adds `STUDENT_PREFERENCE`, `STUDENT_AVAILABILITY`, `STUDENT_COURSE_PROFILE`, and `NOTIFICATION`. Migration 002 is applied through `migrations/apply_h08_preferences_notifications.py`. The runner creates a verified backup, applies the schema once, and validates database integrity and foreign keys. Docker applies this migration automatically before starting Gunicorn. A separate database must be migrated explicitly before it is used with H-08 features. The current Study Planner still uses deterministic scheduling defaults; persistent availability and course self-assessments are not yet integrated into its scheduling algorithm.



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
| Application server | Gunicorn |
| Containerization | Docker |
| Continuous Integration | GitHub Actions |

The Flask application package is in `app/`. HTTP routes and controllers are organized under `app/blueprints/`. Domain models are defined under `app/models/`, database access is handled by repositories under `app/repositories/`, and application workflows and business rules are handled by services under `app/services/`. Jinja views are stored under `app/templates/`, static assets are under `app/static/`, and database schema and connection management are under `app/database/`.

## 4. Repository structure

```text
UniPlan/
├── .github/
│   └── workflows/
│       └── ci.yml             # Automated tests and Docker verification
├── .dockerignore
├── .env.example
├── Dockerfile
├── docker-entrypoint.sh
├── app/                    # Flask application source package
│   ├── blueprints/         # HTTP routes and controllers
│   │   └── study_planner/  # Study Planner routes and controller
│   ├── database/           # SQLite schema and connection management
│   ├── models/             # Domain models and application data structures
│   ├── repositories/       # Database queries and persistence operations
│   │   └── study_planner_repository.py
│   ├── services/           # Business rules and application workflows
│   │   └── study_planner_service.py
│   ├── static/             # CSS and image assets
│   ├── templates/          # Jinja views
│   │   └── study_planner/  # Study Planner pages
│   ├── config.py
│   ├── extensions.py
│   └── __init__.py
├── docs/                   # SRS and design documentation
│   ├── phase-2/            # SRS baseline
│   └── phase-3/            # Design submission and supporting artifacts
├── migrations/             # Database migration scripts
├── scripts/                # Dataset, administration, and audit scripts
├── tests/                  # Automated tests, manual test plan, and CI fixtures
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
- [Manual Test Plan](tests/MANUAL_TEST_PLAN.md)

Run the automated test suite:

```bash
DATABASE_PATH="$PWD/app/database/uniplan_test.db"
SECRET_KEY=ci-test-secret python migrations/apply_h08_preferences_notifications.py --database "$DATABASE_PATH"
SECRET_KEY=ci-test-secret DATABASE_PATH="$DATABASE_PATH" python -m unittest discover -s tests -v
```

Verified local result: 490 tests passed on a migrated copy of the CI seed database (December 19, 2026).


## 6. Demonstration database

The application expects a prepared SQLite demonstration database at:

`app/database/uniplan_test.db`

For Docker deployment, the container uses `/data/uniplan.db`.
On first startup, it initializes this database from the bundled
synthetic sample database. A Docker named volume can preserve
the database across container restarts.




## 7. Limitations

- Academic records and course information are simulated.
- The application is a local demonstration prototype.
- The GPA scale is a project demonstration configuration, not an official university grading policy.
- No live SIS/LMS integration or official enrollment action is provided.
- AI Study Lab user-facing processing, grounded practice generation, and quiz workflows are not yet implemented and verified.
