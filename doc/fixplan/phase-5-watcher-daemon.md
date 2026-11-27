# PHASE 5 — Watcher and daemon reliability

---
## TASK 5.1 — a dead watcher must not exit with status 0

**Allowed files:** `src/app_dir_launcher/watcher.py`, `src/app_dir_launcher/daemon.py`.

Bug: `_inotify_loop` catches `OSError` and `break`s; `start()` returns normally; the daemon exits with code 0 and systemd (`Restart=on-failure`) never restarts it.

Steps:
1. In `watcher.py`, in `_inotify_loop`, replace the final line `except (OSError, asyncio.CancelledError): break` (and its `try` body stays) with:
```python
            except asyncio.CancelledError:
                raise
            except OSError:
                if not self._running:
                    break
                logger.exception('inotify read failed; watcher stopping')
                raise
```
   Make sure the `try:` block above it is unchanged and the new `except` lines are indented to align with `try:`.
2. In `FileWatcher.start`, the existing `except asyncio.CancelledError: pass` stays. (An exception from the task now propagates out of `start()`, out of `asyncio.run`, and the process exits with code 1.)
3. In `daemon.py`, `Daemon.start`, the last line is `await self.watcher.start(self._handle_event)`. Add directly after it:
```python
        if self.running:
            logger.error('File watcher stopped unexpectedly')
            sys.exit(1)
```
Verify: suite and ruff green. (No new test; behavior is covered by review.)
Commit: `fix: watcher failure makes the daemon exit non-zero so systemd restarts it`

---
## TASK 5.2 — log exceptions from callbacks run by the debounce thread

**Allowed files:** `src/app_dir_launcher/watcher.py`, `src/tests/test_watcher.py`.

Bug: `asyncio.run_coroutine_threadsafe(...)` futures are dropped; errors in event handlers vanish.

Steps:
1. Add these two methods to `FileWatcher` (exact), right above `_debounce_loop`:
```python
    def _dispatch(self, path: Path, event_type: str) -> None:
        if not (self._loop and self._callback):
            return
        future = asyncio.run_coroutine_threadsafe(self._callback(path, event_type), self._loop)
        future.add_done_callback(self._log_future_error)

    @staticmethod
    def _log_future_error(future) -> None:
        if future.cancelled():
            return
        exc = future.exception()
        if exc is not None:
            logger.error('Event handler failed: %r', exc, exc_info=exc)
```
2. In `_debounce_loop` there are TWO blocks of the form
```python
                    if self._loop and self._callback:
                        asyncio.run_coroutine_threadsafe(
                            self._callback(file_path, 'deleted'), self._loop
                        )
```
   (and the same with `'created'`). Replace each block with `self._dispatch(file_path, 'deleted')` and `self._dispatch(file_path, 'created')` respectively.
3. Also in `_debounce_loop` move `import time` to the top of `watcher.py` (module imports, alphabetical) and delete the inline import.
4. Test in `test_watcher.py`:
```python
async def test_dispatch_logs_handler_errors(watch_dir: Path, caplog):
    async def boom(path: Path, event_type: str):
        raise RuntimeError('handler exploded')

    watcher = FileWatcher(watch_dir, 30, 0.1, lambda p: False)
    watcher._callback = boom
    watcher._loop = asyncio.get_running_loop()
    watcher._dispatch(watch_dir / 'x', 'created')
    await asyncio.sleep(0.2)
    assert 'handler exploded' in caplog.text
```
Verify: suite and ruff green.
Commit: `fix: log errors raised by watcher event handlers`

---
## TASK 5.3 — one wizard at a time, no duplicate handling

**Allowed files:** `src/app_dir_launcher/daemon.py`, `src/tests/test_daemon.py`.

Bug: two dropped AppImages open two wizards at once; the same file can be handled twice (startup scan + debounce thread).

Steps:
1. In `Daemon.__init__` add:
```python
        self._wizard_lock = asyncio.Lock()
        self._in_flight: set[Path] = set()
```
2. Rename the current `_handle_event` to `_handle_event_unlocked` (keep its body), and add this new method above it (exact):
```python
    async def _handle_event(self, path: Path, event_type: str) -> None:
        """Serialize events: one wizard at a time, and never the same path twice at once."""
        key = path
        if key in self._in_flight:
            logger.debug('Already handling %s', path)
            return
        self._in_flight.add(key)
        try:
            async with self._wizard_lock:
                await self._handle_event_unlocked(path, event_type)
        finally:
            self._in_flight.discard(key)
```
3. Test (add to `test_daemon.py`):
```python
async def test_events_are_serialized(config: Config):
    import asyncio

    daemon = Daemon(config, test_mode=True)
    running = 0
    max_running = 0

    async def fake_wizard(path: Path):
        nonlocal running, max_running
        running += 1
        max_running = max(max_running, running)
        await asyncio.sleep(0.05)
        running -= 1

    daemon._spawn_install_wizard = fake_wizard
    files = []
    for i in range(3):
        f = config.watch_dir / f'app{i}.AppImage'
        f.write_text(str(i))
        files.append(f)

    await asyncio.gather(*(daemon._handle_event(f, 'created') for f in files))
    assert max_running == 1
```
Verify: suite and ruff green.
Commit: `fix: serialize wizard launches and de-duplicate in-flight events`

