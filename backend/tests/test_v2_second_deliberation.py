"""V2 — the repêchage and the second deliberation (owner 2026-11-27/28). The law: under 50 % at a repêchage the pupil has
failed (« reprend »), whatever his percentage of the year; a pupil sent by the financial rule succeeds, his marks do not count."""
from edusync.modules.pedagogy.domain import deliberation as dl

CODE = {"Mathématiques": "MATHEMATIQUES", "Français": "FRANCAIS"}
FIRST = [
    {"student_id": "a", "name": "A", "decision": "REPECHAGE", "repechage": ["Mathématiques", "Français"]},
    {"student_id": "b", "name": "B", "decision": "REPECHAGE", "repechage": ["Mathématiques"]},
    {"student_id": "c", "name": "C", "decision": "REPECHAGE", "repechage": ["Français"]},
    {"student_id": "f", "name": "F", "decision": "REPECHAGE", "repechage": ["Mathématiques"], "financial": True},
    {"student_id": "r", "name": "R", "decision": "REUSSITE", "repechage": []},
]


def test_under_half_at_one_repechage_is_a_failure_even_with_70_in_the_other():
    got = {s.student_id: s for s in dl.second_round(FIRST, {("a", "MATHEMATIQUES"): 70, ("a", "FRANCAIS"): 49, ("b", "MATHEMATIQUES"): 50},
                                                    CODE)}
    assert set(got) == {"a", "b", "c", "f"}                                       # only the pupils sent to the repêchage
    assert got["a"].decision == "A_ECHOUE" and got["a"].failed == ["Français"]
    assert got["b"].decision == "A_REUSSI"                                        # 50 % exactly: succeeded
    assert got["c"].decision == "EN_ATTENTE"                                      # the % is not given yet
    assert got["f"].decision == "A_REUSSI" and got["f"].financial                 # the financial rule: marks do not count


def test_what_the_bulletin_says_at_each_step():
    assert dl.bulletin_decision(None, None) == ("", [], {})                       # before the deliberation: nothing
    assert dl.bulletin_decision({"decision": "REUSSITE"}, None) == ("PASSE", [], {})
    assert dl.bulletin_decision({"decision": "ECHEC"}, None)[0] == "DOUBLE"
    assert dl.bulletin_decision({"decision": "NON_DELIBERE"}, None)[0] == "DOUBLE"
    assert dl.bulletin_decision({"decision": "RATTRAPAGE"}, None)[0] == ""         # a rattrapage is not decided yet
    first = {"decision": "REPECHAGE", "repechage": ["Mathématiques"]}
    assert dl.bulletin_decision(first, None) == ("REPECHAGE", ["Mathématiques"], {})
    second = {"decision": "A_ECHOUE", "courses": [{"code": "MATHEMATIQUES", "label": "Mathématiques", "percent": 41}]}
    assert dl.bulletin_decision(first, second) == ("DOUBLE", ["Mathématiques"], {"MATHEMATIQUES": 41})
    financial = {"decision": "A_REUSSI", "financial": True, "courses": [{"code": "MATHEMATIQUES", "label": "Mathématiques", "percent": 20}]}
    assert dl.bulletin_decision(first, financial) == ("PASSE", ["Mathématiques"], {})   # his % is not written: it does not count
