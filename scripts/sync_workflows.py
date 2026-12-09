#!/usr/bin/env python3
"""Generate legacy Antigravity workflows (.agents/workflows/<name>.md) from the canonical skills.

Antigravity documents workflows as deprecated in favour of skills (docs checked 2026-12-09), but existing
workflows still work and give slash commands in older builds. Skills are the source of truth; edit those,
then run `make sync-workflows`. Workflow files are limited to 12,000 characters.
"""
import json, pathlib, re
import yaml

root = pathlib.Path(__file__).resolve().parent.parent
src = root / ".agents" / "skills"
dst = root / ".agents" / "workflows"
dst.mkdir(parents=True, exist_ok=True)
for skill in sorted(src.glob("*/SKILL.md")):
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", skill.read_text(), re.S)
    fm, body = yaml.safe_load(m.group(1)), m.group(2).strip()
    name = fm.get("name", skill.parent.name)
    body = re.sub(r"^# .*\n", "", body, count=1).strip()  # drop the skill's own H1, we write the workflow title
    title = name.replace("-", " ").capitalize()
    text = (f"---\ndescription: {json.dumps(fm['description'].split('. ')[0].rstrip('.') + '.')}\n---\n\n"
            f"# {title}\n\n_Generated from `.agents/skills/{name}/SKILL.md` by `scripts/sync_workflows.py`. Do not edit here._\n\n{body}\n")
    assert len(text) <= 12000, f"{name} workflow exceeds 12,000 characters"
    (dst / f"{name}.md").write_text(text)
    print("wrote", (dst / f"{name}.md").relative_to(root))
