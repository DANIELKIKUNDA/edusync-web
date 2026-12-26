"""The list of schools as a spreadsheet file (UTF-8 with BOM, « ; »), safe against formulas."""
from __future__ import annotations

import csv
import io

_WORDS = {"ACTIVE": "Active", "SUSPENDED": "Suspendue", "DISABLED": "Désactivée", "COMPLETE": "Configuration complète", "INCOMPLETE": "À finaliser",
          "ADMIN_PENDING": "Activation en attente", "ADMIN_MISSING": "Administrateur à créer"}
_HEAD = ["Nom de l’école", "Code EduSync", "Promoteur / contact", "Téléphone du contact", "Province", "Ville", "Statut", "Configuration", "Utilisateurs actifs", "Créée le"]
_TYPED = ("name", "code", "contact_name", "contact_phone_display", "province", "city")


def _safe(v):
    return "" if v is None else "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def schools_csv(rows) -> str:
    out = io.StringIO()
    w = csv.writer(out, delimiter=";")
    w.writerow(_HEAD)
    for r in rows:
        w.writerow([_safe(r[k]) for k in _TYPED] + [_WORDS[r["status"]], _WORDS[r["config_state"]], r["users_count"], r["created_at"].date().isoformat()])
    return "\ufeff" + out.getvalue()
