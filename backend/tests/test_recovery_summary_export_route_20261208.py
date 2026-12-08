"""Synthèses de recouvrement : le PDF / Excel doit atteindre l'export (08/12/2026 : « Synthèse inconnue »)."""
import re
from starlette.routing import Match

from edusync.modules.finance_recovery.api.router import router


def _endpoint(path):
    for r in router.routes:
        m, child = r.matches({"type": "http", "path": path, "method": "GET", "root_path": ""})
        if m == Match.FULL:
            return r.endpoint.__name__, child.get("path_params")


def test_summary_exports_reach_the_export_route():
    for kind in ("class", "section", "school"):
        assert _endpoint(f"/summary/{kind}") == ("summary", {"kind": kind})
        for fmt in ("pdf", "xlsx"):
            assert _endpoint(f"/summary/{kind}.{fmt}") == ("summary_export", {"kind": kind, "fmt": fmt})


def test_no_export_route_of_the_application_is_hidden_by_an_earlier_route():
    from edusync.bootstrap.app import create_app
    from fastapi.routing import APIRoute
    routes = [r for r in create_app().routes if isinstance(r, APIRoute)]
    hidden = []
    for i, r in enumerate(routes):
        if not re.search(r"\.(\{fmt\}|pdf|xlsx|csv)$", r.path):
            continue
        sample = re.sub(r"\{fmt\}", "pdf", r.path)
        sample = re.sub(r"\{[^}]+\}", "00000000-0000-4000-8000-000000000000", sample)
        for prev in routes[:i]:
            if set(prev.methods) & set(r.methods) and prev.path_regex.match(sample):
                hidden.append((r.path, prev.path))
                break
    assert hidden == []
