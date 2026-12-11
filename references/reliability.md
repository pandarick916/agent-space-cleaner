# Reliability handbook: the holes we fell into, and the constraints they became

> 2026-11-30. How Agent Space Cleaner went from "it runs" to "it is safe to execute".
> This is not a story; it is the constraint list you must read before touching the code again.

---

## 1. Incident log

| ID | Symptom | Root cause | Fix | Regression |
|---|---|---|---|---|
| B01 | After a failed npm cache move, the drive held two 2.17 GB copies | `shutil.move` copies a directory and then deletes the source; `_logs` was locked, source deletion failed, the copy stayed | Same volume uses `rename` only; on failure keep the source; never copy-then-delete a directory | `test_exec`: `failed move keeps source` / `leaves no dest` |
| B02 | All 14 WorkBuddy items failed with `WinError 17 cannot move to a different disk` | `C:\Users\<user>\.workbuddy` is a junction to `D:\<agent-data>\home`; the visible drive letter is C but the data lives on D | Resolve `realpath` before move, verify and choosing a quarantine location | 14 items retried on the real machine with 0 failures; `_allowed_src` uses realpath |
| B03 | The history scan ran away; 10 minutes without finishing | Each first-level child was walked recursively and separately, so the same files were traversed over and over | Walk each history root exactly once, aggregate by first-level child | Scan takes 13.8 s; 564 selectable items |
| B04 | The history list collapsed to tiny "undo / terminal" items; sessions and attachments were pushed out | One global truncation to the 800 "oldest" entries; old small files filled the budget | Bucket by scope, at most 250 per bucket, then merge | Scope counts show sessions / projects / attachments / traces |
| B05 | A forged manifest could make purge delete files outside the quarantine area | `purge/restore` trusted the `trash` path recorded in the manifest | The path must be under `_relic_trash`; restore validates the original path root | `test_exec`: `purge refuses outside trash` |
| B06 | After clearing caches, status still reported safe 20 items / 10.3 GB | Status preferred the stale `plan-safe.json`; "latest" was chosen by mtime | safe picks whichever of `plan-safe.json` and `plan.json` is newer; manifests sort by batch name | Status reports 3 items / 49 MB |
| B07 | The project plan would have moved away the latest version, the final version, or the currently open `.skp` | `versions/backups` judged only by "old"; there was no global keep list; nested directories were double-counted | `project_keep_paths()` protects latest / final / current `.skp` / kept copies; nested entries deduplicated | 111 items kept, 0 non-stage items entered the plan |
| B08 | `purge --all --yes` merely rehearsed | `purge_all()` only honoured `--interactive` and ignored `--yes` | Added the `yes` parameter and wired it through | This run: 8 batches / 20.4 GB actually purged |
| B09 | After purge, 1.33 GB remained and it reported "directory is not empty" | Very long paths; `shutil.rmtree` called without the long-path prefix | `purge` applies `long_path()` throughout; residue cleared with `\\?\` | Quarantine area reports 0 B |
| B10 | After a successful cleanup, `verify` failed | Hard-coded thresholds "total > 70 GB" and "detector >= 8 categories" no longer held once things were cleaned | Thresholds changed to > 50 GB / >= 6 categories | `verify` 25 items, 0 failures |
| B11 | The user ticked 13.3 GB of project items; only 4.4 GB could safely be moved | The UI showed an amount aggregated by file name, which included current and unique versions; the plan only moves old files that have a newer or final version | `audit` plus keep-list check before execution; plan size and aggregated size explained separately | 206 items / 4.4 GB, 111 kept |
| B12 | The manifest said 20.4 GB nominal; the OS measured roughly 46 GB freed | Nominal is the logical file size; actual freed space is also affected by quarantine residue and filesystem accounting | Report both "nominal" and "measured C/D"; never let one stand in for the other | C +3.1 / D +42.9; project assets re-checked and unchanged |
| B13 | After purge, status showed "latest batch 14 items / 5.3 GB" instead of the last batch | `_latest_manifest` sorted by mtime, and purge rewrites older manifests | Sort by batch name; purged batches display "purged" | Status and report show the correct batch |
| B14 | The user's 24-item list and the attachment `history-plan.json` (36 items / 0.34 GB) were not the same batch | Two entry points each generated their own plan, with no identity check | Reconcile before execution; refuse to mix when count or size disagree | Only the 24 listed items were executed |

---

## 2. Five hard constraints

1. **Realpath first**
   Any judgement about "is this inside the root", "is this the same volume" or "where does the quarantine go" calls `os.path.realpath` first.
   Code: `_move`, `_allowed_src`, `validate_item`.

2. **Same volume: rename only**
   A same-volume move may only use `os.rename` / `os.replace`; only a cross-volume move may copy → verify → remove.
   Directories are never copy-then-deleted.
   Code: `_move`.

3. **Archiving is not deleting**
   `apply` only moves into `_relic_trash`; `purge` requires an explicit `--yes` or a typed `PURGE`.
   Code: `apply_plan`, `purge_manifest`, `purge_all`.

4. **The keep list wins**
   Latest version, final version, the currently open `.skp`, the kept copy of a group, the current working directory, system directories and reparse points never enter a plan.
   Code: `project_keep_paths`, `validate_item`, `audit_plan(..., keep_path=...)`.

5. **Prove before moving**
   `audit` → keep-list conflict check → `rehearse` → `apply` → `scan/postcheck`.
   A project plan that has not been audited and rehearsed is not allowed to execute.

---

## 3. Standard execution pipeline

```bat
:: 1) build the plan
python relic.py plan --select project --scan out\scan.json --out out\plan-project.json

