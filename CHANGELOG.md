# Changelog: vet-skill

## 1.0.1: released 14/12/2026
Prepared for publishing to a public GitHub repo, after a privacy and security sweep.
- **Security fix in `fetch_github.py`:** file names from GitHub could escape the review folder on Windows. Git allows backslashes (`..\..\x`), drive letters (`C:`) and device names (`NUL`) in names, and Windows reads these as paths. So a hostile repo could have written files outside the scratchpad, including into `~/.claude/skills`. A new `safe_target` check now skips such names, both when listing (flagged `[HIGH]`) and right before each file is written. This also covers single-file `blob` downloads.
- **Wording:** the instructions now speak of "the user" rather than a named person. Mentions of a personal protected file and a personal backup setup are removed. Language and date style now follow the user's own preferences instead of being fixed in the skill.
- Added `README.md`, an MIT `LICENSE` and a `.gitignore`.
- No change to how reviews work.

## 1.0.0: released 14/12/2026
- First version. Turns the manual reviews of Better Colors and Break UI (14/12/2026) into a repeatable /vet-skill command.
- Runs only from the slash command (`disable-model-invocation: true`).
- Bundled scripts so every review runs the same checks: `inspect_archive.py` (safe unzip and fingerprint), `scan_skill.py` (hidden characters, load-time shell commands, frontmatter fields, risky patterns), `fetch_github.py` (commit-pinned download and repo details), `compare_dirs.py` (byte-for-byte comparison).
- Any GitHub link works: whole repo, folder or single file. The fetcher looks before downloading, summarises large repos, lists every skill inside with its description and a commit-pinned link, and classifies the link (single skill, skill collection, app that only contains skills, not a skill, plugin). It only ever downloads a single skill folder, and explains GitHub's hourly lookup limit and missing repos in plain words. Tested on a 5,800-file app repo, a 22-skill collection and links to single files.
- Tested against seven varied repos (14/12/2026): a template kit, a subagent pack, a plugin with hooks and its own program, a 10,700-file tool, a 27 MB single-skill repo, an MCP server and a 17-skill collection. Fixes from that round:
  - New link kinds `contains-skills` and `plugin-skill`, and a `LOOKS LIKE` hint that names what a non-skill repo is.
  - Plugins are checked for parts that run by themselves, and only skills in a plugin's own skills folder count as the plugin's.
  - Skills whose header has no name field, or a multi-line description, now read correctly.
  - GitHub lookups use the signed-in `gh` tool when available.
  - Media files (images, PDFs) are checked to be what their names claim.
  - Look-alike letter checks no longer flag maths symbols such as θ.
  - Repeated flags are grouped, with a summary at the end.
  - New "Large skills" reading plan, and checklist items for programs a skill depends on and extra files it brings along.
- End-to-end test round (14/12/2026), with Claude following the skill on four links. All four reached the right outcome:
  - anatomy (large single skill): Install with care
  - Ravenseat (plugin): stopped
  - claude-agents (subagents): stopped
  - jakubkrehel/skills (collection): asked which skill, then gave Install with care for better-accessibility

  Fixes from their feedback:
  - Fetching a single file: a `blob` link to any file other than `SKILL.md` downloads just that file, pinned to the commit (used for a repo's root `LICENSE` or `plugin.json`).
  - The fetcher now shows the plugin version, pinned links for skills at a repo's root, readable sizes with the share taken by media, and download progress.
  - Scanner:
    - Marks code files with powerful abilities (`[POWER]`) and lists them, tests separately, as the files Claude must read personally.
    - Labels hits inside Markdown code examples.
    - No longer mistakes `process.env` for a `.env` file.
    - Flags web pages that load from the internet, and more kinds of active PDF content.
    - Its summary now counts every occurrence.
  - Instructions:
    - A "Stopping early" section, with a short reply format and a register row for stops.
    - Plugins now stop explicitly.
    - Collection lists mark skills the user already has or that overlap theirs.
    - The licence travels with installed skills.
    - Large skills are read by risk rather than size, and the user is asked before reviews over about 20,000 lines (the anatomy review cost about a million tokens).
    - A search-only check for generated pages and media.
    - Flags may be explained in groups.
    - New checklist items: reading Claude's transcripts, opt-in publish features, how to check installed programs, finding references to sibling skills, and star counts that don't fit the account.
    - Clearer rules for "Safe" versus "Install with care".
    - A "top 3" box in the report.
- Adds checks the manual reviews lacked: frontmatter fields, load-time shell commands, how broadly the skill triggers, conflicts with installed skills, an update review mode, and a central review register.
