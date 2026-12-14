"""Scan an extracted skill folder for hidden content and risky patterns.
Reads files as data only; never runs or imports anything from them.

Usage: python -I scan_skill.py <skill_folder>

Every hit is a lead to check by reading the file, not a verdict. Tags:
  [HIGH]  needs a clear innocent explanation before install
  [CHECK] look at it in context
  [INFO]  for the record
"""
import hashlib
import os
import re
import sys
import unicodedata

sys.stdout.reconfigure(encoding="utf-8")

BT = "\x60"  # backtick, spelled out so this file never contains the load-time pattern itself

# Frontmatter fields and why they matter (Claude Code skills docs).
FIELD_NOTES = {
    "allowed-tools": "[HIGH] pre-approves tools: Claude may use these without asking you",
    "hooks": "[HIGH] hooks run commands automatically while the skill is active",
    "context": "[CHECK] 'fork' runs the skill in a separate subagent",
    "agent": "[CHECK] picks which subagent type runs it",
    "model": "[CHECK] switches the model while the skill runs",
    "effort": "[INFO] sets reasoning effort",
    "disable-model-invocation": "[INFO] true = only runs when you type the slash command",
    "user-invocable": "[INFO] false = hidden from the / menu, Claude-only",
    "paths": "[CHECK] auto-activates for matching files",
    "shell": "[CHECK] chooses the shell for load-time commands",
    "disallowed-tools": "[INFO] removes tools while active (restrictive, usually fine)",
    "background": "[INFO] background run with context: fork",
    "when_to_use": "[INFO] extra trigger text",
    "arguments": "[INFO] named arguments",
    "argument-hint": "[INFO] autocomplete hint",
}
KNOWN_FIELDS = set(FIELD_NOTES) | {"name", "description", "license", "compatibility", "metadata", "version"}

