#!/usr/bin/env python3
"""
calibration_marches.py - Règle figée : regle_calibration_2026-12-15.md. Lecture seule, aucun ordre.

Usage :  python calibration_marches.py download   (reprend là où il s'est arrêté ; écrit dans data_calib/)
         python calibration_marches.py analyze    (applique la règle ; écrit dans results/)
         python calibration_marches.py all
"""
import argparse
import asyncio
import csv
import gzip
import hashlib
import json
import os
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import aiohttp
import numpy as np

from recorder_v4 import keep_awake

GAMMA = "https://gamma-api.polymarket.com/markets/keyset"
PRICES = "https://data-api.polymarket.com/v2/prices-history"
OUT = Path("data_calib")
PERIODS = {"decouverte": (date(2026, 5, 1), date(2026, 9, 1)), "confirmation": (date(2026, 9, 1), date(2026, 12, 8))}
HORIZONS = {"1j": 86400, "7j": 7 * 86400}
PER_CATEGORY, PER_EVENT = 300, 2
MIN_VOLUME = 10000
MAX_AGE = 12 * 3600
PACE_S = 0.25
CATEGORIES = (("Meteo", {"weather"}), ("Sport", {"sports", "games", "esports"}), ("Crypto", {"crypto"}),
              ("Geopolitique", {"geopolitics", "world"}), ("Economie", {"economy", "finance", "business"}),
              ("Tech", {"tech", "ai", "science"}), ("Culture", {"culture", "pop culture", "movies", "music"}),
              ("Politique", {"politics", "elections"}))
EDGES = (0.02, 0.10, 0.30, 0.70, 0.90, 0.98)
SPREADS = (0.0, 0.01, 0.02)
ERRORS = Counter()


class Pacer:
    def __init__(self, gap):
        self.gap, self.next, self.lock = gap, 0.0, asyncio.Lock()

    async def wait(self):
        async with self.lock:
            now = time.monotonic()
            if now < self.next:
                await asyncio.sleep(self.next - now)
            self.next = max(now, self.next) + self.gap


async def get_json(session, pacer, url, params):
    for attempt in range(7):
        await pacer.wait()
        try:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=40)) as r:
                if r.status == 200:
                    return await r.json(content_type=None)
                ERRORS[f"HTTP {r.status}"] += 1
                if r.status in (400, 404, 422):
                    return None
        except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError) as e:
            ERRORS[type(e).__name__] += 1
        await asyncio.sleep(min(60.0, 1.5 * 2 ** attempt))
    ERRORS["abandon"] += 1
    return None


def parse_time(s):
    if not s:
        return None
    s = s.strip().replace(" ", "T")
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    elif s.endswith("+00"):
        s += ":00"
    try:
        return int(datetime.fromisoformat(s).timestamp())
    except ValueError:
        return None


def compact(m):
    """Garde les champs utiles ; None (avec la raison) si le marché est hors champ."""
    slug = m.get("slug") or ""
    if "updown" in slug or "up-or-down" in slug:
        return None, "up_or_down"
    try:
        outcomes = json.loads(m["outcomes"])
        pay = [float(x) for x in json.loads(m["outcomePrices"])]
        token = json.loads(m["clobTokenIds"])[0]
    except (KeyError, TypeError, ValueError, IndexError):
        return None, "champs_manquants"
    if len(outcomes) != 2 or len(pay) != 2 or not 0.99 <= sum(pay) <= 1.01:
        return None, "non_resolu"
    ref = parse_time(m.get("gameStartTime") or m.get("endDate"))
    closed = parse_time(m.get("closedTime"))
    created = parse_time(m.get("createdAt") or m.get("startDate"))
    if not ref or not closed or not created:
        return None, "dates_manquantes"
    tags = {str(t.get("label", "")).lower() for t in (m.get("tags") or [])}
    cat = next((name for name, labels in CATEGORIES if tags & labels), "Autre")
    sched = m.get("feeSchedule") or {}
    on = bool(m.get("feesEnabled"))
    events = m.get("events") or []
    return {"id": m["id"], "slug": slug, "cat": cat, "ev": str(events[0]["id"]) if events else f"m{m['id']}",
            "ref": ref, "closed": closed, "created": created, "outcomes": outcomes, "pay": pay, "token": token,
            "rate": float(sched.get("rate") or 0) if on else 0.0, "exp": float(sched.get("exponent") or 1),
            "vol": float(m.get("volumeNum") or 0)}, None


