"""« À faire aujourd'hui » (owner, 2026-12-23): five things at the most for each person, the most urgent first, each with the
screen that settles it. Pure: figures in, sentences out; a figure that is missing or zero gives no line."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Iterable, Mapping

from edusync.modules.finance_agent.domain.families import owed

LIMIT = 5
CLOSING_HOUR = 15
MIN_PUPILS, MIN_MORE_LATE, MIN_DROP = 5, 3, 15


@dataclass(frozen=True, slots=True)
class Task:
    code: str
    tone: str                       # bad · warn · info
    title: str
    text: str
    action: str
    target: str                     # cash · receipts · families · disputes · unpaid

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def _n(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def my_desk(opened_on: date | None, today: date, hour: int) -> Task | None:
    if opened_on is None:
        return None
    if opened_on < today:
        return Task("MY_DESK_LATE", "bad", "Clôturez votre caisse", f"Elle est restée ouverte depuis le {opened_on:%d/%m}. Comptez l’argent, puis clôturez.", "Ouvrir ma caisse", "cash")
    if hour >= CLOSING_HOUR:
        return Task("MY_DESK", "info", "Pensez à clôturer votre caisse", "Elle est ouverte depuis ce matin. Clôturez-la avant de partir.", "Ouvrir ma caisse", "cash")
    return None


def other_desks(cashiers: list[str]) -> Task | None:
    if not cashiers:
        return None
    names = ", ".join(cashiers[:3]) + (f" et {len(cashiers) - 3} autre(s)" if len(cashiers) > 3 else "")
    return Task("DESKS_LATE", "bad", f"{_n(len(cashiers), 'caisse non clôturée', 'caisses non clôturées')} depuis hier ou avant", f"{names} : demandez la clôture.", "Voir les caisses", "cash")


def receipts(waiting: int, failed: int) -> Task | None:
    if not waiting and not failed:
        return None
    text = f"Dont {_n(failed, 'reçu dont l’impression a échoué', 'reçus dont l’impression a échoué')}." if failed else "Les familles attendent leur preuve de paiement."
    return Task("RECEIPTS", "warn" if failed else "info", _n(waiting + failed, "reçu à imprimer", "reçus à imprimer"), text, "Imprimer les reçus", "receipts")


def families(to_call: list[Mapping[str, Any]]) -> Task | None:
    if not to_call:
        return None
    broken = sum(1 for f in to_call if f["promise_broken"])
    first = to_call[0]
    text = f"{_n(broken, 'promesse non tenue', 'promesses non tenues')}. " if broken else ""
    who = first["contact_name"] or first["family_name"]
    return Task("FAMILIES", "warn", _n(len(to_call), "famille à contacter", "familles à contacter"), text + (f"Commencez par {who}." if who else ""), "Voir les familles", "families")


def disputes(items: list[Mapping[str, Any]]) -> Task | None:
    if not items:
        return None
    return Task("DISPUTES", "warn", _n(len(items), "famille conteste ce qu’elle doit", "familles contestent ce qu’elles doivent"),
                "Vérifiez leur compte, puis rappelez-les.", "Voir les contestations", "disputes")


def reversals(count: int) -> Task | None:
    if not count:
        return None
    return Task("REVERSALS", "info", f"{_n(count, 'annulation', 'annulations')} de paiement depuis hier", "Vérifiez les motifs avec les caissiers.", "Voir les caisses", "cash")


def falling_classes(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Classes whose share of pupils in order drops between the last two months due clearly MORE than the whole school: the
    newest month is always paid less than the one before, so a plain drop says nothing."""
    late: dict[tuple[str, int], set[str]] = defaultdict(set)
    seen: dict[tuple[str, int], set[str]] = defaultdict(set)
    months: dict[int, str] = {}
    label: dict[str, str] = {}
    for r in rows:
        if r["periodicity"] != "MONTHLY" or r.get("period_order") is None or float(r["net"] or 0) <= 0:
            continue
        cls, order = str(r["class_id"]), r["period_order"]
        label[cls] = r["class_label"]; months[order] = r["period_label"]
        for key in (cls, "*"):
            seen[key, order].add(str(r["enrollment_id"]))
            if owed(r) > 0:
                late[key, order].add(str(r["enrollment_id"]))
    if len(months) < 2:
        return []
    before, last = sorted(months)[-2:]
    share = lambda key, order: 100 * (1 - len(late[key, order]) / len(seen[key, order])) if seen[key, order] else None   # noqa: E731
    school = share("*", before) - share("*", last)
    out = []
    for cls, name in label.items():
        was, now = share(cls, before), share(cls, last)
        if was is None or now is None or len(seen[cls, last]) < MIN_PUPILS or len(late[cls, last]) - len(late[cls, before]) < MIN_MORE_LATE:
            continue
        if was - now - school >= MIN_DROP:
            out.append({"class_label": name, "was": round(was), "now": round(now), "before": months[before], "last": months[last], "drop": was - now})
    return sorted(out, key=lambda c: (-c["drop"], c["class_label"]))


def classes(falling: list[Mapping[str, Any]]) -> Task | None:
    if not falling:
        return None
    c = falling[0]
    title = f"La classe {c['class_label']} paie moins bien" if len(falling) == 1 else f"{len(falling)} classes paient moins bien"
    text = f"{c['class_label']} : {c['now']} % des élèves en ordre pour {c['last']}, contre {c['was']} % pour {c['before']}."
    return Task("CLASSES", "warn", title, text, "Voir les élèves", "unpaid")


def choose(found: Iterable[Task | None]) -> list[Task]:
    """The most urgent first; the order given breaks ties."""
    rank = {"bad": 0, "warn": 1, "info": 2}
    return sorted((t for t in found if t), key=lambda t: rank[t.tone])[:LIMIT]
