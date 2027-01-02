"""The device reads a question as the server does: contracts/QUESTION_READING.json holds every sentence of the training book, and
conversations, with what the server reads; frontend/tests/questions_reading.test.ts reads the same file.
After a change of the words: python backend/tests/test_questions_reading.py"""
from __future__ import annotations

import json
from dataclasses import fields, replace
from pathlib import Path

from edusync.modules.questions.domain.follow_up import in_conversation
from edusync.modules.questions.domain.phrasing import SAID
from edusync.modules.questions.domain.question import Fee, Question, SchoolClass, Unclear
from edusync.modules.questions.domain.reading_table import table
from edusync.modules.questions.domain.training import SAMPLE, lines
from edusync.modules.questions.domain.phrasing import Saying
from edusync.modules.questions.domain.who import Ages

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "QUESTION_READING.json"
SCHOOL = replace(SAMPLE, taught=(Saying(("sous",), ("argent",)), Saying(("bic", "rouge"), ("combien", "eleves"), whole=True)))
TALKS = (("Combien d’élèves avons-nous ?", "et les filles ?", "et en 7e A", "et au primaire ?", "et en 9e ?", "et hier ?"), ("Qui n’a pas payé septembre ?", "et octobre ?", "et pour le minerval", "et en 7e B ?", "et en dollars", "et le transport ?"),
         ("Combien est entré aujourd’hui ?", "et hier", "et cette semaine ?", "et le mois passé ?", "et en octobre ?", "et les filles ?"), ("Combien doit Kabongo Amani ?", "et Mwamba ?", "et pour novembre", "et en 7e"),
         ("Fais le point", "et en 7e ?"), ("Comment ouvrir la caisse ?", "et hier ?"), ("zigzague", "et en 7e ?"), ("Qui est absent aujourd’hui ?", "et hier ?", "et la semaine passée ?", "et en 1re CG", "et les garçons"))
MORE = ("les sous entrés aujourd’hui", "bic rouge", "combien de sous", "la 7e A a combien d’élèves", "septembre et octobre", "compare ce mois au mois passé", "Combien doit Kabongo Amani", "combien de mois Kasongo a déjà payé", "",
        "???", "constructor", "toString combien", "élève hasOwnProperty", "COMBIEN D'ÉLÈVES EN 7ème A ???", "çà et là", "combien doit Français Ngoy", "élèves de la 1ère CG", "deuxième primaire combien", "combien d’élèves en 1re maternelle")


def told(q: Question | Unclear) -> dict:
    """Only what is not the usual value; classes and fees by their id."""
    if isinstance(q, Unclear):
        return {"unknown": list(q.unknown), "reason": q.reason}
    usual = Question(q.topic)
    out = {"topic": str(q.topic), "wanted": str(q.wanted)}
    for f in fields(q):
        v = getattr(q, f.name)
        if f.name not in out and v != getattr(usual, f.name):
            out[f.name] = [x.id if isinstance(x, SchoolClass) else list(x) if isinstance(x, tuple) else x for x in v] if isinstance(v, tuple) else v.id if isinstance(v, Fee) else [v.youngest, v.oldest] if isinstance(v, Ages) else v
    return out


def contract() -> dict:
    said = dict.fromkeys(line[2:] if line[:2] in ("= ", "! ") else line for line in lines())
    talks = [{"before": list(t[:n]), "text": t[n], **dict(zip(("read", "goes_on"), (told(r[0]), r[1])))} for t in TALKS for n in range(1, len(t)) for r in [in_conversation(t[n], t[:n], SCHOOL)]]
    return {"said": {s: told(in_conversation(s, (), SCHOOL)[0]) for s in (*said, *MORE)}, "talks": talks}


def written() -> str:
    c = contract()
    line = lambda v: json.dumps(v, ensure_ascii=False)                                                            # noqa: E731
    return '{"said": {\n' + ",\n".join(f"{line(k)}: {line(v)}" for k, v in c["said"].items()) + '},\n"talks": [\n' + ",\n".join(map(line, c["talks"])) + "]}\n"


def test_the_device_is_checked_against_what_the_server_reads_today():
    assert CONTRACT.read_text(encoding="utf-8") == written(), "python backend/tests/test_questions_reading.py"
    assert len(json.loads(written())["said"]) > 1000


def test_the_table_can_be_read_by_an_old_telephone():
    """An iPhone before iOS 16.4 refuses a whole page for one look-behind."""
    assert not [s for s, _ in SAID if "(?<" in s]
    assert json.loads(json.dumps(table())) == table()


if __name__ == "__main__":
    CONTRACT.write_text(written(), encoding="utf-8", newline="\n")
