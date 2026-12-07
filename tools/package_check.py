"""Fail if the package holds anything personal or secret.

Usage: python -I tools/package_check.py [folder]      (default: the package root)

It reads every text file in the package and reports, by file and line number, anything that looks like:
  - a key or token (long random strings, common key prefixes)
  - an email address
  - a personal folder path (a Windows or Unix home folder)
  - an account or document id (UUIDs, long document ids)
  - a name on the deny list in tools/package_check.deny.txt, if that file exists (one word per line, kept
    out of the repository by .gitignore, so the list of names to keep out is not itself published)
The `examples/` folder is checked too, and reported separately, because dated copies from a real unit
are the likeliest place for a leak. Exit code 0 means nothing was found outside the allow list below.
"""
import os
import re
import sys

ROOT = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEXT = {".md", ".py", ".json", ".txt", ".html", ".mjs", ".js", ".yml", ".yaml", ".toml", ".csv", ""}
CHECKS = [
    ("key or token", re.compile(r"\b(?:sk-|ghp_|gho_|lin_api_|lin_oauth_|xox[bap]-|AKIA)[A-Za-z0-9_\-]{8,}|\b(?=[A-Za-z0-9_\-]*[0-9])(?=[A-Za-z0-9_\-]*[A-Z])(?=[A-Za-z0-9_\-]*[a-z])[A-Za-z0-9_\-]{40,}\b")),   # or any long string with digits and both cases
    ("email address", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("personal folder path", re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/<\s]+|/(?:home|Users)/[^/<\s]+|C--Users-[A-Za-z0-9]+")),
    ("account or document id", re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b|\b1[A-Za-z0-9_\-]{32,43}\b")),
]
ALLOW = re.compile(r"<[^>]+>|example\.com|noreply@|YOUR_|PLACEHOLDER|^[0-9a-f]{40}$|^[0-9a-f]{64}$")   # template placeholders, and full
# lowercase hex git or SHA-256 hashes (document IDs mix cases; commit hashes in fixtures are not IDs)


def deny_words():
    p = os.path.join(ROOT, "tools", "package_check.deny.txt")
    if not os.path.exists(p):
        return []
    return [w.strip() for w in open(p, encoding="utf-8") if w.strip() and not w.startswith("#")]


def main():
    deny = deny_words()
    found = {"package": [], "examples": []}
    files = 0
    for base, dirs, names in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "out", "node_modules")]
        for n in names:
            if os.path.splitext(n)[1].lower() not in TEXT or n == "package_check.deny.txt" or ".local." in n:
                continue
            path = os.path.join(base, n)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            if rel == "tools/package_check.py":
                continue
            files += 1
            bucket = "examples" if rel.startswith("examples/") else "package"
            try:
                lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
            except OSError:
                continue
            for i, line in enumerate(lines, 1):
                for label, rx in CHECKS:
                    for m in rx.finditer(line):
                        if ALLOW.search(m.group(0)):
                            continue
                        found[bucket].append(f"{rel}:{i}: {label}")       # never print the match itself
                for w in deny:
                    if re.search(r"\b" + re.escape(w) + r"\b", line, flags=re.I):
                        found[bucket].append(f"{rel}:{i}: a name on the deny list")
    print(f"Checked {files} files under {os.path.basename(ROOT)}. Deny-list words loaded: {len(deny)}.")
    for bucket in ("package", "examples"):
        rows = sorted(set(found[bucket]))
        print(f"{bucket}: {len(rows)} finding(s)")
        for r in rows[:80]:
            print("  " + r)
    sys.exit(1 if found["package"] or found["examples"] else 0)


if __name__ == "__main__":
    main()
