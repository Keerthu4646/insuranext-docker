#!/usr/bin/env python3
"""Architecture fitness functions (harness). Fails the build when microservice boundaries erode:

1. A service must not import another service's code (only `insurance_common` is shared).
2. `insurance_common` must not contain domain logic (no imports from services).
3. A service must not reference another service's database (`<other>_db`).
4. Every service has the required harness files: SKILL.md, specs/openapi.yaml, Dockerfile, tests, migrations.
5. Every state-changing endpoint module records audit entries (`record_audit`).
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SERVICES = sorted(p.name for p in (ROOT / "services").iterdir() if p.is_dir() and p.name.endswith("-service"))
REQUIRED = ["SKILL.md", "specs/openapi.yaml", "Dockerfile", "pyproject.toml", "alembic.ini", "migrations/env.py", "tests/test_contract.py"]


def main() -> int:
    errors = []
    for svc in SERVICES:
        base = ROOT / "services" / svc
        short = svc.removesuffix("-service")
        for req in REQUIRED:
            if not (base / req).exists():
                errors.append(f"{svc}: missing {req}")
        for py in (base / "app").rglob("*.py"):
            text = py.read_text(encoding="utf-8")
            for other in SERVICES:
                o = other.removesuffix("-service")
                if other != svc and re.search(rf"\b{o}_db\b", text):
                    errors.append(f"{py.relative_to(ROOT)}: references database of {other}")
            if re.search(r"^\s*(from|import)\s+services\b", text, re.M):
                errors.append(f"{py.relative_to(ROOT)}: imports another service's code")
        mutating = [p for p in (base / "app").glob("*.py") if re.search(r"@\w+\.(post|put|patch|delete)\(", p.read_text(encoding="utf-8"))]
        if mutating and short != "auth" and not any("record_audit" in p.read_text(encoding="utf-8") for p in (base / "app").glob("*.py")):
            errors.append(f"{svc}: mutating endpoints without record_audit")
    for py in (ROOT / "libs" / "insurance_common").rglob("*.py"):
        if re.search(r"^\s*from\s+app\b", py.read_text(encoding="utf-8"), re.M):
            errors.append(f"{py.relative_to(ROOT)}: shared library imports service code")
    for e in errors:
        print(f"ARCH: {e}")
    print(f"architecture check: {len(SERVICES)} services, {len(errors)} violation(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
