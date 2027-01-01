"""« Comment… ? »: the steps, with the very names of the buttons, for whoever has the right to do it."""
from __future__ import annotations

from collections.abc import Sequence, Set

from edusync.modules.questions.domain.answer import Screen
from edusync.modules.questions.domain.guide import Guide
from edusync.modules.questions.domain.setup_guides import SETUP, after
from edusync.modules.questions.domain.words import nearest, without_elision


_CASH, _STUDENTS = Screen("CASH", "Ouvrir la caisse"), Screen("STUDENTS", "Ouvrir les élèves")
_CANCEL, _PAID = "annuler annulation supprimer effacer", "recu recus paiement paiements encaissement"
_AFTER = "Le paiement reste dans l’historique ; les frais qu’il réglait redeviennent payables."
_RECORD = "Cherchez l’élève et ouvrez sa fiche."
_DAILY: tuple[Guide, ...] = (
    Guide("Annuler un paiement de l’école", "finance.payments.reverse.supervisor",
          ("Ouvrez « Finances », puis « Caisse ».", "Dans « Journée de caisse de l’école », cherchez l’élève, le reçu ou le montant.", "Touchez « Annuler le paiement » et écrivez le motif.", _AFTER),
          _CASH, _CANCEL, _PAID),
    Guide("Annuler un paiement de ma caisse", "finance.payments.reverse",
          ("Ouvrez « Finances », puis « Caisse ». Votre caisse doit être ouverte.", "Dans « Mouvements de ma caisse », cherchez le reçu.", "Touchez « Contre-opération » et écrivez le motif.", _AFTER),
          _CASH, _CANCEL, _PAID),
    Guide("Réimprimer un reçu", "finance.receipts.reprint", ("Ouvrez « Élèves ».", _RECORD, "Dans « Frais », regardez les paiements.", "Touchez le numéro du reçu."), _STUDENTS,
          "reimprimer imprimer retrouver", "recu recus"),
    Guide("Encaisser un paiement", "finance.checkout.collect", ("Ouvrez « Finances », puis « Encaissement ».", "Cherchez l’élève.", "Choisissez les frais à payer, puis confirmez."),
          Screen("CHECKOUT", "Ouvrir l’encaissement"), "encaisser payer enregistrer percevoir", "paiement paiements frais minerval argent eleve"),
    Guide("Ouvrir la caisse", "finance.cash.open", ("Ouvrez « Finances », puis « Caisse ».", "Touchez « Ouvrir ma caisse ».", "Écrivez le fond initial en FC et en USD, puis confirmez."), _CASH,
          "ouvrir commencer", "caisse"),
    Guide("Clôturer la caisse", "finance.cash.close", ("Ouvrez « Finances », puis « Caisse ».", "Touchez « Clôturer ma caisse ».", "Comptez l’argent et comparez-le au montant théorique, puis confirmez."), _CASH,
          "cloturer fermer terminer", "caisse"),
    Guide("Enregistrer une dépense", "finance.cash.expense.create", ("Ouvrez « Finances », puis « Caisse ». Votre caisse doit être ouverte.", "Touchez « Nouvelle dépense ».", "Écrivez la catégorie, le montant et le motif, puis confirmez."), _CASH,
          "enregistrer faire noter ajouter saisir", "depense depenses sortie"),
    Guide("Changer un élève de classe", "students.class.change", ("Ouvrez « Élèves ».", _RECORD, "Touchez « Changer de classe »."), _STUDENTS, "changer deplacer", "classe"),
    Guide("Transférer un élève", "students.lifecycle.transfer", ("Ouvrez « Élèves ».", _RECORD, "Touchez « Transfert ».", "Écrivez le motif et la date."), _STUDENTS, "transferer transfert", "eleve eleves enfant ecole transfert transferer"),
    Guide("Déclarer un abandon", "students.lifecycle.abandon", ("Ouvrez « Élèves ».", _RECORD, "Touchez « Déclarer abandon ».", "Écrivez le motif et la date."), _STUDENTS,
          "declarer noter signaler enregistrer", "abandon abandons"),
    Guide("Noter un décès", "students.lifecycle.abandon", ("Ouvrez « Élèves ».", _RECORD, "Touchez « Noter un décès ». Il est compté à part des abandons."), _STUDENTS,
          "declarer noter signaler enregistrer", "deces mort"),
    Guide("Réintégrer un élève", "students.lifecycle.reintegrate", ("Ouvrez « Élèves ».", _RECORD, "Touchez « Réintégrer »."), _STUDENTS, "reintegrer", "eleve eleves enfant reintegrer"),
    Guide("Inscrire un nouvel élève", "enrollments.create", ("Ouvrez « Élèves ».", "Touchez « Nouvelle inscription ».", "Suivez les étapes : la famille, l’élève, la classe."), _STUDENTS,
          "inscrire ajouter enregistrer creer", "eleve eleves enfant enfants nouveau nouvel inscription inscrire"),
    Guide("Faire l’appel", "pedagogy.attendance.take", ("Ouvrez « Pédagogie », puis « Présences ».", "Choisissez votre classe.", "Marquez les absents et les retards, puis enregistrez."),
          Screen("ATTENDANCE", "Ouvrir les présences"), "faire prendre marquer noter", "appel presence presences absence absences absent absents"),
    Guide("Voir qui n’a pas payé", "finance.recovery.tab.unpaid", ("Ouvrez « Finances », puis « Recouvrement ».", "Touchez « Qui n’a pas payé ? ».", "Choisissez le frais et le mois. La liste donne le reste de chaque élève."),
          Screen("RECOVERY", "Ouvrir le recouvrement"), "voir trouver suivre connaitre", "paye payes impaye impayes dette dettes retard"),
    Guide("Imprimer les bulletins", "pedagogy.grades.read", ("Ouvrez « Pédagogie », puis « Bulletins ».", "Choisissez la classe.", "Choisissez la période, puis imprimez."), Screen("BULLETINS", "Ouvrir les bulletins"),
          "imprimer voir sortir preparer", "bulletin bulletins"),
    Guide("Écrire les cotes", "pedagogy.grades.enter", ("Ouvrez « Pédagogie », puis « Mes classes ».", "Touchez votre cours.", "Choisissez la période.", "Écrivez la cote de chaque élève."),
          Screen("MINE", "Ouvrir mes classes"), "saisir entrer mettre encoder ecrire noter remplir", "cote cotes points note notes"),
    Guide("Ajouter un agent", "personnel.create", ("Ouvrez « Personnel ».", "Touchez « Nouvel agent ».", "Écrivez son nom et choisissez sa fonction, puis confirmez."), Screen("PERSONNEL", "Ouvrir le personnel"),
          "ajouter enregistrer creer", "agent agents enseignant professeur personnel"),
    Guide("Donner un compte à un membre", "access.users.create", ("Ouvrez « Accès & rôles ».", "Touchez « Ajouter un membre ».", "Écrivez son nom et choisissez son rôle, puis confirmez."), Screen("ACCESS", "Ouvrir les accès"),
          "ajouter creer donner", "utilisateur utilisateurs membre membres compte comptes"),
    Guide("Écrire un message", "communications.compose", ("Ouvrez « Communication ».", "Touchez « Écrire un message ».", "Choisissez à qui, écrivez, relisez, puis envoyez."), Screen("COMMUNICATIONS", "Ouvrir la communication"),
          "envoyer ecrire rediger", "message messages communique communiques"),
    Guide("Noter une entrée de stock", "inventory.stock.receive", ("Ouvrez « Intendance ».", "Cherchez l’article, puis touchez « Entrée ».", "Écrivez la quantité, puis confirmez."), Screen("STEWARDSHIP", "Ouvrir l’intendance"),
          "enregistrer noter faire ajouter entrer", "stock stocks article articles"),
)
GUIDES = SETUP + _DAILY
OFFERED = 5                                      # more is a wall on a phone: « que peux-tu faire ? » shows them all


