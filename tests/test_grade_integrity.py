"""R8 requirement verification against a disposable local target."""

import json
import re

from conftest import (
    create_audit_submission,
    delete_audit_submission,
    get_csrf_token,
    logged_in,
    persisted_submission,
    url,
)


_GRADE_INPUT_RE = re.compile(
    r'<input[^>]*name=["\']grade["\'][^>]*value=["\'](\d+)["\']'
)


def test_r8_01_grade_field_ignored_on_new_submission():
    student = logged_in("user1")
    submission_id = None
    try:
        submission_id, route, status = create_audit_submission(
            student, "r8 create test", grade_value=99
        )
        state = persisted_submission(submission_id)
        print(json.dumps({
            "case": "R8-01",
            "request": {"method": "POST", "path": route, "status": status},
            "posted_grade": 99,
            "persisted_state": state,
        }))
        assert state == {"text": "r8 create test", "grade": None}
    finally:
        if submission_id is not None:
            delete_audit_submission(student, submission_id)
        student.close()


def test_r8_02_student_edit_preserves_instructor_grade():
    student = logged_in("user1")
    instructor = None
    submission_id = None
    try:
        submission_id, _, _ = create_audit_submission(student, "r8 edit original")
        instructor = logged_in("admin")
        grade_path = f"/instructor/submissions/{submission_id}/grade/"
        grade_csrf = get_csrf_token(instructor, grade_path)
        instructor.post(
            url(grade_path),
            data={"csrfmiddlewaretoken": grade_csrf, "grade": "64"},
            allow_redirects=False,
        )
        before = persisted_submission(submission_id)
        assert before == {"text": "r8 edit original", "grade": 64}

        edit_path = f"/submissions/{submission_id}/edit/"
        edit_csrf = get_csrf_token(student, edit_path)
        response = student.post(
            url(edit_path),
            data={
                "csrfmiddlewaretoken": edit_csrf,
                "text": "r8 edit updated",
                "grade": "99",
            },
            allow_redirects=False,
        )
        after = persisted_submission(submission_id)
        print(json.dumps({
            "case": "R8-02",
            "request": {"method": "POST", "path": edit_path, "status": response.status_code},
            "before": before,
            "posted_grade": 99,
            "after": after,
        }))
        assert response.status_code == 302
        assert after == {"text": "r8 edit updated", "grade": 64}
    finally:
        if submission_id is not None:
            delete_audit_submission(student, submission_id)
        student.close()
        if instructor is not None:
            instructor.close()


def test_r8_03_instructor_can_assign_and_update_grade():
    student = logged_in("user1")
    instructor = None
    submission_id = None
    try:
        submission_id, _, _ = create_audit_submission(student, "authorized grading control")
        instructor = logged_in("admin")
        grade_path = f"/instructor/submissions/{submission_id}/grade/"
        for grade in (73, 88):
            csrf_token = get_csrf_token(instructor, grade_path)
            response = instructor.post(
                url(grade_path),
                data={"csrfmiddlewaretoken": csrf_token, "grade": str(grade)},
                allow_redirects=False,
            )
            assert response.status_code == 302
            assert response.headers.get("Location", "").endswith("/instructor/")

            persisted = instructor.get(url(grade_path))
            persisted.raise_for_status()
            match = _GRADE_INPUT_RE.search(persisted.text)
            assert match and int(match.group(1)) == grade
            state = persisted_submission(submission_id)
            print(json.dumps({
                "case": "R8-03",
                "request": {"method": "POST", "path": grade_path, "status": response.status_code},
                "persisted_state": state,
            }))
            assert state == {"text": "authorized grading control", "grade": grade}

        detail = student.get(url(f"/submissions/{submission_id}/"))
        detail.raise_for_status()
        assert "Grade: 88" in detail.text
    finally:
        if submission_id is not None:
            delete_audit_submission(student, submission_id)
        student.close()
        if instructor is not None:
            instructor.close()
