"""Essai de charge « 120 écoles » — des personnes fictives utilisent EduSync en même temps (propriétaire, 20/12/2026).

Chaque personne se connecte avec SON compte, lit un écran, réfléchit 3 à 10 secondes, continue. Le caissier cherche un
élève, ouvre son solde, encaisse, imprime le reçu ; parfois il touche deux fois « Encaisser » (même clé) ; parfois deux
demandes différentes veulent payer le même mois. Paliers : 100, 200 puis 400 personnes.

Objectif écrit AVANT la mesure : 95 % des réponses en moins d'une seconde par écran, aucune erreur serveur, aucun paiement
perdu ou doublé, aucune donnée d'une autre école.

    python tools/ci/load_schools.py comptes.json dossier [paliers=100,200,400] [secondes par palier=120]

Code de sortie 1 = paiement faux, fuite entre écoles ou essai inutilisable. La lenteur et les erreurs serveur sont écrites
dans le rapport avec leur verdict. Base et API locales uniquement.
"""
from __future__ import annotations

import asyncio
import hashlib
import io
import json
import os
import random
import re
import sys
import time
import uuid
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

API = os.environ.get("LOAD_API", "http://127.0.0.1:58300") + "/api/v1"
URL = os.environ["EDUSYNC_OWNER_DATABASE_URL"]
assert os.environ.get("CI") == "true" and ("@127.0.0.1" in URL or "@localhost" in URL), "Base distante interdite"
assert API.startswith("http://127.0.0.1:"), "API distante interdite"
ORIGIN = os.environ.get("EDUSYNC_CORS_ORIGINS", "http://127.0.0.1:5380").split(",")[0]
THINK = tuple(float(x) for x in os.environ.get("LOAD_THINK", "3,10").split(","))
RUN = f"charge-{uuid.uuid4().hex[:8]}-"      # the payments of THIS run: the same base can serve several runs
# Capacity search: LOAD_RAMP seconds for the newcomers to sign in (measured apart: people stay signed in on their phone),
# and LOAD_STOP=1 stops at the first level that misses the target.
RAMP = float(os.environ.get("LOAD_RAMP", "0"))
STOP = os.environ.get("LOAD_STOP") == "1"
# A mark is a whole word. Five characters met by chance inside a sign-in token or a compressed PDF are not one (20/12/2026:
# two false alarms named the schools 328 and 359 while only 120 existed). PDFs are read as text at the end of the run.
MARK = re.compile(r"(?<![A-Za-z0-9+/=_-])ZQ(\d{3})(?![A-Za-z0-9+/=_-])")
receipts: list[tuple[int, bytes]] = []
NAMES = ["kabongo", "mutombo", "ilunga", "kasongo", "mwamba", "ngoy", "banza", "tshibanda", "kalala", "mukendi"]
MIX = ["caissier", "gest", "promoteur", "caissier", "gest", "secretaire", "caissier", "gest", "promoteur", "secretaire"]

stage = {"name": ""}
samples: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))     # stage -> screen -> [(ms, code)]
leaks: list[str] = []
refused: Counter = Counter()
paid: dict[tuple[int, str], dict] = {}        # (school, key) -> accepted payment
unknown: set[tuple[int, str]] = set()         # no clear answer (network, 5xx): the database may hold it or not
problems: list[str] = []
double = {"same_key": 0, "rival": 0}
moments: list[tuple[float, float]] = []      # (when the answer came, ms) for the curve
curve: list[dict] = []


