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
    ENROLLED = "ENROLLED"        # the day a pupil was enrolled
    SIZE = "SIZE"                # « effectif »: of the pupils, unless the staff is named
    PARENT = "PARENT"            # those who pay: read only for money
    FINISHED = "FINISHED"        # paid to the end, or an article that is out
    RATE = "RATE"                # « taux », « pourcentage »
    RECOVERY = "RECOVERY"        # the money expected that has come in
    AGE = "AGE"
    OPTION = "OPTION"


WORDS: dict[Idea, str] = {
    Idea.COUNT: "combien nombre total montant somme chiffre nbre denombre",
    Idea.WHO: "qui quel quels quelle quelles lesquels liste montre montrer affiche afficher donne donner voir nom noms cite imprime lister enumere trouve trouver sors sortir cherche chercher",
    Idea.HOW: "comment",
    Idea.NOT: "pas non",
    Idea.PAY: "paye payes payee payees payer paient paiement paiements verse verses verser solde soldes solder paieront payait payaient apporte honore acquitte acquittes",
    Idea.OWE: "dette dettes doit doivent devoir devons impaye impayes impayee arriere arrieres reste restent restant recouvrer debiteur debiteurs insolvable insolvables endette endettes endettee endettees redevable redevables creance creances relancer chasser traine trainent",
    Idea.IN_ORDER: "ordre regle regles reglee",
    Idea.RECEIVED: "entre entree entrees rentre encaisse encaisser encaissement encaissements recette recettes percu gagne entrer entres recu recus recue recues recolte collecte",
    Idea.SPENT: "depense depenses depenser sortie sorties sorti utilise debourse consomme",
    Idea.DESK: "caisse caisses",
    Idea.ACCOUNT: "situation releve",
    Idea.STAFF: "personnel agent agents employe employes travailleur travailleurs salarie salaries",
    Idea.TEACHER: "enseignant enseignants enseignante enseignantes professeur professeurs prof profs maitre maitres maitresse maitresses instituteur instituteurs institutrice institutrices",
    Idea.OFFICE: "administratif administratifs",
    Idea.WORKER: "ouvrier ouvriers",
    Idea.STOCK: "stock stocks article articles fourniture fournitures",
    Idea.LOW: "faible faibles rupture epuise epuises reapprovisionner acheter commander insuffisant insuffisants",
    Idea.COMPARE: "compare comparer comparaison evolution",
    Idea.BRIEF: "point bilan resume analyse analyser priorite priorites",
    Idea.PUPIL: "eleve eleves enfant enfants ecolier ecoliers gosse gosses apprenant apprenants",
    Idea.ENROLLED: "inscrit inscrits inscrite inscrites inscription inscriptions inscrire enregistre enregistres enregistree enregistrees arrive arrives arrivee arrivees rejoint ajoute ajoutes",
    Idea.SIZE: "effectif effectifs",
    Idea.PARENT: "parent parents famille familles",
    Idea.FINISHED: "fini finis finie finies termine termines terminee complete completes",
    Idea.RATE: "taux pourcentage pourcentages pourcent proportion",
    Idea.RECOVERY: "recouvrement recouvrements recouvre recouvres recouvree",
    Idea.AGE: "age ages agee agees",
    Idea.OPTION: "option options filiere filieres",
    Idea.GIRL: "fille filles",
    Idea.BOY: "garcon garcons",
    Idea.CLASS: "classe classes",
    Idea.DROPOUT: "abandon abandons abandonne abandonner quitte",
    Idea.TRANSFER: "transfert transferts transfere transferes",
    Idea.DEATH: "deces decede decedes mort morts",
    Idea.ABSENT: "absent absents absente absentes absence absences manque manquent manquant manquants",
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
    meilleurs premier premiers ancien anciens nouveau nouveaux nouvelle nouvelles par chaque hors excepte net nette nettes benefice benefices
    perdu perdue perdus perdre annule annulee annules annulees annulation annulations""".split()) - {"entre"}

# Words that carry nothing by themselves: read, and left aside. A word that would change the answer (« depuis », « sauf »,
# « jamais », « plus de ») is NOT here: the engine says it does not know it. Neither is a word somebody may be called by (« Petit »,
# « Général », « Chef »): left aside, it would give the debt of the whole school for the pupil's. Such words are read in phrasing.py.
SILENT = frozenset("""c d l m n ne nont s t a ai ait au aux avec avoir avons ce cela ces cet cette chez dans de des deja du elle elles en encore
    ecole est et etait ete etre eu eux faire fait faut il ils j je la le les leur leurs lui ma me mes moi mon
    notre nos nous on ont ou parmi pour que quoi sa se ses si son sont sur svp stp ta te tes ton toi
    tous tout toute toutes tu un une va vas veux voudrais vos votre vous y argent frais section niveau scolaire savoir dire dis
    bonjour bonsoir merci edusync sais peux peut peuvent actuellement maintenant financiere financier fais dois puis alors ensuite
    etaient etions etiez etais avait avaient avions aviez sera seront aura aurons ceux celles celui celle ci ici chacun etudie etudient frequente frequentent existe existent
    organise organisons organisent organisee organisees actif actifs travaille travaillent ouvert ouverts ouverte ouvertes connaitre aimerais souhaite souhaiterais besoin toujours etablissement global globale possede heberge trouvent suivent fonctionnent font faites beaucoup bien actuel actuelle ca veut ayant membres scolaires donc aussi stp exact exactement""".split())
