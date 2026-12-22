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
            continue
        # the adapter is handed to a use case: `use_case(PostgresXxxDesk(conn), ...)`
        caller = re.search(r"(?:(\w+)\.)?(\w+)\(\s*$", route[:m.start()])
        if caller:
            methods = _methods(m.group(1))
            case = _use_case(caller.group(1) or "", caller.group(2), tuple(methods))
            used = [methods[n] for n in methods if re.search(rf"\.{n}\b", case)]
            yield m.start(), "\n".join([case, *used])


@lru_cache(maxsize=None)
def _use_case(module: str, name: str, methods: tuple[str, ...]) -> str:
    """Source of the application function (modules/*/application/*.py) called `module.name(` or `name(` that works
    with the adapter whose methods are given."""
    found = []
    for path in sorted((ADAPTERS.parent / "modules").glob(f"*/application/{module or '*'}.py")):
        src = path.read_text(encoding="utf-8")
        for node in ast.parse(src).body:
            if isinstance(node, ast.FunctionDef) and node.name == name:
                case = ast.get_source_segment(src, node)
                if any(re.search(rf"\.{m}\b", case) for m in methods):
                    found.append(case)
    if len(found) != 1:
        raise LookupError(f"use case {name}: {len(found)} definitions")
    return found[0]


MODULES = ADAPTERS.parent / "modules"


def _application_calls(route: str):
    """Source of each application function the source calls, resolved through its own imports
    (`from edusync.modules.X.application import queries` then `queries.f(`, or `from ….application.Y import f` then `f(`)."""
    files: dict[str, Path] = {}
    for mod, names in re.findall(r"from edusync\.modules\.(\w+)\.application import ([\w, ]+)", route):
        for n in (x.strip() for x in names.split(",")):
            files[n] = MODULES / mod / "application" / f"{n}.py"
    for mod, sub, names in re.findall(r"from edusync\.modules\.(\w+)\.application\.(\w+) import ([\w, ]+)", route):
        for n in (x.strip() for x in names.split(",")):
            files["." + n] = MODULES / mod / "application" / f"{sub}.py"
    for m in re.finditer(r"(?<![\w.])(?:(\w+)\.)?(\w+)\(", route):
        path = files.get(m.group(1)) if m.group(1) else files.get("." + m.group(2))
        if path is None or not path.exists():
            continue
        src = path.read_text(encoding="utf-8")
        for node in ast.parse(src).body:
            if isinstance(node, ast.FunctionDef) and node.name == m.group(2):
                yield ast.get_source_segment(src, node)


def with_called_methods(route: str, _seen: set | None = None) -> str:
    """The route source, then what it runs: the adapter methods it calls, and the application functions it calls with
    what those run in turn (never a whole adapter or module)."""
    seen = set() if _seen is None else _seen
    parts = [route] if _seen is None else []
    for _, method in _calls(route):
        if method not in seen:
            seen.add(method); parts.append(method)
    for case in _application_calls(route):
        if case not in seen:
            seen.add(case); parts.append(case)
            parts.append(with_called_methods(case, seen))
    return "\n".join(p for p in parts if p)


def index_of(route: str, token: str) -> int:
    """Where `token` happens in the route: written in it, or inside an adapter method called at that position."""
    places = [route.find(token)] if token in route else []
    places += [pos for pos, method in _calls(route) if token in method]
    if not places:
        raise ValueError(f"{token!r} neither in the route nor in an adapter method it calls")
    return min(places)
