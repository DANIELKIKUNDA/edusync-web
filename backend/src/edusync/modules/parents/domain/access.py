"""How a parent enters: his phone, the code the school hands over once, then his own password. Pure."""
from __future__ import annotations

import re
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

CODE_DAYS = 30                 # the paper given at the school is good for a month
CODE_FAILURES = 10             # beyond, the paper is worth nothing: the school prints another
MIN_PASSWORD = 8


class CodeRefused(ValueError):
    """One answer for every wrong phone or code: nobody learns which families have an account."""

    def __init__(self):
        super().__init__("Ce numéro et ce code ne vont pas ensemble, ou le code n’est plus valable. Vérifiez le papier, sinon demandez un nouveau code à l’école.")


class AccountExists(ValueError):
    """This phone already has a password: the parent types it, or chooses a new one knowingly."""

    def __init__(self):
        super().__init__("Ce numéro a déjà un compte EduSync Parents. Tapez votre mot de passe actuel pour y ajouter cette école.")


def phone_of(value: str | None) -> str | None:
    """081 234 5678, 81 234 5678, 243…, 00243…, +243… are one number. None when it is not a phone number."""
    raw = (value or "").strip()
    digits = re.sub(r"\D", "", raw)
    if raw.startswith("+"):
        pass
    elif digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("0") and len(digits) == 10:
        digits = "243" + digits[1:]
    elif len(digits) == 9:
        digits = "243" + digits
    if digits.startswith("2430") and len(digits) == 13:         # +243 (0)81…, written on many files
        digits = "243" + digits[4:]
    if digits.startswith("243") and len(digits) != 12:
        return None
    return "+" + digits if 8 <= len(digits) <= 15 and digits[0] != "0" else None


def new_code() -> str:
    return f"{secrets.randbelow(10 ** 8):08d}"


def code_digits(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def code_shown(code: str) -> str:
    """1234 5678: read and typed by groups of four."""
    return f"{code[:4]} {code[4:]}"


def expiry(now: datetime) -> datetime:
    return now + timedelta(days=CODE_DAYS)


@dataclass(frozen=True, slots=True)
class WaitingCode:
    id: str
    school_id: str
    guardian_id: str
    full_name: str
    fingerprint: str
    failures: int
    expires_at: datetime

    def opens(self, fingerprint: str, now: datetime) -> bool:
        return self.failures < CODE_FAILURES and now < self.expires_at and secrets.compare_digest(self.fingerprint, fingerprint)


def check_password(password: str, phone: str) -> str:
    """Long enough, and not the first thing a pupil of the house would try."""
    if len(password or "") < MIN_PASSWORD:
        raise ValueError(f"Choisissez un mot de passe d’au moins {MIN_PASSWORD} caractères.")
    digits = re.sub(r"\D", "", password)
    if len(set(password)) < 4 or (digits == password and (digits in "01234567890123456789" or digits in "98765432109876543210")):
        raise ValueError("Ce mot de passe est trop facile à deviner. Mélangez un mot et des chiffres.")
    if len(digits) >= 8 and digits[-8:] == phone[-8:]:
        raise ValueError("N’utilisez pas votre numéro de téléphone comme mot de passe.")
    return password


def check_entry(password: str, phone: str, *, has_account: bool, forgot: bool, matches: Callable[[], bool]) -> None:
    """The first entry chooses a password; an account that exists is proven by its own, or given a new one knowingly.

    A code proves the family of ONE school. A new password chosen with it closes the other schools until their own code: a paper
    lost at one school never opens the children of another."""
    if not has_account or forgot:
        check_password(password, phone)
    elif not matches():
        raise AccountExists


def access_state(phone: str | None, linked: bool, waiting: bool) -> str:
    """Where a pupil's parent stands: already in the portal, no usable phone, holding a code, or nothing yet."""
    return "ACTIVE" if linked else "NO_PHONE" if phone_of(phone) is None else "WAITING" if waiting else "NONE"
