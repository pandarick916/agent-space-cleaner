# Data and privacy

- **No upload, no network.** Scanning, reporting, quarantining and purging all happen on the local machine.
- The report is a single local HTML file with file paths, sizes and timestamps embedded. **Check the paths for anything private before sharing a report.**
- File contents are never read — only size, timestamp and path. Byte-by-byte comparison happens only for "confirmed duplicate" candidates.
- Chat content is not read and no database is parsed; everything is aggregated by file and directory.
- Purging the quarantine area is permanent deletion and requires explicit user confirmation before it runs.
- Uninstalling the expert does not delete generated reports or quarantine areas; remove them manually.
