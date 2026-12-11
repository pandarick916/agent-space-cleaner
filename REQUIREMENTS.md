# Requirements

| Item | Requirement |
|---|---|
| OS | Windows 10 / 11 (this version is Windows-only) |
| WorkBuddy | 5.9+ (expert / skill mechanism) |
| Python | 3.9+, 3.11 recommended; standard library only |
| Permissions | Read/write on the selected workspace, agent home directories and tool caches; quarantining moves files |
| Network | Not required; report, scan and quarantine are entirely local |
| Disk | Quarantining frees nothing; space is released only after the quarantine area is purged |
| Scan time | A typical 15–20 GB home plus a 50 GB project takes about 12–15 s (SSD; actual time depends on file count) |

## Not supported

- macOS / Linux: path, junction and drive-letter semantics differ; not adapted.
- System directories that need administrator rights: skipped by default, never attempt escalation.
- Files locked by a running process: skipped with a stated reason, never force-deleted.
