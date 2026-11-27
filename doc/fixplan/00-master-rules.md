# MASTER RULES (read fully before every task)

You are fixing bugs in a small Python project called `app-dir-launcher` (source in `src/app_dir_launcher/`, tests in `src/tests/`). A human reviews your work. Follow these rules literally. When a rule and your own idea disagree, the rule wins.

## 1. Scope rules
1. Do exactly ONE task per session: the one named in the launcher prompt. Never start the next task.
2. Each task lists **Allowed files**. Edit ONLY those files. If you think another file needs changing, do NOT change it; write the reason in `doc/fixplan/PROGRESS.md` under the task as `NOTE:` and continue.
3. Do not refactor, rename, reformat or "improve" anything that the task does not mention. No new dependencies. No new files except those the task lists.
4. Do not change function names or signatures unless the task says so exactly.
5. Never edit `pyproject.toml`, `Makefile`, `systemd/` or docs unless the task lists them as allowed.

## 2. Style rules (the code base uses these everywhere)
- Python 3.11+. Single quotes `'like this'`. 4-space indent. Max line length 100.
- Type hints like `str | None` (not `Optional`). `pathlib.Path` for paths.
- Logging: `logger = logging.getLogger(__name__)`; use `logger.info/warning/error` with `%s` arguments, not f-strings.
- Imports at the top of the file, not inside functions (unless the task shows otherwise).

## 3. How to work (follow in this order)
1. Run `git status`. It must be clean (or contain only `doc/fixplan/PROGRESS.md`). If not, stop and write `BLOCKED: dirty tree` in PROGRESS.md.
2. Open and READ every file listed under "Read first" and "Allowed files" in full before editing. Use the file reader, never guess file contents.
3. Make the edits. Make small edits one at a time; after each edit file the changed region again to confirm it is correct and indentation is right.
4. Write or update the tests the task asks for (in `src/tests/`).
5. Run the verification commands from the task, exactly as written:
   - Tests: `QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest src/tests -q -x`
   - Lint: `.venv/bin/python -m ruff check src`
   - Format check on touched files only: `.venv/bin/python -m ruff format --check <files>`; if it complains, run `.venv/bin/python -m ruff format <files>`.
6. If all pass: commit (see section 5) and update PROGRESS.md (section 6). Then STOP.

## 4. Hard prohibitions
- NEVER delete, skip (`pytest.mark.skip`, `xfail`), or weaken an existing test to make it pass. You may change a test ONLY if the task explicitly says that test's expectation changes, and then change only that expectation.
- NEVER add `# noqa`, `# type: ignore`, `try/except: pass` to hide a problem, EXCEPT a line that a task shows you verbatim with its `noqa` (task 7.1 has one).
- NEVER run the daemon or wizard against the real home directory. Manual runs must use `HOME=$(pwd)/test/home`. Tests must use `tmp_path`/`tmp_home` fixtures.
- NEVER run `rm -rf` on anything except paths the task names explicitly.
- NEVER run `git push`, `git reset --hard`, `git clean`, `git checkout .`, or `git stash`. (Task 5.5 names one single-file `git checkout --` that is allowed.)
- NEVER use `sudo`, `pip install` of new packages, or network commands. The only pip commands allowed are the ones written in tasks 0.1 and 6.1.
- NEVER invent code for the parts where the task gives exact code: copy it exactly, then only adapt names if the task says so.
- If a command output contains a Python traceback you do not understand, do not guess-fix more than twice (see section 7).

## 5. Commit rules
- One commit per task: `git add <only the files you changed>` then `git commit -m "<message from the task>"`.
- Do NOT use `git add -A` or `git add .`.
- Commit message ends with the two attribution lines only if your Kilo configuration adds them; otherwise nothing extra.

## 6. Progress file
After the commit, edit `doc/fixplan/PROGRESS.md`: find the line for your task id and change `[ ]` to `[x]`, then add under it one line: `done: <commit hash short> — <what test count passes e.g. "42 passed">`. Commit that change with message `progress: task <id>`.

## 7. When stuck (the stop rule)
- If the same test or command fails 3 times after your fixes: STOP. Do not try a 4th approach.
- Write in PROGRESS.md under the task: `BLOCKED: <exact failing command> <last 20 lines of output>`.
- Leave your uncommitted work in place (do not revert) and end the session with a message that says `BLOCKED`.

## 8. Final message format
End the session with exactly these lines, nothing else:
```
TASK <id>: DONE | BLOCKED
Files changed: <list>
Tests: <N passed / failed>
Notes: <one line, or "none">
```