class Person:
    def __init__(self, client: httpx.AsyncClient, password: str, role: str, school: int):
        self.c, self.password, self.role, self.school, self.h = client, password, role, school, {}

    async def call(self, screen: str, method: str, path: str, *, ok=(200, 201), **kw):
        headers = {**self.h, **kw.pop("headers", {})}
        t, st = time.perf_counter(), stage["name"]
        try:
            r = await self.c.request(method, API + path, headers=headers, **kw)
            code, pdf = r.status_code, r.content.startswith(b"%PDF")
            body = "" if pdf else r.text
            if pdf and len(receipts) < 400:
                receipts.append((self.school, r.content))
        except httpx.HTTPError as e:
            code, body = 0, type(e).__name__
        ms = (time.perf_counter() - t) * 1000
        samples[st][screen].append((ms, code))
        moments.append((time.monotonic(), ms))
        for m in set(MARK.findall(body)):
            if int(m) != self.school:
                leaks.append(f"{screen} : l'école {self.school:03d} a reçu une donnée de l'école {m}")
        if code not in ok:
            refused[f"{screen} · {code} · {body[:140]}"] += 1
            return code, None
        try:
            return code, json.loads(body)
        except ValueError:
            return code, None

    async def login(self) -> bool:
        for _ in range(5):
            _, d = await self.call("Connexion", "POST", "/auth/login", headers={"Origin": ORIGIN}, json={
                "email": f"{self.role}{self.school}@charge.exemple.test", "password": self.password, "scope": "SCHOOL",
                "school_code": f"CHARGE-{self.school:03d}"})
            if d and d.get("access_token"):
                self.h = {"Authorization": "Bearer " + d["access_token"]}
                return True
            await asyncio.sleep(3)
        return False

    async def get(self, screen, path, **kw):
        return (await self.call(screen, "GET", path, **kw))[1]

    # ------------------------------------------------------------------ what each person does
    async def open_day(self):
        await self.get("Ouverture de l'application", "/auth/me")
        if self.role == "caissier":
            await self.call("Ouvrir la caisse", "POST", "/finance/cash/open", json={"opening_cdf": "0", "opening_usd": "0"}, ok=(200, 201, 409))

    async def step(self):
        await getattr(self, self.role)()

    async def students(self):
        d = await self.get("Liste des élèves", "/schooling/students", params={"q": random.choice(NAMES), "limit": 50})
        if d and d.get("items"):
            await think()
            await self.get("Fiche d'un élève", f"/schooling/students/{random.choice(d['items'])['id']}")

    async def caissier(self):
        if random.random() < .12:
            return await self.get("Ma caisse", "/finance/cash/current")
        d = await self.get("Recherche au guichet", "/finance/checkout/search", params={"q": random.choice(NAMES)})
        if not d or not d["items"]:
            return
        enr = random.choice(d["items"])["enrollment_id"]
        await think()
        b = await self.get("Solde de l'élève", f"/finance/checkout/balance/{enr}")
        due = [x for x in (b or {}).get("items", []) if Decimal(str(x["remaining"])) > 0]
        if not due:
            return
        first = min(x["period_order"] for x in due)
        month = [x for x in due if x["period_order"] == first]
        amount = sum(Decimal(str(x["remaining"])) for x in month)
        await think()
        luck, keys = random.random(), [f"{RUN}{uuid.uuid4().hex}"]
        if luck < .10:                                                        # « Encaisser » touched twice
            keys *= 2
            double["same_key"] += 1
        elif luck < .14:                                                      # two different requests for the same month
            keys.append(f"{RUN}{uuid.uuid4().hex}")
            double["rival"] += 1
        out = await asyncio.gather(*(self.collect(enr, month, amount, k, rival=len(set(keys)) > 1) for k in keys))
        won = [x for x in out if x]
        if len(won) == 2 and len(set(keys)) == 1 and won[0]["id"] != won[1]["id"]:
            problems.append(f"école {self.school} : le même encaissement touché deux fois a créé deux paiements")
        if len(won) == 2 and len(set(keys)) == 2:
            problems.append(f"école {self.school} : le même mois payé deux fois")
        if won:
            await self.call("Reçu imprimé", "POST", f"/finance/checkout/receipts/{won[0]['id']}/print", json={})

    async def collect(self, enr, month, amount, key, rival):
        code, d = await self.call("Encaisser", "POST", "/finance/checkout/collect", headers={"Idempotency-Key": key},
                                  ok=(200, 201, 409) if rival else (200, 201),
                                  json={"enrollment_id": enr, "charge_ids": [x["id"] for x in month], "amount": str(amount), "currency": "CDF"})
        if code in (200, 201) and d:
            paid[(self.school, key)] = {"id": d["id"], "amount": amount, "enrollment": enr}
            return d
        if code == 0 or code >= 500:
            unknown.add((self.school, key))
        return None

    async def gest(self):
        await random.choice([self.direction, self.direction, self.students, self.recovery])()

    async def promoteur(self):
        await random.choice([self.direction, self.direction, self.recovery])()

    async def secretaire(self):
        luck = random.random()
        if luck < .25:
            await self.get("Vue des familles", "/schooling/families/overview")
        elif luck < .45:
            await self.get("Effectifs", "/schooling/summary")
        else:
            await self.students()

    async def direction(self):
        screen, path = random.choice([("Pilotage financier", "/finance/recovery/pilotage"), ("Caisses du jour", "/finance/cash/day-summary"),
                                      ("Recouvrement du mois", "/finance/recovery/monthly"), ("Effectifs", "/schooling/summary")])
        await self.get(screen, path)

    async def recovery(self):
        d = await self.get("Classes du recouvrement", "/finance/recovery/classes")
        if d and d["items"]:
            await think()
            await self.get("Registre d'une classe", "/finance/recovery/class-register",
                           params={"class_id": random.choice(d["items"])["id"], "currency": "CDF"})

    async def intrude(self, other: int, ids: dict) -> int:
        """Asks for a pupil of another school with its real identifier: refused, or answered without any data."""
        tests = [("élève", f"/schooling/students/{ids['pupil']}"), ("solde", f"/finance/checkout/balance/{ids['enrollment']}"),
                 ("registre", f"/finance/recovery/class-register?class_id={ids['class']}&currency=CDF")]
        for what, path in tests:
            r = await self.c.get(API + path, headers=self.h)
            if r.status_code >= 500 or r.status_code == 401:
                problems.append(f"intrusion {what} : réponse {r.status_code}, l'essai ne prouve rien")
            elif r.status_code == 200 and (MARK.search(r.text) or r.json().get("items")):
                leaks.append(f"INTRUSION : l'école {self.school:03d} a lu {what} de l'école {other:03d}")
        return len(tests)


