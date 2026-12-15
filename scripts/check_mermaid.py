#!/usr/bin/env python3
"""Extract every ```mermaid block from docs/**/*.md and README.md and render it with mermaid-cli to prove it parses."""
import os, pathlib, re, subprocess, sys, tempfile, shutil

root = pathlib.Path(__file__).resolve().parent.parent
files = [f for f in [root / "README.md", *sorted((root / "docs").rglob("*.md"))] if f.exists()]
mac_chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
chrome = (
    os.environ.get("PUPPETEER_EXECUTABLE_PATH")
    or shutil.which("google-chrome")
    or shutil.which("chromium")
    or (mac_chrome if pathlib.Path(mac_chrome).exists() else None)
)
cfg = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
cfg.write('{"args":["--no-sandbox"]}'); cfg.close()
env = {**os.environ, "PUPPETEER_EXECUTABLE_PATH": chrome or ""}
if chrome:
    env.setdefault("PUPPETEER_SKIP_DOWNLOAD", "true")
mmdc = shutil.which("mmdc") or ["npx", "--yes", "-p", "@mermaid-js/mermaid-cli", "-p", "puppeteer", "mmdc"]
mmdc = [mmdc] if isinstance(mmdc, str) else mmdc
n = bad = 0
for f in files:
    for i, m in enumerate(re.finditer(r"```mermaid\n(.*?)```", f.read_text(), re.S), 1):
        n += 1
        with tempfile.TemporaryDirectory() as d:
            src = pathlib.Path(d, "d.mmd"); src.write_text(m.group(1))
            r = subprocess.run([*mmdc, "-i", str(src), "-o", str(pathlib.Path(d, "o.svg")), "-p", cfg.name, "-q"],
                               capture_output=True, text=True, env=env)
        ok = r.returncode == 0
        bad += not ok
        print(("ok  " if ok else "FAIL"), f.relative_to(root), f"diagram #{i}", "" if ok else (r.stderr or r.stdout)[-400:])
print(f"{n} diagrams, {bad} failed")
sys.exit(1 if bad else 0)
