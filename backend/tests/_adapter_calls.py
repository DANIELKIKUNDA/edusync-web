"""Contract tests that read a route's source (architecture of 20/12/2026).

The SQL of a route now lives in the adapter methods it calls. A check such as « this route locks the row » must stay
bound to *that* route: these helpers add only the methods the given source calls, never the whole adapter."""
from __future__ import annotations

import ast
import re
from functools import lru_cache
from pathlib import Path

ADAPTERS = Path(__file__).resolve().parents[1] / "src/edusync/adapters"
_CALL = re.compile(r"\b(Postgres\w+Desk)\(")


@lru_cache(maxsize=None)
def _methods(cls: str) -> dict[str, str]:
    for path in sorted(ADAPTERS.glob("postgres_*.py")):
        src = path.read_text(encoding="utf-8")
        if f"class {cls}" not in src:
            continue
        tree = ast.parse(src)
        consts = {t.id: ast.get_source_segment(src, node) for node in tree.body if isinstance(node, ast.Assign)
                  for t in node.targets if isinstance(t, ast.Name)}
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and node.name == cls:
                return {m.name: _with_constants(ast.get_source_segment(src, m), consts) for m in node.body if isinstance(m, ast.FunctionDef)}
    raise LookupError(cls)


def _with_constants(method: str, consts: dict[str, str]) -> str:
    """A method plus the module-level SQL constants it uses (they are part of what the method runs)."""
    parts, todo, seen = [method], [method], set()
    while todo:
        piece = todo.pop()
        for name, source in consts.items():
            if name not in seen and re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", piece):
                seen.add(name); parts.append(source); todo.append(source)
    return "\n".join(parts)


def _calls(route: str):
    """(position in route, method source) for each `PostgresXxxDesk(conn).method(` the route makes."""
    for m in _CALL.finditer(route):
        depth, i = 0, m.end() - 1
        while True:                                   # skip the constructor's arguments
            depth += {"(": 1, ")": -1}.get(route[i], 0)
            i += 1
            if depth == 0:
                break
        name = re.match(r"\.(\w+)\(", route[i:])
        if name:
            yield m.start(), _methods(m.group(1))[name.group(1)]


def with_called_methods(route: str) -> str:
    """The route source followed by the source of every adapter method it calls."""
    seen, parts = set(), [route]
    for _, method in _calls(route):
        if method not in seen:
            seen.add(method); parts.append(method)
    return "\n".join(parts)


def index_of(route: str, token: str) -> int:
    """Where `token` happens in the route: written in it, or inside an adapter method called at that position."""
    places = [route.find(token)] if token in route else []
    places += [pos for pos, method in _calls(route) if token in method]
    if not places:
        raise ValueError(f"{token!r} neither in the route nor in an adapter method it calls")
    return min(places)
