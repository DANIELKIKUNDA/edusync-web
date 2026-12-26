"""Présences, étape 1 (owner, 2026-12-24): the days of class, who calls the roll, the marks and the averages."""
from __future__ import annotations

from datetime import date

import pytest

from edusync.modules.attendance.domain.rights import CONFIGURE, READ, TAKE, Member
from edusync.modules.attendance.domain.absence import Excuse, check_cover, reason_text
from edusync.modules.attendance.domain.averages import Tally, together
from edusync.modules.attendance.domain.roll import Access, check_moment, correction, marks_of
from edusync.modules.attendance.domain.roster import Line, Pupil, Stay, counted_marks, month_tally
from edusync.modules.attendance.domain.school_days import AttendanceError, DayOff, SchoolDays, check_twice
from edusync.modules.attendance.domain.classroom import ClassRoom, Cover

START, END = date(2026, 9, 1), date(2027, 7, 2)
NOEL = DayOff("Congé de Noël", date(2026, 12, 22), date(2027, 1, 9))
DAYS = SchoolDays(START, END, saturday=True, twice=frozenset({"PRIMAIRE"}), off=(NOEL,))
TITULAR, DIRECTOR, READER = Access(True, False, False), Access(False, True, True), Access(False, False, True)


def test_the_days_the_school_chose():
    week = SchoolDays(START, END)
    assert week.closed(date(2026, 12, 19)) == "Samedi" and DAYS.closed(date(2026, 12, 19)) is None
    assert DAYS.closed(date(2026, 12, 20)) == "Dimanche"
    assert week.closed(date(2026, 8, 31)) == "Hors de l’année scolaire"


def test_no_call_during_the_christmas_holidays_and_classes_resume_on_the_11th():
    assert DAYS.closed(date(2026, 12, 22)) == DAYS.closed(date(2027, 1, 9)) == "Congé de Noël"
    assert DAYS.next_open(date(2026, 12, 24)) == date(2027, 1, 11)


def test_two_calls_only_where_the_school_chose_it_and_never_in_secondary():
    assert DAYS.moments("PRIMAIRE") == ("ENTRY", "EXIT") and DAYS.moments("SECONDAIRE") == ("ENTRY",)
    assert SchoolDays(START, END).moments("PRIMAIRE") == ("ENTRY",)
    with pytest.raises(AttendanceError):
        check_twice(["SECONDAIRE"])


def test_legal_holidays_are_proposed_once_and_only_on_days_of_class():
    wanted = DAYS.missing_holidays()
    labels = [d.label for d in wanted]
    assert "Noël" not in labels and "Nouvel An" not in labels                   # already inside the Christmas holidays
    assert "Laurent-Désiré Kabila" in labels and "Patrice Emery Lumumba" not in labels        # 17/01/2027 is a Sunday
    again = SchoolDays(START, END, True, off=(NOEL, *wanted))
    assert again.missing_holidays() == []


@pytest.mark.parametrize("label,a,b", [("X", NOEL.starts_on, NOEL.ends_on), ("Congé", NOEL.ends_on, NOEL.starts_on), ("Congé", date(2027, 7, 1), date(2027, 8, 1))])
def test_a_wrong_day_off_is_refused(label, a, b):
    with pytest.raises(AttendanceError):
        DayOff.of(label, a, b, START, END)


SEPT, OCT, NOV = (date(2026, 9, 1), date(2026, 9, 30)), (date(2026, 10, 1), date(2026, 10, 31)), (date(2026, 11, 1), date(2026, 11, 30))


def test_a_pupil_who_abandoned_in_october_is_not_in_november():
    gone = Pupil("A", "A", "F", (Stay(START, date(2026, 10, 14), "ABANDON"),))
    assert gone.line(*SEPT) == Line(None, None, "") and gone.line(*SEPT).counted                  # September does not change
    assert gone.line(*OCT) == Line(None, date(2026, 10, 14), "Abandon") and not gone.line(*OCT).counted
    assert gone.line(*NOV) is None and not gone.present_on_list(date(2026, 11, 3))
    assert gone.present_on_list(date(2026, 10, 13)) and not gone.present_on_list(date(2026, 10, 14))      # not called any more
    assert Pupil("B", "B", "F", (Stay(START, date(2026, 11, 1), "ABANDON"),)).line(*NOV) is None           # left on the first day


def test_a_pupil_who_arrives_in_october_was_not_absent_in_september():
    new = Pupil("N", "N", "M", (Stay(date(2026, 10, 10)),))
    assert new.line(*SEPT) is None and not new.present_on_list(date(2026, 10, 9))
    assert new.line(*OCT) == Line(date(2026, 10, 10), None, "") and new.line(*OCT).counted
    assert new.line(*NOV) == Line(None, None, "")


def test_a_pupil_who_comes_back_or_changes_class():
    back = Pupil("R", "R", "M", (Stay(START, date(2026, 10, 5), "ABANDON"), Stay(date(2026, 11, 9))))
    assert not back.line(*OCT).counted and back.line(*NOV) == Line(date(2026, 11, 9), None, "")
    assert Pupil("C", "C", "F", (Stay(START, date(2026, 10, 5), "CLASS_CHANGE"),)).line(*OCT).why == "Changé de classe"