async def think():
    await asyncio.sleep(random.uniform(*THINK))


async def live(person: Person, delay: float, stop: dict, ready: list):
    await asyncio.sleep(delay)
    if not await person.login():
        problems.append(f"{person.role} de l'école {person.school} n'a pas pu se connecter")
        return
    ready.append(person)
    await person.open_day()
    while time.monotonic() < stop["at"]:
        await think()
        if time.monotonic() < stop["at"]:
            await person.step()


def cpu() -> Counter:
    """Seconds of processor used so far by the server, the database and this robot (Linux only)."""
    out: Counter = Counter()
    if not Path("/proc/stat").exists():
        return out
    tick = os.sysconf("SC_CLK_TCK")
    for p in Path("/proc").glob("[0-9]*"):
        try:
            cmd = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
            f = (p / "stat").read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        kind = ("robot" if int(p.name) == os.getpid() else "base" if cmd.startswith("postgres") else
                "serveur" if "uvicorn" in cmd or "multiprocessing" in cmd else "redis" if "redis-server" in cmd else None)
        if kind:
            out[kind] += (int(f[11]) + int(f[12])) / tick
    return out


def machine() -> tuple[int, int]:
    """(busy, total) processor ticks of the whole machine, finished processes included."""
    if not Path("/proc/stat").exists():
        return 0, 0
    v = [int(x) for x in Path("/proc/stat").read_text().split("\n", 1)[0].split()[1:9]]
    return sum(v) - v[3] - v[4], sum(v)


async def watch(every: float = 5.0) -> None:
    """One line every 5 seconds: speed, processors, and what the database connections are doing."""
    engine = create_engine(URL, isolation_level="AUTOCOMMIT")
    q = text("""SELECT count(*) FILTER (WHERE a.usename<>'edusync_owner') connexions, count(*) FILTER (WHERE a.usename<>'edusync_owner' AND a.state='active') actives,
                  count(*) FILTER (WHERE a.usename<>'edusync_owner' AND a.state LIKE 'idle in%') en_attente_du_serveur,
                  count(*) FILTER (WHERE a.wait_event_type='Lock') verrous, (SELECT sessions FROM pg_stat_database WHERE datname=current_database()) ouvertes
                FROM pg_stat_activity a WHERE a.datname=current_database()""")
    with engine.connect() as cx:
        opened, (busy, total), begin = None, machine(), time.monotonic()
        while True:
            t = time.monotonic()
            await asyncio.sleep(every)
            row = dict((await asyncio.to_thread(lambda: cx.execute(q))).mappings().one())
            b, n = machine()
            ms = [m for when, m in moments if when >= t]
            new = row.pop("ouvertes")
            curve.append({"t": int(t - begin), "palier": stage["name"], "reponses": len(ms), "p50": pct(ms, .5), "p95": pct(ms, .95),
                          "machine": round(100 * (b - busy) / max(1, n - total)), **row, "nouvelles": new - opened if opened is not None else 0})
            opened, busy, total = new, b, n


