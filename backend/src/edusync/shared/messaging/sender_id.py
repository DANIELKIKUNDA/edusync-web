"""Alphanumeric SMS sender name, shared by the providers that carry one (ACTOR Hub, D7 Networks).

Airtel does not deliver SMS sent from a number, and operators refuse generic names: EduSync only accepts 3 to 11
letters or digits, with at least one letter, and no generic word such as INFO.
"""
from __future__ import annotations

import re

_SENDER_RX = re.compile(r"[A-Za-z0-9]{3,11}")
GENERIC_SENDERS = frozenset({"INFO", "SMS", "TEST", "ALERT", "ALERTE", "NOTIF", "NOREPLY"})


def sender_problem(sender: str | None) -> str | None:
    """None when the sender name is acceptable, otherwise the French reason shown in the configuration error."""
    s = (sender or "").strip()
    if not _SENDER_RX.fullmatch(s) or s.isdigit():
        return "nom d'expéditeur de 3 à 11 lettres ou chiffres, avec au moins une lettre"
    if s.upper() in GENERIC_SENDERS:
        return "nom d'expéditeur trop générique (choisir par exemple EDUSYNC)"
    return None