def find(words: Sequence[str], permissions: Set[str]) -> tuple[Guide | None, tuple[Guide, ...]]:
    """(the guide asked for, the guides to offer). No guide when two fit: they are offered instead; when none fits, the nearest ones, a few."""
    offered = tuple(g for g in GUIDES if g.right in permissions)
    known = tuple(dict.fromkeys(w for g in GUIDES for w in (g.actions + " " + g.objects).split()))
    read = {w if w in known else nearest(w, known) or nearest(without_elision(w) or "", known) for w in words}
    fit = [g for g in GUIDES if read & set(g.actions.split()) and read & set(g.objects.split())]
    mine = [g for g in fit if g in offered]
    if mine:
        return (mine[0], ()) if len(mine) == 1 else (None, tuple(mine))
    near = tuple(g for g in offered if read & set((g.actions + " " + g.objects).split()))
    return (fit[0] if fit else None), (near or offered)[:OFFERED]


def following(guide: Guide, permissions: Set[str]) -> tuple[Guide, ...]:
    """The next lesson on the way that this person may follow: one, or none."""
    mine = {g.title: g for g in held(permissions)}
    return tuple(mine[t] for t in after(guide.title) if t in mine)[:1]


def held(permissions: Set[str]) -> tuple[Guide, ...]:
    """The lessons of a person: what their rights let them do, one lesson for each gesture."""
    return tuple(g for g in GUIDES if g.right in permissions)
