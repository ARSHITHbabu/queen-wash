"""Generate the software bill of materials from what is actually installed.

Python: every distribution in the backend virtualenv (importlib.metadata: version, licence
expression / licence field / classifiers, whether it is a direct requirement).
JavaScript: every package under frontend/node_modules reachable from the production
dependencies in frontend/package.json (devDependencies are listed separately; they are build
tools, not shipped).
Models: models/MANIFEST.json plus the files on disk with SHA-256.

Licences are reported as the packages declare them; "UNKNOWN" means the metadata does not say.
Usage: backend/.venv/Scripts/python.exe scripts/generate_bom.py  -> docs/evaluation/bom.json
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COPYLEFT = re.compile(r"\b(A?GPL|LGPL|MPL|EPL|CDDL|SSPL|CC-BY-NC|Commons Clause|BUSL|non-commercial)\b", re.I)


def _req_names(path: Path) -> set[str]:
    names = set()
    if not path.exists():
        return names
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            names.add(re.split(r"[<>=!~;\[ ]", line, 1)[0].lower().replace("_", "-"))
    return names


def py_licence(d: metadata.Distribution) -> str:
    m = d.metadata
    expr = m.get("License-Expression")
    if expr:
        return expr
    classifiers = [c.split("::")[-1].strip() for c in m.get_all("Classifier") or [] if c.startswith("License ::")]
    lic = (m.get("License") or "").strip()
    if lic and len(lic) < 80 and "\n" not in lic:
        return lic + (f" [{'; '.join(classifiers)}]" if classifiers else "")
    if classifiers:
        return "; ".join(classifiers)
    if lic:
        return lic.splitlines()[0][:80] + " (licence text in metadata)"
    return "UNKNOWN"


def python_bom() -> list[dict]:
    runtime = _req_names(ROOT / "backend" / "requirements.txt")
    dev = _req_names(ROOT / "backend" / "requirements-dev.txt")
    out = []
    for d in metadata.distributions():
        name = (d.metadata.get("Name") or "").lower().replace("_", "-")
        if not name:
            continue
        lic = py_licence(d)
        out.append(
            {
                "name": name,
                "version": d.version,
                "licence": lic,
                "scope": "runtime-direct" if name in runtime else "dev" if name in dev else "transitive-or-tooling",
                "copyleft_flag": bool(COPYLEFT.search(lic)),
                "home": d.metadata.get("Home-page") or next((u.split(",", 1)[1].strip() for u in d.metadata.get_all("Project-URL") or [] if "," in u), None),
            }
        )
    return sorted(out, key=lambda x: x["name"])


def npm_bom() -> list[dict]:
    fe = ROOT / "frontend"
    pkg = json.loads((fe / "package.json").read_text(encoding="utf-8"))
    nm = fe / "node_modules"
    seen: dict[str, dict] = {}

    def visit(name: str, scope: str) -> None:
        if name in seen:
            return
        pj = nm / name / "package.json"
        if not pj.exists():
            return
        p = json.loads(pj.read_text(encoding="utf-8"))
        lic = p.get("license") or (p.get("licenses") or [{}])[0].get("type") if isinstance(p.get("licenses"), list) else p.get("license")
        lic = lic if isinstance(lic, str) else json.dumps(lic) if lic else "UNKNOWN"
        seen[name] = {"name": name, "version": p.get("version"), "licence": lic, "scope": scope, "copyleft_flag": bool(COPYLEFT.search(lic))}
        for dep in (p.get("dependencies") or {}):
            visit(dep, scope)

    for dep in pkg.get("dependencies", {}):
        visit(dep, "shipped (bundled into frontend/dist)")
    for dep in pkg.get("devDependencies", {}):
        visit(dep, "build-tool (not shipped)")
    return sorted(seen.values(), key=lambda x: (x["scope"], x["name"]))


def models_bom() -> list[dict]:
    md = ROOT / "models"
    manifest = json.loads((md / "MANIFEST.json").read_text(encoding="utf-8")) if (md / "MANIFEST.json").exists() else {}
    out = []
    for f in sorted(md.rglob("*")):
        if f.is_file() and f.suffix.lower() in (".onnx", ".yaml", ".yml", ".json", ".txt") and f.name != "MANIFEST.json":
            h = hashlib.sha256(f.read_bytes()).hexdigest() if f.suffix == ".onnx" else None
            out.append({"path": f.relative_to(ROOT).as_posix(), "bytes": f.stat().st_size, "sha256": h})
    return [{"manifest": manifest, "files": out}]


def main() -> int:
    py, js = python_bom(), npm_bom()
    doc = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "python": py,
        "npm": js,
        "models": models_bom(),
        "summary": {
            "python_packages": len(py),
            "python_copyleft_flags": [f"{p['name']} {p['version']}: {p['licence']}" for p in py if p["copyleft_flag"]],
            "python_unknown": [f"{p['name']} {p['version']}" for p in py if p["licence"] == "UNKNOWN"],
            "npm_packages": len(js),
            "npm_shipped": sum(1 for p in js if p["scope"].startswith("shipped")),
            "npm_copyleft_flags": [f"{p['name']} {p['version']}: {p['licence']} ({p['scope']})" for p in js if p["copyleft_flag"]],
            "npm_unknown": [f"{p['name']} {p['version']}" for p in js if p["licence"] == "UNKNOWN"],
        },
    }
    out = ROOT / "docs" / "evaluation" / "bom.json"
    out.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    print(json.dumps(doc["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
