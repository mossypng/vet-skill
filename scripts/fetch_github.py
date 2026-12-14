"""Download one skill folder from GitHub, pinned to an exact commit, and report on the repo.
Downloads files as data only; never runs anything.

Usage:
  python -I fetch_github.py <github_url> <empty_dest_dir>
  python -I fetch_github.py <github_url> <empty_dest_dir> --info-only

<github_url> examples:
  https://github.com/owner/repo
  https://github.com/owner/repo/tree/main/skills/my-skill
  https://github.com/owner/repo/blob/main/skills/my-skill/SKILL.md   (uses the containing folder)

API lookups go through the GitHub CLI (`gh`) when it is installed and signed in (5,000 an hour;
its sign-in stays inside gh and is never read here). Otherwise it uses the public API without
signing in (60 an hour). File downloads come from raw.githubusercontent.com.

Prints a KIND line: single-skill, plugin-skill, skill-collection, contains-skills, plugin or
not-a-skill, plus a LOOKS LIKE line for things that are not plain skills. Downloads only when
the link is a single skill folder.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.stdout.reconfigure(encoding="utf-8")

API = "https://api.github.com"
RAW = "https://raw.githubusercontent.com"
MAX_FILES = 600
MAX_BYTES = 100 * 1024 * 1024
LIST_LIMIT = 150        # list every file up to this many; summarise beyond
MAX_SKILLS_SHOWN = 25
HEADERS = {"User-Agent": "skill-vetting-script", "Accept": "application/vnd.github+json"}


GH = shutil.which("gh")
_gh_ok = None


def gh_ready():
    """True when the GitHub CLI is installed and signed in. Its sign-in stays inside gh."""
    global _gh_ok
    if _gh_ok is None:
        _gh_ok = bool(GH) and subprocess.run([GH, "auth", "status"], capture_output=True).returncode == 0
    return _gh_ok


def get(url, as_json=True):
    # API lookups go through gh when available (5,000 an hour instead of 60).
    if url.startswith(API) and gh_ready():
        r = subprocess.run([GH, "api", "-H", "Accept: application/vnd.github+json", url[len(API):]],
                           capture_output=True)
        if r.returncode == 0:
            return json.loads(r.stdout) if as_json else r.stdout
        err = r.stderr.decode("utf-8", "replace")
        code = 404 if "404" in err else 403 if ("403" in err or "rate limit" in err.lower()) else 500
        raise urllib.error.HTTPError(url, code, err.strip()[:200], {}, None)
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return json.loads(data) if as_json else data


def raw_text(owner, repo, sha, path):
    return get(f"{RAW}/{owner}/{repo}/{sha}/{urllib.parse.quote(path)}", as_json=False).decode("utf-8", "replace")


def fm_name_desc(text, default_name):
    """Pull name and description from SKILL.md frontmatter, including multi-line YAML values."""
    name, desc = default_name, "(none)"
    if not text.startswith("---"):
        return name, "(no frontmatter)"
    lines = text[3:].split("\n---", 1)[0].splitlines()
    for i, ln in enumerate(lines):
        m = re.match(r"^(name|description)\s*:\s*(.*)$", ln)
        if not m:
            continue
        val = m.group(2).strip()
        if val in ("", ">", "|", ">-", "|-", ">+", "|+"):
            cont = []
            for nxt in lines[i + 1:]:
                if nxt.startswith((" ", "\t")):
                    cont.append(nxt.strip())
                else:
                    break
            val = " ".join(cont)
        val = val.strip("'\"")
        if m.group(1) == "name":
            name = val or default_name
        else:
            desc = val[:200] or "(empty)"
    return name, desc


def parse(url):
    m = re.match(r"https?://github\.com/([^/]+)/([^/#?]+)(?:/(tree|blob)/([^/]+)(?:/(.*))?)?/?$", url.strip())
    if not m:
        print(f"STOP: not a recognised GitHub link: {url}")
        sys.exit(2)
    owner, repo, kind, ref, path = m.groups()
    repo = repo[:-4] if repo.endswith(".git") else repo
    path = urllib.parse.unquote(path or "").strip("/")
    single_file = None
    if kind == "blob" and path:
        if path.rsplit("/", 1)[-1] == "SKILL.md":
            path = path.rsplit("/", 1)[0] if "/" in path else ""   # a link to SKILL.md means its skill folder
        else:
            single_file = path                                       # any other file: fetch just that file
    return owner, repo, ref, path, single_file


def human(n):
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024


WIN_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$", re.I)


def safe_target(base, rel):
    """Return where a repo file may be saved under base, or None if its name could escape base.
    Git allows names that Windows reads as paths: backslashes ('..\\..\\x'), drive letters ('C:'),
    and device names ('NUL'). None of these belong in a skill, so such files are skipped."""
    parts = rel.split("/")
    for p in parts:
        if (p in ("", ".", "..") or "\\" in p or ":" in p or p != p.rstrip(". ")
                or any(ord(c) < 32 for c in p) or WIN_RESERVED.match(p)):
            return None
    base = os.path.abspath(base)
    target = os.path.abspath(os.path.join(base, *parts))
    return target if os.path.commonpath([base, target]) == base and target != base else None


def fetch_one_file(owner, repo, ref, path, dest):
    """Download a single file pinned to the commit behind ref, e.g. a repo-root LICENSE or plugin.json."""
    target = safe_target(dest, path.rsplit("/", 1)[-1])
    if target is None:
        print(f"STOP: unsafe file name, not downloading: {path!r}")
        sys.exit(2)
    commit = get(f"{API}/repos/{owner}/{repo}/commits/{urllib.parse.quote(ref, safe='')}")
    sha = commit["sha"]
    data = get(f"{RAW}/{owner}/{repo}/{sha}/{urllib.parse.quote(path)}", as_json=False)
    os.makedirs(dest, exist_ok=True)
    if os.path.exists(target):
        print(f"STOP: {target} already exists; not overwriting")
        sys.exit(2)
    with open(target, "wb") as f:
        f.write(data)
    print(f"file: {path}\ncommit: {sha}\nsize: {len(data)} bytes\nsha256: {hashlib.sha256(data).hexdigest()}\nsaved to: {target}")


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(2)
    url, dest = sys.argv[1], sys.argv[2]
    info_only = "--info-only" in sys.argv
    owner, repo, ref, path, single_file = parse(url)
    dest = os.path.normpath(dest)
    if single_file:
        fetch_one_file(owner, repo, ref, single_file, dest)
        return

    meta = get(f"{API}/repos/{owner}/{repo}")  # errors are explained at the bottom of the file
    ref = ref or meta.get("default_branch", "main")
    print("--- repository")
    for k in ("full_name", "description", "fork", "archived", "stargazers_count", "forks_count",
              "open_issues_count", "created_at", "pushed_at", "default_branch"):
        print(f"{k}: {meta.get(k)}")
    lic = meta.get("license") or {}
    print(f"license: {lic.get('spdx_id')}")
    if meta.get("fork") and meta.get("parent"):
        print(f"[CHECK] this is a fork of {meta['parent'].get('full_name')}")
    try:
        owner_meta = get(f"{API}/users/{owner}")
        print(f"owner: {owner_meta.get('login')} ({owner_meta.get('type')}), account created {owner_meta.get('created_at')}, "
              f"public repos {owner_meta.get('public_repos')}, followers {owner_meta.get('followers')}")
    except urllib.error.HTTPError:
        print("owner: could not read")

    commit = get(f"{API}/repos/{owner}/{repo}/commits/{urllib.parse.quote(ref, safe='')}")
    sha = commit["sha"]
    print(f"\nref: {ref}\ncommit: {sha}\ncommit date: {commit['commit']['committer']['date']}")
    q = urllib.parse.urlencode({"sha": sha, "path": path, "per_page": 5}) if path else urllib.parse.urlencode({"sha": sha, "per_page": 5})
    print("\n--- recent commits touching this folder")
    for c in get(f"{API}/repos/{owner}/{repo}/commits?{q}"):
        msg = c["commit"]["message"].splitlines()[0][:100]
        author = (c.get("author") or {}).get("login") or c["commit"]["author"]["name"]
        print(f"{c['commit']['committer']['date']}  {c['sha'][:10]}  {author}: {msg}")

    tree = get(f"{API}/repos/{owner}/{repo}/git/trees/{sha}?recursive=1")
    if tree.get("truncated"):
        print("[CHECK] GitHub truncated the file list (very large repo); listing may be incomplete")
    prefix = path + "/" if path else ""
    items = [t for t in tree["tree"] if t["path"].startswith(prefix) or t["path"] == path]
    files, listing = [], []
    for t in items:
        rel = t["path"][len(prefix):] if prefix else t["path"]
        note = ""
        if t["type"] != "tree" and safe_target("x", rel) is None:
            note = "[HIGH] file name could escape the folder on Windows (not downloaded)"
            listing.append((t.get("size", ""), rel, note))
            continue
        if t["mode"] == "120000":
            note = "[HIGH] symlink (not downloaded)"
        elif t["type"] == "commit":
            note = "[CHECK] submodule: points at another repo (not downloaded)"
        elif t["type"] == "blob":
            files.append((t["path"], rel, t.get("size", 0)))
        if t["type"] != "tree":
            listing.append((t.get("size", ""), rel, note))

    total_bytes = sum(s for _, _, s in files)
    media = sum(s for full, _, s in files if os.path.splitext(full)[1].lower() in
                (".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".mp4", ".mov", ".woff", ".woff2", ".ttf", ".ico"))
    print(f"\n--- contents of '{path or '(repo root)'}': {len(files)} files, {human(total_bytes)}"
          + (f" ({human(media)} of it images, PDFs, video or fonts)" if media else ""))
    if len(listing) <= LIST_LIMIT:
        for size, rel, note in listing:
            print(f"{size:>9}  {rel}  {note}")
    else:
        # Too many to list usefully: summarise by top-level folder, and still show every flagged entry.
        counts = {}
        for _, rel, _ in listing:
            top = rel.split("/", 1)[0] if "/" in rel else "(top-level files)"
            counts[top] = counts.get(top, 0) + 1
        print(f"(too many to list; files per top-level folder)")
        for top, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            print(f"{n:>7}  {top}")
        for size, rel, note in listing:
            if note:
                print(f"{size:>9}  {rel}  {note}")

    # ---- What kind of thing is this? ----
    # Look at the whole repo, not just the linked folder: a skill folder can sit inside a plugin.
    all_paths = [t["path"] for t in tree["tree"] if t["type"] == "blob"]
    all_skill_dirs = sorted({p.rsplit("/", 1)[0] if "/" in p else "" for p in all_paths
                             if p.rsplit("/", 1)[-1] == "SKILL.md"})
    skill_dirs = [d for d in all_skill_dirs if not path or d == path or d.startswith(prefix)]
    in_skills = sum(1 for full, _, _ in files if any(d == "" or full.startswith(d + "/") for d in skill_dirs))

    print(f"\n--- skills found: {len(skill_dirs)}")
    for d in skill_dirs[:MAX_SKILLS_SHOWN]:
        name, desc = "(not set: folder name is used)", "?"
        try:
            text = raw_text(owner, repo, sha, (d + "/" if d else "") + "SKILL.md")
            name, desc = fm_name_desc(text, name)
        except urllib.error.HTTPError:
            pass
        link = f"https://github.com/{owner}/{repo}/tree/{sha[:12]}" + (f"/{d}" if d else "")
        print(f"- {d or '(repo root)'}\n    name: {name}\n    description: {desc}\n    link: {link}")
    if len(skill_dirs) > MAX_SKILLS_SHOWN:
        print(f"... and {len(skill_dirs) - MAX_SKILLS_SHOWN} more")

    # Plugins: a folder holding .claude-plugin/plugin.json. Find out whether each one has parts that run
    # on their own (hooks, MCP servers, programs) or is just a wrapper around skills.
    plugin_roots = sorted({p[: -len(".claude-plugin/plugin.json")].rstrip("/") for p in all_paths
                           if p.endswith(".claude-plugin/plugin.json")})
    runtime_plugins = {}   # plugin root -> folders its skills live in
    if plugin_roots:
        print("\n--- plugins in this repo")
    for root in plugin_roots[:5]:
        rp = root + "/" if root else ""
        parts = []
        skill_paths = ["skills"]
        try:
            manifest = json.loads(raw_text(owner, repo, sha, rp + ".claude-plugin/plugin.json"))
            if manifest.get("version"):
                parts.append(f"version {manifest['version']}")
            declared = manifest.get("skills")
            if declared:
                declared = declared if isinstance(declared, list) else [declared]
                skill_paths = [str(s).strip("./").rstrip("/") for s in declared if isinstance(s, str)]
            for key in ("hooks", "mcpServers", "lspServers", "commands", "agents", "outputStyles", "monitors", "bin"):
                if key in manifest:
                    parts.append(f"{key} (in manifest)")
        except (urllib.error.HTTPError, ValueError):
            parts.append("manifest unreadable")
        for marker, label in (("hooks/hooks.json", "hooks"), (".mcp.json", "MCP servers"), (".lsp.json", "language servers"),
                              ("bin/", "programs (bin/)"), ("commands/", "slash commands"), ("agents/", "subagents"),
                              ("monitors/", "monitors")):
            if any(p.startswith(rp + marker) for p in all_paths):
                parts.append(label)
        runs_own = any(x.split(" ")[0] in ("hooks", "mcpServers", "lspServers", "MCP", "language", "programs", "bin", "monitors")
                       for x in parts)
        owned_dirs = [rp + sp for sp in skill_paths]
        n_owned = sum(1 for d in all_skill_dirs if any(d.startswith(o + "/") for o in owned_dirs))
        if runs_own:
            runtime_plugins[root] = owned_dirs
        tag = "[HIGH] has parts that run by themselves" if runs_own else "[INFO] wrapper around skills only"
        print(f"- {root or '(repo root)'}: {', '.join(sorted(set(parts))) or 'skills only'}  {tag}")
        print(f"    its skills folder: {', '.join(owned_dirs)} ({n_owned} skills there)")

    def owning_plugin(d):
        for root, owned_dirs in runtime_plugins.items():
            if any(d.startswith(o + "/") for o in owned_dirs):
                return root
        return None

    here_is_skill = path in all_skill_dirs
    target_plugin = owning_plugin(path) if here_is_skill else None
    plugin_skills = [d for d in skill_dirs if owning_plugin(d) is not None]

    # Hints for what a non-skill repo is instead.
    looks = []
    names = [p.rsplit("/", 1)[-1] for p in all_paths]
    if any(re.match(r"(.*/)?agents/[^/]+\.md$", p) for p in all_paths):
        looks.append("Claude Code subagents (agents/*.md)")
    if any(re.match(r"(.*/)?commands/[^/]+\.md$", p) for p in all_paths):
        looks.append("slash commands (commands/*.md)")
    mcp_text = ((meta.get("description") or "") + " " + repo).lower()
    if (re.search(r"\bmcp\b", mcp_text) or any(n in ("glama.json", "smithery.yaml", "server.json", ".mcp.json") for n in names)
            or any("/mcp/" in "/" + p for p in all_paths)):
        looks.append("an MCP server (a connector program Claude talks to)")
    if any(n in ("package.json", "pyproject.toml", "Cargo.toml", "go.mod", "Dockerfile") for n in names):
        looks.append("a software project (app, tool or library)")
    if any(re.search(r"(^|/)templates?/.*(claude|agents|settings)[^/]*$", p, re.I) for p in all_paths):
        looks.append("Claude setup templates (CLAUDE.md / settings templates to copy into projects)")

    if here_is_skill and target_plugin is not None:
        kind = "plugin-skill"
    elif here_is_skill:
        kind = "single-skill"
    elif skill_dirs and len(plugin_skills) == len(skill_dirs):
        kind = "plugin"
    elif not skill_dirs:
        kind = "plugin" if (plugin_roots and runtime_plugins) else "not-a-skill"
    elif in_skills < 0.5 * len(files):
        kind = "contains-skills"
    else:
        kind = "skill-collection"
    if plugin_roots and kind == "skill-collection":
        print("[INFO] the repo is also packaged as a plugin wrapper; each skill folder can be vetted and installed on its own")
    if here_is_skill and not path and len(files) > len([f for f in files if not re.match(r"(tests?|\.github|examples?|evals?|docs?|bench)/", f[1])]):
        print("[INFO] the skill is the whole repo: tests, CI, examples or docs folders would be installed with it")
    if looks and kind in ("not-a-skill", "contains-skills", "plugin"):
        print("LOOKS LIKE: " + "; ".join(looks))
    print(f"\nKIND: {kind}")
    if lic.get("spdx_id") in (None, "NOASSERTION", "NONE"):
        print("[CHECK] licence not recognised by GitHub: read the LICENSE file for what you may do with it")
    if info_only:
        return
    if not here_is_skill:
        print("STOP: this link is not a single skill folder. Choose one of the skills above and pass its link.")
        sys.exit(3)
    if len(files) > MAX_FILES or total_bytes > MAX_BYTES:
        print("STOP: folder is too large for a skill; not downloading")
        sys.exit(1)
    if os.path.exists(dest) and os.listdir(dest):
        print(f"STOP: destination is not empty: {dest}")
        sys.exit(2)
    folder = safe_target(dest, path.rsplit("/", 1)[-1] if path else repo)
    if folder is None:
        print("STOP: unsafe folder name; not downloading")
        sys.exit(2)
    print(f"\ndownloading {len(files)} files ({human(total_bytes)})...", flush=True)
    for n, (full, rel, _) in enumerate(files, 1):
        target = safe_target(folder, rel)
        if target is None:   # already filtered when listing; checked again right before writing
            print(f"  skipped unsafe name: {rel!r}")
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        data = get(f"{RAW}/{owner}/{repo}/{sha}/{urllib.parse.quote(full)}", as_json=False)
        with open(target, "wb") as f:
            f.write(data)
        if n % 25 == 0:
            print(f"  {n}/{len(files)}", flush=True)
    print(f"\ndownloaded {len(files)} files at commit {sha[:10]} to: {folder}")


if __name__ == "__main__":
    try:
        main()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429):
            reset = e.headers.get("X-RateLimit-Reset")
            when = ""
            if reset:
                import datetime
                when = " after " + datetime.datetime.fromtimestamp(int(reset)).strftime("%H:%M")
            print(f"STOP: GitHub's limit for lookups without signing in (60 an hour) is used up. Try again{when}.")
        elif e.code == 404:
            print("STOP: GitHub says not found. The repo may be private, renamed or deleted, or the branch/folder name is wrong.")
        else:
            print(f"STOP: GitHub returned HTTP {e.code} for {e.url}")
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"STOP: could not reach GitHub: {e.reason}")
        sys.exit(1)
