#!/usr/bin/env python3
"""Import-parity check: every third-party import in app/ must be a declared
runtime dependency in pyproject.toml.

Catches dependency-classification errors (e.g. httpx living only in dev
extras, pydantic riding in as a transitive dep) that pass all tests on a
dev machine but break a clean production install.

Stdlib only. Exit 1 listing undeclared imports; exit 0 on parity.
"""
from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent

# import name -> distribution name in pyproject (PEP 503 normalised on compare)
IMPORT_ALIASES = {
    "bs4": "beautifulsoup4",
    "readability": "readability-lxml",
}


def third_party_imports(app_dir: Path) -> set[str]:
    names: set[str] = set()
    for path in sorted(app_dir.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split(".")[0])
    return names


def declared_deps(pyproject: Path) -> set[str]:
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]

    def norm(name: str) -> str:
        return re.sub(r"[-_.]+", "-", name).lower()

    return {norm(re.match(r"[A-Za-z0-9._-]+", dep).group()) for dep in deps}


def main() -> int:
    imported = third_party_imports(BACKEND / "app")
    stdlib = set(sys.stdlib_module_names)
    third_party = {
        IMPORT_ALIASES.get(name, name)
        for name in imported
        if name not in stdlib and name != "app"
    }
    declared = declared_deps(BACKEND / "pyproject.toml")
    undeclared = third_party - declared
    if undeclared:
        print("ERROR: imported in app/ but not declared in [project] dependencies:")
        for name in sorted(undeclared):
            print(f"  {name}")
        return 1
    print(f"import-parity OK: {len(third_party)} third-party imports all declared.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
