# UniPlan – Deployment and Setup Guide

**Course:** CSAI 203 – Introduction to Software Engineering

**Project:** UniPlan

**Phase:** 4 – Core Functionality Prototype

## 1. Deployment Overview

UniPlan is a local web application built using Python, Flask, SQLite, HTML, CSS, JavaScript, and Jinja templates.

This guide describes how to prepare and run the application in a local demonstration environment.

## 2. System Requirements

- Python 3.12 or compatible version.
- pip package manager.
- SQLite support.
- A prepared UniPlan demonstration database.
- A supported operating system (Windows, macOS, or Linux).

## 3. Environment Preparation

Create a virtual environment:

```bash
python3 -m venv .venv
```

Activate it on macOS/Linux:

```bash
source .venv/bin/activate
```

Activate it on Windows:

```bash
.venv\Scripts\activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

## 4. Environment Variables

The application requires a SECRET_KEY.

Generate a secure value:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Create a `.env` file in the project root:

```text
SECRET_KEY=YOUR_GENERATED_VALUE
```

The `.env` file must remain local and must not be committed to GitHub.

## 5. Database Configuration

The application uses SQLite.

Configured database location:

`app/database/uniplan_test.db`

A prepared demonstration database must be available at this location before running the application.

Database files and local backups are excluded from normal Git version control.

## 6. Application Startup

Run the application:

```bash
python run.py
```

Default local address:

`http://127.0.0.1:5000`

If port 5000 is unavailable, use:

```bash
python -c "from run import app; app.run(host='127.0.0.1', port=5001, debug=True)"
```

Then open:

`http://127.0.0.1:5001`

## 7. Application Access

Sign in using the prepared demonstration accounts.

Available application roles:

- Student
- Teaching Assistant
- Instructor
- Administrator

Access to application features is controlled through role-based authorization.

## 8. Deployment Limitations

- This setup describes a local demonstration environment.
- Academic information is simulated.
- The application does not connect to live university systems.
- Production hosting and HTTPS deployment are outside this local setup guide.
- The GPA scale is a project demonstration configuration, not an official university grading policy.

---

**UniPlan – CSAI 203 Software Engineering Project**