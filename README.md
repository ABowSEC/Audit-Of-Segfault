# SegFault Portal - Audit (CS456 MP2, Part 2)

Red-team audit of **Team SegFault's** course portal
(<https://github.com/robert-csu/SegFault-secure-course-portal>).

clone this repo into same directory next to this above repo folder

## What's here

- **Task 1 - Requirement Verification** (`tests/test_requirements.py`): verifies 4 of
  SegFault's stated requirements against the live app - **R3** (session ID rotation +
  hardened cookie), **R5** (old cookie rejected after logout), **R6** (student can't reach
  another student's submission - IDOR/404), **R7** (students get 403 on instructor pages).
  Non-destructive and repeatable.
  - **Browser evidence:** [`photo_evidence/Task1_Evidence.pdf`](photo_evidence/Task1_Evidence.pdf)
    (R3 Figs 1-3, R5 Figs 4-6, R6 Figs 7-9, R7 Fig 10).
- **Task 2 - Architecture breaker** (`tests/test_lockout_dos.py`): the account-lockout DoS
  issue below.
- **Task 2 - Defense Held & Cookie Audit** (`tests/test_stale_session_on_lock.py`,
  `tests/test_cookie_secure_flag.py`): verifies that locking a student immediately
  invalidates their active session, and checks that `sessionid`/`csrftoken` lack the
  `Secure` flag. Non-destructive and repeatable.

## The issues (Task 2)

### 1: Availability Issue
- SegFault's requirement **R1** locks a username for 15 minutes after 5 failed logins.
  The lock is server-side and fires for *any* client and *any* username - so an
  **unauthenticated attacker** can lock a legitimate user out on demand (including the
  instructor `admin` account) by sending just 5 bad passwords. The lockout defense is
  itself a **denial-of-service** weapon, and their QAS2 never modeled this.
- **Code & Spec Evidence:**
  - `docs/SegFault-MP2.1-Specification.md` (QAS 2, lines 24-33) models password guessing as a confidentiality threat and does not model availability/lockout abuse.
  - `portal/forms.py` (`CustomAuthenticationForm.clean()`, lines 9-33) and `portal/models.py` (`LoginAttempt`, lines 28-31) track failed attempts solely by `username` with no IP or client distinction.
- **Runtime Evidence:**
  - `tests/test_lockout_dos.py` proves it: baseline login works -> attacker sends 5 bad guesses -> the victim's correct password is refused for the full lockout window.
  - ![Manual lockout DoS login error](photo_evidence/Case1_manual_lockout_dos_screenshot.png)
  - ![Automated pytest lockout DoS output](photo_evidence/Case1_test_lockout_dos_screenshot.png)

### 2: Stale Session After Account Deactivation (Defense Held)
- **Hypothesis tested:** SegFault's instructor portal provides `instructor_toggle_student` (`portal/views.py`, lines 149-162) to lock a student account by setting `student.is_active = False` and saving only `["is_active"]`, without explicitly deleting rows from `django_session` or checking `is_active` in `AbsoluteSessionTimeoutMiddleware` (`portal/middleware.py`). We tested whether an already-logged-in student could continue using their active session after being locked by the instructor.
- **Result — Defense Held:** Using two separate browser sessions (`user1` in a normal window, `admin` in an incognito window), locking `user1` immediately invalidated `user1`'s access: refreshing `/dashboard/` within the 15-minute window redirected `user1` to `/login/`.
- **Why the defense held:**
  - `config/settings.py` (line 63) enables Django 6.1.3's `django.contrib.auth.middleware.LoginRequiredMiddleware` alongside `AuthenticationMiddleware` (line 61).
  - When `student.is_active` is set to `False` in the database, Django's session/authentication layer treats the inactive user as unauthenticated on the next request, so `LoginRequiredMiddleware` intercepts the request and redirects the client to `LOGIN_URL` (`/login/`).
- **Runtime Evidence:**
  - `tests/test_stale_session_on_lock.py` verifies this automatically (logs in `user1`, locks `user1` as `admin`, confirms `/dashboard/` redirects `user1` to `/login/`, then unlocks `user1` in cleanup).
  - ![Account lock invalidates active student session](photo_evidence/Case2_Successful_account_Lock_screenshot.png)

### 3: Missing `Secure` Flag on Session and CSRF Cookies
- SegFault's requirement **R3** specifies `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = "Strict"`, and `CSRF_COOKIE_SAMESITE = "Strict"` (`config/settings.py`).
- **The missed threat:** Neither `SESSION_COOKIE_SECURE` nor `CSRF_COOKIE_SECURE` is configured in `config/settings.py` (both default to `False` in Django, noted in SegFault's `README.md` for local HTTP).
- Outside of `localhost`, browsers will transmit `sessionid` and `csrftoken` cookies over plaintext HTTP, exposing session identifiers to network sniffing or active man-in-the-middle interception.
- **Code & Spec Evidence:**
  - `docs/SegFault-MP2.1-Specification.md` (R3, line 52) specifies `HttpOnly` and `SameSite=Strict`, omitting `Secure`.
  - `config/settings.py` (lines 86-92) configures `SESSION_COOKIE_HTTPONLY = True`, `SESSION_COOKIE_SAMESITE = "Strict"`, and `CSRF_COOKIE_SAMESITE = "Strict"`, but omits `SESSION_COOKIE_SECURE` and `CSRF_COOKIE_SECURE`.
  - `README.md` (line 78) explicitly notes that `SESSION_COOKIE_SECURE` is off.
- **Runtime Evidence:**
  - `tests/test_cookie_secure_flag.py` verifies that both `sessionid` and `csrftoken` cookies are returned with `Secure=False`.
  - ![Session and CSRF cookies missing Secure flag](photo_evidence/Case3_Secure_session_flag_screenshot.png)
- **Remediation:** Configure `SESSION_COOKIE_SECURE` and `CSRF_COOKIE_SECURE` via an environment-driven toggle that defaults to `True` in non-local deployments, paired with HTTPS/HSTS.

## Run it

Start the target (separate terminal):

```bash
cd SegFault-secure-course-portal
docker compose up --build        # serves http://localhost:8000
```

Then:

```bash
pip install -r requirements.txt   # requests, pytest

python -m pytest tests/test_requirements.py         # Task 1 (safe, repeatable)
python -m pytest tests/test_stale_session_on_lock.py  # Task 2 <ISSUE 2> Defense Held (safe, repeatable)
python -m pytest tests/test_cookie_secure_flag.py     # Task 2 <ISSUE 3> Cookie Secure flag check (safe, repeatable)
python -m pytest tests/test_lockout_dos.py            # Task 2 <ISSUE 1> DoS (DESTRUCTIVE, Will lock the account for 15 min)
python -m pytest                                      # everything
```

Override the target with `BASE_URL=http://127.0.0.1:8000 python -m pytest`.

## The DoS test is destructive

`tests/test_lockout_dos.py` locks `admin` for **15 minutes** - that is the behavior being
proven. Run it against a freshly seeded DB, and reset afterwards:

```bash
# in the target repo
docker compose down -v && docker compose up --build
```

If the test skips/fails with "could not log in to begin with", the DB needs re-seeding.
