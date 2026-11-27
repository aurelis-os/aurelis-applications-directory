# PHASE 2 — AppImage detection and .desktop handling

---
## TASK 2.1 — fix AppImage magic-byte detection

**Read first / Allowed files:** `src/app_dir_launcher/utils.py`, `src/tests/test_utils.py`.

Bug: `is_appimage` compares the first 4 bytes with `b'AI\x02\x00'`. Real AppImages are ELF files (start with `\x7fELF`) and carry the marker `AI` + type byte (1 or 2) at byte offset 8.

Steps:
1. In `utils.py` replace the whole `is_appimage` function with exactly:
```python
def is_appimage(file_path: Path) -> bool:
    """Check if a file is an AppImage.

    True for a `.appimage` extension (any case), or for an ELF file whose bytes 8..10 are
    `AI` followed by type 1 or 2 (the AppImage magic).
    """
    if file_path.suffix.lower() == '.appimage':
        return True

    try:
        if not file_path.is_file():
            return False
        with open(file_path, 'rb') as f:
            head = f.read(11)
    except OSError:
        return False

    return len(head) == 11 and head[:4] == b'\x7fELF' and head[8:10] == b'AI' and head[10] in (1, 2)
```
   Note: the "must be executable" requirement is intentionally removed (downloaded AppImages are usually not executable).
2. Add tests to `test_utils.py` (import `is_appimage`):
```python
def test_is_appimage_magic_without_extension(tmp_path: Path):
    f = tmp_path / 'noext'
    f.write_bytes(b'\x7fELF\x02\x01\x01\x00AI\x02' + b'\x00' * 64)
    assert is_appimage(f) is True


def test_is_appimage_rejects_plain_elf_and_text(tmp_path: Path):
    elf = tmp_path / 'plain'
    elf.write_bytes(b'\x7fELF\x02\x01\x01\x00' + b'\x00' * 64)
    text = tmp_path / 'text'
    text.write_text('hello')
    assert is_appimage(elf) is False
    assert is_appimage(text) is False
    assert is_appimage(tmp_path / 'missing') is False
```
3. If an existing test now fails because it relied on the old executable check (for example a test about non-executable files), do NOT delete it: change only the single assertion that contradicts the new rule and add a one-line comment `# no longer requires +x`. List the test name in PROGRESS.md as `NOTE:`.
Verify: suite green (apart from baseline failures), ruff clean.
Commit: `fix: detect AppImages by ELF + AI magic at offset 8`

---
## TASK 2.2 — remove the broken `file_lock`

**Read first / Allowed files:** `src/app_dir_launcher/utils.py`, tests that mention it.

Bug: `file_lock` deletes the lock file even when it did not acquire the lock, and can yield twice. The project already uses `single_instance.py` (socket) for locking.

Steps:
1. `grep -rn "file_lock" src/` — list all uses.
2. If the ONLY uses are the definition in `utils.py` (and possibly the `fcntl` import, plus tests of it): delete the `file_lock` function and its `@contextmanager`; delete the `import fcntl` and `from contextlib import contextmanager` lines IF ruff reports them unused (run `ruff check src`). Delete tests that exist only to test `file_lock` (this is the ONE allowed test deletion; say so in PROGRESS.md).
3. If something else in `src/app_dir_launcher/` (not tests) calls `file_lock`: STOP, write `BLOCKED: file_lock is used by <file>` in PROGRESS.md.
Verify: `grep -rn "file_lock" src/` prints nothing; suite and ruff green.
Commit: `fix: remove unused broken file_lock`

---
## TASK 2.3 — find_desktop_file prefers the top-level file

**Read first / Allowed files:** `src/app_dir_launcher/utils.py`, `src/tests/test_utils.py`.

Bug: it returns the first `*.desktop` found recursively, which can be a nested, unrelated file. The AppImage standard puts the app's `.desktop` at the top level.

Steps:
1. Replace `find_desktop_file` with exactly:
```python
def find_desktop_file(root: Path) -> Path | None:
    """Find the application's .desktop file. Prefer the top level, then search recursively."""
    top_level = sorted(p for p in root.glob('*.desktop') if p.is_file())
    if top_level:
        return top_level[0]
    nested = sorted(p for p in root.rglob('*.desktop') if p.is_file())
    return nested[0] if nested else None
```
2. Add to `test_utils.py` (there may already be a `find_desktop_file` test; do not touch it):
```python
def test_find_desktop_file_prefers_top_level(tmp_path: Path):
    nested = tmp_path / 'usr' / 'share' / 'applications'
    nested.mkdir(parents=True)
    (nested / 'aaa-other.desktop').write_text('[Desktop Entry]\n')
    (tmp_path / 'zzz-main.desktop').write_text('[Desktop Entry]\n')
    assert find_desktop_file(tmp_path) == tmp_path / 'zzz-main.desktop'
```
Verify: suite and ruff green.
Commit: `fix: prefer top-level .desktop file`

---
## TASK 2.4 — DesktopFile parser robustness

**Read first / Allowed files:** `src/app_dir_launcher/desktop.py`, `src/tests/test_desktop.py`.

Bugs: strict `configparser` raises on duplicate keys in real-world files; files are read/written with the locale encoding (breaks non-ASCII names under a C locale).

