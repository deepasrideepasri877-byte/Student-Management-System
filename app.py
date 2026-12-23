import os
import re
import secrets
import sqlite3
from pathlib import Path

from flask import (
    Flask,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_wtf.csrf import generate_csrf, validate_csrf
from wtforms.validators import ValidationError


DEPARTMENTS = {
    "CSE": "Computer Science",
    "IT": "Information Technology",
    "ECE": "Electronics and Communication",
    "EEE": "Electrical and Electronics",
    "MECH": "Mechanical",
}
FIELDS = ("name", "email", "phone", "department")
EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL CHECK (length(name) BETWEEN 3 AND 100),
    email TEXT NOT NULL COLLATE NOCASE UNIQUE
        CHECK (length(email) BETWEEN 1 AND 254),
    phone TEXT NOT NULL CHECK (length(phone) = 10),
    department TEXT NOT NULL
        CHECK (department IN ('CSE', 'IT', 'ECE', 'EEE', 'MECH'))
);
"""


def create_app(test_config=None):
    test_config = test_config or {}
    app_environment = test_config.get(
        "APP_ENV", os.environ.get("APP_ENV", "development")
    ).lower()
    secret_key = test_config.get("SECRET_KEY") or os.environ.get("SECRET_KEY")

    if app_environment == "production":
        if not secret_key:
            raise RuntimeError(
                "SECRET_KEY must be configured when APP_ENV is production."
            )
        if len(secret_key.encode("utf-8")) < 32:
            raise RuntimeError(
                "SECRET_KEY must contain at least 32 bytes in production."
            )

    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        APP_ENV=app_environment,
        SECRET_KEY=secret_key or secrets.token_hex(32),
        DATABASE=str(Path(app.instance_path) / "students.sqlite3"),
    )
    app.config.update(test_config)
    Path(app.instance_path).mkdir(parents=True, exist_ok=True)

    @app.context_processor
    def provide_csrf_token():
        return {"csrf_token": generate_csrf}

    @app.teardown_appcontext
    def close_db(_error=None):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.cli.command("init-db")
    def init_db_command():
        init_db()
        print("Initialized the student database.")

    @app.get("/")
    def home():
        return redirect(url_for("add_student"))

    @app.route(
        "/add-student", methods=("GET", "POST"), endpoint="legacy_add_student"
    )
    @app.route("/students/add", methods=("GET", "POST"))
    def add_student():
        values = {field: "" for field in FIELDS}
        errors = {}
        if request.method == "POST":
            require_student_csrf_token()
            values = student_form_values(request.form)
            errors = validate_student(values)
            if not errors and email_exists(values["email"]):
                errors["email"] = "A student with this email already exists."

            if not errors:
                try:
                    db = get_db()
                    cursor = db.execute(
                        "INSERT INTO students (name, email, phone, department) "
                        "VALUES (?, ?, ?, ?)",
                        tuple(values[field] for field in FIELDS),
                    )
                    db.commit()
                except sqlite3.IntegrityError:
                    db.rollback()
                    if email_exists(values["email"]):
                        errors["email"] = (
                            "A student with this email already exists."
                        )
                    else:
                        current_app.logger.exception(
                            "Student insert failed due to a database constraint"
                        )
                        errors["_form"] = (
                            "The student could not be saved because a database "
                            "constraint was not satisfied."
                        )
                else:
                    flash("Student added successfully.", "success")
                    return redirect(
                        url_for("edit_student", student_id=cursor.lastrowid)
                    )

        return (
            render_template(
                "add_student.html",
                values=values,
                errors=errors,
                departments=DEPARTMENTS,
            ),
            400 if errors else 200,
        )

    @app.route("/students/<int:student_id>/edit", methods=("GET", "POST"))
    def edit_student(student_id):
        student = get_student(student_id)
        values = {field: student[field] for field in FIELDS}
        errors = {}
        if request.method == "POST":
            require_student_csrf_token()
            values = student_form_values(request.form)
            errors = validate_student(values)
            if not errors and email_exists(values["email"], exclude_id=student_id):
                errors["email"] = "A student with this email already exists."

            if not errors:
                try:
                    db = get_db()
                    db.execute(
                        "UPDATE students SET name = ?, email = ?, phone = ?, "
                        "department = ? WHERE id = ?",
                        tuple(values[field] for field in FIELDS) + (student_id,),
                    )
                    db.commit()
                except sqlite3.IntegrityError:
                    db.rollback()
                    if email_exists(values["email"], exclude_id=student_id):
                        errors["email"] = (
                            "A student with this email already exists."
                        )
                    else:
                        current_app.logger.exception(
                            "Student update failed due to a database constraint"
                        )
                        errors["_form"] = (
                            "The student could not be saved because a database "
                            "constraint was not satisfied."
                        )
                else:
                    flash("Student updated successfully.", "success")
                    return redirect(
                        url_for("edit_student", student_id=student_id)
                    )

        return (
            render_template(
                "edit_student.html",
                student=student,
                values=values,
                errors=errors,
                departments=DEPARTMENTS,
            ),
            400 if errors else 200,
        )

    @app.route("/students/<int:student_id>/delete", methods=("GET", "POST"))
    def delete_student(student_id):
        student = get_student(student_id)
        if request.method == "POST":
            require_student_csrf_token()
            db = get_db()
            db.execute("DELETE FROM students WHERE id = ?", (student_id,))
            db.commit()
            flash("Student deleted successfully.", "success")
            return redirect(url_for("add_student"))
        return render_template("delete_student.html", student=student)

    return app


def require_student_csrf_token():
    try:
        validate_csrf(request.form.get("csrf_token"))
    except ValidationError as error:
        abort(400, description=str(error))


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"], timeout=5)
        g.db.row_factory = sqlite3.Row
    return g.db


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    db.commit()


def get_student(student_id):
    student = get_db().execute(
        "SELECT id, name, email, phone, department FROM students WHERE id = ?",
        (student_id,),
    ).fetchone()
    if student is None:
        abort(404)
    return student


def student_form_values(form):
    values = {field: form.get(field, "").strip() for field in FIELDS}
    values["email"] = values["email"].lower()
    return values


def validate_student(values):
    errors = {}

    name = values["name"]
    if not name:
        errors["name"] = "Name is required."
    elif (
        len(name) < 3
        or len(name) > 100
        or any(ord(char) < 32 for char in name)
    ):
        errors["name"] = "Name must be 3 to 100 characters."

    email = values["email"]
    if not email:
        errors["email"] = "Email is required."
    elif len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        errors["email"] = "Enter a valid email address (maximum 254 characters)."

    phone = values["phone"]
    if not phone:
        errors["phone"] = "Phone number is required."
    elif not re.fullmatch(r"[0-9]{10}", phone):
        errors["phone"] = "Phone number must contain exactly 10 digits."

    department = values["department"]
    if not department:
        errors["department"] = "Department is required."
    elif department not in DEPARTMENTS:
        errors["department"] = "Select a valid department."

    return errors


def email_exists(email, exclude_id=None):
    query = "SELECT 1 FROM students WHERE email = ? COLLATE NOCASE"
    parameters = [email]
    if exclude_id is not None:
        query += " AND id != ?"
        parameters.append(exclude_id)
    return get_db().execute(query, parameters).fetchone() is not None


app = create_app()


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(debug=True)
