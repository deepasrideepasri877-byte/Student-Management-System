import sqlite3
from html.parser import HTMLParser
from pathlib import Path

import pytest

from app import create_app, init_db


class FormAttributeParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.forms = []
        self.csrf_tokens = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "form":
            self.forms.append(attributes)
        elif tag == "input" and attributes.get("name") == "csrf_token":
            self.csrf_tokens.append(attributes.get("value"))


@pytest.fixture
def app(tmp_path):
    test_app = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-key",
            "DATABASE": str(tmp_path / "students.sqlite3"),
        }
    )
    with test_app.app_context():
        init_db()
    yield test_app


@pytest.mark.parametrize("secret_key", [None, "too-short"])
def test_production_requires_a_strong_secret_key(monkeypatch, secret_key):
    monkeypatch.setenv("APP_ENV", "production")
    if secret_key is None:
        monkeypatch.delenv("SECRET_KEY", raising=False)
    else:
        monkeypatch.setenv("SECRET_KEY", secret_key)

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app()


def test_production_uses_a_configured_secret_key(monkeypatch, tmp_path):
    secret_key = "s" * 64
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", secret_key)

    configured_app = create_app(
        {"DATABASE": str(tmp_path / "production-test.sqlite3")}
    )

    assert configured_app.config["SECRET_KEY"] == secret_key
    assert configured_app.config["APP_ENV"] == "production"


@pytest.fixture
def client(app):
    return app.test_client()


def student_form(**overrides):
    values = {
        "name": "Alex Morgan",
        "email": "alex@example.com",
        "phone": "1234567890",
        "department": "CSE",
    }
    values.update(overrides)
    return values


def get_csrf_token(client, path):
    response = client.get(path)
    assert response.status_code == 200

    parser = FormAttributeParser()
    parser.feed(response.get_data(as_text=True))
    assert len(parser.csrf_tokens) == 1
    return parser.csrf_tokens[0]


def post_form(client, path, data=None):
    form_data = dict(data or {})
    form_data["csrf_token"] = get_csrf_token(client, path)
    return client.post(path, data=form_data)


def get_students(app):
    db = sqlite3.connect(app.config["DATABASE"])
    try:
        return db.execute(
            "SELECT id, name, email, phone, department FROM students"
        ).fetchall()
    finally:
        db.close()


def add_rejection_trigger(app, sql):
    db = sqlite3.connect(app.config["DATABASE"])
    try:
        db.executescript(sql)
        db.commit()
    finally:
        db.close()


def test_client_validation_is_scoped_to_student_forms(client):
    registration = client.get("/students/add")
    post_form(client, "/students/add", student_form())
    edit = client.get("/students/1/edit")
    delete = client.get("/students/1/delete")

    registration_forms = FormAttributeParser()
    registration_forms.feed(registration.get_data(as_text=True))
    edit_forms = FormAttributeParser()
    edit_forms.feed(edit.get_data(as_text=True))
    delete_forms = FormAttributeParser()
    delete_forms.feed(delete.get_data(as_text=True))

    assert len(registration_forms.forms) == 1
    assert "data-student-validation" in registration_forms.forms[0]
    assert len(edit_forms.forms) == 1
    assert "data-student-validation" in edit_forms.forms[0]
    assert len(delete_forms.forms) == 1
    assert "data-student-validation" not in delete_forms.forms[0]

    script_path = Path(__file__).resolve().parents[1] / "static" / "js" / "script.js"
    script = script_path.read_text(encoding="utf-8")
    assert 'querySelectorAll("form[data-student-validation]")' in script
    assert "form.querySelector('[name=\"name\"]')" in script


@pytest.mark.parametrize(
    "path",
    [
        "/students/add",
        "/add-student",
        "/students/1/edit",
        "/students/1/delete",
    ],
)
@pytest.mark.parametrize("token", [None, "invalid-token"], ids=["missing", "invalid"])
def test_student_mutation_routes_reject_missing_or_invalid_csrf_tokens(
    client, app, path, token
):
    if path.endswith(("/edit", "/delete")):
        post_form(client, "/students/add", student_form())

    students_before = get_students(app)
    data = student_form()
    if token is not None:
        data["csrf_token"] = token

    response = client.post(path, data=data)

    assert response.status_code == 400
    assert get_students(app) == students_before


def test_legacy_add_route_accepts_a_valid_csrf_token(client, app):
    response = post_form(client, "/add-student", student_form())

    assert response.status_code == 302
    assert len(get_students(app)) == 1


