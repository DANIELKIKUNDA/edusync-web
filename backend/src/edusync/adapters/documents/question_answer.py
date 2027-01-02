"""The answer to a question, on paper: the same sentence, the same figures, every line. Nothing is computed here."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.platypus import Paragraph

from edusync.adapters.documents.letterhead import letterhead
from edusync.adapters.documents.organisation_figures import SIDE
from edusync.adapters.documents.organisation_work import printed, styles, table
from edusync.modules.questions.domain.answer import Answer

LONG = 90                                        # a name longer than this is folded by the table


def answer_pdf(owner: str, question: str, answer: Answer, today: date, heads: Sequence[str] = ("", "", "")) -> bytes:
    width = A4[0] - 2 * SIDE
    head, note = styles()
    story = letterhead({"name": owner}, width, question[:1].upper() + question[1:], f"Au {today:%d/%m/%Y}", compact=True)
    story.append(Paragraph(escape(answer.sentence), head))
    if answer.figures:
        story.append(table([["", ""], *([f"{f.title}{f' ({f.detail})' if f.detail else ''}", f.value] for f in answer.figures)], [110, 40], width))
    if answer.rows:
        detailed, valued = any(r.detail for r in answer.rows), any(r.value for r in answer.rows)
        cells = lambda n, r: [str(n), r.title[:LONG], *([r.detail[:LONG]] if detailed else []), *([r.value] if valued else [])]                    # noqa: E731
        names = ["N°", heads[0], *([heads[1]] if detailed else []), *([heads[2]] if valued else [])]
        story.append(table([names, *(cells(n, r) for n, r in enumerate(answer.rows, 1))], [10, 75, *([60] if detailed else []), *([30] if valued else [])], width))
    story += [Paragraph(escape(n), note) for n in answer.notes]
    return printed(story, {"name": owner}, question)
