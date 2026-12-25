"""Présences, étape 3 (owner, 2026-12-25): the pupils to follow, the words for the family, the register on paper."""
from __future__ import annotations

import io
from datetime import date, timedelta

import pytest
from pypdf import PdfReader

from edusync.modules.attendance.application.register_pdf import register_pdf
from edusync.modules.attendance.application.rights import READ, TAKE, WRITE, Member
from edusync.modules.attendance.domain.family_letter import School, write
from edusync.modules.attendance.domain.watch import Day, check_contact, look, say, to_contact, urgency
from edusync.modules.attendance.ports.register import ClassRoom

TODAY = date(2026, 12, 18)


def history(marks: str, excuse: str | None = None) -> list[Day]:
    """The last mark is today's. P present, A absent, J absent with a reason, F sent home for fees, L late."""
    first = TODAY - timedelta(days=len(marks) - 1)
    return [Day(first + timedelta(days=i), m in "AJF", m == "L", {"J": "SICK", "F": "FEES"}.get(m)) for i, m in enumerate(marks)]


def codes(marks: str) -> list[str]:
    w = look(history(marks), TODAY)
    return [s.code for s in w.signs] if w else []


@pytest.mark.parametrize("marks,expected", [
    ("PPPPPPPPPP", []), ("PPPPPPPPPA", []), ("PPPPPPPPAA", ["IN_A_ROW"]), ("PPPPPPPPAAP", []), ("PPPPPPPPJJ", []), ("PPPPPPPPJA", ["IN_A_ROW"]),
    ("PAPAPAPPPP", ["UNJUSTIFIED"]), ("PAPAPAPPAA", ["IN_A_ROW", "UNJUSTIFIED"]), ("PPPPPPPAAA", ["IN_A_ROW"]), ("LLPLPLPPP", []), ("LLPLPLPLP", ["LATE"]),
    ("PJPJPJPJPPPPPPPPPPPP", ["OFTEN"]), ("PJPJPJPJPPPPPPPPPPP", []), ("PFFFFFFFPPPPPPPPPPPPPPPP", []), ("PPPPPPPPPPPPFF", [])])
def test_the_signs(marks, expected):
    assert codes(marks) == expected


def test_an_old_absence_is_no_news_and_old_unjustified_ones_are_out_of_the_30_days():
    assert look(history("PPPPPPPPAA"), TODAY + timedelta(days=15)) is None
    assert look(history("PAPAPAPPPP"), TODAY + timedelta(days=40)) is None


def test_what_the_member_reads_and_the_days_to_justify():
    w = look(history("PAPAPAPPAA"), TODAY)
    assert [say(s) for s in w.signs] == ["Absent 2 jours de suite, depuis le 17/12", "5 absences non justifiées depuis le 10/12"]
    assert w.to_justify == (date(2026, 12, 10), TODAY)


def test_a_contacted_family_is_left_in_peace_until_something_new():
    w = look(history("PPPPPPPPAA"), TODAY)
    assert to_contact(w, None) and not to_contact(w, TODAY) and to_contact(w, TODAY - timedelta(days=1))
    healed = look(history("PAPAPAJJJ"), TODAY)                         # justified absences are nothing new
    assert not to_contact(healed, TODAY - timedelta(days=3))


def test_the_most_urgent_first():
    now, often, late = (look(history(m), TODAY) for m in ("PPPPPPPAAA", "PAPAPAPPPP", "LLPLPLPLP"))
    assert sorted([late, often, now], key=urgency) == [now, often, late]


def test_only_known_ways_to_contact():
    assert check_contact("CALL", "  sa   mère ") == "sa mère"
    with pytest.raises(ValueError):
        check_contact("PIGEON", "")


SCHOOL = School("C.S. Robot", "Lubumbashi", "0990000000")


