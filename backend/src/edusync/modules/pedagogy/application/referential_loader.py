"""Loads the official referential into the shared ref_* tables (provisioning, owner connection). Idempotent: an
unchanged version (same checksum) is skipped; a changed one is rewritten in the same transaction. The files are
validated first (domain.referential.validate) and the database constraints check the weighting again."""
from __future__ import annotations


from edusync.adapters.postgres_pedagogy_referential_loader import PostgresReferentialLoaderDesk
from edusync.modules.pedagogy.domain.referential import CURRENT_VERSION, MAX_KEYS, Referential, load


def load_referential(conn, version: str = CURRENT_VERSION) -> str:
    ref: Referential = load(version)
    current = PostgresReferentialLoaderDesk(conn).version_checksum({"v": ref.version})
    if current == ref.checksum:
        return f"Référentiel {ref.version} : déjà à jour"
    PostgresReferentialLoaderDesk(conn).save_section(ref.sections)
    PostgresReferentialLoaderDesk(conn).save_option(ref.options)
    PostgresReferentialLoaderDesk(conn).save_class(ref.classes)
    PostgresReferentialLoaderDesk(conn).save_course(ref.courses)
    PostgresReferentialLoaderDesk(conn).ensure_version({"v": ref.version, "y": ref.meta["reference_year"], "d": ref.meta["published_on"]})
    PostgresReferentialLoaderDesk(conn).clear_lines({"v": ref.version})
    rows = []
    for p in ref.programmes:
        for line in p["lines"]:
            rows.append({"v": ref.version, "cls": p["class"], "course": line["course"], "order": line["order"],
                         "mandatory": line["mandatory"], "exam": line["exam"], "calculable": line["calculable"],
                         "semester": p["structure"] == "SEMESTRIEL", "domain": line["domain"], "subdomain": line["subdomain"],
                         **dict(zip(MAX_KEYS, line["max"]))})
    PostgresReferentialLoaderDesk(conn).insert_line(rows)
    PostgresReferentialLoaderDesk(conn).stamp_version({"v": ref.version, "y": ref.meta["reference_year"], "d": ref.meta["published_on"], "c": ref.checksum})
    return (f"Référentiel {ref.version} : {len(ref.options)} options, {len(ref.classes)} classes, {len(ref.courses)} cours, "
            f"{len(ref.programmes)} programmes, {len(rows)} lignes")
