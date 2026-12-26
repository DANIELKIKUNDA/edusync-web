"""Loads the official referential (provisioning). Idempotent: an unchanged version (same checksum) is skipped; a changed
one is rewritten. The files are validated first (domain.referential) and the database constraints check the weighting again."""
from __future__ import annotations

from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION, load, programme_lines
from edusync.modules.pedagogy.ports.referential import ReferentialStore


def load_referential(store: ReferentialStore, version: str = CURRENT_VERSION) -> str:
    ref = load(version)
    if store.checksum(ref.version) == ref.checksum:
        return f"Référentiel {ref.version} : déjà à jour"
    lines = programme_lines(ref)
    store.replace(ref, lines)
    return (f"Référentiel {ref.version} : {len(ref.options)} options, {len(ref.classes)} classes, {len(ref.courses)} cours, "
            f"{len(ref.programmes)} programmes, {len(lines)} lignes")