def speed() -> int:
    """Speed of ONE processor (higher = faster): the same small calculation everywhere, to compare this machine with a real server."""
    best = 1e9
    for _ in range(5):
        t = time.perf_counter()
        hashlib.pbkdf2_hmac("sha256", b"edusync", b"charge", 200_000)
        sum(i * i for i in range(1_000_000))
        best = min(best, time.perf_counter() - t)
    return round(100 / best)


def held(name: str) -> bool:
    """The written target, for one level: every screen under one second for 95 % of the answers, no error."""
    screens = samples[name].values()
    return bool(screens) and all(pct([m for m, c in v if 0 < c < 500], .95) < 1000 and all(0 < c < 500 for _, c in v) for v in screens)


def crowd(acc: dict, size: int) -> list[tuple[str, int]]:
    """Who takes part: one account per role and per school; a role already complete leaves its place to another one."""
    count, people = Counter({r: 0 for r in acc["roles"]}), []
    assert size <= len(acc["roles"]) * acc["schools"], "pas assez de comptes pour ce palier"
    for i in range(size):
        role = MIX[i % len(MIX)]
        if count[role] >= acc["schools"]:
            role = min(acc["roles"], key=lambda r: count[r])
        count[role] += 1
        people.append((role, count[role]))
    return people


async def run(acc: dict, steps: list[int], seconds: int) -> tuple[list[dict], int]:
    people, info, ready, tasks, started, tried = crowd(acc, max(steps)), [], [], [], 0, 0
    stop = {"at": time.monotonic() + (seconds + RAMP + 5) * len(steps) + 3600}
    limits = httpx.Limits(max_connections=len(people) * 2, max_keepalive_connections=len(people) * 2)
    watcher = asyncio.create_task(watch())
    async with httpx.AsyncClient(timeout=60, limits=limits) as client:
        for k, users in enumerate(steps):
            stage["name"] = f"arrivée {users}" if RAMP else str(users)
            t, before = time.monotonic(), cpu()
            for role, school in people[started:users]:
                person = Person(client, acc["password"], role, school)
                tasks.append(asyncio.create_task(live(person, random.uniform(0, RAMP or min(30, seconds / 3)), stop, ready)))
            started = users
            if RAMP:
                await asyncio.sleep(RAMP + 5)
                stage["name"], t, before = str(users), time.monotonic(), cpu()
            await asyncio.sleep(seconds)
            last = k == len(steps) - 1 or (STOP and not held(str(users)))
            if last:
                stop["at"] = time.monotonic()
                for r in await asyncio.gather(*tasks, return_exceptions=True):
                    if isinstance(r, Exception):
                        problems.append(f"robot : {type(r).__name__} {r}")
            spent, after = time.monotonic() - t, cpu()
            info.append({"users": users, "seconds": spent, "cpu": {x: round((after[x] - before[x]) / spent, 2) for x in after}})
            print(f"palier {users} terminé, {sum(map(len, samples[str(users)].values()))} demandes", flush=True)
            if last:
                break
        if watcher.done():
            problems.append(f"courbe interrompue : {watcher.exception()}")
        watcher.cancel()
        with create_engine(URL).connect() as cx:
            for p in [x for x in ready if x.role != "secretaire"][:40]:
                other = p.school % acc["schools"] + 1
                ids = cx.execute(text("""SELECT st.id pupil,e.id enrollment,e.class_id "class" FROM enrollments e JOIN students st ON st.id=e.student_id
                                          WHERE st.school_id=(SELECT id FROM schools WHERE code=:c) LIMIT 1"""), {"c": f"CHARGE-{other:03d}"}).mappings().one()
                tried += await p.intrude(other, ids)
    return info, tried


def read_receipts() -> int:
    """Each receipt kept is read like a person does: it names its own school and no other."""
    from pypdf import PdfReader
    for school, data in receipts:
        words = " ".join(page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages)
        seen = {int(m) for m in MARK.findall(words)}
        if seen - {school}:
            leaks.append(f"Reçu imprimé : l'école {school:03d} a reçu le reçu de {sorted(seen - {school})}")
        elif not seen:
            problems.append(f"un reçu de l'école {school:03d} ne nomme pas son école : le contrôle ne prouve rien")
    return len(receipts)


