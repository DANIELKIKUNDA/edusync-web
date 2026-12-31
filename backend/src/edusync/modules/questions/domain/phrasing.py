"""The many ways people say one thing (owner, 01/2027): « ne doivent rien », « à jour », « en règle » are all « en ordre ».

A turn of phrase is put back into the words the engine reads. Only ways of saying the SAME thing belong here: the training book
(tests/questions_corpus.txt) holds each of them, and the questions that must stay refused."""
from __future__ import annotations

import re

_ORDINALS = {"premiere": "1e", "deuxieme": "2e", "troisieme": "3e", "quatrieme": "4e", "cinquieme": "5e", "sixieme": "6e", "septieme": "7e", "huitieme": "8e"}
_NOT_A_CLASS = "classe|classes|fois|periode|semaine|tranche|eleve|session|epreuve|de|des|du|place"
_COME = r"(?:venu|venus|venue|venues|arrive|arrives|arrivee|arrivees)"
# (what is said, what is read), in this order, on the words without accents and separated by one space
_SAID: tuple[tuple[re.Pattern[str], str], ...] = tuple((re.compile(rf"\b(?:{said})\b"), read) for said, read in (
    (rf"(?:en|de|la|classe) ({'|'.join(_ORDINALS)})(?! (?:{_NOT_A_CLASS})\b)", ""),       # see _ordinal
    (r"(\de) annee", r"\1"),
    (r"(pas|toujours) toujours|toujours (pas)", r"\1\2"),
    (r"payes? en retard", "payerontard"),                                                 # who paid, but late: nobody answers it, and no word is that near
    (rf"{_COME} en retard", "en retard"),
    (r"(?:sont |est )?(?:venus?|venues?) inscrire", "inscrits"), (r"nouvelles? inscriptions?", "inscriptions"),
    (r"eleves (avons nous|sont|on a|ont ete|a t on) (?:recus|entres|accueillis|admis)", r"eleves \1 inscrits"),
    (r"rien (?:encore )?(paye|verse|regle|solde)", r"pas \1"), (r"(?:eleves|enfants) non (payes|soldes)", r"eleves pas \1"),
    (r"argent (?:est )?(?:dehors|a (?:recuperer|encaisser))|reste a recuperer", "reste a payer"), (r"a recuperer", "a payer"),
    (r"chiffre d? ?affaires?", "recette"), (r"mois en cours", "ce mois"), (r"(?:est|sont) rentrees?", "encaisse"),
    (r"on a (?:eu|touche)|avons nous (?:eu|touche)|avons (?:eu|touche)", "encaisse"),
    (r"(?:combien d? ?argent|^argent|quel argent)(?= d? ?(?:aujourd|hier|ce mois|cette semaine)|$)", "combien encaisse"),
    (r"(?:les )?parents (?:nous )?ont (?:paye|verse|donne)", "encaisse"),
    (r"(?:sont |est )?(?:partis?|parties?) (?:l )?argent|argent (?:est )?parti", "depenses"),
    (r"(?:sont|est) (?:partis?|parties?)|(?:ne )?(?:viennent|vient) plus", "abandons"),
    (r"classe (?:paie|paye) (?:mal|moins|le moins)|classe a beaucoup de dettes", "classe doit le plus"),
    (r"(?:resume|point|bilan) (?:de |moi )*(?:la )?journee", "resume"), (r"chiffres de (?:notre |mon |la )?(?:ecole|journee)|chiffres$", "bilan"),
    (r"comment (?:ca |se )?(?:va|porte|marche)(?: t)?(?: elle)?(?: a)? (?:notre |mon )?ecole|(?:que se|ce qui se|qui se) passe(?: t il)?(?: a)? (?:notre |mon )?ecole", "bilan"),
    (r"population (?:scolaire|de (?:notre |mon )?ecole)", "effectif"), (r"petits (?=en|au)", "eleves "), (r"salles? de classes?", "classes"), (r"(?:ont|a) (?:rate|seche)", "absents"), (r"est a combien(?: eleves)?$", "combien eleves"),
    (r"etat (?:de )?(?:notre |mon )?ecole", "bilan"), (r"nouvellement inscrits?", "inscrits"), (r"mis en ordre", "en ordre"), (r"en service", ""),
    (rf"pas (?:encore )?(?:{_COME}|presents?|presentes?)", "absents"),
    (r"(est|sont|etait|etaient) pas la(?= aujourd| hier| cette|$)", "absents"),
    (r"a jour", "en ordre"),
    (r"(?:doit|doivent) (?:plus )?rien", "en ordre"),
    (r"(?:la|les) plus (?:grande|grosse|grandes|grosses|forte|fortes) dettes?", "doit le plus"),
    (r"la plus (?:nombreuse|peuplee|chargee|remplie)", "a le plus eleves"),
    (r"mauvais payeurs?", "impayes"),
    (r"le reste a (?:payer|percevoir|recouvrer|encaisser)", "combien reste a payer"),
    (r"a (?:percevoir|recouvrer)", "a payer"),
    (r"a combien (?:eleve|elevent)", "combien"),                                          # « à combien s’élève »
    (r"fait entrer", "encaisse"), (r"fait combien", "encaisse combien"), (r"combien (avons|a|on a) fait", r"combien \1 encaisse"),
    (r"arrete (?:les )?(?:ecole|etudes|cours|scolarite)", "abandonne"),
    (r"personnes? (?:qui )?(?:travaille|travaillent)", "agents"),
    (r"situation (?:generale|globale)(?: de (?:notre |mon )?ecole)?|situation de (?:notre |mon |cette )?ecole|quoi de neuf|les nouvelles$|nouvelles de (?:notre |mon )?ecole", "bilan"),
    (r"(?:dois|doit|faut il|faut) encore (?:configurer|parametrer|regler)", "reste faire"),
    (r"bien (?:configuree?|parametree?)", "prete")))


def _ordinal(m: re.Match[str]) -> str:
    before, _, word = m.group(0).partition(" ")
    return f"{before} {_ORDINALS[word]}"


def reworded(words: list[str]) -> list[str]:
    said = " ".join(words)
    for i, (pattern, read) in enumerate(_SAID):
        said = pattern.sub(read if i else _ordinal, said)
    return said.split()
