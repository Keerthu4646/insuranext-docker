#!/usr/bin/env python3
"""Refresh the generated blocks inside docs/specs/*.md so specs never drift from the contract:
  <!-- BEGIN:api -->  ... endpoint table from services/<svc>/specs/openapi.yaml
  <!-- BEGIN:data --> ... table/column list from the service's SQLAlchemy models
Narrative sections (architecture, rules, acceptance criteria) are hand-written and reviewed."""

import importlib
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "libs" / "insurance_common"))
INFRA = {"outbox_events", "processed_events", "audit_log"}


def api_table(svc: str) -> str:
    spec = yaml.safe_load((ROOT / "services" / svc / "specs" / "openapi.yaml").read_text(encoding="utf-8"))
    rows = ["| Method | Path | Summary | Auth |", "|---|---|---|---|"]
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            auth = "Bearer JWT" if op.get("security") else "public"
            rows.append(f"| {method.upper()} | `{path}` | {op.get('summary', '')} | {auth} |")
    return "\n".join(rows)


def data_table(svc: str) -> str:
    path = str(ROOT / "services" / svc)
    for m in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[m]
    sys.path.insert(0, path)
    try:
        models = importlib.import_module("app.models")
    finally:
        sys.path.remove(path)
    out = []
    for t in models.Base.metadata.sorted_tables:
        if t.name in INFRA:
            continue
        cols = ", ".join(f"`{c.name}`{' (PK)' if c.primary_key else ''}" for c in t.columns)
        out.append(f"- **{t.name}**: {cols}")
    out.append("- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`")
    return "\n".join(out)


def fill(text: str, tag: str, content: str) -> str:
    return re.sub(rf"<!-- BEGIN:{tag} -->.*?<!-- END:{tag} -->", f"<!-- BEGIN:{tag} -->\n{content}\n<!-- END:{tag} -->", text, flags=re.S)


for md in sorted((ROOT / "docs" / "specs").glob("*-service.md")):
    svc = md.stem
    text = md.read_text(encoding="utf-8")
    text = fill(text, "api", api_table(svc))
    text = fill(text, "data", data_table(svc))
    md.write_text(text, encoding="utf-8")
    print(f"refreshed {md.relative_to(ROOT)}")
