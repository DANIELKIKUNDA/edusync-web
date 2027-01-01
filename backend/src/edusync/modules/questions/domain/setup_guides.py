"""From an empty school to its first payment (document of the owner, 31/12/2026): one lesson for each setting, in the order to follow.
Each says why the setting exists: a school far away, alone, must get it right the first time."""
from __future__ import annotations

from edusync.modules.questions.domain.answer import Screen
from edusync.modules.questions.domain.guide import Guide

_OPEN, _ADD = "Ouvrez « Paramètres ».", "ajouter creer configurer mettre definir"


def _in(section: str) -> Screen:
    return Screen("SETTINGS", "M’y emmener", section=section)


# The state of each setting comes from the server (« Mise en service »): the lesson that completes it.
LESSON_OF = {"IDENTITY": "Compléter l’identité de l’école", "ACADEMIC_YEAR": "Activer l’année scolaire", "STRUCTURE": "Créer les classes", "FEE_TYPES": "Créer les types de frais", "TARIFFS": "Fixer les tarifs",
             "LATE_ARRIVALS": "Régler l’arrivée en cours d’année", "ENROLLMENT_POLICY": "Fixer les conditions d’inscription", "PAYMENT_POLICY": "Régler l’encaissement",
             "PEDAGOGY_LEADER": "Donner un compte à un membre", "CASHIER": "Donner un compte à un membre"}
