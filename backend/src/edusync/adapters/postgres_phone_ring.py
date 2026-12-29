"""The phones of one member of a school, rung for what was just written in the bell. The title only: the text is read in EduSync."""
from __future__ import annotations

from uuid import NAMESPACE_URL, uuid4, uuid5

from edusync.adapters.postgres_messaging import request_message
from edusync.modules.communications.domain.outbound import Recipient


def ring(connection, school_id, user_id, title: str, link_path: str | None = None) -> None:
    request_message(connection, school_id=school_id, kind="ALERT", channels=["PUSH"], subject=title[:120], body="Ouvrez EduSync pour lire le message.",
                    link_path=link_path, idempotency_key=f"bell:{uuid4()}",
                    recipients=[Recipient("USER", uuid5(NAMESPACE_URL, f"{user_id}:{school_id}"), user_id=user_id)])
