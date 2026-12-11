# Agent Space Cleaner

**See what AI agents leave on your Windows machine, sort it into four risk buckets, tick what goes, and quarantine instead of deleting.**

A single-file local Python script plus a one-page HTML report. No network, no upload, no "one-click delete".

![Overview](docs/screenshots/01-overview.png)

---

## The problem

WorkBuddy, DSH, Codex, Claude Code, CodeBuddy — run any of them for a few months and your disk fills up with three layers of residue:

- **Home** — sessions, workspaces, attachments, call chains, caches, logs, skills, plugins
- **Project** — assets, intermediate copies, old versions, auto-backups, stage folders, build output
- **Tool caches** — npm / pip / Playwright / Chromium / misc

Typical cleanup tools merge all three into a single "you can free 20 GB". But inside those 20 GB sit your videos, models and design sources — and the one version of a file the project needs to open.

**This tool isolates the "do not touch" part first, then talks about what's left.**

---

## How it works

```
read-only audit → four-quadrant plan → audit → rehearse → quarantine → verify → (you confirm) purge
   untouched        proposals only     no change   copies only   reversible         permanent
```

| Stage | Output | Touches data |
|---|---|---|
| Read-only audit | `report.html` + `scan.json` | no |
| Cleanup plan | `plan-*.json` (per file, with reason and cost) | no |
| Pre-execution audit | path / existence / link / keep-list conflict checks | no |
| Rehearsal | copy to a drill area, quarantine → restore → hash compare | no (copies only) |
| Quarantine | `_relic_trash` + `manifest-*.json` | yes (reversible, per item) |
| Verify | `scan-after.json` reconciliation | no |
| Purge | delete the quarantine area | yes (irreversible, explicit confirm) |

---

## Three design principles

**1. No one-click cleanup.**
A one-click button means the software bets on your behalf — and on the question "can this file be deleted", nobody is entitled to bet for you.

**2. Some things you can't tick.**
Latest version, final version, the `.skp` currently open, the kept copy of a group, the current working directory, system folders, login state — these never enter the plan. Not because you're trusted to skip them, but because they were never in the list.

**3. The irreversible step stays with you.**
`apply` only moves files into a quarantine area. `purge` requires an explicit `--yes` or a typed `PURGE`.

---

## Supported agents

| Agent | Home directories scanned |
|---|---|
| WorkBuddy | `~/.workbuddy`, `~/.workbuddy-ai` |
| DSH | `~/.dsh` |
| Codex | `~/.codex` |
| Claude Code | `~/.claude` |
| CodeBuddy | `~/.codebuddy`, `~/.codebuddycn` |

`.cursor` and `.aider` are detected and skipped, but get no dedicated profile. The tool-cache layer (npm / pip / Playwright / Chromium) is agent-agnostic and covered for any client.

---

## Quick start

Requirements: **Windows 10 / 11**, **Python 3.9+**, standard library only — nothing to `pip install`.

```bat
:: 1) Read-only audit (project root defaults to the current directory)
python scripts\relic.py all --workspace "D:\your-project" --outdir "%USERPROFILE%\AgentSpaceClean\out" --html "%USERPROFILE%\AgentSpaceClean\out\report.html" --fresh

:: 2) Open the report and decide for yourself
start "" "%USERPROFILE%\AgentSpaceClean\out\report.html"
```

Both steps are read-only. The report is a single local HTML file.

> **Note on language:** the documentation is English, but the generated report and the CLI output are currently in Chinese. An English UI is not implemented yet.

---

## Commands

```bat
:: Plans (caches / logs / empty dirs / pycache)
python scripts\relic.py plan --select safe    --scan out\scan.json --out out\plan-safe.json

:: Plans (old backups / confirmed duplicates / old versions / stage folders)
python scripts\relic.py plan --select project --scan out\scan.json --out out\plan-project.json

:: Three gates before anything moves: audit → rehearsal → your approval
python scripts\relic.py audit    --plan out\plan-project.json --keep out\keep-project.json
python scripts\relic.py rehearse --plan out\plan-project.json --max-mb 200

:: Quarantine (move only, never delete)
python scripts\relic.py apply --plan out\plan-project.json --yes

:: Verify by rescanning
python scripts\relic.py scan --workspace "D:\your-project" --out out\scan-after.json

:: Inspect / restore / permanent purge
python scripts\relic.py status
python scripts\relic.py restore --latest
python scripts\relic.py purge --all --yes
```

---

## Safety boundaries

- **Never touches**: assets, memory, skills, plugins, login state, system folders, the current working directory
- **Never deletes by default**: `apply` only quarantines; only `purge` destroys
- **Never bets for you**: uncertain items are skipped and the reason is written into the report
- **No network, no upload**: the report is generated locally as a single HTML file
- **Same-volume moves are renames only**: cross-volume uses copy → verify → remove; directories are never copy-then-delete
- **Junctions resolve to real paths**: `C:\Users\x\.workbuddy` may physically live on `D:`

---

## Known limits

- Windows only; macOS / Linux are not supported (path, junction and drive-letter semantics differ)
- Directories that can't be read (no permission, locked, path too long) are excluded — **the reported total is a lower bound, not the whole picture**
- History scanning stops at first-level session / project / attachment items, not individual attachments inside a session
- `purge` is not reversible; the manifest is shown for confirmation before execution
- Nominal deleted size and OS-measured freed space are reported separately and never substituted for one another

---

## Reliability

Fourteen real incidents and the hard constraints they produced are documented in [`references/reliability.md`](references/reliability.md): cross-volume junctions, locked-file copy residue, runaway history scans, tampered manifests, keep-list items slipping into plans, long-path purge residue.

**Every safety rule in this repo was paid for by an incident, not invented up front.**

Each entry records the symptom, the root cause, the fix and the regression test that now guards it. If you are changing the move, keep-list or purge logic, read it first.

---

## Screenshots

| Four quadrants | Time filter | Pipeline |
|---|---|---|
| ![Quadrants](docs/screenshots/02-quadrant.png) | ![History](docs/screenshots/03-history.png) | ![Safety](docs/screenshots/04-safety.png) |

---

## License

MIT — see [LICENSE](LICENSE).

Provided "as is", without warranty of any kind. **Back up before you clean.**
