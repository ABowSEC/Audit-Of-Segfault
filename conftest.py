"""
Shared harness for the SegFault portal audit.

Runs against a live instance of the app (default http://localhost:8000; set BASE_URL
to override). Login posts need a CSRF token, so login() first GETs the page to read
the csrftoken cookie and the hidden csrfmiddlewaretoken field.
"""

import os
import re
import sqlite3

import pytest
import requests

BASE_URL = os.environ.get("BASE_URL", "http://localhost:8000").rstrip("/")

# Seeded demo accounts.
CREDS = {
    "user1": "password1",      # student
    "user2": "password2",      # student
    "admin": "adminpassword",  # instructor
}

_TOKEN_RE = re.compile(r'name=["\']csrfmiddlewaretoken["\']\s+value=["\']([^"\']+)["\']')
_SUB_URL_RE = re.compile(r"/submissions/(\d+)/")
_SUBMIT_URL_RE = re.compile(r"/assignments/(\d+)/submit/")


def url(path):
    return f"{BASE_URL}{path}"


def new_session():
    # A fresh cookie jar: a new browser / client.
    s = requests.Session()
    s.headers.update({"User-Agent": "segfault-audit/1.0"})
    return s


def get_csrf_token(session, path):
    # Return the csrfmiddlewaretoken from a form page.
    r = session.get(url(path))
    r.raise_for_status()
    m = _TOKEN_RE.search(r.text)
    assert m, f"no csrfmiddlewaretoken found on {path}"
    return m.group(1)


def login(session, username, password):
    # Post the login form. 302 = success, 200 = failure.
    token = get_csrf_token(session, "/login/")
    data = {"csrfmiddlewaretoken": token, "username": username, "password": password, "next": ""}
    return session.post(url("/login/"), data=data, allow_redirects=False)


def logged_in(username):
    # A session logged in as username, or skip if the account is locked/unusable.
    s = new_session()
    if login(s, username, CREDS[username]).status_code != 302:
        pytest.skip(
            f"could not log in as {username} (locked from a destructive run?). "
            f"Re-seed the target DB: docker compose down -v && docker compose up --build."
        )
    return s


def is_authenticated(session):
    # True if a protected page serves 200; False if it redirects to login.
    return session.get(url("/dashboard/"), allow_redirects=False).status_code == 200


def get_or_create_submission(session):
    # pk of a submission owned by the logged-in student, creating one if needed.
    r = session.get(url("/dashboard/"))
    r.raise_for_status()
    m = _SUB_URL_RE.search(r.text)
    if m:
        return int(m.group(1))

    r = session.get(url("/assignments/"))
    r.raise_for_status()
    am = _SUBMIT_URL_RE.search(r.text)
    assert am, "no assignment with a Submit link found on /assignments/"
    aid = am.group(1)

    token = get_csrf_token(session, f"/assignments/{aid}/submit/")
    resp = session.post(
        url(f"/assignments/{aid}/submit/"),
        data={"csrfmiddlewaretoken": token, "text": "audit submission"},
        allow_redirects=False,
    )
    loc = resp.headers.get("Location", "")
    m = _SUB_URL_RE.search(loc)
    assert m, f"submit did not redirect to a submission detail ({resp.status_code} {loc!r})"
    return int(m.group(1))


def create_audit_submission(session, text, grade_value=None):
    """Create one disposable submission through the student HTTP interface."""
    assignments = session.get(url("/assignments/"))
    assignments.raise_for_status()
    match = _SUBMIT_URL_RE.search(assignments.text)
    assert match, "no assignment with a Submit link found on /assignments/"
    path = f"/assignments/{match.group(1)}/submit/"
    data = {"csrfmiddlewaretoken": get_csrf_token(session, path), "text": text}
    if grade_value is not None:
        data["grade"] = str(grade_value)
    response = session.post(url(path), data=data, allow_redirects=False)
    location = response.headers.get("Location", "")
    match = _SUB_URL_RE.search(location)
    assert response.status_code == 302 and match, (
        f"submission creation returned {response.status_code} and {location!r}"
    )
    return int(match.group(1)), path, response.status_code


def persisted_submission(submission_id):
    """Read persisted submission data from the isolated audit DB, read-only."""
    data_dir = os.environ.get("DJANGO_DATA_DIR")
    assert data_dir, "DJANGO_DATA_DIR must point to the isolated audit database"
    db_path = os.path.join(data_dir, "db.sqlite3")
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        row = connection.execute(
            "SELECT text, grade FROM portal_submission WHERE id = ?",
            (submission_id,),
        ).fetchone()
    finally:
        connection.close()
    return None if row is None else {"text": row[0], "grade": row[1]}


def delete_audit_submission(session, submission_id):
    """Clean up one disposable submission through its owner's HTTP interface."""
    path = f"/submissions/{submission_id}/"
    token = get_csrf_token(session, path)
    response = session.post(
        url(f"/submissions/{submission_id}/delete/"),
        data={"csrfmiddlewaretoken": token},
        allow_redirects=False,
    )
    assert response.status_code == 302
    assert persisted_submission(submission_id) is None


@pytest.fixture(scope="session", autouse=True)
def require_server():
    # Skip the suite if the target is not reachable.
    try:
        requests.get(url("/login/"), timeout=5)
    except requests.exceptions.RequestException as exc:
        pytest.skip(
            f"target not reachable at {BASE_URL} ({exc}). "
            f"Start it with 'docker compose up --build' in the cloned repo."
        )