# --------------------------------------------------------------------------- téléchargement
async def list_day(session, pacer, day):
    path = OUT / "listing" / f"{day}.json.gz"
    if path.exists():
        return True
    base = {"closed": "true", "limit": 100, "include_tag": "true", "volume_num_min": MIN_VOLUME,
            "end_date_min": f"{day}T00:00:00Z", "end_date_max": f"{day + timedelta(days=1)}T00:00:00Z"}
    rows, skipped, cursor, seen = [], Counter(), None, set()
    while True:
        d = await get_json(session, pacer, GAMMA, {**base, "after_cursor": cursor} if cursor else base)
        if d is None:
            return False
        new = [m for m in d.get("markets", []) if m["id"] not in seen]
        for m in new:
            seen.add(m["id"])
            row, why = compact(m)
            if row:
                rows.append(row)
            else:
                skipped[why] += 1
        cursor = d.get("next_cursor")
        if not cursor or not new:
            break
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump({"rows": rows, "skipped": skipped}, f)
    os.replace(tmp, path)
    return True


def days_of(period):
    start, end = PERIODS[period]
    return [start + timedelta(days=i) for i in range((end - start).days)]


def load_listing(period):
    rows, skipped, missing, seen = [], Counter(), 0, set()
    for day in days_of(period):
        path = OUT / "listing" / f"{day}.json.gz"
        if not path.exists():
            missing += 1
            continue
        with gzip.open(path, "rt", encoding="utf-8") as f:
            d = json.load(f)
        skipped.update(d["skipped"])
        for r in d["rows"]:
            if r["id"] not in seen:
                seen.add(r["id"])
                rows.append(r)
    return rows, skipped, missing


def h(x):
    return hashlib.sha256(str(x).encode()).hexdigest()


def horizons_of(m):
    """Instants utilisables, avec des informations connues à T seulement."""
    return [hz for hz, delta in HORIZONS.items()
            if m["created"] <= m["ref"] - delta - 86400 and m["closed"] > m["ref"] - delta]


def sample(rows):
    groups = defaultdict(lambda: defaultdict(list))
    for m in rows:
        if horizons_of(m):
            groups[m["cat"]][m["ev"]].append(m)
    out = []
    for cat, events in groups.items():
        for ev in sorted(events, key=h)[:PER_CATEGORY]:
            out += sorted(events[ev], key=lambda m: h(m["id"]))[:PER_EVENT]
    return out


def load_prices():
    prices = {}
    path = OUT / "prices.jsonl"
    if path.exists():
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                prices[(r["id"], r["hz"])] = r
    return prices


async def fetch_price(session, pacer, m, hz):
    t = m["ref"] - HORIZONS[hz]
    d = await get_json(session, pacer, PRICES, {"token_id": m["token"], "as_of": t})
    if d is None:
        return None
    rec = {"id": m["id"], "hz": hz, "p": None}
    for pt in reversed(d.get("data") or []):
        end = pt["timestamp"] + pt.get("resolution_seconds", 0)
        if end <= t:
            if t - end <= MAX_AGE:
                rec.update(p=float(pt["price"]), age=t - end, res=pt.get("resolution_seconds"))
            break
    return rec


