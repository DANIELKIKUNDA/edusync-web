"""Essai de charge : le même serveur, avec une réserve de connexions différente (LOAD_POOL=« gardées,en plus »), pour comparer.

Vide = le serveur tel quel. Ne sert qu'au banc jetable : l'application elle-même n'est pas changée.
"""
from __future__ import annotations

import os

from edusync.bootstrap.app import create_app as real_app
from edusync.shared.infrastructure import postgres


def create_app():
    assert os.environ.get("CI") == "true", "CI jetable seulement"
    value = os.environ.get("LOAD_POOL", "")
    if value:
        kept, extra = (int(x) for x in value.split(","))
        original = postgres.create_engine
        postgres.create_engine = lambda *a, **kw: original(*a, **{**kw, "pool_size": kept, "max_overflow": extra})
    return real_app()
