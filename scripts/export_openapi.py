#!/usr/bin/env python3
"""Export (or --check) each service's OpenAPI contract into services/<svc>/specs/openapi.yaml.

Spec-driven workflow: the committed specs are the contract. After an APPROVED spec change,
run `make spec` to regenerate; CI runs the per-service contract tests which fail on drift.
"""

import argparse
import importlib
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "libs" / "insurance_common"))
from insurance_common.testing import base_test_env

SERVICES = ["auth", "customer", "premium", "policy", "payment", "notification", "admin", "document", "claims"]


def build(name: str):
    path = str(ROOT / "services" / f"{name}-service")
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[m]
    sys.path.insert(0, path)
    try:
        main, config = importlib.import_module("app.main"), importlib.import_module("app.config")
        return main.create_app(config.Settings(**base_test_env(f"{name}-service"))).openapi()
    finally:
        sys.path.remove(path)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="fail if committed specs differ")
    args = ap.parse_args()
    drift = []
    for name in SERVICES:
        spec = yaml.safe_dump(build(name), sort_keys=False, allow_unicode=True)
        target = ROOT / "services" / f"{name}-service" / "specs" / "openapi.yaml"
        if args.check:
            if not target.exists() or target.read_text(encoding="utf-8") != spec:
                drift.append(name)
        else:
            target.write_text(spec, encoding="utf-8")
            print(f"wrote {target.relative_to(ROOT)}")
    if drift:
        print(f"OpenAPI drift in: {', '.join(drift)}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
