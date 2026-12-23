import sqlite3
from pathlib import Path

from app import app


PROJECT_ROOT = Path(__file__).resolve().parents[1]
EXPECTED_DATABASE = (PROJECT_ROOT / "instance" / "students.sqlite3").resolve()


def test_existing_database_path_schema_and_constraints():
    configured_database = Path(app.config["DATABASE"]).resolve()

    assert configured_database == EXPECTED_DATABASE
    assert configured_database.is_file()

    read_only_uri = configured_database.as_uri() + "?mode=ro"
    connection = sqlite3.connect(read_only_uri, uri=True)
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        assert "students" in tables

        columns = connection.execute("PRAGMA table_info(students)").fetchall()
        assert [column[1] for column in columns] == [
            "id",
            "name",
            "email",
            "phone",
            "department",
        ]
        assert columns[0][5] == 1
        assert all(column[3] == 1 for column in columns[1:])

        schema_row = connection.execute(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name = 'students'"
        ).fetchone()
        assert schema_row is not None
        schema = " ".join(schema_row[0].lower().split())
        assert "name text not null check (length(name) between 3 and 100)" in schema
        assert (
            "email text not null collate nocase unique "
            "check (length(email) between 1 and 254)"
        ) in schema
        assert "phone text not null check (length(phone) = 10)" in schema
        assert (
            "department text not null check "
            "(department in ('cse', 'it', 'ece', 'eee', 'mech'))"
        ) in schema
    finally:
        connection.close()
