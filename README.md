# UniPlan
### Smart University Planner

**Course:** CSAI 203 – Introduction to Software Engineering
**Technology:** Python, Flask, SQLite, Jinja, HTML, CSS, and JavaScript

UniPlan is a university-planning web application prototype that helps students organize courses, timetables, assignments, personal tasks, study sessions, and academic progress.

The application uses simulated academic data. It does not connect to a live university information system or modify official university records.

## 1. Features and Requirements Coverage

| Requirement | Functionality | Status |
|---|---|---|
| FR-01 | Student registration and input validation | Implemented |
| FR-02 | Authentication and role-based access | Implemented |
| FR-03 | Student profile, saved preferences, availability, and course self-assessments | Partial: saved preferences are not yet used by study-plan generation |
| FR-04 | Mock course catalogue management | Implemented |
| FR-05 | Personal course selection | Implemented |
| FR-06 | Prerequisite and capacity validation | Implemented |
| FR-07 | Timetable option generation | Implemented |
| FR-08 | Schedule Lab comparison and selection | Implemented |
| FR-09 | Academic dashboard and calendar | Partial: dashboard and weekly schedule exist; no unified calendar |
| FR-10 | Assignment brief management | Implemented |
| FR-11 | Student assignment information | Implemented |
| FR-12 | Assignment submission and receipt | Implemented |
| FR-13 | Personal academic tasks | Implemented |
| FR-14 | Study-plan generation and preview | Implemented |
| FR-15 | Study-session management and progress | Implemented |
| FR-16 | Missed-session recovery | Implemented |
| FR-17 | In-app notifications and reminders | Implemented with limitations |
| FR-18 to FR-20 | AI Study Lab bonus workflows | Not implemented |
| FR-21 | GPA Calculator extension | Additional capability |

## 2. Technology and Architecture

- **Backend:** Python and Flask
- **Frontend:** HTML, CSS, JavaScript, and Jinja
- **Database:** SQLite
- **Architecture:** Modular MVC using Flask Blueprints
- **Deployment:** Docker and Gunicorn
- **Continuous Integration:** GitHub Actions

Routes and controllers are organized in `app/blueprints/`, business logic in `app/services/`, database operations in `app/repositories/`, models in `app/models/`, and views in `app/templates/`.

## 3. Local Setup

Requirements: Python 3.12 or compatible.

Create a virtual environment and install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Prepare the demonstration database:

```bash
mkdir -p app/database
cp .env.example .env
cp tests/fixtures/uniplan_ci_seed.db app/database/uniplan_test.db
```

Edit `.env` and set a unique development `SECRET_KEY`.

Apply the H-08 migration:

```bash
python migrations/apply_h08_preferences_notifications.py --database app/database/uniplan_test.db
```

Start the application:

```bash
python run.py
```

Open `http://127.0.0.1:5000`.

## 4. Testing

Run the automated test suite using a temporary copy of the CI database:

```bash
TMP_DIR="$(mktemp -d)"
export DATABASE_PATH="$TMP_DIR/uniplan_ci.db"
export SECRET_KEY=ci-test-secret
cp tests/fixtures/uniplan_ci_seed.db "$DATABASE_PATH"
python migrations/apply_h08_preferences_notifications.py --database "$DATABASE_PATH"
python -m unittest discover -s tests -v
```

**Verified results:** 490 automated tests passed on a migrated CI seed database. GitHub Actions also passed the automated test job, Docker image build, and container HTTP smoke test.

## 5. Docker

Build the image:

```bash
docker build -t uniplan .
```

Run with persistent database storage:

```bash
docker run --rm -p 8000:8000 -e SECRET_KEY="replace-with-a-unique-secret" -v uniplan-data:/data uniplan
```

The container initializes its demonstration database when needed and applies the H-08 migration before starting Gunicorn.

## 6. Known Limitations

- University records are simulated; no live SIS or LMS integration is available.
- Saved study preferences and course self-assessments are not yet integrated into the Study Planner scheduling algorithm.
- FR-09 does not yet provide a unified calendar containing all required academic item types.
- FR-17 reminders are processed when the Notification Center is opened. No background scheduler, email, or push delivery is configured.
- AI Study Lab bonus workflows (FR-18 to FR-20), including upload processing and quiz generation, are not implemented.
- Performance, usability, and statement-coverage targets have not all been independently verified.

## 7. Project Documentation

- [Phase 2 Software Requirements Specification](docs/phase-2/baseline/UniPlan_Phase2_SRS_Technology_Aligned_v1.2.pdf)
- [Phase 3 Design Document](docs/phase-3/submission/UniPlan_Phase3_Submission/UniPlan_Phase3_Design_Document.pdf)
- [Phase 3 Documentation Overview](docs/phase-3/README.md)
- [Manual Test Plan](tests/MANUAL_TEST_PLAN.md)
