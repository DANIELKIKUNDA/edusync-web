"""« Imprimer le palmarès » without network (robot de tous les rôles, 01/01/2027): the device keeps the copy the server makes,
through the ONE address of the Pédagogie offline copies, with the same function and rights as the normal printing."""
import base64
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.responses import Response

from edusync.modules.pedagogy.api import documents_offline, honours


def test_le_palmares_passe_par_la_meme_fonction_que_l_impression(monkeypatch):
    seen = {}

    def fake(**kw):
        seen.update(kw)
        return Response(b"%PDF-palmares", media_type="application/pdf", headers={"Content-Disposition": 'attachment; filename="palmares-SEC-TG.pdf"'})
    monkeypatch.setattr(honours, "palmares", fake)
    actor, services = SimpleNamespace(), SimpleNamespace()
    out = documents_offline.offline_copy(kind="palmares", class_id=None, section_code="SEC", column="TG", course_code=None, period=None,
                                         with_marks=True, actor=actor, services=services, _module=actor)
    assert seen == {"section_code": "SEC", "column": "TG", "actor": actor, "services": services}
    assert base64.b64decode(out["data"]) == b"%PDF-palmares" and out["filename"] == "palmares-SEC-TG.pdf" and out["kind"] == "palmares"


def test_sans_section_ni_classe_le_document_est_refuse():
    for kind, extra in (("best", {"class_id": None, "section_code": None}), ("bulletins", {"class_id": None, "section_code": None})):
        with pytest.raises(HTTPException) as e:
            documents_offline.offline_copy(kind=kind, column="TG", course_code=None, period=None, with_marks=True,
                                           actor=SimpleNamespace(), services=SimpleNamespace(), _module=SimpleNamespace(), **extra)
        assert e.value.status_code == 422
