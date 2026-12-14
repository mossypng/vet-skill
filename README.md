# vet-skill

A Claude Code skill that security-reviews a third-party skill **before** you install it. Give it a zip file, a GitHub link or a skill-directory page. It fetches the files into a scratch folder, scans them, reads every file, and writes a plain-English report with one verdict: **Safe to install**, **Install with care** or **Do not install**. It installs only after you say yes.

## Why

A skill is instructions written by a stranger that Claude will later follow, and some parts of a skill can act as soon as it loads (for example, load-time shell commands). This skill reviews skills where nothing can run, and it never runs anything from the skill under review.

## What it checks

- Load-time shell commands, frontmatter fields such as `allowed-tools` and `hooks`, and bundled scripts
- Invisible and text-direction characters, look-alike letters, hidden comments and encoded blobs
- Network calls, sensitive paths, package installs and phrases that try to steer Claude
- Whether a download matches the author's GitHub original, byte for byte
- Provenance: author, repo age, stars, licence and recent changes
- Fit with your setup: name clashes, overlapping skills and how broadly it triggers

## Install

Copy this folder to `~/.claude/skills/vet-skill/`. It runs only when you type the command, because `disable-model-invocation: true` stops Claude from starting it on its own.

## Use

```
/vet-skill <zip path | GitHub link | skill page link> [extra notes]
```

## Requirements

- Python 3 (standard library only)
- Optional: the GitHub CLI (`gh`), signed in. It raises GitHub's lookup limit from 60 to 5,000 an hour. The scripts call `gh` and never read your sign-in themselves.

## Scripts

| Script | What it does |
| --- | --- |
| `scripts/fetch_github.py` | Looks at a GitHub link, classifies it and downloads one skill folder pinned to a commit. Skips file names that could escape the folder on Windows. |
| `scripts/inspect_archive.py` | Fingerprints a zip and extracts only ordinary files, skipping unsafe paths, symlinks and zip bombs. |
| `scripts/scan_skill.py` | Flags hidden content and risky patterns. It reads files as data only. |
| `scripts/compare_dirs.py` | Compares two folders file by file. |

All scripts are meant to be run with `python -I` (isolated mode), from this skill's own folder.

## Limits

This is a careful review aid, not a guarantee. The scans find leads, Claude judges intent, and the report always lists what was not verified.

## Licence

MIT. See [LICENSE](LICENSE). The version history is in [CHANGELOG.md](CHANGELOG.md).