async def download():
    (OUT / "listing").mkdir(parents=True, exist_ok=True)
    pacer = Pacer(PACE_S)
    keep_awake(True)
    try:
        async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
            days = [d for p in PERIODS for d in days_of(p)]
            sem, done, failed = asyncio.Semaphore(4), 0, 0

            async def one_day(day):
                nonlocal done, failed
                async with sem:
                    ok = await list_day(session, pacer, day)
                done += 1
                failed += not ok
                if done % 20 == 0 or done == len(days):
                    print(f"liste : {done}/{len(days)} jours, {failed} en échec", flush=True)

            await asyncio.gather(*(one_day(d) for d in days))

            todo, known = [], load_prices()
            for period in PERIODS:
                rows, _, _ = load_listing(period)
                chosen = sample(rows)
                print(f"{period} : {len(rows)} marchés listés, {len(chosen)} échantillonnés", flush=True)
                todo += [(m, hz) for m in chosen for hz in horizons_of(m) if (m["id"], hz) not in known]
            print(f"prix à télécharger : {len(todo)}", flush=True)
            queue, count = iter(todo), 0
            with open(OUT / "prices.jsonl", "a", encoding="utf-8") as sink:

                async def worker():
                    nonlocal count
                    for m, hz in queue:
                        rec = await fetch_price(session, pacer, m, hz)
                        count += 1
                        if rec:
                            sink.write(json.dumps(rec) + "\n")
                            sink.flush()
                        if count % 1000 == 0:
                            print(f"prix : {count}/{len(todo)} | erreurs {dict(ERRORS)}", flush=True)

                await asyncio.gather(*(worker() for _ in range(6)))
    finally:
        keep_awake(False)
    print(f"téléchargement terminé | erreurs : {dict(ERRORS) or 'aucune'}")


# --------------------------------------------------------------------------- analyse
def bets_of(chosen, prices):
    bets, missing = [], Counter()
    for m in chosen:
        for hz in horizons_of(m):
            rec = prices.get((m["id"], hz))
            if rec is None:
                missing["non téléchargé"] += 1
                continue
            if rec["p"] is None:
                missing["pas de prix récent"] += 1
                continue
            yesno = [str(o).lower() for o in m["outcomes"]] == ["yes", "no"]
            for i, q in enumerate((rec["p"], 1 - rec["p"])):
                if not EDGES[0] <= q <= EDGES[-1]:
                    continue
                k = min(int(np.searchsorted(EDGES, q, side="right")), len(EDGES) - 1) - 1
                pnl = []
                for s in SPREADS:
                    p = min(q + s, 1.0)
                    pnl.append(m["pay"][i] - p - m["rate"] * max(p * (1 - p), 0.0) ** m["exp"])
                bets.append({"cat": m["cat"], "hz": hz, "k": k, "side": str(m["outcomes"][i]) if yesno else None,
                             "ev": m["ev"], "q": q, "pay": m["pay"][i], "pnl": pnl,
                             "cost": m["pay"][i] - pnl[-1], "days": (m["closed"] - m["ref"] + HORIZONS[hz]) / 86400})
    return bets, missing