def test_a_change_of_class_is_not_an_absence():
    """In 1re HP until 14 November, in 1re Scientifique from the 15th: the new class counts him the whole month."""
    change, end = date(2026, 11, 15), "END"
    pupil = Pupil("C", "C", "F", (Stay(change),), (Stay(START, change, "CLASS_CHANGE"),))
    assert pupil.line(*OCT) is None and pupil.line(*NOV).counted
    calls = [(date(2026, 11, d), "START") for d in (3, 4, 5, 6, 16, 17)]
    other = {calls[0]: "PRESENT", calls[1]: "ABSENT", (date(2026, 11, 5), end): "LATE"}                     # no call on the 6th there
    assert counted_marks(pupil, calls, {calls[4]: "ABSENT", calls[5]: "PRESENT"}, other) == ["PRESENT", "ABSENT", "LATE", "PRESENT", "ABSENT", "PRESENT"]
    late_comer = Pupil("D", "D", "F", (Stay(change),), (Stay(date(2026, 11, 5), change),))
    assert counted_marks(late_comer, calls[:3], {}, {}) == ["ABSENT", "ABSENT", "PRESENT"]                  # not in the school before the 5th


def test_the_days_before_the_arrival_count_as_absences():
    """20 days: 39 pupils always there, one arrived after 12 days. Adding the presences of each pupil gives the same total."""
    t = month_tally(20, [(20, 0)] * 39 + [(8, 1)])
    assert (t.called, t.absent, t.figures()["present"], t.figures()["average"]) == (800, 12, 39 * 20 + 8, 39)


def test_who_calls_the_roll():
    teacher = Member(frozenset({TAKE}), (("SCHOOL", None),), ())
    director = Member(frozenset({TAKE, READ, CONFIGURE}), (("SECTION", "SECONDAIRE"),), (("SECTION", "SECONDAIRE"),))
    reader = Member(frozenset({READ}), (), (("SCHOOL", None),))
    room = lambda section, mine: ClassRoom("C", "4e", section, section, None, mine, 30)          # noqa: E731
    assert teacher.access(room("SECONDAIRE", True)).may_call
    assert not teacher.access(room("SECONDAIRE", False)).may_see                                  # teaching there is not enough
    assert director.access(room("SECONDAIRE", False)).may_call and not director.access(room("PRIMAIRE", False)).may_see
    assert reader.access(room("PRIMAIRE", False)).may_see and not reader.access(room("PRIMAIRE", False)).may_call


def test_the_titular_is_absent():
    """His replacement calls the roll those days; only the direction names him."""
    teacher = Member(frozenset({TAKE}), (("SCHOOL", None),), ())
    office = Member(frozenset({READ, CONFIGURE}), (), (("SCHOOL", None),))
    room = lambda mine: ClassRoom("C", "4e", "SECONDAIRE", "", "Titulaire", False, 30, Cover("V", "Remplaçant", mine, START, START))          # noqa: E731
    assert teacher.access(room(True)).may_call and not teacher.access(room(False)).may_see
    assert not teacher.may_entrust(room(True)) and office.may_entrust(room(False)) and not office.access(room(False)).may_call
    today = date(2026, 12, 21)
    check_cover(today, date(2027, 1, 30), today, START, END)
    for a, b in ((date(2026, 12, 1), date(2026, 12, 20)), (today, date(2026, 12, 20)), (today, date(2027, 6, 30)), (date(2027, 7, 1), date(2027, 7, 9))):
        with pytest.raises(AttendanceError):
            check_cover(a, b, today, START, END)


def test_an_absence_is_justified():
    day = date(2026, 12, 14)
    e = Excuse.of(day, date(2026, 12, 16), "SICK", "  billet   du médecin ", START, END)
    assert (e.note, reason_text(e.reason, e.note), reason_text("SICK", "")) == ("billet du médecin", "Maladie (billet du médecin)", "Maladie")
    for a, b, reason, note in ((day, day, "FEVER", ""), (day, day, "OTHER", " "), (day, date(2026, 12, 13), "SICK", ""), (day, date(2027, 3, 1), "SICK", "")):
        with pytest.raises(AttendanceError):
            Excuse.of(a, b, reason, note, START, END)


def test_when_a_call_is_refused():
    today = date(2026, 12, 21)
    check_moment(DAYS, "SECONDAIRE", today, "ENTRY", today, TITULAR)
    for section, day, moment, access in (("SECONDAIRE", date(2026, 12, 22), "ENTRY", TITULAR), ("SECONDAIRE", date(2026, 12, 20), "ENTRY", TITULAR),
                                         ("SECONDAIRE", today, "EXIT", TITULAR), ("SECONDAIRE", date(2026, 12, 11), "ENTRY", TITULAR)):
        with pytest.raises(AttendanceError):
            check_moment(DAYS, section, day, moment, today, access)
    check_moment(DAYS, "SECONDAIRE", date(2026, 12, 11), "ENTRY", today, DIRECTOR)               # a director still may
    with pytest.raises(PermissionError):
        check_moment(DAYS, "SECONDAIRE", today, "ENTRY", today, READER)


