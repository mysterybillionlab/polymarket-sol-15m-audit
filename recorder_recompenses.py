#!/usr/bin/env python3
"""
recorder_recompenses.py - Enregistre les carnets de marchés récompensés. Règle : regle_recompenses_2026-12-15.md.
Lecture seule, aucun ordre.

Usage :  python recorder_recompenses.py    (choisit les marchés au 1er lancement, puis enregistre jusqu'à Ctrl+C)

Sorties dans data_rewards/ :
  selection_<date>.json      marchés choisis (réutilisé à chaque relance)
  books_<jour UTC>.jsonl.gz  un carnet par marché toutes les 30 s (token Yes ; le carnet No en est le miroir)
  rates.jsonl                récompense journalière et état des marchés, relevés toutes les heures
  recorder.log               démarrages, trous et erreurs
"""
import asyncio
import gzip
import hashlib
import json
import math
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

from recorder_v4 import Clock, keep_awake

CLOB = "https://clob.polymarket.com"
GAMMA = "https://gamma-api.polymarket.com/markets"
OUT = Path("data_rewards")
PERIOD_S = 30
MIN_RATE = 5.0
MIN_DAYS_LEFT = 10
PER_GROUP = 60
VARIANTS = {"proche": 0.25, "loin": 0.70}
ERRORS = Counter()


def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with open(OUT / "recorder.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


async def request(session, method, url, **kw):
    for attempt in range(4):
        try:
            async with session.request(method, url, timeout=aiohttp.ClientTimeout(total=20), **kw) as r:
                if r.status == 200:
                    return await r.json(content_type=None)
                ERRORS[f"HTTP {r.status}"] += 1
        except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError) as e:
            ERRORS[type(e).__name__] += 1
        await asyncio.sleep(1.5 * 2 ** attempt)
    return None


async def reward_markets(session):
    rows, cursor = [], None
    while True:
        d = await request(session, "GET", f"{CLOB}/rewards/markets/current",
                          params={"next_cursor": cursor} if cursor else None)
        if d is None:
            return None
        rows += d.get("data", [])
        cursor = d.get("next_cursor")
        await asyncio.sleep(0.2)
        if not cursor or cursor == "LTE=" or not d.get("data"):
            return rows


async def gamma_markets(session, conditions):
    out = {}
    for i in range(0, len(conditions), 50):
        params = [("condition_ids", c) for c in conditions[i:i + 50]] + [("limit", "100")]
        for m in await request(session, "GET", GAMMA, params=params) or []:
            out[m["conditionId"]] = m
        await asyncio.sleep(0.25)
    return out


async def get_books(session, tokens):
    out = {}
    for i in range(0, len(tokens), 100):
        d = await request(session, "POST", f"{CLOB}/books", json=[{"token_id": t} for t in tokens[i:i + 100]])
        for b in d or []:
            out[b["asset_id"]] = b
    return out


def levels(book):
    bids = sorted(((float(x["price"]), float(x["size"])) for x in book.get("bids", [])), reverse=True)
    asks = sorted((float(x["price"]), float(x["size"])) for x in book.get("asks", []))
    return bids, asks


def adjusted_mid(bids, asks, min_size):
    bid = next((p for p, s in bids if s >= min_size), None)
    ask = next((p for p, s in asks if s >= min_size), None)
    if bid is None or ask is None or ask <= bid:
        return None, None
    return (bid + ask) / 2, ask - bid


def quotes(mid, v, tick, k):
    d = max(tick, k * v)
    b = math.floor((mid - d) / tick + 1e-9) * tick
    a = math.ceil((mid + d) / tick - 1e-9) * tick
    return round(b, 6), round(a, 6)


def score(v, s):
    return ((v - s) / v) ** 2 if -1e-9 <= s <= v else 0.0


def estimate(bids, asks, mid, v, tick, size, rate, k):
    """Récompense estimée ($/jour) et capital immobilisé pour notre ordre virtuel."""
    b, a = quotes(mid, v, tick, k)
    if b < tick - 1e-9 or a > 1 - tick + 1e-9:
        return 0.0, None
    q1, q2 = score(v, mid - b) * size, score(v, a - mid) * size
    ours = max(min(q1, q2), max(q1, q2) / 3) if 0.10 <= mid <= 0.90 else min(q1, q2)
    others = (sum(score(v, mid - p) * s for p, s in bids) + sum(score(v, p - mid) * s for p, s in asks)) / 2
    reward = rate * ours / (ours + others) if ours > 0 else 0.0
    return (reward if reward >= 1 else 0.0), size * (b + 1 - a)


def h(x):
    return hashlib.sha256(str(x).encode()).hexdigest()


