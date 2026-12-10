"""
Task 1: verify 4 of SegFault's stated requirements against the live app.
Non-destructive and repeatable.

  R3  Login issues a new session ID; cookie is HttpOnly + SameSite=Strict.
  R5  After logout, a replayed old session cookie is rejected.
  R6  A student requesting another student's submission gets 404, same as a
      submission ID that does not exist.
  R7  A student hitting any instructor page gets 403.
"""

import pytest

from conftest import (
    url, CREDS, new_session, login, logged_in, is_authenticated,
    get_csrf_token, get_or_create_submission,
)


def _sessionid_set_cookie(response):
    # The sessionid Set-Cookie line from a response, or None.
    for sc in response.raw.headers.getlist("Set-Cookie"):
        if sc.startswith("sessionid="):
            return sc
    return None


def test_r3_session_id_rotates_and_cookie_is_hardened():
    s = new_session()
    s.get(url("/login/"))                 # establish any anonymous session id first
    pre = s.cookies.get("sessionid")

    resp = login(s, "user1", CREDS["user1"])
    if resp.status_code != 302:
        pytest.skip("could not log in as user1 (locked?). Re-seed the target DB.")

    sc = _sessionid_set_cookie(resp)
    assert sc, "no sessionid Set-Cookie at login"
    new = sc.split("sessionid=", 1)[1].split(";", 1)[0]
    if pre:
        assert new != pre, "session id did not change on login (R3 FAIL)"
    assert "HttpOnly" in sc, f"sessionid not HttpOnly: {sc}"
    assert "SameSite=Strict" in sc, f"sessionid not SameSite=Strict: {sc}"
    s.close()


def test_r5_old_cookie_rejected_after_logout():
    s = logged_in("user1")
    stolen = s.cookies.get("sessionid")
    assert stolen and is_authenticated(s)

    token = get_csrf_token(s, "/dashboard/")   # logout form is on the dashboard
    s.post(url("/logout/"), data={"csrfmiddlewaretoken": token}, allow_redirects=False)

    thief = new_session()                        # replay the captured cookie fresh
    thief.cookies.set("sessionid", stolen)
    r = thief.get(url("/dashboard/"), allow_redirects=False)
    assert r.status_code == 302 and "/login" in r.headers.get("Location", ""), \
        f"replayed post-logout cookie still reached a protected page (R5 FAIL): {r.status_code}"
    s.close()
    thief.close()


def test_r6_student_cannot_reach_another_students_submission():
    victim = logged_in("user2")
    victim_pk = get_or_create_submission(victim)

    attacker = logged_in("user1")
    foreign = attacker.get(url(f"/submissions/{victim_pk}/"), allow_redirects=False)
    missing = attacker.get(url("/submissions/999999/"), allow_redirects=False)

    assert foreign.status_code == 404, \
        f"foreign submission returned {foreign.status_code}, expected 404 (R6 FAIL)"
    assert foreign.status_code == missing.status_code and foreign.text == missing.text, \
        "foreign vs missing responses differ, so ids are enumerable (R6 FAIL)"
    victim.close()
    attacker.close()


def test_r7_student_forbidden_from_instructor_pages():
    s = logged_in("user1")
    for path in ("/instructor/", "/instructor/students/", "/instructor/assignments/create/"):
        r = s.get(url(path), allow_redirects=False)
        assert r.status_code == 403, f"GET {path} returned {r.status_code}, expected 403 (R7 FAIL)"
    s.close()
