#!/usr/bin/env python3
"""Look for personal data in everything git would publish. Run it before every commit and push.

  python tests/privacy_scan.py [EXTRA_PATTERN...]

Checks files that are tracked or not ignored: text, file names, and the readable strings of binary files.
It looks for home folders, private IP addresses, e-mails, this computer's user and host names, and the patterns
(one regular expression per line) in .privacy-patterns, a local file that git ignores: write your own names,
folders and projects there, never here. Also checks the e-mail of the commits. Exit 1 if it finds anything.
"""
import getpass
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GENERIC = {
    "home folder": r"/home/(?!runner\b)[a-z][\w.-]+|/Users/[A-Za-z][\w.-]+|[A-Z]:\\+Users\\+\w+",
    "private address": r"\b(?:192\.168|10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01]))\.(?!0\.0/)\d{1,3}\.\d{1,3}\b",
    "e-mail": r"[\w.+-]+@(?!example\.|users\.noreply\.github\.com)[\w-]+\.(?:com|org|net|es|io|dev|eu)\b",
    "secret": r"(?:ghp_|github_pat_|sk-ant-|AKIA)[A-Za-z0-9_-]{12,}|-----BEGIN [A-Z ]*PRIVATE KEY",
}


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    pats = dict(GENERIC)
    ci = os.environ.get("CI")
    for label, v in (("user name", getpass.getuser()), ("host name", socket.gethostname().split(".")[0])):
        if len(v) > 3 and not ci:
            pats[label] = r"\b" + re.escape(v) + r"\b"
    local = ROOT / ".privacy-patterns"
    mine = [x.strip() for x in local.read_text(encoding="utf-8").splitlines() if x.strip() and x[0] != "#"] if local.is_file() else []
    for i, p in enumerate(mine + sys.argv[1:], 1):
        pats[f"own pattern {i}"] = p
    rx = {k: re.compile(v, re.I if k.startswith(("own", "user", "host")) else 0) for k, v in pats.items()}
    found = 0
    files = [f for f in git("ls-files", "-z", "--cached", "--others", "--exclude-standard").split("\0") if f]
    for name in files:
        path = ROOT / name
        if not path.is_file():
            continue
        data = path.read_bytes()
        if b"\0" in data[:8000]:
            text = "\n".join(m.decode("ascii") for m in re.findall(rb"[\x20-\x7e]{6,}", data))
        else:
            text = data.decode("utf-8", errors="replace")
        for n, line in enumerate([name, *text.splitlines()]):
            for label, r in rx.items():
                if name.endswith("privacy_scan.py") and label in GENERIC:
                    continue
                if m := r.search(line):
                    found += 1
                    print(f"{name}:{n}: {label}: {m.group(0)[:80]}")
    mails = set(git("log", "--all", "--format=%ae%n%ce").split())
    if not ci:
        mails.add(git("config", "user.email").strip())
    bad = [m for m in mails if m and not m.endswith("noreply.github.com")]
    if bad and not ci:
        found += 1
        print("commit e-mail: use the noreply address of GitHub (git config user.email)")
    print(f"{len(files)} files, {len(mine)} own patterns")
    print("PRIVACY_SCAN_OK" if not found else f"PRIVACY_SCAN_FOUND {found}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
