"""
Task 2: account reactivation and time-based expiration.

Fast, non-destructive (run by default):
  - test_reactivated_student_old_session_stays_dead
      Lock user1 while logged in, then unlock. The session that was open before the
      lock should NOT come back to life. Django's ModelBackend.get_user() returns None
      for an inactive user, so request.user becomes anonymous, but nothing deletes the
      django_session row; with SESSION_SAVE_EVERY_REQUEST = True each redirected
      request can even keep that row fresh. If the test FAILS, a pre-lock cookie
      becomes valid again as soon as the instructor reactivates the account.
      Leaves user1 unlocked afterwards.
  - test_session_cookie_expires_after_15_minutes
      The sessionid cookie is issued with Max-Age=900 (R4).

Slow (each waits ~15 real minutes). Skipped unless RUN_SLOW=1:
  - test_idle_session_expires_after_15_minutes          (R4, non-destructive)
  - test_lockout_survives_reactivation_then_expires     (R1; locks user2 for 15 min,
      user2 can log in again by the end, so the DB is left usable)

    RUN_SLOW=1 python -m pytest tests/test_reactivation_and_expiration.py
"""

import os
import re
import time

import pytest

from conftest import (
    CREDS,
    get_csrf_token,
    is_authenticated,
    logged_in,
    login,
    new_session,
    url,
)

LOCK_SECONDS = 15 * 60  # R1 lockout window
IDLE_SECONDS = 15 * 60  # R4 idle timeout (SESSION_COOKIE_AGE = 900)
MARGIN = 20             # slack for clock skew / request latency

slow = pytest.mark.skipif(
    os.environ.get("RUN_SLOW") != "1",
    reason="waits ~15 minutes; set RUN_SLOW=1 to run",
)


def _toggle_path(admin, username):
    # /instructor/students/<id>/toggle/ for username, read from the manage page.
    resp = admin.get(url("/instructor/students/"))
    resp.raise_for_status()
    m = re.search(
        rf"<td>\s*{re.escape(username)}\s*</td>.*?action=[\"']([^\"']+/toggle/)[\"']",
        resp.text,
        re.DOTALL,
    )
    assert m, f"no toggle form for {username} on /instructor/students/"
    return m.group(1)


def _toggle(admin, username):
    path = _toggle_path(admin, username)
    csrf = get_csrf_token(admin, "/instructor/students/")
    resp = admin.post(url(path), data={"csrfmiddlewaretoken": csrf}, allow_redirects=False)
    assert resp.status_code == 302, f"toggle {username} returned {resp.status_code}"


def _is_active_on_manage_page(admin, username):
    # Reads the "Account Status" cell (Active / Locked) for username.
    resp = admin.get(url("/instructor/students/"))
    resp.raise_for_status()
    m = re.search(
        rf"<td>\s*{re.escape(username)}\s*</td>\s*<td>\s*(\w+)\s*</td>", resp.text
    )
    assert m, f"{username} not listed on /instructor/students/"
    return m.group(1) == "Active"


# Reactivation

def test_reactivated_student_old_session_stays_dead():
    student = logged_in("user1")
    admin = logged_in("admin")
    assert is_authenticated(student), "baseline: user1 should be authenticated"
    old_cookie = student.cookies.get("sessionid")
    assert old_cookie, "user1 has no sessionid cookie"

    _toggle(admin, "user1")  # lock
    try:
        assert not is_authenticated(student), "precondition: lock should cut user1 off"
    finally:
        _toggle(admin, "user1")  # reactivate (always, so user1 is left usable)

    assert _is_active_on_manage_page(admin, "user1"), "user1 was not reactivated"

    # Replay the exact pre-lock cookie from a clean client, as an attacker holding a
    # stolen cookie (or the next person at a shared computer) would.
    replay = new_session()
    replay.cookies.set("sessionid", old_cookie)
    resp = replay.get(url("/dashboard/"), allow_redirects=False)
    assert resp.status_code == 302 and "/login/" in resp.headers.get("Location", ""), (
        "FINDING: the session that existed before the lock is valid again after the "
        f"instructor reactivated user1 (GET /dashboard/ -> {resp.status_code}). Locking "
        "makes the session anonymous but does not delete it, so reactivation revives it."
    )


# Expiration

def test_session_cookie_expires_after_15_minutes():
    s = new_session()
    resp = login(s, "user1", CREDS["user1"])
    if resp.status_code != 302:
        pytest.skip("could not log in as user1; re-seed the target DB")
    headers = resp.raw.headers.getlist("Set-Cookie")
    session_cookie = next((h for h in headers if h.startswith("sessionid=")), None)
    assert session_cookie, f"no sessionid in Set-Cookie headers: {headers!r}"
    assert re.search(r"max-age=900\b", session_cookie, re.IGNORECASE), (
        f"sessionid not issued with Max-Age=900: {session_cookie!r}"
    )


@slow
def test_idle_session_expires_after_15_minutes():
    # Two sessions logged in together. 'early' is touched just before the deadline
    # and must still work; 'idle' is left alone past it and must be rejected.
    early = logged_in("user1")
    idle = logged_in("user1")
    start = time.monotonic()

    time.sleep(IDLE_SECONDS - 60)
    assert is_authenticated(early), "session expired before 15 minutes of idle time"

    time.sleep(max(0, start + IDLE_SECONDS + MARGIN - time.monotonic()))
    resp = idle.get(url("/dashboard/"), allow_redirects=False)
    assert resp.status_code == 302 and "/login/" in resp.headers.get("Location", ""), (
        f"session idle for >15 min still served /dashboard/ ({resp.status_code})"
    )


@slow
def test_lockout_survives_reactivation_then_expires():
    victim = "user2"
    s = new_session()
    if login(s, victim, CREDS[victim]).status_code != 302:
        pytest.skip(f"{victim} cannot log in to begin with; re-seed the target DB")

    for i in range(5):
        assert login(new_session(), victim, f"wrong-{i}").status_code == 200
    locked_at = time.monotonic()  # the 5th failure sets locked_until = now + 15 min

    assert login(new_session(), victim, CREDS[victim]).status_code != 302, (
        "5 failures did not lock the account"
    )

    # Instructor "unlock" (deactivate + reactivate) only touches is_active, not the
    # R1 LoginAttempt lock, so it should not lift the lockout.
    admin = logged_in("admin")
    _toggle(admin, victim)
    _toggle(admin, victim)
    assert _is_active_on_manage_page(admin, victim)
    assert login(new_session(), victim, CREDS[victim]).status_code != 302, (
        "instructor reactivation lifted the R1 lockout"
    )

    # Still locked shortly before the window ends. (A rejected correct password is
    # not counted as a failure while locked, so this probe doesn't extend the lock.)
    time.sleep(max(0, locked_at + LOCK_SECONDS - 30 - time.monotonic()))
    assert login(new_session(), victim, CREDS[victim]).status_code != 302, (
        "lock lifted before 15 minutes"
    )

    # Unlocked after it.
    time.sleep(max(0, locked_at + LOCK_SECONDS + MARGIN - time.monotonic()))
    assert login(new_session(), victim, CREDS[victim]).status_code == 302, (
        "correct password still refused after the 15-minute lock expired"
    )
