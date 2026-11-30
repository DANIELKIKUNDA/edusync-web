"""Type d'inscription d'un élève importé (propriétaire, 29/11/2026, reprise de l'école Riziki).

L'import mettait « arrivé d'une autre école » (TRANSFER_IN) dès que la colonne « École de provenance » était remplie. Mais
les écoles y écrivent souvent LEUR PROPRE NOM pour un ancien élève (« RIZIKI » pour EXCELLENCIA COLLEGE RIZIKI) : c'est une
réinscription. Les cartes « Nouvelles inscriptions » et « Réinscriptions » étaient alors fausses (264 / 0 au lieu de
377 / 104).

  provenance vide                                  → NEW           (nouvel élève)
  le nom de l'école elle-même, ou « ancien élève »  → REENROLLMENT  (réinscription ; pas d'école d'origine)
  une autre école                                  → TRANSFER_IN   (nouvel élève venu d'une autre école)
"""
from __future__ import annotations

import re
import unicodedata

# Mots qu'une école écrit pour dire « c'est déjà notre élève »
ANCIEN = {"ANCIEN", "ANCIENNE", "ANCIEN ELEVE", "ANCIENNE ELEVE", "REINSCRIPTION", "REINSCRIT", "REINSCRITE", "MEME ECOLE",
          "ICI", "NOTRE ECOLE"}
# Mots du nom d'une école qui ne la distinguent pas d'une autre
GENERIQUES = {"ECOLE", "COMPLEXE", "SCOLAIRE", "COLLEGE", "INSTITUT", "LYCEE", "CS", "C S", "EP", "GS", "GROUPE", "LE", "LA", "LES",
              "DE", "DU", "DES", "SAINT", "SAINTE", "ST", "STE", "PRIVE", "PRIVEE", "CENTRE"}


def _norm(v: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode().upper()
    return " ".join(re.sub(r"[^A-Z0-9]+", " ", s).split())


def is_own_school(previous_school: str | None, school_name: str | None) -> bool:
    """La provenance désigne l'école elle-même : même nom, ou un mot propre à son nom (RIZIKI pour EXCELLENCIA COLLEGE RIZIKI)."""
    p, s = _norm(previous_school), _norm(school_name)
    if not p:
        return False
    if p in ANCIEN:
        return True
    if not s:
        return False
    if p == s or p in s.split() and p not in GENERIQUES and len(p) >= 4:
        return True
    propres = [w for w in s.split() if w not in GENERIQUES and len(w) >= 4]
    mots_p = [w for w in p.split() if w not in GENERIQUES]
    # « C.S. RIZIKI », « RIZIKI LUBUMBASHI » : tous les mots propres de la provenance appartiennent au nom de l'école
    return bool(mots_p) and all(w in propres for w in mots_p if len(w) >= 4) and any(w in propres for w in mots_p)


def enrollment_kind(previous_school: str | None, school_name: str | None) -> str:
    if not _norm(previous_school):
        return "NEW"
    return "REENROLLMENT" if is_own_school(previous_school, school_name) else "TRANSFER_IN"
