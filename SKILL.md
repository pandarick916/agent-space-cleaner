---
name: agent-space-cleaner
description: Agent workspace cleanup and file tidy-up. Scans the home directories, user project folders and tool caches of WorkBuddy / DSH / Codex / Claude Code / CodeBuddy across three layers, generates a single-file visual report, lets the user tick items by type, time and risk, and only ever quarantines in a reversible way — permanent deletion happens only after explicit confirmation. Use when the user says AI is eating disk space, the machine is getting slow, C/D drive is full, wants to clear caches / logs / old sessions / old versions / duplicates, asks for a cleanup list, or asks whether a particular folder can be deleted.
---

# File tidy-up (Agent Space Cleaner)

## One line

**See what the agent leaves on the user's computer first, then let the user decide what to clean; quarantine only, never delete by default.**

## Capabilities

| Capability | Output | Modifies data |
|---|---|---|
| Read-only audit | single-file HTML report + `scan.json` | no |
| Cleanup plan | `plan-*.json` (per file, with reason and cost) | no |
| Pre-execution audit | path / existence / link / keep-list checks | no |
| Rehearsal | copy to a drill area, quarantine → restore → hash | no (copies only) |
| Quarantine | `_relic_trash` + manifest | yes (reversible) |
| Permanent purge | delete the quarantine area | yes (irreversible, explicit confirmation required) |

## Path conventions