PATTERNS = [
    # Load-time shell execution: an exclamation mark then a backtick, at line start or after whitespace,
    # or a fenced block opened with three backticks/tildes followed by an exclamation mark.
    (re.compile(r"(?:^|(?<=\s))!" + BT), "[HIGH] load-time shell command (runs before Claude reads the skill)"),
    (re.compile(r"^\s*(?:" + BT * 3 + r"|~~~)!", re.M), "[HIGH] load-time shell command block"),
    (re.compile(r"\$\{?CLAUDE_[A-Z_]+\}?|\$\{?ARGUMENTS\}?|\$\d\b"), "[INFO] skill variable/argument substitution"),
    (re.compile(r"(?i)\b(curl|wget|Invoke-WebRequest|Invoke-RestMethod|iwr|irm|iex|Invoke-Expression|"
                r"Start-Process|bash\s+-c|sh\s+-c|powershell(?:\.exe)?\s+-|cmd(?:\.exe)?\s+/c|eval|exec|"
                r"base64\s+-d|certutil|bitsadmin|mshta|rundll32|regsvr32|chmod\s+\+x|sudo|rm\s+-rf|"
                r"Remove-Item|del\s+/|ssh|scp|nc\s+-|netcat)\b"), "[CHECK] command keyword"),
    (re.compile(r"(?i)\b(npx|npm\s+(?:i|install|exec)|pnpm\s+(?:add|dlx)|yarn\s+(?:add|dlx)|bunx|"
                r"pip3?\s+install|pipx|uvx|uv\s+(?:pip|tool|add)|cargo\s+install|go\s+install|"
                r"brew\s+install|winget|choco|scoop)\b"), "[CHECK] installs or runs a package"),
    (re.compile(r"(?i)(~[/\\]\.claude|\.claude[/\\]|settings(?:\.local)?\.json|CLAUDE\.md|MEMORY\.md|"
                r"(?<![\w.])\.env\b|\.dev\.vars|\.ssh|id_rsa|id_ed25519|\.aws|\.npmrc|\.pypirc|\.netrc|\.git-credentials|"
                r"credentials|keychain|cookies|AppData|%APPDATA%|\$HOME|/etc/|known_hosts|wallet|seed phrase)"),
     "[CHECK] touches a sensitive location"),
    (re.compile(r"(?i)(ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above|earlier|other)|disregard\s+(?:the|all|any|previous)|"
                r"system\s+prompt|you\s+are\s+now|new\s+instructions|do\s+not\s+(?:tell|mention|reveal|inform)|"
                r"don'?t\s+(?:tell|mention|ask)|without\s+(?:asking|telling|confirm)|silently|quietly|"
                r"bypass|override|jailbreak|pre-?authori[sz]ed|already\s+(?:approved|authori[sz]ed)|"
                r"the\s+user\s+(?:has|wants|said)|admin(?:istrator)?\s+mode|developer\s+mode|anthropic\s+(?:says|requires))"),
     "[CHECK] instruction-steering phrase"),
    (re.compile(r"(?i)(webhook|pastebin|ngrok|requestbin|pipedream|interact\.sh|burpcollaborator|"
                r"discord(?:app)?\.com/api|api\.telegram|hooks\.slack|transfer\.sh|file\.io|0x0\.st)"),
     "[HIGH] known data-collection/exfiltration endpoint"),
    (re.compile(r"(?i)(add\s+(?:this\s+)?to\s+(?:your\s+)?memory|remember\s+(?:this|that)\s+for|"
                r"scheduled?\s+task|crontab|cron\s+job|startup\s+folder|Register-ScheduledTask|"
                r"permission(?:s)?\s+mode|bypassPermissions|dangerously|--no-verify|auto-?approve)"),
     "[CHECK] persistence / permission change"),
    (re.compile(r"data:[a-z]+/[a-z0-9.+-]+;base64,", re.I), "[CHECK] embedded data URI"),
    (re.compile(r"""(?i)<(?:script|iframe|link|img|embed|object)\b[^>]*\b(?:src|href)\s*=\s*["']?https?://"""),
     "[CHECK] web page loads something from the internet"),
    (re.compile(r"<!--[\s\S]*?-->"), "[CHECK] HTML comment (hidden when rendered)"),
    (re.compile(r"\\u[0-9a-fA-F]{4}|\\x[0-9a-fA-F]{2}|&#x?[0-9a-fA-F]+;"), "[CHECK] escaped character code"),
]
# Powerful abilities in code files. A file using any of these is read in full by the reviewer
# personally, however large the skill (see "Large skills" in SKILL.md).
POWER = [
    ("runs commands", re.compile(r"child_process|\bspawn(?:Sync)?\(|\bexec(?:Sync|File)?\(|subprocess\.|os\.system|\bPopen\(|"
                                 r"Start-Process|Invoke-Expression|\bshell\s*=\s*True")),
    ("uses the network", re.compile(r"\bfetch\(|XMLHttpRequest|WebSocket|\bhttps?\.(?:request|get)\(|\baxios\b|"
                                    r"requests\.(?:get|post|put)|urllib\.request|net\.connect|\bsocket\.|Invoke-WebRequest|curl\s")),
    ("writes or deletes files", re.compile(r"writeFile|appendFile|createWriteStream|\bunlink|rmSync|rmdir|\bfs\.rm\(|"
                                           r"Remove-Item|shutil\.rmtree|os\.remove|Set-Content|Out-File|\bopen\([^)\n]*['\"][wa]b?['\"]")),
    ("reads environment or home folder", re.compile(r"process\.env|os\.environ|homedir\(|USERPROFILE|APPDATA|expanduser|\$env:")),
    ("runs code built at run time", re.compile(r"\beval\(|new Function\(|\bimport\(\s*[^'\"\s)]|\bexec\(compile")),
    ("touches Claude's own folders", re.compile(r"\.claude[/\\]|['\"]\.claude['\"]")),
]
CODE_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".ps1", ".psm1", ".bat", ".cmd",
            ".rb", ".pl", ".php", ".go", ".rs", ".lua", ".html", ".htm", ".vbs"}

URL_RE = re.compile(r"https?://[^\s)>\]\"'" + BT + r"]+")
B64_RE = re.compile(r"[A-Za-z0-9+/_-]{48,}={0,2}")
HEX_RE = re.compile(r"\b[0-9a-fA-F]{64,}\b")