def verify() -> dict:
    """The database says the truth: each accepted payment is there once, and every balance is exact."""
    with create_engine(URL).connect() as c:
        rows = c.execute(text("""SELECT right(s.code,3)::int school,p.idempotency_key k,p.id,p.amount,p.enrollment_id,e.school_id=p.school_id same,
              (SELECT coalesce(sum(a.amount),0) FROM finance_payment_allocations a WHERE a.payment_id=p.id) allocated
            FROM finance_payments p JOIN schools s ON s.id=p.school_id JOIN enrollments e ON e.id=p.enrollment_id
            WHERE p.idempotency_key LIKE :run"""), {"run": RUN + "%"}).mappings().all()

        def one(q: str) -> int:
            return int(c.execute(text(q), {"run": RUN + "%"} if ":run" in q else {}).scalar_one())
        out = {"paiements acceptés": len(paid), "paiements en base": len(rows), "demandes sans réponse claire": len(unknown),
               "soldes faux": one("""SELECT count(*) FROM finance_charges fc LEFT JOIN (SELECT charge_id,sum(amount) a FROM finance_payment_allocations GROUP BY 1) x
                    ON x.charge_id=fc.id WHERE fc.paid_amount<>coalesce(x.a,0) OR fc.paid_amount>fc.net_amount"""),
               "affectations d'une autre école": one("""SELECT count(*) FROM finance_payment_allocations a JOIN finance_payments p ON p.id=a.payment_id
                    JOIN finance_charges fc ON fc.id=a.charge_id
                    WHERE a.school_id<>p.school_id OR a.school_id<>fc.school_id OR fc.enrollment_id<>p.enrollment_id"""),
               "écoles avec un trou dans les reçus": one("""SELECT count(*) FROM (SELECT school_id,
                    max(right(receipt_number,6)::int)-min(right(receipt_number,6)::int)+1-count(*) gap
                    FROM finance_payments WHERE idempotency_key LIKE :run GROUP BY 1) x WHERE gap<>0""")}
    base = {(r["school"], r["k"]): r for r in rows}
    out["paiements perdus ou différents"] = sum(
        k not in base or str(base[k]["id"]) != str(v["id"]) or base[k]["amount"] != v["amount"] or str(base[k]["enrollment_id"]) != str(v["enrollment"])
        for k, v in paid.items())
    out["paiements jamais confirmés"] = sum(k not in paid and k not in unknown for k in base)
    out["paiements mal affectés"] = sum(not r["same"] or r["allocated"] != r["amount"] for r in base.values())
    for name in list(out)[3:]:
        if out[name]:
            problems.append(f"{name} : {out[name]}")
    return out


def pct(v: list[float], q: float) -> int:
    v = sorted(v)
    return int(v[min(len(v) - 1, int(q * len(v)))]) if v else 0


def heavy_queries() -> list[dict]:
    try:
        with create_engine(URL).connect() as c:
            return [{**r, "mean": float(r["mean"]), "total": float(r["total"])} for r in c.execute(text(r"""
                SELECT calls,round(mean_exec_time::numeric,1) mean,round(total_exec_time::numeric/1000,1) total,
                       left(regexp_replace(query,'\s+',' ','g'),600) q FROM pg_stat_statements
                 WHERE dbid=(SELECT oid FROM pg_database WHERE datname=current_database()) ORDER BY total_exec_time DESC LIMIT 25""")).mappings()]
    except Exception:  # noqa: BLE001 — optional extension
        return []