SETUP: tuple[Guide, ...] = (
    Guide("Compléter l’identité de l’école", "settings.school_identity.update", (_OPEN, "Touchez « École & identité ».", "Vérifiez le nom, l’adresse, le téléphone et le logo, puis enregistrez."), _in("identity"),
          "completer modifier changer mettre", "identite logo nom adresse telephone", "Le nom, l’adresse et le logo apparaissent sur chaque reçu et chaque document."),
    Guide("Préparer l’année scolaire", "settings.academic_year.create", (_OPEN, "Touchez « Années scolaires ».", "Touchez « Préparer une nouvelle année ».", "Écrivez la rentrée et la fin de l’année, puis touchez « Préparer l’année »."),
          _in("years"), "preparer creer ajouter", "annee annees rentree", "Les classes, les tarifs et les inscriptions se rattachent à une année."),
    Guide("Activer l’année scolaire", "settings.academic_year.activate", (_OPEN, "Touchez « Années scolaires ».", "À côté de l’année préparée, touchez « Activer », puis confirmez."), _in("years"),
          "activer demarrer lancer", "annee annees rentree", "Sans année active, on ne peut ni inscrire ni facturer. Une seule année est active à la fois.", "Une année doit être préparée."),
    Guide("Choisir les sections et les options", "settings.sections.manage", (_OPEN, "Touchez « Structure & classes ».", "Touchez « Sections & options ».", "Ajoutez les sections de votre école, puis les options des humanités."),
          _in("structure"), _ADD + " choisir organiser", "section sections option options", "Seules les sections de votre école apparaissent ensuite dans les listes."),
    Guide("Créer les classes", "settings.classes.create", (_OPEN, "Touchez « Structure & classes ».", "Touchez « Ouvrir des classes ».", "Choisissez les niveaux et le nombre de classes, puis touchez « Créer les classes »."),
          _in("structure"), _ADD + " ouvrir", "classe classes", "Ouvrez seulement les classes qui existent vraiment : les autres encombrent les listes.", "L’année et les sections doivent exister."),
    Guide("Créer les types de frais", "settings.fee_types.manage", (_OPEN, "Touchez « Types de frais ».", "Touchez « Ajouter un type de frais ».", "Choisissez le frais, dites s’il est mensuel, puis touchez « Créer le frais »."),
          _in("fees"), _ADD, "type types frais minerval", "Sans type de frais, aucun tarif n’est possible."),
    Guide("Fixer les tarifs", "settings.tariffs.manage", (_OPEN, "Touchez « Tarifs & barèmes ».", "Touchez « Assistant tarifaire ».", "Choisissez le frais, écrivez le montant de chaque classe, puis enregistrez."),
          _in("tariffs"), _ADD + " fixer", "tarif tarifs prix montant montants bareme baremes", "Ce que chaque élève doit est calculé à partir de ces montants.", "Les classes et les types de frais doivent exister."),
    Guide("Choisir les mois à payer", "settings.billing_months.manage", (_OPEN, "Touchez « Tarifs & barèmes ».", "Touchez « Mois facturés ».", "Cochez les mois que l’école fait payer, puis touchez « Enregistrer les mois »."),
          _in("tariffs"), "choisir regler configurer cocher", "mois mensuel mensuelle facturation", "Un mois qui n’est pas coché n’est jamais demandé aux familles."),
    Guide("Régler l’arrivée en cours d’année", "settings.tariffs.manage",
          (_OPEN, "Touchez « Tarifs & barèmes ».", "Touchez « Arrivée en cours d’année ».", "Dites ce que paie l’élève selon son jour d’arrivée, puis touchez « Valider et activer »."),
          _in("tariffs"), "regler configurer definir", "arrivee tard retard cours arrive",
          "Un élève arrivé à la fin du mois paie-t-il ce mois ? Les mois d’avant ? Votre école décide, et la même règle vaut pour tous.", "Les tarifs doivent être fixés."),
    Guide("Fixer les conditions d’inscription", "settings.enrollment_policy.manage", (_OPEN, "Touchez « Inscriptions ».", "Touchez « Nouvelle condition » et choisissez le frais exigé.", "Touchez « Valider les conditions d’inscription »."),
          _in("enrollment"), _ADD + " fixer regler", "condition conditions inscription inscriptions", "Un élève qui n’a pas payé ce qui est exigé n’est pas inscrit, sauf dérogation."),
    Guide("Régler l’encaissement", "settings.payment_policy.manage", (_OPEN, "Touchez « Encaissement ».", "Choisissez les acomptes, les mois futurs et les modes de paiement.", "Touchez « Enregistrer les règles d’encaissement »."),
          _in("payment"), "regler configurer autoriser", "encaissement acompte acomptes mode modes regle regles", "Le caissier encaisse seulement comme l’école l’a décidé."),
    Guide("Créer un rôle pour mon école", "access.roles.manage", ("Ouvrez « Accès & rôles ».", "Touchez « Nouveau rôle ».", "Donnez-lui un nom et cochez ce qu’il peut faire, puis touchez « Créer le rôle »."), Screen("ACCESS", "M’y emmener"),
          _ADD, "role roles", "Chacun ne voit que ce que son travail demande."),
    Guide("Importer les élèves", "migration.students.execute", ("Ouvrez « Élèves & inscriptions ».", "Touchez « Import ».", "Téléchargez le modèle, remplissez-le, puis choisissez votre fichier.", "Vérifiez les lignes, puis touchez « Importer définitivement »."),
          Screen("STUDENTS", "M’y emmener"), "importer reprendre", "eleve eleves excel fichier", "Toute l’école entre en une fois, sans réécrire chaque élève.", "Les classes doivent être ouvertes."),
    Guide("Importer les anciens paiements", "migration.finance_history.analyze", ("Ouvrez « Finances ».", "Touchez « Import historique ».", "Choisissez votre fichier, puis vérifiez les lignes avant de confirmer."), Screen("IMPORT", "M’y emmener"),
          "importer reprendre", "paiement paiements historique", "Les familles gardent ce qu’elles ont déjà payé.", "Les élèves et les tarifs doivent être en place."),
)


# The whole way: the settings, then the people, then what the school already had, then the daily work.
_PEOPLE = ("Donner un compte à un membre", "Ajouter un agent")
PATH = (*(g.title for g in SETUP[:-3]), *_PEOPLE, *(g.title for g in SETUP[-3:]), "Ouvrir la caisse", "Encaisser un paiement")


def after(title: str) -> tuple[str, ...]:
    """What follows on the way, the nearest first: a person goes on with the first one they have the right to do."""
    return PATH[PATH.index(title) + 1:] if title in PATH else ()
