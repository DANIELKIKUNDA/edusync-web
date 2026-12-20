"""Garde-fou d'architecture (propriétaire, 20/12/2026 ; ADR-002 et ADR-005) : DDD, hexagonale, commands / queries.

Règles vérifiées sur backend/src/edusync/modules, par lecture du code (AST, rien n'est exécuté) :
  1. le domaine n'importe aucune technique (FastAPI, SQLAlchemy, Redis…) ni les couches extérieures, et n'a pas de SQL ;
  2. pas de SQL dans `api` ni dans `application` : il vit dans un adaptateur, derrière un port ;
  3. un module a sa couche `application` ;
  4. un read model (adaptateur `*read_model*.py`) lit seulement.
Les écarts d'avant la règle sont comptés, fichier par fichier, dans architecture_baseline.json : ils ne peuvent que
DIMINUER. Après un nettoyage :  python tools/ci/architecture_guard.py --update   (refuse toute augmentation).
"""
from __future__ import annotations

import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "backend/src/edusync"
BASELINE = Path(__file__).with_name("architecture_baseline.json")
# Uppercase on purpose: a French or English sentence (« Select a class ») is not a query.
SQL = re.compile(r"^\s*(?:--[^\n]*\n\s*)*(?:SELECT\s|INSERT\s+INTO\s|UPDATE\s+[\w.\"{}]+\s|DELETE\s+FROM\s|WITH\s+(?:RECURSIVE\s+)?\w+\s*(?:\([^)]*\)\s*)?AS\s|MERGE\s+INTO\s|TRUNCATE\s|LOCK\s+TABLE\s)")
WRITES = re.compile(r"\b(?:INSERT\s+INTO|UPDATE\s+[\w.\"]+\s+(?:\w+\s+)?SET|DELETE\s+FROM|MERGE\s+INTO|TRUNCATE)\b")
TECHNICAL = {"fastapi", "starlette", "sqlalchemy", "psycopg", "asyncpg", "redis", "httpx", "requests", "boto3", "pydantic"}
OUTER = re.compile(r"^edusync\.(?:adapters|bootstrap|shared\.infrastructure|modules\.\w+\.(?:api|application|adapters|infrastructure))(?:\.|$)")


def strings(tree: ast.AST):
    """Every string of the code; an f-string counts once, through its whole text."""
    inside = {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in ast.walk(node) if part is not node}
    for node in ast.walk(tree):
        if id(node) in inside:
            continue
        if isinstance(node, ast.JoinedStr):
            yield "".join(p.value if isinstance(p, ast.Constant) and isinstance(p.value, str) else "{x}" for p in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value


def count_sql(tree: ast.AST) -> int:
    return sum(1 for s in strings(tree) if SQL.match(s))


def imports(tree: ast.AST):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module


def scan(source: Path = SOURCE) -> dict:
    """{"sql": {file: count}, "without_application": [modules], "errors": [rules that accept no exception]}"""
    sql: dict[str, int] = {}
    errors: list[str] = []
    for path in sorted((source / "modules").rglob("*.py")):
        rel = path.relative_to(source).as_posix()
        layer = rel.split("/")[2] if rel.count("/") >= 2 else ""
        if layer not in ("domain", "api", "application"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        found = count_sql(tree)
        if layer == "domain":
            if found:
                errors.append(f"{rel} : du SQL dans le domaine")
            errors += [f"{rel} : le domaine importe {name}" for name in imports(tree)
                       if name.split(".")[0] in TECHNICAL or OUTER.match(name)]
        elif found:
            sql[rel] = found
    for path in sorted(source.rglob("*read_model*.py")):
        if any(WRITES.search(s) for s in strings(ast.parse(path.read_text(encoding="utf-8")))):
            errors.append(f"{path.relative_to(source).as_posix()} : un read model écrit dans la base")
    modules = [p for p in sorted((source / "modules").iterdir()) if p.is_dir() and any(p.rglob("*.py"))]
    return {"sql": sql, "without_application": [p.name for p in modules if not any((p / "application").glob("*.py"))], "errors": errors}


def compare(now: dict, before: dict) -> tuple[list[str], list[str]]:
    """(refused, cleaned up but still in the list)"""
    bad, stale = list(now["errors"]), []
    for rel in sorted(set(now["sql"]) | set(before["sql"])):
        n, b = now["sql"].get(rel, 0), before["sql"].get(rel, 0)
        if n > b:
            bad.append(f"{rel} : {n} requêtes SQL, {b} permises. Écrire la requête dans un adaptateur, derrière un port (ADR-005).")
        elif n < b:
            stale.append(f"{rel} : {b} → {n}")
    for name in now["without_application"]:
        if name not in before["without_application"]:
            bad.append(f"modules/{name} : pas de couche application (command ou query)")
    stale += [f"modules/{m} : a maintenant sa couche application" for m in before["without_application"] if m not in now["without_application"]]
    return bad, stale


def main(argv: list[str]) -> int:
    now = scan()
    kept = {"sql": now["sql"], "without_application": now["without_application"]}
    if "--update" in argv and not BASELINE.exists():
        before = kept
    else:
        before = json.loads(BASELINE.read_text(encoding="utf-8"))
    bad, stale = compare(now, before)
    for line in bad:
        print(f"REFUSÉ  {line}")
    if bad:
        return 1
    if "--update" in argv:
        BASELINE.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        stale = []
    for line in stale:
        print(f"NETTOYÉ {line} — lancer : python tools/ci/architecture_guard.py --update")
    api = sum(n for f, n in now["sql"].items() if "/api/" in f)
    print(f"Écarts restants : {api} requêtes SQL dans api, {sum(now['sql'].values()) - api} dans application, "
          f"{len(now['without_application'])} modules sans couche application.")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
