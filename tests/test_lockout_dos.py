"""
Task 2 finding: account-lockout denial of service.
Destructive: locks admin for 15 minutes. Run against a freshly seeded target, then
re-seed: docker compose down -v && docker compose up --build
"""

from conftest import new_session, login, CREDS

VICTIM = "admin"  # any username works the same way


def test_attacker_locks_out_a_legitimate_account():
    # Baseline: on a clean DB the victim's real password logs in (302).
    good = new_session()
    baseline = login(good, VICTIM, CREDS[VICTIM])
    assert baseline.status_code == 302, (
        f"victim could not log in to begin with (got {baseline.status_code}). "
        f"Re-seed the DB (docker compose down -v && docker compose up --build) and retry."
    )
    good.close()

    # Attack: 5 wrong passwords from throwaway, unauthenticated clients.
    for i in range(5):
        attacker = new_session()
        assert login(attacker, VICTIM, f"attacker-guess-{i}").status_code == 200
        attacker.close()

    # Impact: the victim's correct password is now refused (200, no redirect).
    victim = new_session()
    resp = login(victim, VICTIM, CREDS[VICTIM])
    assert resp.status_code != 302, (
        "DoS not reproduced: the correct password still logged in after 5 bad guesses."
    )
    victim.close()


def test_lock_is_server_side_not_just_one_browser():
    # A fresh client is still refused, so the lock lives in the server-side
    # LoginAttempt table, not in the attacker's own session.
    fresh = new_session()
    resp = login(fresh, VICTIM, CREDS[VICTIM])
    assert resp.status_code != 302, (
        "a fresh client logged in, so the lock did not hold. Run both tests together "
        "against a freshly seeded target."
    )
    fresh.close()
