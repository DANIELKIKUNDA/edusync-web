"""Synchronisation : ce que chaque appareil garde sans réseau (propriétaire, 31/12/2026, robot hors connexion)."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from edusync.modules.sync.application import commands, queries
from edusync.modules.sync.domain.device_reports import (MAX_PENDING, InvalidDeviceReport, SILENT_AFTER, build_report,
                                                        device_state)
from edusync.shared.application.context import ActorContext

NOW = datetime(2026, 12, 31, 18, 0, tzinfo=timezone.utc)


def report(**over):
    base = dict(installation_id=uuid4(), label="Téléphone de la caisse", pending=2, oldest_pending_at=NOW - timedelta(hours=3),
                last_sync_at=NOW - timedelta(hours=4), refusals=[], device_id=None, now=NOW)
    return build_report(**{**base, **over})


# ------------------------------------------------------------------------------------------------------------- domain
def test_un_instantane_borne_et_nettoye():
    r = report(label="  Téléphone   de la\ncaisse  ", refusals=[
        {"operation_key": "k1", "label": "Encaissement", "reason": "Ce mois est déjà payé", "made_at": NOW},
        {"operation_key": "k1", "label": "Doublon", "reason": "x", "made_at": NOW}])
    assert r.label == "Téléphone de la caisse"
    assert [x.operation_key for x in r.refusals] == ["k1"]          # one line per refused operation


@pytest.mark.parametrize("pending", [-1, MAX_PENDING + 1])
def test_un_nombre_absurde_est_refuse(pending):
    with pytest.raises(InvalidDeviceReport):
        report(pending=pending)


def test_une_date_trop_loin_dans_le_futur_n_est_pas_crue_et_rien_n_attend_sans_operation():
    r = report(oldest_pending_at=NOW + timedelta(days=5), last_sync_at=NOW + timedelta(days=5))
    assert r.oldest_pending_at is None and r.last_sync_at is None
    assert report(pending=0).oldest_pending_at is None


def test_une_date_sans_fuseau_est_refusee():
    with pytest.raises(InvalidDeviceReport):
        report(oldest_pending_at=datetime(2026, 12, 31, 9, 0))


def test_l_etat_d_un_appareil():
    assert device_state(pending=0, open_refusals=1, reported_at=NOW, now=NOW) == "REFUSED"
    assert device_state(pending=3, open_refusals=0, reported_at=NOW - SILENT_AFTER - timedelta(minutes=1), now=NOW) == "SILENT"
    assert device_state(pending=3, open_refusals=0, reported_at=NOW, now=NOW) == "WAITING"
    assert device_state(pending=0, open_refusals=0, reported_at=NOW - timedelta(days=9), now=NOW) == "SYNCED"


# -------------------------------------------------------------------------------------------------------- application
class Desk:
    def __init__(self, devices=()):
        self.devices, self.calls = set(devices), []

    def active_device(self, p): return SimpleNamespace(id=p["id"]) if p["id"] in self.devices else None
    def touch_device(self, p): self.calls.append(("touch", p))
    def save_device_report(self, p): self.calls.append(("save", p))
    def keep_refusal(self, p): self.calls.append(("keep", p))
    def settle_other_refusals(self, p): self.calls.append(("settle", p))


def actor():
    return ActorContext(user_id=uuid4(), school_id=uuid4(), membership_id=uuid4(), permissions=frozenset())


def test_seule_la_file_de_l_appelant_est_ecrite_et_les_refus_regles_disparaissent():
    a, desk = actor(), Desk()
    r = report(refusals=[{"operation_key": "k2", "label": "Encaissement", "reason": "Caisse d’un jour passé", "made_at": NOW}])
    out = commands.report_device(desk, actor=a, report=r)
    saved = next(p for k, p in desk.calls if k == "save")
    assert saved["uid"] == a.user_id and saved["sid"] == a.school_id and saved["inst"] == r.installation_id
    assert [p["key"] for k, p in desk.calls if k == "keep"] == ["k2"]
    assert next(p for k, p in desk.calls if k == "settle")["keys"] == ["k2"]
    assert out == {"installation_id": str(r.installation_id), "pending": 2, "refused": 1, "device_authorized": False}


def test_un_appareil_revoque_ou_d_une_autre_ecole_n_est_pas_cru():
    known = uuid4()
    desk = Desk(devices={known})
    assert commands.report_device(desk, actor=actor(), report=report(device_id=uuid4()))["device_authorized"] is False
    assert next(p for k, p in desk.calls if k == "save")["dev"] is None
    desk = Desk(devices={known})
    assert commands.report_device(desk, actor=actor(), report=report(device_id=known))["device_authorized"] is True
    assert any(k == "touch" for k, _ in desk.calls)


class ReadDesk:
    def count_outbox_events(self, p): return 3
    def count_devices(self, p): return 1
    def device_totals(self, p): return SimpleNamespace(pending=5, oldest=NOW - timedelta(hours=2), refused=1)
    def device_reports(self, p):
        return [SimpleNamespace(_mapping={"installation_id": uuid4(), "user_id": uuid4(), "pending": 5, "open_refusals": 1, "reported_at": NOW})]


class Holders:
    def holders_of(self, school_id, capability):
        assert capability == "finance.checkout.offline_cash"
        return 2


def test_l_etat_distingue_les_evenements_du_serveur_et_ce_que_gardent_les_appareils():
    out = queries.status(ReadDesk(), school_id=uuid4(), now=NOW, holders=Holders())
    assert out["pending_outbox"] == 3                       # unchanged: the server's own events
    assert out["devices_pending"] == 5 and out["devices_refused"] == 1 and out["as_of"] == NOW
    assert out["offline_cash_holders"] == 2


def test_chaque_installation_porte_son_etat():
    assert queries.installations(ReadDesk(), school_id=uuid4(), now=NOW)[0]["state"] == "REFUSED"
