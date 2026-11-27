# PROGRESS (edited by the model after each task; reviewed by the human)

## Baseline (task 0.1 fills this)
- tests passing before any change: 37
- tests failing before any change: none 

## Phase 0 — setup
- [x] 0.1 venv + baseline
  done: baseline — 37 passed
- [x] 0.2 repo cleanup
  done: 871ff0e — 37 passed
- [x] 0.3 pyproject tidy
  done: 22d25bf — 37 passed

## Phase 1 — data safety
- [x] 1.1 move sanitize helpers to utils
  done: e190347 — 39 passed
- [x] 1.2 is_within path guard + manifest removal guard
  done: bbfe15c — 41 passed
- [x] 1.3 safe manual uninstall
  done: 6d22d6d — 42 passed

## Phase 2 — detection & desktop files
- [x] 2.1 AppImage magic detection
  done: 67a5fa6 — 44 passed
- [x] 2.2 remove broken file_lock
  done: f1a395c — 44 passed
- [x] 2.3 find_desktop_file prefers top level
  done: cf66ae9 — 45 passed
- [x] 2.4 DesktopFile strict=False + utf-8
  done: 2261fae — 46 passed
- [x] 2.5 keep Exec arguments, drop TryExec
  done: 5c6af0e — 48 passed

## Phase 3 — manifest identity & update flow
- [x] 3.1 manifest gets id + helpers
  done: 86700e8 — 49 passed
- [x] 3.2 find manifest by link / by desktop path
  done: c124340 — 51 passed
- [x] 3.3 daemon uses link lookup; cancel restores exact link
  done: d912cb7 — 54 passed
- [x] 3.4 update_lock gets expiry
  done: 942c0c7 — 57 passed
- [x] 3.5 update flow: install first, remove old after
  done: 7f63403 — 60 passed
- [x] 3.6 wizard uses new lookups; remove duplicate finder
  done: 0d2c597 — 60 passed

## Phase 4 — install robustness
- [x] 4.1 rollback on failure
  done: c9f1254 — 61 passed
- [x] 4.2 no QThread.terminate; cancel disabled while working
  done: 6cffdef — 61 passed
- [x] 4.3 seen-store: no re-prompt after restart
  done: a6ad392 — 65 passed

## Phase 5 — watcher & daemon
- [x] 5.1 watcher failure is not silent
  done: 184f5d0 — 65 passed
- [x] 5.2 log callback exceptions
  done: 108c29d — 66 passed
- [x] 5.3 serialize wizards + dedupe
  done: d3b7351 — 67 passed
- [x] 5.4 start watching before startup scan; no blocking sleep on loop
  done: bac2f68 — 68 passed
- [x] 5.5 (optional) inotify batching latency
  done: 3b8af59 — 69 passed

## Phase 6 — packaging
- [x] 6.1 service unit as package data + --install-service
  done: 44418ec — 70 passed
- [x] 6.2 Makefile + install.sh + uninstall.sh
  done: 407e323 — 70 passed
- [x] 6.3 display environment check
  done: 879e0b0 — 71 passed

## Phase 7 — security hardening
- [x] 7.1 prefs keyed by content
  done: adfbe41 — 73 passed
- [x] 7.2 mktemp removal
  done: 3c939c6 — 73 passed
- [x] 7.3 extract without executing (extract.py)
  done: 04c4515 — 76 passed
- [x] 7.4 use extract.py everywhere; no chmod before confirmation
  done: 39c4025 — 76 passed

## Phase 8 — docs & cleanup
- [x] 8.1 docs match code
  done: 24fe129 — 76 passed
- [x] 8.2 test gaps
  done: 0004174 — 78 passed

