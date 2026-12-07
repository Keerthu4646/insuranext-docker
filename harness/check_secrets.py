#!/usr/bin/env python3
"""Guardian: fail if anything that looks like a secret is committed.
Runs in pre-commit and CI (alongside gitleaks). Allow-list with an inline `# secret-scan: ignore`."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "node_modules", "dist", ".venv", "__pycache__", ".run", ".secrets", ".pytest_cache", ".ruff_cache"}
SKIP_FILES = {"package-lock.json"}
PATTERNS = {
    "private key": re.compile(r"-----BEGIN (RSA |EC |OPENSSH |)PRIVATE KEY-----"),
    "aws access key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "github token": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}"),
    "slack token": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "generic api key": re.compile(r"(?i)(api[_-]?key|secret[_-]?key)\s*[:=]\s*['\"][A-Za-z0-9/+_\-]{24,}['\"]"),
    "jwt": re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    "db url with password": re.compile(r"postgres(ql)?(\+\w+)?://[^:\s/]+:(?!insurance@|\$\{|\$\(|<)[^@\s]{6,}@"),
}
ENV_REF = re.compile(r"://[^@\s]*:\$\{[A-Z_]+\}@")
FORBIDDEN_FILES = re.compile(r"(^|/)(\.env|id_rsa|.*\.pem|.*\.p12|credentials\.json)$")


def main() -> int:
    findings = []
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT).as_posix()
        if any(part in SKIP_DIRS for part in path.parts) or not path.is_file() or path.name in SKIP_FILES:
            continue
        if FORBIDDEN_FILES.search(rel):
            findings.append(f"{rel}: forbidden file type committed")
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for n, line in enumerate(text.splitlines(), 1):
            if "secret-scan: ignore" in line:
                continue
            for name, rx in PATTERNS.items():
                if name == "db url with password" and ENV_REF.search(line):
                    continue  # credentials injected from environment, e.g. ${POSTGRES_PASSWORD}
                if rx.search(line):
                    findings.append(f"{rel}:{n}: possible {name}")
    for f in findings:
        print(f"SECRET-SCAN: {f}")
    print(f"secret scan: {len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