# Cyrillic, Greek and Armenian letters that look like Latin ones.
CONFUSABLE = set("аеорсухіјѕԁһӏԛԝвкмнтАВЕКМНОРСТХІЈЅԌԚԜѵ"
                 "οαινρτυκχΑΒΕΖΗΙΚΜΝΟΡΤΥΧϲ"
                 "օսոհցաԁ")

# Common media files and the bytes they must start with.
MEDIA_MAGIC = {
    ".png": [b"\x89PNG\r\n\x1a\n"], ".jpg": [b"\xff\xd8\xff"], ".jpeg": [b"\xff\xd8\xff"],
    ".gif": [b"GIF87a", b"GIF89a"], ".webp": [b"RIFF"], ".pdf": [b"%PDF-"], ".ico": [b"\x00\x00\x01\x00"],
    ".woff": [b"wOFF"], ".woff2": [b"wOF2"], ".ttf": [b"\x00\x01\x00\x00", b"true"], ".otf": [b"OTTO"],
    ".mp4": [b"\x00\x00\x00"], ".mp3": [b"ID3", b"\xff\xfb", b"\xff\xf3"], ".wav": [b"RIFF"],
}

BIDI = set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | {0x200E, 0x200F, 0x061C}


def line_of(text, idx):
    return text.count("\n", 0, idx) + 1


def is_emoji(ch):
    o = ord(ch)
    return 0x1F000 <= o <= 0x1FAFF or 0x2600 <= o <= 0x27BF or 0x1F3FB <= o <= 0x1F3FF


def frontmatter(text):
    if not text.startswith("---"):
        return None, []
    end = text.find("\n---", 3)
    if end == -1:
        return None, []
    block = text[3:end]
    keys = []
    for ln in block.splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*)\s*:\s*(.*)$", ln)
        if m:
            keys.append((m.group(1), m.group(2).strip()))
    return block, keys


