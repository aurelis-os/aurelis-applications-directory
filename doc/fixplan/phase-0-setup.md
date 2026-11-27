# PHASE 0 — Setup and baseline

Goal: a working virtualenv, a clean repository, and a recorded list of which tests pass BEFORE any fix. No behavior changes in this phase.

---
## TASK 0.1 — venv and baseline

**Allowed files:** `doc/fixplan/PROGRESS.md` only. (Exception to rule 3.1: the tree may be dirty with the unpacked project; ignore that for this task.)

Steps:
1. `python3 --version` — must be 3.11 or newer. If not, write BLOCKED.
2. `python3 -m venv .venv`
3. `.venv/bin/pip install -e '.[dev]'`
   - This is the ONE time network/pip is allowed. If it fails because `PyQt6` or `inotify` cannot be installed, write BLOCKED with the output.
4. `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest src/tests -q 2>&1 | tail -40`
5. In `doc/fixplan/PROGRESS.md`, under "Baseline", write the number passing and the exact ids of failing tests (copy from the "short test summary info" lines).
6. Known from earlier runs: these 4 tests were failing for the author: `test_debounce_logic`, `test_scan_once_detects_new_file`, `test_desktop_file_deleted_event`, `test_non_executable_not_detected` (these names may not exist in the current test file; that's fine—just record reality).

Do NOT fix any failing test in this task. Do NOT commit `.venv`.

Verification: PROGRESS.md baseline lines are filled in.
No commit needed for this task other than the PROGRESS.md edit (message: `progress: baseline`).

---
## TASK 0.2 — repository cleanup

**Allowed files:** `.gitignore`, and deletion of the junk paths listed below.

Why: the archive contains generated junk, and a test run created directories named `MagicMock/...`.

Steps:
1. If there is no `.git` directory: run `git init` and `git add .gitignore` first; then continue. (If `.git` exists, skip.)
2. Delete exactly these paths if they exist (use `rm -rf` on these literal paths only):
   - `MagicMock`
   - `.ruff_cache`
   - `.pytest_cache`
   - `src/app_dir_launcher.egg-info`
   - `.directory`
   - every `__pycache__` directory under `src` (`find src -name __pycache__ -type d -prune -exec rm -rf {} +`)
3. Make sure `.gitignore` contains these lines (add any that are missing, do not remove existing lines): `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `*.egg-info/`, `.venv/`, `MagicMock/`, `.kilo/`, `.kilocode/`, `test/home/`.
4. Do NOT delete `doc/`, `src/`, `systemd/`, `LICENSE`, `README.md`, `Makefile`, `install.sh`, `uninstall.sh`, `pyproject.toml`.
5. Run the test suite once: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest src/tests -q`. Then run `ls -d MagicMock 2>&1`.
   - If `MagicMock` exists again, a test creates a directory from a mock object's string name. Find it with `grep -rn "TemporaryDirectory\|MagicMock" src/tests | head -30`. Write what you found in PROGRESS.md as `NOTE:` (do not fix here; task 8.2 handles it), then delete the `MagicMock` directory again.
6. `git add .gitignore` and any tracked-file deletions (`git add -u`), then commit: `chore: remove generated files and extend .gitignore`.

Verification: `git status --short` shows nothing except possibly untracked `.venv` (ignored). Test results equal the baseline from 0.1.

---
## TASK 0.3 — pyproject tidy

**Allowed files:** `pyproject.toml`.

Make exactly these edits and no others:
1. Replace the ruff top-level `select`/`ignore` keys with the new layout. The block
```
[tool.ruff]
target-version = "py311"
line-length = 100
select = [ ... ]
ignore = [ ... ]
```
becomes
```
[tool.ruff]
target-version = "py311"
line-length = 100

[tool.ruff.lint]
select = [
    "E",   # pycodestyle errors
    "W",   # pycodestyle warnings
    "F",   # pyflakes
    "I",   # isort
    "UP",  # pyupgrade
    "B",   # flake8-bugbear
    "C4",  # flake8-comprehensions
]
ignore = [
    "E501",  # line too long (handled by formatter)
]
```
Keep the existing `[tool.ruff.format]` section unchanged.
2. In `classifiers`, add the lines `"Programming Language :: Python :: 3.13",` after the 3.12 line.
3. Do not change anything else (not dependencies, not scripts).

Verification: `.venv/bin/python -m ruff check src` prints `All checks passed!` and NO deprecation warning. Tests equal baseline.
Commit message: `chore: update ruff config layout`