---
## TASK 5.4 — watch first, then scan; no blocking sleep on the event loop

**Read first / Allowed files:** `src/app_dir_launcher/watcher.py`, `src/app_dir_launcher/daemon.py`, `src/tests/test_watcher.py`.

Bug: at startup, `scan_once` runs (and awaits wizards, and blocks the loop with `time.sleep`) BEFORE the inotify watch exists, so files dropped meanwhile are missed.

Steps:
1. In `watcher.py` `scan_once`, DELETE these three lines at the start of the method:
```python
        self._stop_debounce.set()
        if self._debounce_thread and self._debounce_thread.is_alive():
            self._debounce_thread.join(timeout=5)
```
2. In `watcher.py` `_process_pending`, replace the line
`if wait_for_stable_size(path, interval=0.5, stable_duration=self.debounce_seconds):`
with
```python
                stable = await asyncio.get_running_loop().run_in_executor(
                    None, wait_for_stable_size, path, 0.5, self.debounce_seconds
                )
                if stable:
```
   (and keep the two indented lines below it that append to `ready` and pop from `_pending_files`).
3. In `daemon.py` `Daemon.start`, replace the last two awaits
```python
        await self.watcher.scan_once(self._handle_event)
        await self.watcher.start(self._handle_event)
        if self.running:  # (added in task 5.1)
```
   with:
```python
        watcher_task = asyncio.create_task(self.watcher.start(self._handle_event))
        await asyncio.sleep(0)  # let the watcher register its inotify watch first
        await self.watcher.scan_once(self._handle_event)
        await watcher_task
        if self.running:  # (added in task 5.1)
```
   Keep the 5.1 lines that follow exactly as they are.
4. Run the whole suite. The watcher tests that call `scan_once` directly must still pass unchanged. If a test fails because it relied on `scan_once` stopping the debounce thread, STOP with BLOCKED (do not edit the test).
5. Add a test to `test_watcher.py`:
```python
async def test_process_pending_does_not_block_loop(watch_dir: Path):
    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            await asyncio.sleep(0.05)
            ticks += 1

    async def callback(path: Path, event_type: str):
        pass

    f = watch_dir / 'a.AppImage'
    f.write_text('x')
    watcher = FileWatcher(watch_dir, 30, 0.6, lambda p: False)
    task = asyncio.create_task(ticker())
    await watcher.scan_once(callback)
    task.cancel()
    assert ticks >= 3  # the loop kept running during the 0.6s stability wait
```
Verify: suite and ruff green.
Commit: `fix: start watching before the startup scan and keep the event loop free`

---
## TASK 5.5 (OPTIONAL — skip if anything is unclear) — inotify events are delivered late

**Allowed files:** `src/app_dir_launcher/watcher.py`, `src/tests/test_watcher_inotify.py` (NEW).

Suspicion: `_read_inotify_events` collects events in a list and only returns when `event_gen` ends (after 1 s with no events), so a steady stream of events delays everything.

Steps:
1. Write the test FIRST (`test_watcher_inotify.py`), it uses the real inotify of the machine:
```python
"""Real inotify smoke test (Linux only)."""

import asyncio
import time
from pathlib import Path

import pytest

from app_dir_launcher.watcher import FileWatcher


async def test_new_appimage_is_reported_quickly(tmp_path: Path):
    watch = tmp_path / 'watch'
    watch.mkdir()
    seen: list[tuple[str, str]] = []

    async def callback(path: Path, event_type: str):
        seen.append((path.name, event_type))

    watcher = FileWatcher(watch, 30, 0.2, lambda p: False)
    task = asyncio.create_task(watcher.start(callback))
    try:
        await asyncio.sleep(0.3)
        start = time.monotonic()
        (watch / 'x.AppImage').write_text('data')
        while not seen and time.monotonic() - start < 6:
            await asyncio.sleep(0.1)
        assert ('x.AppImage', 'created') in seen
        assert time.monotonic() - start < 4
    finally:
        await watcher.stop()
        task.cancel()
```
2. Run it BEFORE changing the code. If it PASSES, change nothing, write `NOTE: 5.5 not needed, test passes` in PROGRESS.md, commit only the test (`test: real inotify smoke test`), mark the task done.
3. If it FAILS: in `_read_inotify_events` change
`for event in self._inotify.event_gen(yield_nones=False, timeout_s=1.0):` and the body so that it becomes:
```python
        for event in self._inotify.event_gen(yield_nones=True, timeout_s=1.0):
            if event is None:
                break  # nothing more pending right now: deliver what we have
            _, mask, _, name = event
```
   keeping the rest of the loop body (starting at `if not name:`) unchanged. Run the test again.
4. If it still fails or errors with something about the `inotify` library: revert your change to `watcher.py` (`git checkout -- src/app_dir_launcher/watcher.py` is the ONE allowed use of checkout in this task), write BLOCKED with the output.
Commit: `fix: deliver inotify events promptly` (or the test-only message from step 2).