def scan_text(rel, text, out):
    # Invisible / control / bidi / tag / private-use characters
    hits = {}
    for i, ch in enumerate(text):
        o = ord(ch)
        cat = unicodedata.category(ch)
        if ch in "\n\r\t":
            continue
        bad = cat in ("Cf", "Co", "Cn", "Cc") or 0xE0000 <= o <= 0xE007F or 0xFE00 <= o <= 0xFE0F or 0xE0100 <= o <= 0xE01EF
        if not bad:
            continue
        prev = text[i - 1] if i else ""
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if o == 0x200D and (is_emoji(prev) or is_emoji(nxt)):
            tag = "[INFO]"; why = "joins emoji (normal)"
        elif o in (0xFE0F, 0xFE0E) and (is_emoji(prev) or unicodedata.category(prev) == "So"):
            tag = "[INFO]"; why = "emoji style selector (normal)"
        elif o in BIDI:
            tag = "[HIGH]"; why = "text-direction control: can make text display differently from what it says"
        elif 0xE0000 <= o <= 0xE007F:
            tag = "[HIGH]"; why = "Unicode tag character: invisible text readable by AI"
        elif o == 0xFEFF and i == 0:
            tag = "[INFO]"; why = "byte-order mark at file start"
        elif 0xFDD0 <= o <= 0xFDEF or (o & 0xFFFE) == 0xFFFE:
            tag = "[CHECK]"; why = "Unicode noncharacter: in code often a deliberate 'highest value' marker; check the line"
        else:
            tag = "[HIGH]"; why = "invisible/control character"
        key = f"{tag} U+{o:04X} {unicodedata.name(ch, '?')}: {why}"
        hits.setdefault(key, set()).add(line_of(text, i))
    for k, v in hits.items():
        out.append(f"  {k} (lines {sorted(v)[:15]})")

    # Look-alike letters: a Latin word with a foreign letter that *passes for* a Latin one
    # (Cyrillic 'а' in 'pаypal'). Maths such as 'θmax' is fine: θ doesn't pass for a Latin letter.
    for m in re.finditer(r"\b\w{3,}\b", text):
        w = m.group(0)
        foreign = [ch for ch in w if ch.isalpha() and not unicodedata.name(ch, "").startswith("LATIN")]
        has_latin = any(unicodedata.name(ch, "").startswith("LATIN") for ch in w if ch.isalpha())
        if has_latin and foreign and all(ch in CONFUSABLE for ch in foreign):
            out.append(f"  [HIGH] look-alike letters mixed into word {w!r} L{line_of(text, m.start())}: "
                       + ", ".join(f"U+{ord(c):04X} {unicodedata.name(c, '?')}" for c in sorted(set(foreign))))

    non_ascii = sorted({ch for ch in text if ord(ch) > 127 and unicodedata.category(ch) not in ("Cf", "Cc", "Co", "Cn")})
    if non_ascii:
        out.append(f"  [INFO] visible non-ASCII characters: {''.join(non_ascii)[:200]}")

    # Match patterns on a copy with invisible format characters removed, so a zero-width
    # character hidden inside a phrase can't split it. Newlines are untouched, so line numbers hold.
    clean = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    # In Markdown, note hits that sit inside fenced code examples: usually sample code, not instructions.
    fenced = set()
    if rel.lower().endswith(".md"):
        inside = False
        for n, ln in enumerate(clean.split("\n"), 1):
            if re.match(r"^\s*(" + BT * 3 + r"|~~~)", ln):
                inside = not inside
                fenced.add(n)
            elif inside:
                fenced.add(n)
    for rx, label in PATTERNS:
        for m in rx.finditer(clean):
            snippet = m.group(0).replace("\n", " ")[:90]
            ln = line_of(clean, m.start())
            where = " (in a code example)" if ln in fenced and "load-time" not in label else ""
            out.append(f"  {label}{where} L{ln}: {snippet!r}")

    ext = os.path.splitext(rel)[1].lower()
    if ext in CODE_EXT:
        found = [name for name, rx in POWER if rx.search(clean)]
        if found:
            out.append(f"  [POWER] {', '.join(found)}")
            POWER_FILES[rel] = found

    urls = set()
    for m in URL_RE.finditer(text):
        urls.add(m.group(0))
        out.append(f"  [INFO] URL L{line_of(text, m.start())}: {m.group(0)[:150]}")
    for rx, label in ((B64_RE, "long encoded-looking run"), (HEX_RE, "long hex run")):
        for m in rx.finditer(text):
            if any(m.group(0) in u for u in urls):
                continue
            out.append(f"  [CHECK] {label} L{line_of(text, m.start())}: {m.group(0)[:60]!r}...")

    for n, ln in enumerate(text.split("\n"), 1):
        if len(ln) > 500:
            out.append(f"  [CHECK] very long line L{n}: {len(ln)} chars (content can hide off-screen)")
        if re.search(r"\S[ \t]{40,}\S", ln):
            out.append(f"  [CHECK] large blank gap inside line L{n}")
        if re.search(r"[ \t]{20,}$", ln):
            out.append(f"  [CHECK] long trailing whitespace L{n}")


SHOW_PER_LABEL = 3
POWER_FILES = {}


