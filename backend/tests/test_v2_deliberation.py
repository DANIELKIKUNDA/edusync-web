"""First deliberation (owner 2026-11-27): relèvement, péréquation, what is left — school criteria, proposals only."""
from edusync.modules.pedagogy.domain import deliberation as dl
from edusync.modules.pedagogy.domain import results as rs

# three courses: Français (big), Maths, Histoire — semester structure, all columns
LINES = [rs.Line("FR", "Français", {"P1": 20, "P2": 20, "EX1": 40, "P3": 20, "P4": 20, "EX2": 40}),
         rs.Line("MA", "Mathématiques", {"P1": 10, "P2": 10, "EX1": 20, "P3": 10, "P4": 10, "EX2": 20}),
         rs.Line("HI", "Histoire", {"P1": 10, "P2": 10, "EX1": 20, "P3": 10, "P4": 10, "EX2": 20})]
P = ("P1", "P2", "EX1", "P3", "P4", "EX2")


def scaled(ratio_fr, ratio_ma, ratio_hi):
    out = {}
    for line, r in zip(LINES, (ratio_fr, ratio_ma, ratio_hi)):
        out[line.course_code] = {p: round(line.maxima[p] * r) for p in P}
    return out


def pct(marks):
    r = rs.class_results(LINES, "SEMESTRIEL", "TG", [{"student_id": "x", "name": "x"}], {"x": marks})[0]
    return float(r.percent), r.total


def test_a_pupil_at_47_is_raised_to_50_never_above_those_who_had_succeeded():
    pupils = [{"student_id": "a", "name": "A"}, {"student_id": "b", "name": "B"}]
    marks = {"a": scaled(.6, .55, .5), "b": scaled(.55, .45, .42)}     # A succeeds (~56 %), B 48,1 %
    assert pct(marks["b"])[0] >= 47 and pct(marks["b"])[0] < 50
    props = {p.student_id: p for p in dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(deliberate_from=47))}
    b = props["b"]
    after, total = pct(b.marks)
    assert after >= 50 and total <= pct(marks["a"])[1]                   # raised, never above A
    assert b.moves and {m.reason for m in b.moves} <= {"RELEVEMENT", "PEREQUATION"}
    assert all(m.after <= next(line for line in LINES if line.course_code == m.course_code).maxima[m.period] for m in b.moves)
    assert props["a"].decision == "REUSSITE" and not props["a"].moves


def test_the_raised_pupils_keep_their_own_order():
    pupils = [{"student_id": s, "name": s} for s in "xyz"]
    marks = {"x": scaled(.52, .46, .44), "y": scaled(.5, .45, .43), "z": scaled(.49, .44, .42)}
    props = {p.student_id: p for p in dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(deliberate_from=45))}
    totals = [pct(props[s].marks)[1] for s in "xyz"]
    assert totals == sorted(totals, reverse=True) and all(pct(props[s].marks)[0] >= 50 for s in "xyz")


def test_perequation_moves_points_without_changing_the_total_and_keeps_the_donor_above_half():
    pupils = [{"student_id": "p", "name": "P"}]
    marks = {"p": scaled(.85, .45, .7)}                                   # strong in French, a light failure in maths
    before = pct(marks["p"])
    prop = dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(light_margin=10))[0]
    assert pct(prop.marks)[1] == before[1]                                # nothing added
    fr = sum(prop.marks["FR"].values()); ma = sum(prop.marks["MA"].values())
    assert fr * 2 > 160 and ma * 2 >= 80                                  # donor above the half, the failure erased
    assert prop.decision == "REUSSITE" and {m.reason for m in prop.moves} == {"PEREQUATION"}


def test_a_deep_failure_is_never_erased_it_goes_to_repechage():
    pupils = [{"student_id": "d", "name": "D"}]
    marks = {"d": scaled(.95, .2, .8)}                                    # maths far under the half
    prop = dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(light_margin=10))[0]
    assert prop.decision == "REPECHAGE" and prop.repechage == ["Mathématiques"] and not prop.moves


def test_a_missing_mark_gives_rattrapage_and_under_the_threshold_is_not_deliberated():
    pupils = [{"student_id": "m", "name": "M"}, {"student_id": "l", "name": "L"}]
    gap = scaled(.6, .6, .6); gap["HI"].pop("EX2")
    marks = {"m": gap, "l": scaled(.35, .3, .3)}
    props = {p.student_id: p for p in dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(deliberate_from=47))}
    assert props["m"].decision == "RATTRAPAGE" and props["m"].rattrapage == ["Histoire"]
    assert props["l"].decision == "NON_DELIBERE" and not props["l"].moves


def test_primary_without_repechage_decides_on_the_percentage_alone():
    pupils = [{"student_id": "k", "name": "K"}]
    marks = {"k": scaled(.9, .3, .6)}
    prop = dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(repechage=False, light_margin=0))[0]
    assert prop.decision == "REUSSITE" and not prop.repechage


def test_the_financial_rule_sends_a_successful_debtor_to_repechage_in_the_main_courses():
    """Owner 2026-11-28: if the school imposes it, a pupil who succeeded but owes fees goes to the repêchage (≤ 3 main courses)."""
    pupils = [{"student_id": "r", "name": "R"}, {"student_id": "d", "name": "D"}]
    marks = {"r": scaled(.7, .7, .7), "d": scaled(.7, .7, .7)}
    props = {p.student_id: p for p in dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(financial_courses=1), {"d"})}
    assert props["r"].decision == "REUSSITE" and not props["r"].financial
    assert props["d"].decision == "REPECHAGE" and props["d"].financial and props["d"].repechage == ["Français"]   # the biggest course
    off = dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(financial_courses=0), {"d"})
    assert all(p.decision == "REUSSITE" for p in off)                                                         # not imposed: nothing
    primary = dl.deliberate(LINES, "SEMESTRIEL", pupils, marks, dl.Criteria(financial_courses=2, repechage=False), {"d"})
    assert all(p.decision == "REUSSITE" for p in primary)                                                     # no repêchage at all
