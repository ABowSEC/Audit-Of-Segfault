# SegFault Portal - Audit (CS456 MP2, Part 2)

Red-team audit of **Team SegFault's** course portal
(<https://github.com/robert-csu/SegFault-secure-course-portal>).

clone this repo into the above repo

## What's here

- **Task 1 - Requirement Verification** (`tests/test_requirements.py`): verifies 4 of
  SegFault's stated requirements against the live app - **R3** (session ID rotation +
  hardened cookie), **R5** (old cookie rejected after logout), **R6** (student can't reach
  another student's submission - IDOR/404), **R7** (students get 403 on instructor pages).
  Non-destructive and repeatable.
- **Task 2 - Architecture breaker** (`tests/test_lockout_dos.py`): the account-lockout DoS
  issue below.

## The issues (Task 2)

# 1: Accesibility Issue
- SegFault's requirement **R1** locks a username for 15 minutes after 5 failed logins.
  The lock is server-side and fires for *any* client and *any* username - so an
  **unauthenticated attacker** can lock a legitimate user out on demand (including the
  instructor `admin` account) by sending just 5 bad passwords. The lockout defense is
  itself a **denial-of-service** weapon, and their QAS2 never modeled this.

`tests/test_lockout_dos.py` proves it: baseline login works -> attacker sends 5 bad
guesses -> the victim's correct password is refused for the full lockout window.

# 2:

# 3:

## Run it

Start the target (separate terminal):

```bash
cd SegFault-secure-course-portal
docker compose up --build        # serves http://localhost:8000
```

Then:

```bash
pip install -r requirements.txt   # requests, pytest

python -m pytest tests/test_requirements.py   # Task 1 (safe, repeatable)
python -m pytest tests/test_lockout_dos.py    # Task 2 <ISSUE 1> DoS (DESTRUCTIVE, Will lock the account for 15 min)
python -m pytest                              # everything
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
