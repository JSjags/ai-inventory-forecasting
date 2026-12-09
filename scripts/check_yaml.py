#!/usr/bin/env python3
"""Parse every YAML file in the repo (skips node_modules/.venv) and verify rule/skill frontmatter."""
import pathlib, re, sys
import yaml

root = pathlib.Path(__file__).resolve().parent.parent
skip = {"node_modules", ".venv", ".git", ".next"}
bad = 0
for p in root.rglob("*"):
    if any(part in skip for part in p.parts) or not p.is_file():
        continue
    try:
        if p.suffix in {".yaml", ".yml"}:
            list(yaml.safe_load_all(p.read_text()))
        elif p.parent.name == "rules" and p.parent.parent.name == ".agents" and p.suffix == ".md":
            m = re.match(r"^---\n(.*?)\n---\n", p.read_text(), re.S)
            assert m, "missing frontmatter"
            fm = yaml.safe_load(m.group(1))
            assert fm.get("trigger") in {"always_on", "model_decision", "glob", "manual"}, f"bad trigger {fm.get('trigger')}"
            if fm["trigger"] == "model_decision":
                assert fm.get("description"), "model_decision needs description"
            if fm["trigger"] == "glob":
                assert fm.get("globs"), "glob needs globs"
            assert p.stat().st_size <= 24000, "rule over 24,000 bytes"
        elif p.name == "SKILL.md":
            m = re.match(r"^---\n(.*?)\n---\n", p.read_text(), re.S)
            assert m, "missing frontmatter"
            fm = yaml.safe_load(m.group(1))
            assert fm.get("description") and len(fm["description"]) <= 1024, "description required (<=1024 chars)"
            assert len(p.read_text().encode()) <= 24000, "SKILL.md over 24,000 bytes"
        elif p.parent.name == "workflows" and p.suffix == ".md":
            assert len(p.read_text()) <= 12000, "workflow over 12,000 characters"
            m = re.match(r"^---\n(.*?)\n---\n", p.read_text(), re.S)
            assert m and yaml.safe_load(m.group(1)).get("description"), "workflow needs description frontmatter"
        else:
            continue
        print("ok  ", p.relative_to(root))
    except Exception as e:  # noqa: BLE001
        bad += 1
        print("FAIL", p.relative_to(root), e)
sys.exit(1 if bad else 0)
