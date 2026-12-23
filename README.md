# Student Management System

A beginner-friendly Flask and SQLite application for registering, editing, and
deleting student records. The project keeps the existing department choices
(CSE, IT, ECE, EEE, and MECH) and 10-digit phone-number format. Student listing,
search, and analytics are intentionally not included.

## Requirements

- Python 3.10 or newer
- pip

## Setup

From the project directory, create and activate a virtual environment:

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Initialize the database and start the development server:

```powershell
python -m flask --app app init-db
python -m flask --app app run
```

Open <http://127.0.0.1:5000/> to register a student. The SQLite database is
stored at `instance/students.sqlite3` and persists between runs. Running
`python app.py` also initializes the database automatically.

## Student operations

- `GET/POST /students/add` — display and submit the registration form.
- `GET /add-student` — retained URL for the existing registration form.
- `GET/POST /students/<id>/edit` — display and update one student.
- `GET /students/<id>/delete` — show a deletion confirmation.
- `POST /students/<id>/delete` — delete only after submitting the confirmation.

All four form fields are required and validated on the server. Email addresses
are unique without regard to letter case. Database constraints reinforce the
validation, and unknown student IDs return HTTP 404.

Student registration, edit, and delete submissions require a Flask-WTF CSRF
token. The legacy `/add-student` POST endpoint is protected as well. This check
is scoped to these student mutation routes and does not apply to other project
features.

## Run tests

```powershell
python -m pytest -q
```

Tests use temporary SQLite databases and do not modify the regular application
database.

For deployment, set `SECRET_KEY` to a strong private value and use a production
WSGI server rather than Flask's development server. Set `APP_ENV=production`
and configure the same `SECRET_KEY` on every worker and across restarts. The
application rejects a missing production key or one shorter than 32 bytes.
Generate a suitable value with `python -c "import secrets; print(secrets.token_hex(32))"`.
