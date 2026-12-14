# Report template

Write for a non-coder. Keep sentences short, explain each technical term the first time it appears, and put the verdict first. Use these headings in this order and drop a section only when it would be empty.

```
## Verdict: <Safe to install | Install with care | Do not install>

<One or two sentences: what the skill is, and the single most important reason for the verdict.>

**The three things that matter most:**
1. <...>
2. <...>
3. <...>

**What's in it:** <N files, total size. One line per file or group: what it is for.>

## Security checks
- **Code that runs:** <scripts, programs, load-time shell commands, hooks; or "none">
- **Settings in its header:** <each frontmatter field present and what it means for you>
- **Hidden content:** <invisible characters, comments, encoded text. Explain each [HIGH] flag individually and each kind of [CHECK] flag as a group, with any exceptions.>
- **Data leaving your machine:** <links, network calls, anything sent anywhere, including opt-in features such as publishing>
- **Attempts to steer Claude:** <prompt injection, overriding your rules, acting without asking>
- **Matches the original:** <for a zip or site download: the byte-for-byte result against GitHub, and what the site added. For a direct GitHub download: "downloaded straight from the author's repo, pinned to commit X, so there was nothing to compare".>
- **Author and source:** <account, repo age, stars, licence, fork or not, recent changes>

## Things worth knowing
<Numbered list of behaviours that aren't security problems but will affect you: files it creates, packages it may suggest, how often it switches on, overlap with your skills, other skills it mentions, conflicts with your rules.>

## Is it useful to you?
<A short, honest view of whether it fits your projects.>

## Not verified
<What you could not check, and anything taken on trust.>

<Fingerprint: SHA-256 of the zip, or the commit ID.>

<The offer: "If you say yes, I'll copy these N files to ~/.claude/skills/<name>/ ..." or the recommendation against.>
```

Say "I don't know" rather than guess. Never call something safe on the basis of a check you didn't run.
