"""Vérificateur du robot PDF (propriétaire, 08-09/12/2026) : chaque PDF reçu par le robot doit être en A4, porter le nom
et les contacts de l'école en tête, la date d'impression, « Page 1 / N », et occuper la largeur de la page. Chaque rôle doit
aussi avoir obtenu au moins le nombre de PDF attendu (sinon un bouton a cessé de marcher sans bruit).

    python tools/ci/pdf_verify.py <dossier du robot> <comptes.json> gest:8:3 rf:2:0 caissier:5:2
                                                                     rôle:min avec réseau:min sans réseau (documents distincts)
Écrit le tableau dans $GITHUB_STEP_SUMMARY s'il existe ; sort en 1 au moindre défaut.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

from pypdf import PdfReader

SIZES = {"A4": (595.3, 841.9), "A5": (419.5, 595.3), "A3": (841.9, 1190.6)}


def size_name(w: float, h: float) -> str:
    for name, (a, b) in SIZES.items():
        if abs(min(w, h) - a) < 3 and abs(max(w, h) - b) < 3:
            return name + (" paysage" if w > h else " portrait")
    return f"{w:.0f}×{h:.0f} pt"


def check(path: Path, school: str, hints: list[str]) -> list[str]:
    r = PdfReader(str(path))
    p = r.pages[0]
    w, h = float(p.mediabox.width), float(p.mediabox.height)
    xs, texts = [], []

    def visit(t, cm, tm, fd, fs):
        if t.strip():
            xs.append(tm[4] * cm[0] + cm[4])
            texts.append(t)

    p.extract_text(visitor_text=visit)
    first, text = " ".join(texts[:40]).lower(), " ".join(texts).lower()
    every = " ".join(pg.extract_text() or "" for pg in r.pages).lower()
    issues = []
    if not size_name(w, h).startswith("A4"):
        issues.append(f"format {size_name(w, h)} (attendu A4)")
    if school.lower() not in first:
        issues.append("nom de l'école absent de l'en-tête")
    if hints and not any(x.lower() in text for x in hints):
        issues.append("adresse / contacts de l'école absents")
    if "page 1" not in every:
        issues.append("pas de numéro de page")
    if not any(x in every for x in ("imprimé le", "édité le", "généré le")):
        issues.append("pas de date d'impression")
    if xs and (max(xs) - min(xs)) / w < 0.6:
        issues.append(f"contenu étroit : {(max(xs) - min(xs)) / w:.0%} de la largeur")
    return issues


def main() -> int:
    out, accounts = Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text(encoding="utf-8"))
    school, hints = accounts["school"], accounts["hints"]
    failed, lines = False, ["## Robot PDF — chaque bouton « PDF », avec et sans réseau", "",
                            "| Rôle | Réseau | PDF | Conformes | Défauts |", "|---|---|---|---|---|"]
    for spec in sys.argv[3:]:
        role, *mins = spec.split(":")
        report = json.loads((out / f"{role}.json").read_text(encoding="utf-8")) if (out / f"{role}.json").exists() else {"errors": ["pas de rapport"]}
        for mode, minimum in zip(("en", "hors"), map(int, mins)):
            folder, problems, ok, total, seen = out / f"{role}-{mode}", [], 0, 0, set()
            for f in sorted(folder.glob("*.pdf")) if folder.exists() else []:
                data = f.read_bytes()
                if not data[:5].startswith(b"%PDF"):
                    continue                      # the robot kept the blob tab's HTML page: the PDF itself is counted elsewhere
                digest = hashlib.sha256(data).hexdigest()
                if digest in seen:
                    continue                      # the same document received twice (server answer + download): counted once
                seen.add(digest)
                total += 1
                try:
                    issues = check(f, school, hints)
                except Exception as e:  # noqa: BLE001
                    issues = [f"illisible : {e}"]
                if issues:
                    problems.append(f"{f.name} : {', '.join(issues)}")
                else:
                    ok += 1
            if total < minimum:
                problems.append(f"{total} PDF obtenus, au moins {minimum} attendus (un bouton ne marche plus ?)")
            failed |= bool(problems)
            label = "avec réseau" if mode == "en" else "sans réseau"
            lines.append(f"| {role} | {label} | {total} | {ok} | {'<br>'.join(problems) or '—'} |")
            print(f"{'OK ' if not problems else 'NON'} {role:10} {label:12} {ok}/{total} conformes (minimum {minimum})")
            for x in problems:
                print("     ", x)
        stopped = [e for e in report.get("errors", []) if e.startswith(("robot arrêté", "pas de rapport"))]
        if stopped:
            failed = True
            lines.append(f"| {role} | — | — | — | {'<br>'.join(stopped)} |")
            print("NON", role, *stopped)
        others = [e for e in report.get("errors", []) if e not in stopped]
        if others:
            print(f"    {role} : {len(others)} erreur(s) JavaScript relevée(s) (à lire, non bloquant) :", *others[:5], sep="\n      ")
    lines.append("")
    lines.append("**Verdict : " + ("des PDF à corriger.**" if failed else "tous les PDF sont conformes.**"))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as s:
            s.write("\n".join(lines) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
