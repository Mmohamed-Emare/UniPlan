UNIPLAN – INSTALLATION AND EXECUTION GUIDE
CSAI 203 – Phase 4 Core Functionality Prototype

1. REQUIREMENTS

- Python 3.12 or compatible version.
- pip package manager.
- Git (if cloning from GitHub).
- SQLite demonstration database.

2. PROJECT SETUP

Open the UniPlan project directory in Terminal.

Create a virtual environment:

python3 -m venv .venv

Activate it:

macOS / Linux:
source .venv/bin/activate

Windows:
.venv\Scripts\activate

3. INSTALL DEPENDENCIES

Run:

python -m pip install -r requirements.txt

4. ENVIRONMENT CONFIGURATION

The application requires SECRET_KEY.

Generate a secure value:

python -c "import secrets; print(secrets.token_hex(32))"

Create a .env file in the project root:

SECRET_KEY=YOUR_GENERATED_VALUE

Do not upload .env to GitHub.

5. DATABASE CONFIGURATION

The current local database path is:

app/database/uniplan_test.db

The project uses SQLite and simulated academic data.

The local database is excluded from Git version control.
The prepared demonstration database must be included separately
in the Phase 4 submission package when required.

6. RUN THE APPLICATION

Start UniPlan:

python run.py

Default local address:

http://127.0.0.1:5000

If port 5000 is unavailable, use:

python -c "from run import app; app.run(host='127.0.0.1', port=5001, debug=True)"

Then open:

http://127.0.0.1:5001

7. IMPORTANT NOTES

- Use demonstration accounts only.
- Academic records are simulated.
- UniPlan does not connect to live university systems.
- Assignment submissions are file-based and are not graded.
- Do not expose environment secrets or local database files.

END OF GUIDE