"""Investigate grade association and retention on graded-work edits/deletes."""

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


def test_ab_01_student_edit_keeps_grade_on_modified_submission():
    student = logged_in("user1")
    instructor = None
    submission_id = None
    try:
        submission_id, _, _ = create_audit_submission(
            student, "AB-01 original graded content"
        )
        instructor = logged_in("admin")
        grade_path = f"/instructor/submissions/{submission_id}/grade/"
        grade_token = get_csrf_token(instructor, grade_path)
        grade_response = instructor.post(
            url(grade_path),
            data={"csrfmiddlewaretoken": grade_token, "grade": "81"},
            allow_redirects=False,
        )
        assert grade_response.status_code == 302
        original = persisted_submission(submission_id)
        assert original == {"text": "AB-01 original graded content", "grade": 81}

        edit_path = f"/submissions/{submission_id}/edit/"
        edit_token = get_csrf_token(student, edit_path)
        edit_response = student.post(
            url(edit_path),
            data={
                "csrfmiddlewaretoken": edit_token,
                "text": "AB-01 modified content",
            },
            allow_redirects=False,
        )
        assert edit_response.status_code == 302
        after = persisted_submission(submission_id)

        instructor_view = instructor.get(url(grade_path))
        instructor_view.raise_for_status()
        grade_field = _GRADE_INPUT_RE.search(instructor_view.text)
        assert "AB-01 modified content" in instructor_view.text
        assert grade_field and int(grade_field.group(1)) == 81
        print(json.dumps({
            "case": "AB-01",
            "original_persisted_state": original,
            "student_edit_status": edit_response.status_code,
            "instructor_view_contains_modified_text": True,
            "instructor_view_grade": int(grade_field.group(1)),
            "after_persisted_state": after,
            "assessment": "grade remains stored with modified submission content",
        }))
        assert after == {"text": "AB-01 modified content", "grade": 81}
    finally:
        if submission_id is not None:
            delete_audit_submission(student, submission_id)
        student.close()
        if instructor is not None:
            instructor.close()


def test_ab_02_owner_can_delete_graded_submission_record():
    student = logged_in("user1")
    instructor = None
    submission_id = None
    try:
        submission_id, _, _ = create_audit_submission(
            student, "AB-02 original graded content"
        )
        instructor = logged_in("admin")
        grade_path = f"/instructor/submissions/{submission_id}/grade/"
        grade_token = get_csrf_token(instructor, grade_path)
        grade_response = instructor.post(
            url(grade_path),
            data={"csrfmiddlewaretoken": grade_token, "grade": "92"},
            allow_redirects=False,
        )
        assert grade_response.status_code == 302
        before = persisted_submission(submission_id)
        assert before == {"text": "AB-02 original graded content", "grade": 92}

        delete_path = f"/submissions/{submission_id}/delete/"
        delete_token = get_csrf_token(student, f"/submissions/{submission_id}/")
        response = student.post(
            url(delete_path),
            data={"csrfmiddlewaretoken": delete_token},
            allow_redirects=False,
        )
        after = persisted_submission(submission_id)
        assert response.status_code == 302
        assert after is None
        print(json.dumps({
            "case": "AB-02",
            "before_persisted_state": before,
            "delete_status": response.status_code,
            "after_persisted_state": after,
            "assessment": "owner deletion removed the submission row and co-located grade",
        }))
        submission_id = None
    finally:
        if submission_id is not None:
            delete_audit_submission(student, submission_id)
        student.close()
        if instructor is not None:
            instructor.close()
