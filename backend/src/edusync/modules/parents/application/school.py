"""The school's side of the portal: hand over the codes, withdraw an access, choose what the parents see."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Callable

from edusync.modules.parents.domain.access import code_shown, expiry, new_code, phone_of
from edusync.modules.parents.domain.opening import Opening, check_rule
from edusync.modules.parents.ports.school import AuditTrail, ParentRegister

MANAGE, CONFIGURE = "parents.access.manage", "parents.settings.configure"
MOST = 200
Scopes = tuple[tuple[str, str | None], ...]


@dataclass(frozen=True, slots=True)
class HandOver:
    class_id: str
    student_ids: tuple[str, ...]


def _covers(scopes: Scopes, section: str | None) -> bool:
    return any(t == "SCHOOL" or (t in ("SECTION", "CYCLE") and section and str(v or "").upper() == section.upper()) for t, v in scopes)


def sections_of(scopes: Scopes) -> list[str] | None:
    """None: the whole school."""
    return None if any(t == "SCHOOL" for t, _ in scopes) else sorted({str(v).upper() for t, v in scopes if t in ("SECTION", "CYCLE") and v})


class SchoolSide:
    def __init__(self, register: ParentRegister, scopes: Scopes):
        self.register, self.scopes = register, scopes

    def _class(self, class_id: str) -> None:
        section = self.register.section_of(class_id)
        if section is None:
            raise LookupError("Classe introuvable.")
        if not _covers(self.scopes, section):
            raise PermissionError("Cette classe n’est pas dans votre section.")


class AccessQueries(SchoolSide):
    def classes(self) -> list[dict]:
        return [c for c in self.register.classes() if _covers(self.scopes, c["section_code"])]

    def pupils(self, class_id: str) -> list[dict]:
        self._class(class_id)
        rows = self.register.pupils(class_id)
        for r in rows:
            r["state"] = "ACTIVE" if r.pop("linked") else "NO_PHONE" if phone_of(r["phone"]) is None else "WAITING" if r.pop("waiting") else "NONE"
            r.pop("waiting", None)
        return rows


class AccessHandler(SchoolSide):
    def __init__(self, register: ParentRegister, scopes: Scopes, audit: AuditTrail, fingerprint: Callable[[str, str], str], now: datetime):
        super().__init__(register, scopes)
        self.audit, self.fingerprint, self.now = audit, fingerprint, now

    def hand_over(self, c: HandOver) -> dict:
        """One paper per parent, even with several children. A new code cancels the one before."""
        self._class(c.class_id)
        if not c.student_ids or len(c.student_ids) > MOST:
            raise ValueError(f"Choisissez entre 1 et {MOST} élèves.")
        papers, without_phone = [], []
        until = expiry(self.now)
        for guardian, children in self.register.guardians(c.class_id, list(c.student_ids)):
            phone = phone_of(guardian.phone)
            if phone is None:
                without_phone.append({"guardian": guardian.full_name, "children": children})
                continue
            code = new_code()
            code_id = self.register.keep_code(guardian, phone, self.fingerprint(phone, code), until)
            self.audit.record("PARENT_CODE_ISSUED", "ParentCode", code_id, {"guardian": guardian.id})        # never the code
            papers.append({"guardian": guardian.full_name, "phone": phone, "children": children, "code": code_shown(code), "until": until})
        if not papers:
            raise ValueError("Aucun téléphone enregistré pour ces familles. Ajoutez le numéro du parent dans la fiche de l’élève.")
        return {"papers": papers, "without_phone": without_phone}

    def withdraw(self, class_id: str, guardian_id: str) -> None:
        self._class(class_id)
        if not self.register.withdraw(guardian_id, class_id):
            raise LookupError("Ce parent n’a pas d’accès.")
        self.audit.record("PARENT_ACCESS_WITHDRAWN", "Guardian", guardian_id, {})

    def open(self, school_id: str, opening: Opening) -> None:
        check_rule(opening.bulletin_rule)
        self.register.save_opening(opening)
        self.audit.record("PARENT_PORTAL_SETTINGS", "School", school_id, asdict(opening))
