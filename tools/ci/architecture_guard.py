"""Garde-fou d'architecture (propriétaire, 20/12/2026 ; ADR-002 et ADR-005) : DDD, hexagonale, commands / queries.

Règles vérifiées sur backend/src/edusync/modules, par lecture du code (AST, rien n'est exécuté) :
  1. le domaine n'importe aucune technique (FastAPI, SQLAlchemy, Redis…) ni les couches extérieures, et n'a pas de SQL ;
  2. pas de SQL dans `api`, dans `application` ni à la racine d'un module (programmes de fond) : il vit dans un adaptateur, derrière un port ;
  3. un module a sa couche `application` ;
  4. `application` et `ports` n'importent ni adaptateur, ni `api`, ni technique (web, base, réseau, PDF, Excel, images) : ils passent par un port ;
  5. un module a sa couche `domain` ;
  6. un read model (adaptateur `*read_model*.py`) lit seulement.
Ce qu'il ne voit pas : une règle métier écrite dans `application`. C'est à la relecture de la refuser.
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
# A query written in lowercase: the list of columns tells it from a sentence (« select a class from the list »).
_COLUMN = r"(?:\*|[\w.]+(?:\([^)]*\))?(?:\s+as\s+\w+)?)"
LOWER_SQL = re.compile(rf"^\s*(?:select\s+(?:distinct\s+)?{_COLUMN}(?:\s*,\s*{_COLUMN})*\s+from\s+[\w.{{}}]+|insert\s+into\s+[\w.{{}}]+\s*(?:\(|values|select)"
                       r"|update\s+[\w.{}]+\s+(?:\w+\s+)?set\s|delete\s+from\s+[\w.{}]+|with\s+(?:recursive\s+)?\w+\s+as\s*\()", re.I)
# Leaving the server (web calls, mail, sockets): an adapter's work too.
NETWORK = re.compile(r"^(?:urllib\.request|urllib3|http\.client|aiohttp|smtplib|socket|ftplib)(?:\.|$)")
# What only an adapter may use, besides: drawing a PDF, a workbook, a picture.
DRAWING = {"reportlab", "segno", "openpyxl", "PIL", "pypdf", "fitz"}
INWARD_BROKEN = re.compile(r"^edusync\.(?:adapters|bootstrap|shared\.infrastructure|modules\.\w+\.(?:api|adapters|infrastructure))(?:\.|$)")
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
    return sum(1 for s in strings(tree) if SQL.match(s) or LOWER_SQL.match(s))


def imports(tree: ast.AST, package: tuple[str, ...] = ()):
    """Every imported name in full, « from ....adapters import x » included. `package`: where the file lives."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else ()
            yield from (".".join((*base, *filter(None, [node.module]), a.name)) for a in node.names)


def scan(source: Path = SOURCE) -> dict:
    """{"sql": {file: count}, "outward": {file: count}, "without_application": [modules], "without_domain": [modules], "errors": [rules that accept no exception]}"""
    sql: dict[str, int] = {}
    outward: dict[str, int] = {}
    errors: list[str] = []
    for path in sorted((source / "modules").rglob("*.py")):
        rel = path.relative_to(source).as_posix()
        layer = rel.split("/")[2] if rel.count("/") >= 2 else ""
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=rel)
        found, package = count_sql(tree), ("edusync", *rel.split("/")[:-1])
        if layer == "domain":
            if found:
                errors.append(f"{rel} : du SQL dans le domaine")
            errors += [f"{rel} : le domaine importe {name}" for name in imports(tree, package)
                       if name.split(".")[0] in TECHNICAL or NETWORK.match(name) or OUTER.match(name)]
        elif found:
            sql[rel] = found
        if layer in ("application", "ports"):
            wrong = sum(1 for name in imports(tree, package)
                        if name.split(".")[0] in TECHNICAL | DRAWING or NETWORK.match(name) or INWARD_BROKEN.match(name))
            if wrong:
                outward[rel] = wrong
    for path in sorted(source.rglob("*read_model*.py")):
        if any(WRITES.search(s) for s in strings(ast.parse(path.read_text(encoding="utf-8")))):
            errors.append(f"{path.relative_to(source).as_posix()} : un read model écrit dans la base")
    modules = [p for p in sorted((source / "modules").iterdir()) if p.is_dir() and any(p.rglob("*.py"))]
    without = {f"without_{layer}": [p.name for p in modules if not any((p / layer).glob("*.py"))] for layer in ("application", "domain")}
    return {"sql": sql, "outward": outward, **without, "errors": errors}


def compare(now: dict, before: dict) -> tuple[list[str], list[str]]:
    """(refused, cleaned up but still in the list)"""
    bad, stale = list(now["errors"]), []
    for key, what in (("sql", "requêtes SQL, {b} permises. Écrire la requête dans un adaptateur, derrière un port (ADR-005)."),
                      ("outward", "imports vers l'extérieur, {b} permis. Passer par un port ; la technique va dans un adaptateur.")):
        known = before.get(key, {})
        for rel in sorted(set(now[key]) | set(known)):
            n, b = now[key].get(rel, 0), known.get(rel, 0)
            if n > b:
                bad.append(f"{rel} : {n} {what.format(b=b)}")
            elif n < b:
                stale.append(f"{rel} : {b} → {n}")
    for layer, what in (("application", "command ou query"), ("domain", "règles métier")):
        key = f"without_{layer}"
        known = before.get(key, [])
        bad += [f"modules/{m} : pas de couche {layer} ({what})" for m in now[key] if m not in known]
        stale += [f"modules/{m} : a maintenant sa couche {layer}" for m in known if m not in now[key]]
    return bad, stale


def main(argv: list[str]) -> int:
    now = scan()
    kept = {k: v for k, v in now.items() if k != "errors"}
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
    print(f"Écarts restants : {api} requêtes SQL dans api, {sum(now['sql'].values()) - api} ailleurs dans les modules, "
          f"{len(now['without_application'])} modules sans couche application, {len(now['without_domain'])} sans couche domain, "
          f"{len(now['outward'])} fichiers application ou ports qui sortent sans port.")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