Steps (exact edits in `desktop.py`):
1. In `DesktopFile.__init__` change
`self.parser = configparser.ConfigParser(interpolation=None)` to
`self.parser = configparser.ConfigParser(interpolation=None, strict=False)`.
2. In `parse`, change `desktop.parser.read(path)` to `desktop.parser.read(path, encoding='utf-8')`.
3. In `write`, change `with target.open('w') as f:` to `with target.open('w', encoding='utf-8') as f:`.
4. Add tests to `test_desktop.py` (add `from app_dir_launcher.desktop import DesktopFile` if not imported):
```python
def test_parse_duplicate_keys_and_unicode(tmp_path):
    p = tmp_path / 'a.desktop'
    p.write_text(
        '[Desktop Entry]\nName=Café\nExec=a\nExec=b\n', encoding='utf-8'
    )
    d = DesktopFile.parse(p)
    assert d.get_name() == 'Café'
    assert d.get_exec() == 'b'  # last duplicate wins with strict=False
```
Verify: suite and ruff green.
Commit: `fix: tolerant, utf-8 desktop file parsing`

---
## TASK 2.5 — keep Exec arguments, drop TryExec

**Read first / Allowed files:** `src/app_dir_launcher/desktop.py`, `src/tests/test_desktop.py`, `src/app_dir_launcher/operations.py` (read only; do NOT edit).

Bug: the installer replaces the whole `Exec=` line with `.../AppRun`, losing arguments like `--no-sandbox` and the field codes `%U`/`%F` (so "Open with" cannot pass files). `TryExec` and `[Desktop Action ...]` blocks keep stale relative commands.

Design (already decided): only the FIRST token of `Exec` (the program) is replaced by the absolute `AppRun` path; every following token stays.

Steps:
1. In `desktop.py` add `import shlex` at the top (alphabetical among imports).
2. Add this module-level helper above `class DesktopFile` (exact code):
```python
def _quote_exec_token(token: str) -> str:
    """Quote one token of an Exec= line if needed. Field codes like %U stay unquoted."""
    if token and not any(c in token for c in ' \t\n"\'\\<>~|&;$*?#()`'):
        return token
    escaped = token.replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`')
    escaped = escaped.replace('$', '\\$')
    return f'"{escaped}"'


def rewrite_exec(original: str | None, program: str) -> str:
    """Replace the program (first token) of an Exec value with `program`, keep the arguments."""
    program = program.replace('%', '%%')
    try:
        tokens = shlex.split(original) if original else []
    except ValueError:
        tokens = []
    rest = tokens[1:]
    return ' '.join([_quote_exec_token(program), *(_quote_exec_token(t) for t in rest)])
```
   (Field codes such as `%U` contain no special characters, so `_quote_exec_token('%U')` returns `%U`.)
3. Replace `DesktopFile.set_exec` and `DesktopFile.update_exec_icon` with exactly:
```python
    def set_exec(self, exec_path: str) -> None:
        """Point Exec at `exec_path`, keeping the original arguments."""
        self._set('Exec', rewrite_exec(self.get_exec(), exec_path))

    def update_exec_icon(self, exec_path: str, icon_path: str) -> None:
        self.set_exec(exec_path)
        self.set_icon(icon_path)
        self.parser.remove_option('Desktop Entry', 'TryExec')
        for section in self.parser.sections():
            if section.startswith('Desktop Action ') and self.parser.has_option(section, 'Exec'):
                self.parser[section]['Exec'] = rewrite_exec(
                    self.parser[section]['Exec'], exec_path
                )
```
4. Tests in `test_desktop.py`:
```python
def test_update_exec_keeps_arguments_and_drops_tryexec(tmp_path):
    p = tmp_path / 'a.desktop'
    p.write_text(
        '[Desktop Entry]\nName=A\nExec=myapp --no-sandbox %U\nTryExec=myapp\nIcon=a\n'
        '[Desktop Action new]\nName=New\nExec=myapp --new\n',
        encoding='utf-8',
    )
    d = DesktopFile.parse(p)
    d.update_exec_icon('/opt/My Apps/AppRun', '/opt/icon.png')
    assert d.get_exec() == '"/opt/My Apps/AppRun" --no-sandbox %U'
    assert d.get_icon() == '/opt/icon.png'
    assert not d.parser.has_option('Desktop Entry', 'TryExec')
    assert d.parser['Desktop Action new']['Exec'] == '"/opt/My Apps/AppRun" --new'


def test_update_exec_plain_path(tmp_path):
    p = tmp_path / 'a.desktop'
    p.write_text('[Desktop Entry]\nName=A\nExec=AppRun\n', encoding='utf-8')
    d = DesktopFile.parse(p)
    d.update_exec_icon('/opt/x/AppRun', '')
    assert d.get_exec() == '/opt/x/AppRun'
```
5. Existing tests that assert the old `set_exec` quoting (e.g. a path with a space becomes `"..."`) should still pass. If one asserts a different exact string, change ONLY that expectation to the new behavior and list it under `NOTE:` in PROGRESS.md.
Verify: suite and ruff green.
Commit: `fix: preserve Exec arguments and field codes when rewriting launcher`