async def select(session):
    rewards = await reward_markets(session)
    if rewards is None:
        raise SystemExit("liste des récompenses indisponible, relancer plus tard")
    rich = {r["condition_id"]: r for r in rewards if float(r.get("total_daily_rate") or 0) >= MIN_RATE}
    log(f"choix : {len(rewards)} marchés récompensés, {len(rich)} à au moins {MIN_RATE:.0f} $/jour")
    info = await gamma_markets(session, list(rich))
    horizon = time.time() + MIN_DAYS_LEFT * 86400
    cands, why = [], Counter()
    for cond, r in rich.items():
        m = info.get(cond)
        if not m:
            why["introuvable"] += 1
            continue
        slug = m.get("slug") or ""
        try:
            end = datetime.fromisoformat(m["endDate"].replace("Z", "+00:00")).timestamp()
            tokens = json.loads(m["clobTokenIds"])
        except (KeyError, ValueError, TypeError):
            why["champs manquants"] += 1
            continue
        if m.get("closed") or not m.get("acceptingOrders", True) or end < horizon:
            why["fermé ou fin trop proche"] += 1
            continue
        if "updown" in slug or "up-or-down" in slug:
            why["up or down"] += 1
            continue
        sched = m.get("feeSchedule") or {}
        events = m.get("events") or []
        cands.append({"condition": cond, "slug": slug, "question": m.get("question"),
                      "event": str(events[0]["id"]) if events else cond, "yes": tokens[0], "no": tokens[1],
                      "v": float(r["rewards_max_spread"]) / 100, "min_size": float(r["rewards_min_size"]),
                      "rate": float(r["total_daily_rate"]), "end": m["endDate"],
                      "fee_rate": float(sched.get("rate") or 0) if m.get("feesEnabled") else 0.0})
    books = await get_books(session, [c["yes"] for c in cands])
    usable = []
    for c in cands:
        book = books.get(c["yes"])
        if not book or c["v"] <= 0 or c["min_size"] <= 0:
            why["sans carnet"] += 1
            continue
        bids, asks = levels(book)
        mid, spread = adjusted_mid(bids, asks, c["min_size"])
        if mid is None or not 0.05 <= mid <= 0.95 or spread > 0.10 + 1e-9:
            why["milieu ou écart hors bornes"] += 1
            continue
        c["tick"] = float(book.get("tick_size") or 0.01)
        ratios = []
        for k in VARIANTS.values():
            reward, capital = estimate(bids, asks, mid, c["v"], c["tick"], c["min_size"], c["rate"], k)
            ratios.append(reward / capital if capital else 0.0)
        c["estimate"] = sum(ratios) / len(ratios)
        usable.append(c)
    log(f"choix : {len(usable)} utilisables | écartés : {dict(why)}")
    group_a, seen = [], set()
    for c in sorted(usable, key=lambda c: -c["estimate"]):
        if len(group_a) < PER_GROUP and c["event"] not in seen:
            group_a.append(dict(c, group="A"))
            seen.add(c["event"])
    group_b = []
    for c in sorted(usable, key=lambda c: h(c["condition"])):
        if len(group_b) < PER_GROUP and c["event"] not in seen:
            group_b.append(dict(c, group="B"))
            seen.add(c["event"])
    chosen = group_a + group_b
    path = OUT / f"selection_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json"
    with open(path, "x", encoding="utf-8") as f:
        json.dump(chosen, f, ensure_ascii=False, indent=1)
    log(f"choix : groupe A {len(group_a)}, groupe B {len(group_b)} -> {path.name}")
    return chosen


def trimmed(book, v):
    bids, asks = levels(book)
    if not bids or not asks:
        return bids[:5], asks[:5]
    mid, width = (bids[0][0] + asks[0][0]) / 2, max(2 * v, 0.10)
    return ([x for i, x in enumerate(bids) if i < 5 or mid - x[0] <= width],
            [x for i, x in enumerate(asks) if i < 5 or x[0] - mid <= width])


async def main():
    OUT.mkdir(exist_ok=True)
    clock = Clock()
    keep_awake(True)
    try:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ttl_dns_cache=600)) as session:
            await clock.sync(session)
            existing = sorted(OUT.glob("selection_*.json"))
            if existing:
                chosen = json.loads(existing[-1].read_text(encoding="utf-8"))
                log(f"reprise : {len(chosen)} marchés de {existing[-1].name}")
            else:
                chosen = await select(session)
            tokens = [c["yes"] for c in chosen]
            n, last, next_rates, next_sync = 0, None, 0.0, time.monotonic() + 300
            while True:
                started = time.monotonic()
                if started >= next_sync:
                    await clock.sync(session, n=3)
                    next_sync = started + 300
                if started >= next_rates:
                    rewards = await reward_markets(session)
                    info = await gamma_markets(session, [c["condition"] for c in chosen])
                    if rewards is not None:
                        rate = {r["condition_id"]: float(r.get("total_daily_rate") or 0) for r in rewards}
                        with open(OUT / "rates.jsonl", "a", encoding="utf-8") as f:
                            f.write(json.dumps({"t": int(clock.now() * 1000), "markets": {
                                c["condition"]: [rate.get(c["condition"], 0.0),
                                                 bool(info.get(c["condition"], {}).get("closed"))]
                                for c in chosen}}) + "\n")
                        next_rates = started + 3600
                    else:
                        next_rates = started + 300
                books = await get_books(session, tokens)
                t = int(clock.now() * 1000)
                if books:
                    if last and t - last > 90_000:
                        log(f"TROU de {(t - last) / 1000:.0f} s (veille du PC ou réseau)")
                    last = t
                    with gzip.open(OUT / f"books_{datetime.fromtimestamp(t / 1000, timezone.utc):%Y%m%d}.jsonl.gz",
                                   "at", encoding="utf-8") as f:
                        for i, c in enumerate(chosen):
                            book = books.get(c["yes"])
                            if book:
                                bids, asks = trimmed(book, c["v"])
                                f.write(json.dumps({"t": t, "m": i, "b": bids, "a": asks},
                                                   separators=(",", ":")) + "\n")
                    n += 1
                    if n == 1 or n % 60 == 0:
                        log(f"{n} relevés, {len(books)}/{len(tokens)} carnets | erreurs : {dict(ERRORS) or 'aucune'}")
                await asyncio.sleep(max(1.0, PERIOD_S - (time.monotonic() - started)))
    finally:
        keep_awake(False)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("arrêt demandé")