def cell_stats(bets):
    events = defaultdict(lambda: [0.0, 0])
    for b in bets:
        e = events[b["ev"]]
        e[0] += b["pnl"][-1]
        e[1] += 1
    arr = np.array(list(events.values()))
    k = len(arr)
    idx = np.random.default_rng(1).integers(0, k, size=(3000, k))
    boot = arr[:, 0][idx].sum(axis=1) / arr[:, 1][idx].sum(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    win = float(np.mean([b["pay"] for b in bets]))
    z = 1.96
    wilson = (win + z * z / (2 * k) - z * np.sqrt(win * (1 - win) / k + z * z / (4 * k * k))) / (1 + z * z / k)
    pnl = np.array([b["pnl"] for b in bets]).mean(axis=0)
    return {"n": len(bets), "events": k, "q": float(np.mean([b["q"] for b in bets])), "win": win,
            "pnl0": float(pnl[0]), "pnl1": float(pnl[1]), "pnl2": float(pnl[2]),
            "low": float(min(lo, wilson - np.mean([b["cost"] for b in bets]))), "high": float(hi),
            "days": float(np.median([b["days"] for b in bets]))}


def cells_of(bets):
    cells = defaultdict(list)
    for b in bets:
        for cat in (b["cat"], "toutes"):
            cells[(cat, b["hz"], b["k"], "les deux")].append(b)
            if b["side"]:
                cells[(cat, b["hz"], b["k"], b["side"].capitalize())].append(b)
    return cells


def label(key):
    cat, hz, k, side = key
    return f"{cat:<13} T-{hz}  prix {EDGES[k]:.2f}-{EDGES[k + 1]:.2f}  côté {side:<8}"


def line(s):
    return (f"n={s['n']:5d} ev={s['events']:4d} | prix {s['q']:.3f} gagne {s['win']:.3f} | gain/share 0c {s['pnl0']:+.4f} "
            f"1c {s['pnl1']:+.4f} 2c {s['pnl2']:+.4f} | borne basse {s['low']:+.4f} | {s['days']:.0f} j")


def analyze():
    prices = load_prices()
    stats, cells = {}, {}
    for period in PERIODS:
        rows, skipped, missing_days = load_listing(period)
        chosen = sample(rows)
        bets, missing = bets_of(chosen, prices)
        print(f"\n=== {period} : {len(rows)} marchés listés, {len(chosen)} échantillonnés, {len(bets)} paris ===")
        print(f"jours manquants : {missing_days} | exclus : {dict(skipped)} | instants sans prix : {dict(missing)}")
        print("marchés échantillonnés par catégorie :", dict(Counter(m["cat"] for m in chosen)))
        cells[period] = cells_of(bets)
        stats[period] = {k: cell_stats(v) for k, v in cells[period].items()}
        print("Vue d'ensemble (toutes catégories, les deux côtés) :")
        for key in sorted(k for k in stats[period] if k[0] == "toutes" and k[3] == "les deux"):
            print(f"  {label(key)} {line(stats[period][key])}")

    disc, conf = stats["decouverte"], stats["confirmation"]
    tested = [k for k, s in disc.items() if s["n"] >= 100 and s["events"] >= 30]
    passed = [k for k in tested if disc[k]["low"] > 0]
    confirmed = [k for k in passed
                 if k in conf and conf[k]["n"] >= 50 and conf[k]["events"] >= 20 and conf[k]["low"] > 0]
    print(f"\n=== DÉCISION (spread 2 c) : {len(tested)} cases testables, {len(passed)} passent la découverte, "
          f"{len(confirmed)} confirmées ===")
    for key in sorted(passed):
        print(f"{'CONFIRMÉE ' if key in confirmed else 'non confirmée '}{label(key)}")
        print(f"    découverte   {line(disc[key])}")
        print(f"    confirmation {line(conf[key]) if key in conf else 'aucun pari'}")

    os.makedirs("results", exist_ok=True)
    path = Path("results") / f"calibration_marches_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
    fields = ["n", "events", "q", "win", "pnl0", "pnl1", "pnl2", "low", "high", "days"]
    with open(path, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["periode", "categorie", "instant", "prix_min", "prix_max", "cote", "testable", "passe", "confirmee"]
                   + fields)
        for period, table in stats.items():
            for key, s in sorted(table.items()):
                cat, hz, k, side = key
                w.writerow([period, cat, hz, EDGES[k], EDGES[k + 1], side, int(key in tested), int(key in passed),
                            int(key in confirmed)] + [s[x] for x in fields])
    print(f"\nDétail : {path}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("download", "analyze", "all"))
    step = ap.parse_args().step
    if step in ("download", "all"):
        asyncio.run(download())
    if step in ("analyze", "all"):
        analyze()
