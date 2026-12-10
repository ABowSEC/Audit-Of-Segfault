"""
Task 2 (Issue #2): Verify whether a locked student's existing session remains valid.

Result: Defense Held — locking user1 via /instructor/students/<id>/toggle/
immediately causes user1's existing session to be redirected to /login/.
Non-destructive: unlocks user1 in cleanup so the test is repeatable.
"""

import re

from conftest import get_csrf_token, is_authenticated, logged_in, url


def _find_student_toggle_path(admin_session, username):
    """Return the /instructor/students/<id>/toggle/ path for the given username."""
    resp = admin_session.get(url("/instructor/students/"))
    resp.raise_for_status()
    pattern = re.compile(
        rf"<td>\s*{re.escape(username)}\s*</td>.*?action=[\"']([^\"']+/toggle/)[\"']",
        re.DOTALL,
    )
    match = pattern.search(resp.text)
    assert match, f"Could not find toggle form for {username} on /instructor/students/"
    return match.group(1)


def test_locked_student_session_is_invalidated():
    student = logged_in("user1")
    admin = logged_in("admin")
    assert is_authenticated(student), "baseline: user1 should be authenticated"

    toggle_path = _find_student_toggle_path(admin, "user1")
    csrf = get_csrf_token(admin, "/instructor/students/")

    # Lock user1
    lock_resp = admin.post(
        url(toggle_path),
        data={"csrfmiddlewaretoken": csrf},
        allow_redirects=False,
    )
    assert lock_resp.status_code == 302

    try:
        # Verify whether user1's existing session still works
        dash_resp = student.get(url("/dashboard/"), allow_redirects=False)
        assert dash_resp.status_code == 302
        assert "/login/" in dash_resp.headers.get("Location", "")
        assert not is_authenticated(student)
    finally:
        # Unlock user1 so the database stays clean for subsequent runs
        csrf_unlock = get_csrf_token(admin, "/instructor/students/")
        admin.post(
            url(toggle_path),
            data={"csrfmiddlewaretoken": csrf_unlock},
            allow_redirects=False,
        )