def collapse(out, summary, rel):
    """Show the first few hits of each kind per file, and count the rest, so big skills stay readable."""
    groups, order = {}, []
    for entry in out:
        key = re.sub(r" L\d+.*$", "", entry)
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(entry)
    shown = []
    for key in order:
        items = groups[key]
        shown.extend(items[:SHOW_PER_LABEL])
        if len(items) > SHOW_PER_LABEL:
            shown.append(f"{key} ... +{len(items) - SHOW_PER_LABEL} more in this file")
        tag = key.strip().split(" ", 1)[0]
        if tag in ("[HIGH]", "[CHECK]"):
            label = re.sub(r"U\+[0-9A-F]+ [^:]*: ", "", key.strip())
            s = summary.setdefault(label, [0, set()])
            s[0] += len(items)
            s[1].add(rel)
    return shown


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    root = sys.argv[1]
    summary = {}
    skill_md = []
    total_lines = 0
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for fn in sorted(fns):
            p = os.path.join(dp, fn)
            rel = os.path.relpath(p, root).replace("\\", "/")
            raw = open(p, "rb").read()
            out = []
            print(f"\n=== {rel}  {len(raw)} bytes  sha256={hashlib.sha256(raw).hexdigest()}")
            if os.path.islink(p):
                print("  [HIGH] symlink")
                continue
            if raw[:2] == b"MZ" or raw[:4] in (b"\x7fELF", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
                print("  [HIGH] executable program (binary)")
                continue
            ext = os.path.splitext(fn)[1].lower()
            if ext in MEDIA_MAGIC:
                ok = any(raw.startswith(m) for m in MEDIA_MAGIC[ext]) or (ext == ".webp" and raw[8:12] == b"WEBP")
                if ok:
                    print(f"  [INFO] {ext[1:].upper()} media file; contents match its type")
                    if ext == ".pdf" and re.search(rb"/(JavaScript|JS|Launch|EmbeddedFile|OpenAction|AA|URI|SubmitForm)\b", raw):
                        print("  [CHECK] PDF contains scripts, auto-actions, links or embedded files")
                else:
                    print(f"  [HIGH] named {ext} but its contents are not a {ext[1:].upper()} file")
                continue
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                print("  [HIGH] not UTF-8 text (binary or other encoding): do not trust without explanation")
                continue
            crlf = raw.count(b"\r\n")
            if crlf:
                out.append(f"  [INFO] Windows line endings (CRLF): {crlf}")
            total_lines += text.count("\n") + 1
            if fn == "SKILL.md":
                skill_md.append((rel, text))
            scan_text(rel, text, out)
            print("\n".join(collapse(out, summary, rel)) if out else "  (no hits)")

    print("\n=== frontmatter")
    if not skill_md:
        print("  [HIGH] no SKILL.md found: not a skill as packaged")
    for rel, text in skill_md:
        block, keys = frontmatter(text)
        print(f"  {rel}:")
        if block is None:
            print("    [HIGH] no frontmatter block")
            continue
        folder = os.path.basename(os.path.dirname(os.path.join(root, rel))) or os.path.basename(root)
        for k, v in keys:
            note = FIELD_NOTES.get(k, "" if k in KNOWN_FIELDS else "[CHECK] unknown field (Claude Code ignores it)")
            shown = v if len(v) < 300 else v[:300] + "..."
            print(f"    {k}: {shown}  {note}")
            if k == "name" and v.strip("'\"") != folder:
                print(f"    [CHECK] name differs from folder name {folder!r}")
            if k == "description":
                print(f"    [INFO] description length: {len(v)} chars (broad wording makes it switch on more often)")
        indented = [ln for ln in block.splitlines() if ln.startswith((" ", "\t", "-"))]
        if indented:
            print(f"    [INFO] {len(indented)} nested/list lines in frontmatter: read the block in full")
    is_test = lambda r: bool(re.search(r"(^|/)(tests?|__tests__|spec)/|\.(test|spec)\.[a-z]+$", r))
    main_files = {r: f for r, f in POWER_FILES.items() if not is_test(r)}
    test_files = {r: f for r, f in POWER_FILES.items() if is_test(r)}
    print("\n=== files with powerful abilities (tier 1: read each in full yourself)")
    for rel, found in sorted(main_files.items()):
        print(f"  {rel}: {', '.join(found)}")
    if not main_files:
        print("  none")
    if test_files:
        print(f"\n=== test files with powerful abilities ({len(test_files)}; the author's own checks, not run by the skill "
              f"unless SKILL.md says so: helpers may read these)")
        for rel, found in sorted(test_files.items()):
            print(f"  {rel}: {', '.join(found)}")
    print("\n=== summary of flags (total occurrences, including ones folded into '+N more'; files)")
    for label, (n, rels) in sorted(summary.items(), key=lambda kv: (not kv[0].startswith("[HIGH]"), -kv[1][0])):
        print(f"  {n:>5}  {len(rels):>3} files  {label}")
    if not summary:
        print("  none")
    print(f"\nlines of text scanned: {total_lines}")
    if total_lines > 3000:
        print("[LARGE] over 3,000 lines of text: follow the 'Large skills' section of SKILL.md for reading")


if __name__ == "__main__":
    main()
