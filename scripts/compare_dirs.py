"""Compare two skill folders file by file.

Usage: python -I compare_dirs.py <folder_a> <folder_b> [--label-a NAME] [--label-b NAME]

Used to check a download against the author's original, an update against the
installed version, and an installed copy against what was reviewed.
"""
import difflib
import hashlib
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")


def files(root):
    out = {}
    for dp, _, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            out[os.path.relpath(p, root).replace("\\", "/")] = p
    return out


def main():
    args = sys.argv[1:]
    if len(args) < 2:
        print(__doc__)
        sys.exit(2)
    a, b = args[0], args[1]
    la = args[args.index("--label-a") + 1] if "--label-a" in args else "A"
    lb = args[args.index("--label-b") + 1] if "--label-b" in args else "B"
    fa, fb = files(a), files(b)
    same = diff = 0
    for rel in sorted(set(fa) | set(fb)):
        if rel not in fa:
            print(f"ONLY IN {lb}: {rel}")
            diff += 1
            continue
        if rel not in fb:
            print(f"ONLY IN {la}: {rel}")
            diff += 1
            continue
        ra, rb = open(fa[rel], "rb").read(), open(fb[rel], "rb").read()
        if ra == rb:
            print(f"IDENTICAL: {rel}  sha256={hashlib.sha256(ra).hexdigest()[:16]}")
            same += 1
            continue
        diff += 1
        if ra.replace(b"\r\n", b"\n") == rb.replace(b"\r\n", b"\n"):
            print(f"LINE ENDINGS ONLY: {rel}")
            continue
        print(f"DIFFERENT: {rel}")
        try:
            ta, tb = ra.decode("utf-8").splitlines(), rb.decode("utf-8").splitlines()
            d = list(difflib.unified_diff(ta, tb, f"{la}/{rel}", f"{lb}/{rel}", lineterm="", n=2))
            for ln in d[:200]:
                print("    " + ln)
            if len(d) > 200:
                print(f"    ... {len(d) - 200} more diff lines; read both files in full")
        except UnicodeDecodeError:
            print("    (binary content differs)")
    print(f"\nidentical: {same}, differing or missing: {diff}")


if __name__ == "__main__":
    main()
