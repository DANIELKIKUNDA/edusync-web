"""« Demander l'autorisation » from the cashier's own device (owner, 01/01/2027: no action to ask)."""
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.alerts.domain.alerts import device_authorization_asked
from edusync.modules.sync.application.commands import ask_device_authorization
from edusync.shared.application.errors import Refused

SID, UID, INST, DEV = uuid4(), uuid4(), uuid4(), uuid4()


class Desk:
    def __init__(self, linked=None, active=True):
        self.linked, self.active = linked, active

    def linked_device(self, params):
        assert params == {"sid": SID, "inst": INST, "uid": UID}          # from the session, never from the device
        return self.linked

    def active_device(self, params):
        return self.active


class Alerts:
    def __init__(self):
        self.asked = []

    def authorization_asked(self, school_id, **kw):
        self.asked.append((school_id, kw))
        return 2


def actor(perms=("finance.checkout.offline_cash",)):
    return SimpleNamespace(school_id=SID, user_id=UID, permissions=set(perms))


def test_la_caissiere_demande_et_ceux_qui_autorisent_sont_prevenus():
    alerts = Alerts()
    out = ask_device_authorization(Desk(), alerts, actor=actor(), installation_id=INST, label="  Téléphone Android  ", day="2027-01-01")
    assert out == {"authorized": False, "told": 2}
    assert alerts.asked == [(SID, {"installation_id": INST, "user_id": UID, "label": "Téléphone Android", "day": "2027-01-01", "by": UID})]


def test_un_appareil_deja_autorise_ne_redemande_rien():
    alerts = Alerts()
    out = ask_device_authorization(Desk(linked=SimpleNamespace(device_id=DEV)), alerts, actor=actor(), installation_id=INST, label="x", day="2027-01-01")
    assert out == {"authorized": True, "told": 0} and alerts.asked == []


def test_seul_qui_encaisse_sans_internet_demande():
    with pytest.raises(Refused):
        ask_device_authorization(Desk(), Alerts(), actor=actor(()), installation_id=INST, label="x", day="2027-01-01")


def test_au_plus_une_demande_par_jour_et_par_appareil():
    a = device_authorization_asked(installation_id=INST, user_id=UID, label="Tél", member="Robot Caissier", day="2027-01-01", by=UID)
    b = device_authorization_asked(installation_id=INST, user_id=UID, label="Tél", member="Robot Caissier", day="2027-01-02", by=UID)
    assert a.dedupe_key != b.dedupe_key and "Robot Caissier demande" in a.body and a.link_path == "/sync"