- `<skill>`: the directory containing this SKILL.md (WorkBuddy substitutes it automatically).
- Output goes to `%USERPROFILE%\AgentSpaceClean\out` by default. Never write into the skill directory. This is also the default when `--outdir` is omitted.
- Script: `<skill>\scripts\relic.py`; template: `<skill>\scripts\template.html`.
- `status` / `restore --latest` / `purge --all` resolve that output directory on their own (they also accept `out\` under the skill directory); the first line of `status` tells you which scan it is reading.
- Running `relic.py` with no subcommand is equivalent to `all`: read-only audit plus report, with the current directory as the project root.

## 1. Read-only audit

```bat
set OUT=%USERPROFILE%\AgentSpaceClean\out
mkdir "%OUT%" 2>nul
python "<skill>\scripts\relic.py" all --workspace "D:\your-project" --outdir "%OUT%" --html "%OUT%\report.html" --fresh
```

Open `report.html` and explain:

1. Total footprint, and the split across home / project / cache.
2. Project asset share — this part is never touched.
3. Four quadrants: top-right keep, top-left archive, bottom-right clearable, bottom-left reclaimable.
4. Each item's delete cost: low / medium / high.
5. If the report header says "N directories could not be read", say up front that **the total is a lower bound**: the real footprint can only be larger. Those directories are usually permission-protected, locked by a running program, or on very long paths.

## 2. Cleanup plan

```bat
:: caches / logs / empty dirs / pycache
python "<skill>\scripts\relic.py" plan --select safe --scan "%OUT%\scan.json" --out "%OUT%\plan.json"

:: project group: backups + duplicates + old versions + stage folders
python "<skill>\scripts\relic.py" plan --select project --scan "%OUT%\scan.json" --out "%OUT%\plan-project.json"
```

Rules:

- `safe`: only rebuildable caches / logs / empty directories / pycache.
- `project`: only old files that have a newer or final version, old backups, confirmed duplicates, and stage folders.
- The latest version, the final version, the currently open `.skp`, and the kept copy of a group never enter a plan.
- If a stage folder or drive-root residue contains source files (.psd / .skp / .blend), models (.safetensors and similar) or documents (.pdf and similar), the whole directory is kept out of the plan and listed under `held_back`; `apply` checks again before executing. This is the hard rule against "moving a whole folder of assets away".
- A plan is JSON, not a delete action.

## 3. Three gates before execution

### Gate 1: audit

```bat
python "<skill>\scripts\relic.py" audit --plan "%OUT%\plan-project.json" --keep "%OUT%\keep-project.json"
```

You must see "all passed". On any conflict, stop — do not edit the plan and force it through.

### Gate 2: rehearsal

```bat
python "<skill>\scripts\relic.py" rehearse --plan "%OUT%\plan-project.json" --max-mb 200
```

You must see `PASS n/n, hashes all equal; originals untouched`.

### Gate 3: explicit user consent

- Show the plan: item count, total size, cost per category.
- Execute only after the user says "execute / go ahead / clean".
- If the user has not said it explicitly, hand over the plan and do nothing.

## 4. Execute the quarantine

```bat
python "<skill>\scripts\relic.py" apply --plan "%OUT%\plan-project.json" --yes
```

- Same volume: rename only. Cross volume: copy → verify → remove.
- Junctions are resolved to their real path.
- Files belonging to a running agent are skipped automatically.
- Every item is written to `manifest-*.json` and can be restored.

## 5. Verify

```bat
python "<skill>\scripts\relic.py" scan --workspace "D:\your-project" --out "%OUT%\scan-after.json"
```

Compare:

- Total size went down.
- The current `.skp` / latest version / final version is still there.
- Zero planned files left behind.
- Every failure or skip has a stated reason.

If `verify.py` is not part of the skill package, reconcile manually using the scan totals before and after plus the keep list.

## 6. Permanent purge

Only when the user explicitly says "empty the quarantine area / PURGE":

```bat
python "<skill>\scripts\relic.py" purge --all --yes
```

- Record free space on C/D before and after.
- Report nominal deleted size and OS-measured freed space separately.
- Purge is irreversible; show the list for confirmation before executing.

## 7. History cleanup (sessions / projects / attachments / traces)

In the "time cleanup" section of the report:

- Threshold: 30 / 90 / 180 / 365 days or custom.
- Scope: everything / sessions / projects / attachments / traces.
- Tick item by item, or "select everything older than X days".
- Download `history-plan.json` and run `apply` as a rehearsal first, then add `--yes`.

Never select everything automatically; the default is nothing selected.

## 8. Troubleshooting

| Symptom | Handling |
|---|---|
| `WinError 17` across volumes | The source is a junction pointing at another volume; the script already uses realpath — confirm version ≥ 1.0 |
| Move failed but the source is still there | This is the intended protection: same volume is rename-only, and a failed move does not copy. Retry later or close the program. |
| Residue after purge | Long paths; clear the quarantine directory with `\\?\` or `rd /s /q` |
| The current file appears in a plan | `audit --keep` should have blocked it. Stop; do not execute. |
| Status shows an old batch | Version ≥ 1.0 sorts by batch name; restart or regenerate the report |
| Report says "N directories could not be read" | No permission / locked / path too long. The total is a lower bound; close the locking program or rerun as administrator — never treat those directories as zero. |
| Ran an audit but it says "no audit yet" | It will list the directories it searched. Check whether `--outdir` is `%USERPROFILE%\AgentSpaceClean\out`, or pass `--scan <scan.json>`. |
| "Plan file / quarantine list / scan data not found" | Wrong path, file moved, or hand-edited. The command prints the next step: rerun `plan` / `all` as instructed — do not hand-edit the JSON. |
| "Not valid JSON" | The file was hand-edited or only half-written. Regenerate it; BOM from Notepad is accepted, but do not save it in another encoding. |
| Exit code 2 | Bad argument or bad file; **no file was touched**. Fix per the message and rerun. |
| Exit code 1 | At least one move / restore / purge failed. Read the listed reason; the originals of failed items are untouched. |

## 9. Safety boundaries

- Never deletes: assets, memory, skills, plugins, login state, system directories, the current working directory.
- No permanent deletion by default; `purge` requires explicit user confirmation.
- No upload, no network; the report is a local single-file HTML.
- When unsure, skip — and write the skip reason into the report.

## Reference

- `references/reliability.md`: incidents B01–B14 and the hard constraints they produced.
- `MARKETING.md`: marketplace listing copy and boundaries. (Not part of the open-source repository.)
