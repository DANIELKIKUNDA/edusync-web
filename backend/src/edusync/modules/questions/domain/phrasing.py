"""The many ways people say one thing (owner, 01/2027): « ne doivent rien », « à jour », « en règle » are all « en ordre ».

A turn of phrase is put back into the words the engine reads. Only ways of saying the SAME thing belong here: the training book
(tests/questions_corpus.txt) holds each of them, and the questions that must stay refused."""
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

_ORDINALS = {"premiere": "1e", "deuxieme": "2e", "troisieme": "3e", "quatrieme": "4e", "cinquieme": "5e", "sixieme": "6e", "septieme": "7e", "huitieme": "8e"}
_NOT_A_CLASS = "classe|classes|fois|periode|semaine|tranche|eleve|session|epreuve|de|des|du|place"
_COME = r"(?:venu|venus|venue|venues|arrive|arrives|arrivee|arrivees)"
# (what is said, what is read), in this order, on the words without accents and separated by one space
SAID: tuple[tuple[str, str], ...] = tuple((rf"\b(?:{said})\b", read) for said, read in (          # no look-behind: an old iPhone cannot read one
    (rf"(?:en|de|la|classe) ({'|'.join(_ORDINALS)})(?! (?:{_NOT_A_CLASS})\b)", ""),       # see _ordinal
    # words that may also be somebody's name: only in these turns of phrase
    (r"^(?:mon|ma|cher|chere) (?:frere|soeur|ami|amie)|(?:le |mon )?chef veut savoir", ""), (r"(effectif|total|bilan|nombre|resume) generale?", r"\1"), (r"un petit (bilan|resume|point)", r"\1"),
    (r"(?:le|la) petite? (?=[a-z]+ [a-z]+ (?:doit|a paye))", ""), (r"valeur (?=des |de |d |totale )", "montant "), (r"suivent (?:les )?cours", "etudient"),
    # as on a telephone
    (r"tau|tx", "taux"), (r"ages? moyens?|moyenne (?:des? |d )?ages?", "age"), (r"(?:le|la|les) plus (?:jeunes?|agee?s?|vieux|vieille|vieilles)", "age"),
    (r"(?:est |sont )?(?:comprise?s?|situee?s?) (?=entre)|(?:correspond|correspondent|varie|varient|va|vont|se situe|se situent) (?=entre \d|de \d)", ""),
    (r"cb|cmb|cbien|cbn", "combien"), (r"nbr", "nombre"), (r"ki", "qui"), (r"n ?a pas", "pas"), (r"avon", "avons"), (r"(\d{1,2}) (?:eme|em|ieme|e)", r"\1e"),
    (r"(de )sept|sept$", r"\1septembre"), (r"oct", "octobre"), (r"nov", "novembre"), (r"janv", "janvier"), (r"fevr", "fevrier"),
    (r"les gens (?=qui)", ""), (r"(?:nombre )?(?:total|montant|somme|solde|argent|combien)(?: argent)? (?:a|qui reste a) (?:recouvrer|recuperer|percevoir|encaisser|payer)", "combien reste a payer"),
    (r"(?:va|vont) (?:encore )?payer", "payeraplustard"), (r"combien eleves reste(?: t il)?$", "combien eleves"),
    (r"classe (?:doit|a) plus(?= de dettes|$)(?: de dettes)?", "classe doit le plus"),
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
    (r"depuis (?:le )?debut (?:de )?(?:la )?annee", "cette annee"), (r"combien (?:de )?(?:petits|tetes)(?! [a-z]+ (?:doit|doivent))", "combien eleves"),
    (r"(?:combien (?:on )?en a|(?:ils|elles) sont combien|combien sont (?:ils|elles))(?= en| au)", "combien eleves"),
    (r"combien (?:de )?(?:debiteurs?|insolvables?)|nombre (?:de )?(?:debiteurs?|insolvables?)", "combien eleves pas paye"),
    (r"combien les eleves doivent", "combien reste a payer"), (r"(?:on )?nous doit beaucoup", "doit le plus"), (r"classe a beaucoup (?:de )?eleves", "classe a le plus eleves"),
    (r"(?:les |des )?plus (?:gros|grands) debiteurs", "qui doit le plus"), (r"la plus grande classe", "quelle classe a le plus eleves"),
    (r"classe il y a beaucoup de dettes", "classe doit le plus"), (r"classe a pas bien paye|classe (?:ou )?(?:les )?parents (?:ne )?paient pas bien", "classe doit le plus"),
    (r"presque (?:finis?|finies?|epuises?)", "epuises"), (r"faut il (?:reapprovisionner|commander)", "articles commander"),
    (r"resume(?: moi)? la situation|resume du jour|dis moi tout$|ou en est (?:notre |mon )?ecole|(?:un )?apercu(?: de)?(?: notre| mon)? ecole|vue ensemble(?: de)?(?: notre| mon)? ecole|raconte moi la journee|que je dois savoir(?: aujourd hui)?$", "bilan"),
    (r"(?:manque )?(?:pour )?(?:bien )?configurer (?:notre |mon )ecole|quelles etapes (?:me |nous )?restent|(?:mon|notre) ecole peut elle commencer(?: a travailler)?", "reste faire pour mon ecole"),
    (r"(?:de )?la journee$", "aujourd hui"),
    (r"pas (?:encore )?donne (?=(?:argent )?(?:de |d )?(?:janvier|fevrier|mars|avril|mai|juin|septembre|octobre|novembre|decembre))", "pas paye "),
    (r"argent est pas encore rentre", "reste a payer"), (r"(?:tout le monde paie )?(?:il )?(?:reste )?combien a recevoir", "combien reste a payer"), (r"(?:ca )?fait combien (?=eleves)|(eleves )(?:de (?:notre |mon )?ecole )?(?:ca )?fait combien$", r"\1combien "), (r"combien restent sans payer", "combien eleves pas paye"), (r"parents ont apporte", "encaisse"), (r"^argent du jour", "combien encaisse aujourd hui"),
    (r"la caissiere a", "avons nous"), (r"ont laisse (?:notre |la )?ecole", "abandonne"),
    (r"(?:quels|les) parents (?:faut il|dois je) appeler pour (?:la )?argent", "qui doit"), (r"(?:de )?(?:le|la) (?:parent|pere|mere|maman|papa) de (?=[a-z]+ [a-z]+ doit)", ""),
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


_READ = tuple((re.compile(said), read) for said, read in SAID)
ORDINALS = _ORDINALS


def _ordinal(m: re.Match[str]) -> str:
    before, _, word = m.group(0).partition(" ")
    return f"{before} {_ORDINALS[word]}"


@dataclass(frozen=True, slots=True)
class Saying:
    """What the platform taught: these words mean those. `whole`: only when they are the whole question."""
    said: tuple[str, ...]
    means: tuple[str, ...] = ()
    whole: bool = False


def as_taught(words: list[str], sayings: Sequence[Saying]) -> list[str]:
    for s in sayings:
        if s.whole:
            if tuple(words) == s.said:
                return list(s.means)
            continue
        n, i, out = len(s.said), 0, []
        while i < len(words):
            if tuple(words[i:i + n]) == s.said:
                out += s.means
                i += n
            else:
                out.append(words[i])
                i += 1
        words = out
    return words


def reworded(words: list[str]) -> list[str]:
    said = " ".join(words)
    for i, (pattern, read) in enumerate(_READ):
        said = pattern.sub(read if i else _ordinal, said)
    return said.split()
