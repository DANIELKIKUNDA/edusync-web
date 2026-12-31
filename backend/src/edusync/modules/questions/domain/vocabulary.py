"""The words of a school, and what they are about."""
from __future__ import annotations

from enum import StrEnum


class Idea(StrEnum):
    COUNT = "COUNT"
    WHO = "WHO"
    HOW = "HOW"
    NOT = "NOT"
    PAY = "PAY"
    OWE = "OWE"
    IN_ORDER = "IN_ORDER"
    RECEIVED = "RECEIVED"
    SPENT = "SPENT"
    DESK = "DESK"
    ACCOUNT = "ACCOUNT"
    STAFF = "STAFF"
    TEACHER = "TEACHER"
    OFFICE = "OFFICE"
    WORKER = "WORKER"
    STOCK = "STOCK"
    LOW = "LOW"
    COMPARE = "COMPARE"
    MOST = "MOST"
    BRIEF = "BRIEF"
    PUPIL = "PUPIL"
    GIRL = "GIRL"
    BOY = "BOY"
    CLASS = "CLASS"
    DROPOUT = "DROPOUT"
    TRANSFER = "TRANSFER"
    DEATH = "DEATH"
    ABSENT = "ABSENT"
    LATE = "LATE"
    PRESENT = "PRESENT"


WORDS: dict[Idea, str] = {
    Idea.COUNT: "combien nombre total montant somme",
    Idea.WHO: "qui quel quels quelle quelles lesquels liste montre montrer affiche afficher donne donner voir",
    Idea.HOW: "comment",
    Idea.NOT: "pas non",
    Idea.PAY: "paye payes payee payees payer paient paiement paiements verse verser solde",
    Idea.OWE: "dette dettes doit doivent devoir devons impaye impayes impayee arriere arrieres reste restent restant recouvrer debiteur debiteurs insolvable insolvables",
    Idea.IN_ORDER: "ordre regle",
    Idea.RECEIVED: "entre entree entrees rentre encaisse encaisser encaissement encaissements recette recettes percu gagne",
    Idea.SPENT: "depense depenses depenser sortie sorties sorti",
    Idea.DESK: "caisse caisses",
    Idea.ACCOUNT: "situation releve",
    Idea.STAFF: "personnel agent agents employe employes travailleur travailleurs",
    Idea.TEACHER: "enseignant enseignants enseignante enseignantes professeur professeurs prof profs",
    Idea.OFFICE: "administratif administratifs",
    Idea.WORKER: "ouvrier ouvriers",
    Idea.STOCK: "stock stocks article articles fourniture fournitures",
    Idea.LOW: "faible faibles rupture epuise epuises reapprovisionner acheter",
    Idea.COMPARE: "compare comparer comparaison evolution",
    Idea.BRIEF: "point bilan resume analyse analyser priorite priorites",
    Idea.PUPIL: "eleve eleves enfant enfants ecolier ecoliers apprenant apprenants inscrit inscrits inscrite inscrites effectif effectifs",
    Idea.GIRL: "fille filles",
    Idea.BOY: "garcon garcons",
    Idea.CLASS: "classe classes",
    Idea.DROPOUT: "abandon abandons abandonne abandonner quitte",
    Idea.TRANSFER: "transfert transferts transfere transferes",
    Idea.DEATH: "deces decede decedes mort morts",
    Idea.ABSENT: "absent absents absente absentes absence absences manque",
    Idea.LATE: "retard retards retardataire retardataires",
    Idea.PRESENT: "present presents presente presentes presence presences",
}
IDEA_OF: dict[str, Idea] = {w: idea for idea, words in WORDS.items() for w in words.split()}

LEARNING = frozenset("forme former apprendre apprends apprend apprenez formation lecon lecons maitriser utiliser".split())
MONTHS = {"janvier": 1, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7, "aout": 8, "septembre": 9,
          "octobre": 10, "novembre": 11, "decembre": 12}
MONTH_LABEL = {1: "janvier", 2: "février", 3: "mars", 4: "avril", 5: "mai", 6: "juin", 7: "juillet", 8: "août", 9: "septembre",
               10: "octobre", 11: "novembre", 12: "décembre"}
# How the words read without accents are shown again.
SHOWN_AS = {"eleve": "élève", "eleves": "élèves", "paye": "payé", "payes": "payés", "payee": "payée", "payees": "payées", "impaye": "impayé", "impayes": "impayés",
            "depense": "dépense", "depenses": "dépenses", "entre": "entré", "encaisse": "encaissé", "garcon": "garçon", "garcons": "garçons", "deces": "décès",
            "regle": "règle", "fevrier": "février", "aout": "août", "decembre": "décembre", "annee": "année", "rentree": "rentrée", "presence": "présence", "presences": "présences",
            "abandonne": "abandonné", "transfere": "transféré", "transferes": "transférés", "arriere": "arriéré", "arrieres": "arriérés", "verse": "versé", "releve": "relevé"}
CURRENCIES = {"dollar": "USD", "dollars": "USD", "usd": "USD", "franc": "CDF", "francs": "CDF", "cdf": "CDF", "fc": "CDF"}

# Words that change the question in a way the engine does not follow: never corrected, never taken for a name.
STOPPING = frozenset("""jamais aucun aucune sans sauf depuis avant apres jusqu jusque pendant durant entre plus moins mieux pire dernier derniere
    derniers dernieres passe passee prochain prochaine autre autres seulement presque environ rien personne pourquoi quand moyenne meilleur
    meilleurs premier premiers ancien anciens nouveau nouveaux nouvelle nouvelles par chaque hors excepte""".split()) - {"entre"}

# Words that carry nothing by themselves: read, and left aside. A word that would change the answer (« depuis », « sauf »,
# « jamais », « plus de ») is NOT here: the engine says it does not know it.
SILENT = frozenset("""c d l m n ne nont s t a ai ait au aux avec avoir avons ce cela ces cet cette chez dans de des deja du elle elles en encore
    ecole est et etait ete etre eu eux faire fait faut il ils j je la le les leur leurs lui ma me mes moi mon
    notre nos nous on ont ou parmi pour que quoi sa se ses si son sont sur svp stp ta te tes ton toi
    tous tout toute toutes tu un une va vas veux voudrais vos votre vous y argent frais section niveau scolaire savoir dire dis
    bonjour bonsoir merci edusync sais peux peut peuvent actuellement maintenant financiere financier fais dois puis alors ensuite""".split())
