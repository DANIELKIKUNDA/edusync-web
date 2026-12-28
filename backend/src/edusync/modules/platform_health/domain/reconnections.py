"""Reconnections asked by the server, by cause, in words the platform team understands. They inform: a changed password is
not an incident, so they never degrade the state of the service."""
from __future__ import annotations

from collections.abc import Mapping

CAUSES = {
    "COOKIE_MISSING": "Appareil sans connexion gardée (première ouverture, navigateur nettoyé)",
    "SESSION_NOT_FOUND": "Connexion trop ancienne ou remplacée",
    "SESSION_REVOKED": "Déconnexion demandée par la personne ou un responsable",
    "PASSWORD_CHANGED": "Mot de passe changé",
    "ACCOUNT_DISABLED": "Compte désactivé",
    "ACCESS_CHANGED": "Droits modifiés ou retirés",
    "SCHOOL_SUSPENDED": "École suspendue",
    "MFA_REQUIRED": "Code de sécurité à refaire",
}


def reconnections(day: Mapping[str, int] | None, week: Mapping[str, int] | None) -> dict:
    component = {"key": "reconnections", "label": "Reconnexions demandées"}
    if day is None or week is None:
        return {**component, "state": "NOT_CONFIGURED", "detail": "Compteur indisponible (cache injoignable)"}
    causes = [{"code": code, "label": label, "count_24h": day.get(code, 0), "count_7d": week.get(code, 0)}
              for code, label in CAUSES.items() if week.get(code, 0) or day.get(code, 0)]
    causes.sort(key=lambda c: (-c["count_24h"], -c["count_7d"], c["label"]))
    total = sum(c["count_24h"] for c in causes)
    return {**component, "state": "OK", "detail": f"{total} sur 24 h" if total else "Aucune sur 24 h", "value": total, "causes": causes}
