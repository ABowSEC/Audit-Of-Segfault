"""
Task 2 (Issue #3): Check whether sessionid and csrftoken cookies set the Secure flag.

Result: Missing Secure flag — both sessionid and csrftoken are issued with
Secure=False, matching the omission of SESSION_COOKIE_SECURE / CSRF_COOKIE_SECURE
in config/settings.py.
"""

from conftest import CREDS, login, new_session


def test_cookies_missing_secure_flag():
    s = new_session()
    resp = login(s, "user1", CREDS["user1"])
    assert resp.status_code == 302

    cookies_by_name = {c.name: c for c in s.cookies}
    assert "sessionid" in cookies_by_name, "sessionid cookie was not set on login"
    assert "csrftoken" in cookies_by_name, "csrftoken cookie was not set"

    assert cookies_by_name["sessionid"].secure is False
    assert cookies_by_name["csrftoken"].secure is False