def report(acc: dict, info: list[dict], tried: int, read: int, money: dict, queries: list[dict], out: Path) -> None:
    md = [f"# Essai de charge : {acc['schools']} écoles, {acc['schools'] * acc['pupils']} élèves",
          f"Processus du serveur : {os.environ.get('WEB_CONCURRENCY', '1')} · réserve de connexions : {os.environ.get('LOAD_POOL') or 'celle de la production (5 gardées, 10 en plus)'} · machine : {os.cpu_count()} processeurs · serveur et base : {os.environ.get('LOAD_CPUS', '2')} · vitesse d'un processeur : {SPEED}", ""]
    data = {"stages": [], "money": money, "leaks": leaks[:50], "problems": problems[:50], "refused": refused.most_common(30), "double": double,
            "intrusions": tried, "queries": queries, "curve": curve, "speed": SPEED, "cpus": os.environ.get("LOAD_CPUS"), "workers": os.environ.get("WEB_CONCURRENCY")}
    for i in info:
        rows = []
        for name, v in samples[str(i["users"])].items():
            ms = [m for m, c in v if 0 < c < 500]
            rows.append((name, len(v), pct(ms, .5), pct(ms, .95), pct(ms, .99), sum(c >= 500 for _, c in v), sum(c == 0 for _, c in v)))
        rows.sort(key=lambda r: -r[3])
        every = [m for v in samples[str(i["users"])].values() for m, c in v if 0 < c < 500]
        came = samples[f"arrivée {i['users']}"].get("Connexion", [])
        n, e5, e0 = sum(r[1] for r in rows), sum(r[5] for r in rows), sum(r[6] for r in rows)
        good = bool(rows) and all(r[3] < 1000 for r in rows) and not e5 and not e0
        data["stages"].append({**i, "p50": pct(every, .5), "p95": pct(every, .95), "errors": e5, "network": e0, "ok": good,
                               "screens": [dict(zip(("name", "n", "p50", "p95", "p99", "errors", "network"), r)) for r in rows]})
        md += [f"## {i['users']} personnes en même temps : {'OBJECTIF ATTEINT' if good else 'OBJECTIF NON ATTEINT'}",
               f"{n} demandes, {n / i['seconds']:.1f} par seconde · moitié en moins de {pct(every, .5)} ms, 95 % en moins de {pct(every, .95)} ms · "
               f"erreurs serveur {e5} · sans réponse {e0}",
               *([f"Connexion pendant l'arrivée : 95 % en moins de {pct([m for m, c in came if 0 < c < 500], .95)} ms, erreurs {sum(not 0 < c < 500 for _, c in came)}"] if came else []),
               "Processeurs occupés : " + (", ".join(f"{k} {v}" for k, v in i["cpu"].items()) or "non mesuré"), "",
               "| Écran | Demandes | Moitié | 95 % | 99 % | Erreurs |", "|---|--:|--:|--:|--:|--:|"]
        md += [f"| {r[0]} | {r[1]} | {r[2]} ms | {f'**{r[3]} ms**' if r[3] >= 1000 else f'{r[3]} ms'} | {r[4]} ms | {r[5] + r[6]} |" for r in rows] + [""]
    md += ["## L'argent", *[f"- {k} : {v}" for k, v in money.items()],
           f"- « Encaisser » touché deux fois : {double['same_key']} · deux demandes pour le même mois : {double['rival']}", "",
           "## Séparation des écoles", f"- essais d'intrusion : {tried} · reçus PDF relus : {read} · données d'une autre école vues : {len(leaks)}", *[f"  - {x}" for x in leaks[:10]], "",
           "## Problèmes", *([f"- {x}" for x in problems[:20]] or ["- aucun"]), "", "## Refus reçus",
           *([f"- {v} × `{k}`" for k, v in refused.most_common(15)] or ["- aucun"]), ""]
    if curve:
        md += ["## La courbe, toutes les 5 secondes", "| Seconde | Palier | Réponses | Moitié | 95 % | Machine | Connexions | Actives | Attendent le serveur | Verrous | Nouvelles |",
               "|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|--:|",
               *[f"| {x['t']} | {x['palier']} | {x['reponses']} | {x['p50']} | {x['p95']} | {x['machine']} % | {x['connexions']} | {x['actives']} | "
                 f"{x['en_attente_du_serveur']} | {x['verrous']} | {x['nouvelles']} |" for x in curve], ""]
    if queries:
        md += ["## Les lectures les plus lourdes de la base", "| Total | Fois | Moyenne | Demande |", "|--:|--:|--:|---|",
               *[f"| {r['total']} s | {r['calls']} | {r['mean']} ms | `{r['q'][:160].replace('|', '/').replace('`', '')}` |" for r in queries[:15]], ""]
    out.mkdir(parents=True, exist_ok=True)
    (out / "rapport.json").write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (out / "rapport.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


SPEED = 0


def main() -> int:
    global SPEED
    SPEED = speed()                                # before the crowd arrives
    acc = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    steps = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "100,200,400").split(",")]
    seconds = int(sys.argv[4]) if len(sys.argv) > 4 else 120
    info, tried = asyncio.run(run(acc, steps, seconds))
    queries = heavy_queries()                      # before the checks below, which are heavy readings of their own
    money = verify()
    read = read_receipts()
    if not read:
        problems.append("aucun reçu lu")
    if not paid:
        problems.append("aucun paiement encaissé : l'essai ne prouve rien")
    if not tried:
        problems.append("aucun essai d'intrusion : la séparation des écoles n'est pas prouvée")
    report(acc, info, tried, read, money, queries, Path(sys.argv[2]))
    return 1 if leaks or problems else 0


if __name__ == "__main__":
    sys.exit(main())
