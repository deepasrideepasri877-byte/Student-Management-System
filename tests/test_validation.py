import pytest

from app import validate_student


VALID_STUDENT = {
    "name": "Alex Morgan",
    "email": "alex@example.com",
    "phone": "1234567890",
    "department": "CSE",
}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("name", ""),
        ("name", "Al"),
        ("name", "N" * 101),
        ("email", ""),
        ("email", "not-an-email"),
        ("email", "x" * 250 + "@example.com"),
        ("phone", ""),
        ("phone", "12345"),
        ("phone", "12345abc90"),
        ("department", ""),
        ("department", "INVALID"),
    ],
)
def test_invalid_student_field_is_rejected(field, value):
    student = dict(VALID_STUDENT)
    student[field] = value

    assert field in validate_student(student)


def test_valid_student_has_no_validation_errors():
    assert validate_student(VALID_STUDENT) == {}