def test_add_student_persists_record_and_shows_success(client, app):
    response = post_form(client, "/students/add", student_form())

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/students/1/edit")
    assert get_students(app) == [
        (1, "Alex Morgan", "alex@example.com", "1234567890", "CSE")
    ]
    assert b"Student added successfully." in client.get(response.headers["Location"]).data


def test_existing_add_student_url_still_displays_registration_form(client):
    response = client.get("/add-student")

    assert response.status_code == 200
    assert b"Student Registration" in response.data


def test_add_student_rejects_duplicate_email_case_insensitively(client, app):
    post_form(client, "/students/add", student_form())

    response = post_form(
        client,
        "/students/add",
        student_form(name="Taylor", email="ALEX@example.com"),
    )

    assert response.status_code == 400
    assert b"already exists" in response.data
    assert len(get_students(app)) == 1


def test_add_student_rejects_invalid_form_without_saving(client, app):
    response = post_form(
        client, "/students/add", student_form(phone="123")
    )

    assert response.status_code == 400
    assert b"exactly 10 digits" in response.data
    assert get_students(app) == []


def test_add_reports_non_email_database_constraint_failure(client, app):
    add_rejection_trigger(
        app,
        """
        CREATE TRIGGER reject_insert_name
        BEFORE INSERT ON students
        WHEN NEW.name = 'Rejected Name'
        BEGIN
            SELECT RAISE(ABORT, 'name rejected by test constraint');
        END;
        """,
    )

    response = post_form(
        client, "/students/add", student_form(name="Rejected Name")
    )

    assert response.status_code == 400
    assert b"database constraint was not satisfied" in response.data
    assert b"email already exists" not in response.data
    assert get_students(app) == []


def test_edit_student_updates_record(client, app):
    post_form(client, "/students/add", student_form())

    response = post_form(
        client,
        "/students/1/edit",
        student_form(
            name="Alex Morgan-Smith",
            email="alex.smith@example.com",
            department="IT",
        ),
    )

    assert response.status_code == 302
    assert get_students(app) == [
        (1, "Alex Morgan-Smith", "alex.smith@example.com", "1234567890", "IT")
    ]
    assert b"Student updated successfully." in client.get(response.headers["Location"]).data


def test_edit_student_rejects_another_students_email(client, app):
    post_form(client, "/students/add", student_form())
    post_form(
        client,
        "/students/add",
        student_form(name="Taylor", email="taylor@example.com"),
    )

    response = post_form(
        client, "/students/2/edit", student_form(email="alex@example.com")
    )

    assert response.status_code == 400
    assert b"already exists" in response.data
    assert get_students(app)[1][2] == "taylor@example.com"


def test_edit_reports_non_email_database_constraint_failure(client, app):
    post_form(client, "/students/add", student_form())
    add_rejection_trigger(
        app,
        """
        CREATE TRIGGER reject_update_name
        BEFORE UPDATE OF name ON students
        WHEN NEW.name = 'Rejected Name'
        BEGIN
            SELECT RAISE(ABORT, 'name rejected by test constraint');
        END;
        """,
    )

    response = post_form(
        client, "/students/1/edit", student_form(name="Rejected Name")
    )

    assert response.status_code == 400
    assert b"database constraint was not satisfied" in response.data
    assert b"email already exists" not in response.data
    assert get_students(app)[0][1] == "Alex Morgan"


def test_delete_requires_confirmation_page_and_post_removes_record(client, app):
    post_form(client, "/students/add", student_form())

    confirmation = client.get("/students/1/delete")
    assert confirmation.status_code == 200
    assert b"Are you sure" in confirmation.data
    assert len(get_students(app)) == 1

    response = post_form(client, "/students/1/delete")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/students/add")
    assert get_students(app) == []
    assert b"Student deleted successfully." in client.get(response.headers["Location"]).data


@pytest.mark.parametrize(
    ("path", "method"),
    [
        ("/students/999/edit", "get"),
        ("/students/999/delete", "get"),
        ("/students/999/delete", "post"),
    ],
)
def test_unknown_student_id_returns_404(client, path, method):
    response = getattr(client, method)(path)

    assert response.status_code == 404


def test_student_can_keep_own_email_when_editing(client, app):
    post_form(client, "/students/add", student_form())

    response = post_form(
        client, "/students/1/edit", student_form(name="Alex Changed")
    )

    assert response.status_code == 302
    assert get_students(app)[0][1:3] == ("Alex Changed", "alex@example.com")
