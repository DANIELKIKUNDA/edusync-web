"""22/12/2026 : la CI ignore GHSA-rr9w-vmjp-9cg9 (Pillow, ImageMath divisé par -1) tant qu'aucune version corrigée
n'existe. Ce n'est acceptable que si EduSync n'appelle jamais ImageMath : ce test le garantit, et rappelle de retirer
l'exception dès que requirements.lock ne porte plus Pillow 13.0.0."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_pillow_audit_exception():
    code = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "backend/src").rglob("*.py"))
    assert "ImageMath" not in code                                    # the vulnerable function is never used
    lock = (ROOT / "backend/requirements.lock").read_text(encoding="utf-8")
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    if "pillow==13.0.0" not in lock.lower():
        assert "GHSA-rr9w-vmjp-9cg9" not in ci, "Pillow a changé : retirer l'exception GHSA-rr9w-vmjp-9cg9 de la CI"