def test_the_letter_names_the_school_the_child_and_the_facts():
    m = write(SCHOOL, today=TODAY, addressee="Maman KALENGA", child="KALENGA Moïse", class_label="1re CG", watched=look(history("PAPAPAPPAA"), TODAY))
    assert m["letter"].startswith("C.S. ROBOT\n\nLubumbashi, le 18 décembre 2026\n\nObjet : Absences de votre enfant\n\nÀ l’attention de : Maman KALENGA")
    assert "• 2 jours d’absence de suite, depuis le 17 décembre 2026" in m["letter"] and "0990000000" in m["letter"]
    assert m["sms"].startswith("C.S. ROBOT : Madame, Monsieur, KALENGA Moïse (1re CG)") and "’" not in m["sms"] and len(m["portal"]) <= 600


def test_lates_alone_ask_for_punctuality_and_no_reason():
    m = write(SCHOOL, today=TODAY, addressee="", child="X", class_label="1re", watched=look(history("LLPLPLPLP"), TODAY))
    assert "Retards de votre enfant" in m["letter"] and "motif" not in m["letter"] and "À l’attention" not in m["letter"]


ROOM = ClassRoom("c", "1re CG", "SECONDAIRE", "Secondaire", None, True, 40)


def test_who_contacts_the_family():
    school, primary = (("SCHOOL", None),), (("SECTION", "PRIMAIRE"),)
    assert not Member(frozenset({TAKE}), school, ()).may_write(ROOM)                           # the titular reads, the direction writes
    assert Member(frozenset({READ, WRITE}), (), school, school).may_write(ROOM)
    assert not Member(frozenset({READ, WRITE}), (), school, primary).may_write(ROOM)


def register(pupils: int, days: int, twice: bool = False) -> dict:
    columns = [{"day": f"2026-10-{d:02d}", "moment": m} for d in range(1, days + 1) for m in (("ENTRY", "EXIT") if twice else ("ENTRY",))]
    f = {"rolls": len(columns), "called": pupils * len(columns), "present": pupils * len(columns) - 3, "absent": 3, "late": 1, "average": pupils, "average_enrolled": pupils}
    rows = [{"name": f"KABAMBA MUTOMBO Élève{i}", "marks": ["ABSENT", "LATE", "JUSTIFIED", *["PRESENT"] * (len(columns) - 3)], "arrived": None, "from_class": False, "left": None, **f} for i in range(pupils)]
    rows[0] = {**rows[0], "left": {"day": "2026-10-05", "why": "Abandon"}}
    rows[1] = {**rows[1], "left": {"day": f"2026-10-{days:02d}", "why": "Transféré"}}
    rows[2] = {**rows[2], "arrived": "2026-10-04"}
    return {"class": {"label": "4e CG", "titular": "Robot Titulaire"}, "month": "2026-10", "columns": columns, "pupils": rows, "figures": f, "since_start": f,
            "before_arrival": 3, "not_counted": 2, "twice": twice, "missing_calls": 1}


@pytest.mark.parametrize("pupils,days,twice", [(50, 27, False), (100, 27, True), (5, 6, False)])
def test_the_register_on_paper(pupils, days, twice):
    pdf = PdfReader(io.BytesIO(register_pdf({"name": "C.S. Robot"}, register(pupils, days, twice))))
    text = "\n".join(p.extract_text() for p in pdf.pages)
    for wanted in ("C.S. Robot", "Registre d’appel — 4e CG — octobre 2026", "Robot Titulaire", "Abandon le 05/10", f"Transféré le {days:02d}/10", "(arrivée 04/10)", "Moyenne du mois", "La direction"):
        assert wanted in text, wanted
    assert f"Élève{pupils - 1}" in text and pdf.pages[0].mediabox.width > pdf.pages[0].mediabox.height


def test_a_month_without_any_call_prints_too():
    empty = {**register(5, 6), "columns": [], "figures": {"rolls": 0}}
    assert "Aucun appel ce mois" in PdfReader(io.BytesIO(register_pdf({"name": "C.S. Robot"}, empty))).pages[0].extract_text()