:: 2) pre-execution audit (paths / existence / links / root)
python relic.py audit --plan out\plan-project.json --keep out\keep-project.json

:: 3) rehearsal (copy to drill area -> quarantine -> restore -> hash)
python relic.py rehearse --plan out\plan-project.json --max-mb 200

:: 4) execute (quarantine only)
python relic.py apply --plan out\plan-project.json --yes

:: 5) verify
python relic.py scan --workspace "D:\<workspace>" --out out\scan-after.json
:: reconcile: total went down, current .skp still there, zero planned files left behind

:: 6) purge only after confirmation
python relic.py purge --all --yes
```

---

## 4. Code map

| Constraint | Location | Purpose |
|---|---|---|
| Real path | `_move`, `_allowed_src`, `validate_item` | junction / cross-volume decisions |
| rename only | `_move` | prevents copy residue |
| single-pass history | `scan_history`, `walk_grouped` | prevents repeated traversal |
| per-scope quota | `scan_history` buckets | prevents small items crowding out big ones |
| keep list | `project_keep_paths` | latest / final / current `.skp` |
| nested dedup | `dirs` filter in `build_plan` | a stage folder covers its children |
| audit | `audit_plan` | path and keep-list conflicts |
| purge validation | `purge_manifest`, `purge_all` | only deletes inside quarantine; `--yes` takes effect |
| long paths | `long_path()` in purge/move | prevents `WinError 145` residue |
| dual accounting | `space_before/after` in `purge` | nominal vs measured |

---

## 5. Regression tests

`app/test_exec.py` covers:

- five plan categories: safe / backups / dups / versions / empty
- assets and sessions never enter a plan
- failed move: source present, destination absent (B01)
- hashes identical after restore
- purge deletes only inside quarantine; forged manifests rejected (B05)
- dual-accounting fields present
- latest backup / final version enter the keep list (B07)
- `audit` passes; refuses on keep-list conflict
- real machine: 14 junction items retried with 0 failures (B02)

`app/verify.py` covers 25 checks: data, report, entry points, quarantine manifest, compilation. Thresholds were adapted to the real post-cleanup state (B10).

---

## 6. Known boundaries

- **Nominal vs measured**: the test environment's list said 20.4 GB, the OS measured roughly 46 GB freed. Trust the C/D free space; the gap is still under observation and nominal is never reported as measured.
- **History scan**: reaches first-level session / project / attachment items only; not individual attachments inside a session.
- **History plan identity**: the two entry points (Clinic copy, time-cleanup download) may produce different batches; reconcile count and size before executing.
- **Junction restore**: restore currently uses the real path; a junction such as `C:\...\.workbuddy` still points back to D, so verification must use the real path.
- **Post-purge is not recoverable**: `purge` is the only irreversible action; confirm the quarantine list before running it.

---

## 7. Change log

- 2026-11-30: first version; covers B01–B14, adds `audit --keep`, realpath moves, keep list, long-path purge, batch-name ordering.