def test_everybody_is_present_unless_said_otherwise():
    marks = marks_of("ENTRY", ["a", "b", "c", "gone"], ["a"], ["b"], {"a", "b", "c", "new"})
    assert marks == {"a": "ABSENT", "b": "LATE", "c": "PRESENT"}                 # « new » was not on the list; « gone » left
    for bad in (("ENTRY", ["a"], ["a"], ["a"]), ("EXIT", ["a"], [], ["a"]), ("ENTRY", ["a"], ["z"], [])):
        with pytest.raises(AttendanceError):
            marks_of(*bad, {"a"})


def test_a_correction_says_why():
    assert correction("ENTRY", "ABSENT", "LATE", "  Arrivé   en retard ") == "Arrivé en retard"
    with pytest.raises(AttendanceError):
        correction("ENTRY", "ABSENT", "LATE", " ")
    with pytest.raises(LookupError):
        correction("ENTRY", None, "LATE", "Arrivé en retard")


def test_the_average_of_the_month_and_since_the_start_of_the_year():
    """The owner's example: 40 pupils, 37 came each day. presences = 40 × 20 − 60; 740 ÷ 20 = 37."""
    september, october = Tally(20, 40 * 20, 60, 16), Tally(5, 42 * 5, 0, 0)
    f = september.figures()
    assert (f["present"], f["average"], f["average_enrolled"]) == (740, 37, 40)
    assert (f["presence_rate"], f["absence_rate"], f["late_rate"]) == (92.5, 7.5, 2.0)                     # daily and weekly report
    both = together([september, october]).figures()
    assert (both["present"], both["rolls"], both["average"]) == (950, 25, 38)                              # (740 + 210) ÷ (20 + 5), not (37 + 42) ÷ 2
    assert Tally(2, 10, 5, 0).figures()["average"] == 3 and Tally().figures()["average"] is None           # 2,5 → 3
    assert Tally().figures()["presence_rate"] is None


# --- the report and the register of a month: rules of the domain (2026-12-25) ------------------------------------------
from edusync.modules.attendance.domain.absence import Justified, reasons_by_day  # noqa: E402
from edusync.modules.attendance.domain.month_register import lines_of, months_of, moves_of, since_start  # noqa: E402
from edusync.modules.attendance.domain.report import by_class, check_span  # noqa: E402
from edusync.modules.attendance.domain.roll import Mark, Roll  # noqa: E402

MON, TUE = date(2026, 9, 7), date(2026, 9, 8)
ROLLS = [Roll("r1", "C", MON, "ENTRY"), Roll("r2", "C", MON, "EXIT"), Roll("r3", "C", TUE, "ENTRY")]


def test_the_report_counts_a_day_once_and_an_early_leaving_apart():
    x = by_class(ROLLS, [Mark("r1", "a", "Anna", "ABSENT"), Mark("r2", "a", "Anna", "ABSENT"), Mark("r1", "b", "Ben", "LATE"), Mark("r2", "b", "Ben", "ABSENT"), Mark("r3", "b", "Ben", "PRESENT")])["C"]
    reasons = reasons_by_day([Justified("a", MON, TUE, "Maladie"), Justified("a", MON, MON, "ancien motif")], MON, TUE)
    for p in x.pupils:
        p.justify(reasons)
    anna, ben = x.pupils
    assert anna.absent == {MON} and not anna.left_early and anna.justified == {MON: "Maladie"} and anna.unjustified == 0
    assert ben.late == ben.left_early == {MON} and ben.unjustified == 1 and x.unjustified == 1 and x.tally.rolls == 3
    with pytest.raises(AttendanceError):
        check_span(MON, date(2026, 11, 7))


def test_the_register_shows_a_justified_absence_and_never_changes_the_average():
    members = [Pupil("a", "Anna", "F", (Stay(START),)), Pupil("b", "Ben", "M", (Stay(TUE),)), Pupil("c", "Carl", "M", (Stay(START, TUE, "ABANDON"),))]
    rolls = [ROLLS[0], ROLLS[2]]
    marks = {("a", "r1"): "ABSENT", ("a", "r3"): "PRESENT", ("b", "r3"): "LATE", ("c", "r1"): "PRESENT"}
    anna, ben, carl = lines_of(members, rolls, marks, {("a", MON)}, moves_of(members, "C", []), date(2026, 9, 1), date(2026, 9, 30))
    assert anna.marks == ["JUSTIFIED", "PRESENT"] and anna.tally.absent == 1
    assert ben.marks == [None, "LATE"] and ben.before_arrival == 1 and ben.tally.absent == 1 and carl.marks == ["PRESENT", None] and not carl.line.counted
    rows = months_of(members, rolls, {("2026-09", "a"): (1, 0), ("2026-09", "b"): (1, 1)}, {})
    assert rows[0].tally.figures()["average"] == 1 and since_start(rows, "2026-12") == rows[0].tally and since_start(rows, "2026-08").rolls == 0
