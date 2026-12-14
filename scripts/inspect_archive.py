"""Inspect a skill zip and extract it safely. Never runs anything from the archive.

Usage: python -I inspect_archive.py <zip_path> <empty_dest_dir>

Prints the zip's SHA-256 fingerprint, every entry with red flags, then extracts
only ordinary files into dest (skipping anything unsafe).
"""
import hashlib
import os
import sys
import zipfile

sys.stdout.reconfigure(encoding="utf-8")

MAX_TOTAL = 50 * 1024 * 1024      # 50 MB unpacked is far beyond any real skill
MAX_RATIO = 100                    # compression ratio typical of zip bombs
SCRIPT_EXT = {".py", ".js", ".mjs", ".cjs", ".ts", ".sh", ".bash", ".zsh", ".ps1", ".psm1",
              ".bat", ".cmd", ".vbs", ".rb", ".pl", ".php", ".go", ".rs", ".lua"}
BINARY_EXT = {".exe", ".dll", ".so", ".dylib", ".bin", ".msi", ".scr", ".com", ".jar",
              ".class", ".pyc", ".wasm", ".node", ".app", ".dmg", ".pkg", ".deb", ".rpm"}
ARCHIVE_EXT = {".zip", ".7z", ".rar", ".tar", ".gz", ".tgz", ".xz", ".bz2", ".skill"}
PLUGIN_MARKERS = (".claude-plugin/", "hooks/hooks.json", ".mcp.json", "plugin.json")


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    zpath, dest = sys.argv[1], sys.argv[2]
    if os.path.exists(dest) and os.listdir(dest):
        print(f"STOP: destination is not empty: {dest}")
        sys.exit(2)
    os.makedirs(dest, exist_ok=True)

    raw = open(zpath, "rb").read()
    print(f"archive: {os.path.basename(zpath)}")
    print(f"size: {len(raw)} bytes")
    print(f"sha256: {hashlib.sha256(raw).hexdigest()}")

    flags_total = 0
    with zipfile.ZipFile(zpath) as z:
        if z.comment:
            print(f"[CHECK] zip comment present: {z.comment[:200]!r}")
            flags_total += 1
        infos = z.infolist()
        total = sum(i.file_size for i in infos)
        print(f"entries: {len(infos)}, unpacked total: {total} bytes")
        if total > MAX_TOTAL:
            print("[HIGH] unpacked size is very large (possible zip bomb); not extracting")
            sys.exit(1)

        seen_lower = {}
        print("\n--- entries")
        for i in infos:
            n = i.filename
            norm = n.replace("\\", "/")
            parts = [p for p in norm.split("/") if p not in ("", ".")]
            mode = i.external_attr >> 16
            ext = os.path.splitext(norm)[1].lower()
            f = []
            if norm.startswith("/") or ".." in parts or any(":" in p for p in parts):
                f.append("[HIGH] path escapes folder")
            if (mode & 0o170000) == 0o120000:
                f.append("[HIGH] symlink")
            if i.flag_bits & 0x1:
                f.append("[HIGH] encrypted")
            if i.compress_size and i.file_size / i.compress_size > MAX_RATIO:
                f.append("[CHECK] extreme compression ratio")
            if mode & 0o111 and not i.is_dir():
                f.append("[CHECK] marked executable")
            if any(p.startswith(".") for p in parts):
                f.append("[CHECK] hidden file/folder")
            if ext in SCRIPT_EXT:
                f.append("[CHECK] script: read in full, never run")
            if ext in BINARY_EXT:
                f.append("[HIGH] binary/executable file")
            if ext in ARCHIVE_EXT:
                f.append("[CHECK] nested archive")
            if any(m in norm for m in PLUGIN_MARKERS):
                f.append("[SCOPE] plugin/hook/MCP file: this is not a plain skill")
            low = norm.lower()
            if low in seen_lower and seen_lower[low] != norm:
                f.append("[CHECK] name differs only by case from another entry")
            seen_lower[low] = norm
            flags_total += len(f)
            print(f"{i.file_size:>9}  {norm}  {' '.join(f)}")

        print("\n--- extraction")
        for i in infos:
            norm = i.filename.replace("\\", "/")
            parts = [p for p in norm.split("/") if p not in ("", ".")]
            mode = i.external_attr >> 16
            if not parts or norm.startswith("/") or ".." in parts or any(":" in p for p in parts):
                print(f"skipped unsafe path: {norm!r}")
                continue
            if (mode & 0o170000) == 0o120000 or i.flag_bits & 0x1:
                print(f"skipped symlink/encrypted: {norm!r}")
                continue
            target = os.path.join(dest, *parts)
            if i.is_dir():
                os.makedirs(target, exist_ok=True)
                continue
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with z.open(i) as src, open(target, "wb") as out:
                out.write(src.read())
        print(f"extracted to: {dest}")
    print(f"\nflags raised: {flags_total}")


if __name__ == "__main__":
    main()
