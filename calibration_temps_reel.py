#!/usr/bin/env python3
"""
calibration_temps_reel.py - Règle figée : regle_calibration_temps_reel_2026-12-15.md. Lecture seule, aucun ordre.

Usage :  python calibration_temps_reel.py record          (un relevé toutes les 30 min jusqu'à Ctrl+C)
         python calibration_temps_reel.py record --once   (un seul relevé)
         python calibration_temps_reel.py analyze         (résolutions + bilan provisoire ; écrit dans results/)

Sorties dans data_calib_live/ : observations.jsonl, resolutions.jsonl, recorder.log
"""
import argparse
import asyncio
import csv
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

import calibration_marches as cm
from recorder_v4 import keep_awake

CLOB = "https://clob.polymarket.com"
GAMMA_ONE = "https://gamma-api.polymarket.com/markets"
OUT = Path("data_calib_live")
PERIOD_S = 1800
WINDOW = (23 * 3600, 25 * 3600)
VOL_MAIN, VOL_HIGH = 1000, 10000      # décision à partir de 1 000 $ ; >= 10 000 $ affiché à titre descriptif
BAND, MAX_SPREAD = (0.10, 0.30), 0.10
THRESHOLDS = {"toutes": (900, 500, 7), "Meteo": (250, 150, 7)}


def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with open(OUT / "recorder.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def read_jsonl(name):
    path = OUT / name
    rows = []
    if path.exists():
        for text in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(text))
            except ValueError:
                continue
    return rows


# --------------------------------------------------------------------------- relevés
async def open_markets(session, pacer, now):
    """Marchés ouverts finissant dans les 10 jours. None si la liste est incomplète."""
    base = {"closed": "false", "limit": 100, "include_tag": "true", "volume_num_min": VOL_MAIN,
            "end_date_min": f"{datetime.fromtimestamp(now, timezone.utc):%Y-%m-%dT%H:%M:%SZ}",
            "end_date_max": f"{datetime.fromtimestamp(now + 10 * 86400, timezone.utc):%Y-%m-%dT%H:%M:%SZ}"}
    out, cursor, seen = [], None, set()
    while True:
        d = await cm.get_json(session, pacer, cm.GAMMA, {**base, "after_cursor": cursor} if cursor else base)
        if d is None:
            return None
        new = [m for m in d.get("markets", []) if m["id"] not in seen]
        seen.update(m["id"] for m in new)
        out += new
        cursor = d.get("next_cursor")
        if not cursor or not new:
            return out


def candidate(m, now):
    slug = m.get("slug") or ""
    if "updown" in slug or "up-or-down" in slug or m.get("closed") or not m.get("acceptingOrders", True):
        return None
    ref = cm.parse_time(m.get("gameStartTime") or m.get("endDate"))
    created = cm.parse_time(m.get("createdAt") or m.get("startDate"))
    if not ref or not created or not WINDOW[0] <= ref - now <= WINDOW[1] or created > now - 86400:
        return None
    try:
        outcomes, tokens = json.loads(m["outcomes"]), json.loads(m["clobTokenIds"])
    except (KeyError, TypeError, ValueError):
        return None
    if len(outcomes) != 2 or len(tokens) != 2:
        return None
    tags = {str(t.get("label", "")).lower() for t in (m.get("tags") or [])}
    sched, on = m.get("feeSchedule") or {}, bool(m.get("feesEnabled"))
    events = m.get("events") or []
    return {"id": m["id"], "slug": slug, "cat": next((n for n, lab in cm.CATEGORIES if tags & lab), "Autre"),
            "ev": str(events[0]["id"]) if events else f"m{m['id']}", "ref": ref, "outcomes": outcomes,
            "tokens": tokens, "vol": float(m.get("volumeNum") or 0),
            "rate": float(sched.get("rate") or 0) if on else 0.0, "exp": float(sched.get("exponent") or 1)}


async def books_of(session, pacer, tokens):
    out, failed = {}, 0
    for i in range(0, len(tokens), 100):
        body = [{"token_id": t} for t in tokens[i:i + 100]]
        for attempt in range(4):
            await pacer.wait()
            try:
                async with session.post(f"{CLOB}/books", json=body, timeout=aiohttp.ClientTimeout(total=30)) as r:
                    if r.status == 200:
                        for b in await r.json(content_type=None):
                            out[b["asset_id"]] = b
                        break
                    cm.ERRORS[f"HTTP {r.status}"] += 1
            except (aiohttp.ClientError, asyncio.TimeoutError, json.JSONDecodeError) as e:
                cm.ERRORS[type(e).__name__] += 1
            await asyncio.sleep(1.5 * 2 ** attempt)
        else:
            failed += len(body)
    return out, failed


def best(book):
    bids = [(float(x["price"]), float(x["size"])) for x in book.get("bids", [])]
    asks = [(float(x["price"]), float(x["size"])) for x in book.get("asks", [])]
    bid = max(bids) if bids else (None, 0.0)
    ask = min(asks) if asks else (None, 0.0)
    return {"bid": bid[0], "bid_size": bid[1], "ask": ask[0], "ask_size": ask[1]}


def in_cell(side):
    if side["bid"] is None or side["ask"] is None:
        return False
    mid, spread = (side["bid"] + side["ask"]) / 2, side["ask"] - side["bid"]
    return BAND[0] <= mid <= BAND[1] and 0 < spread <= MAX_SPREAD + 1e-9


async def one_cycle(session, pacer, seen):
    now = time.time()
    markets = await open_markets(session, pacer, now)
    if markets is None:
        log(f"liste indisponible, relevé manqué | erreurs : {dict(cm.ERRORS)}")
        return
    chosen = [c for c in (candidate(m, now) for m in markets) if c and c["id"] not in seen]
    books, failed = await books_of(session, pacer, [t for c in chosen for t in c["tokens"]])
    written = cells = 0
    with open(OUT / "observations.jsonl", "a", encoding="utf-8") as f:
        for c in chosen:
            if not all(t in books for t in c["tokens"]):
                continue                       # réessayé au relevé suivant s'il est encore dans la fenêtre
            c["t"] = int(time.time())
            c["sides"] = [best(books[t]) for t in c["tokens"]]
            f.write(json.dumps(c) + "\n")
            seen.add(c["id"])
            written += 1
            if c["vol"] >= VOL_MAIN:
                cells += sum(in_cell(s) for s in c["sides"])
    log(f"relevé : {len(markets)} marchés ouverts, {written} nouveaux observés, {cells} paris dans la case "
        f"(volume >= {VOL_MAIN}) | carnets manqués {failed} | total observés {len(seen)} | erreurs cumulées "
        f"{dict(cm.ERRORS) or 'aucune'}")


async def record(once):
    OUT.mkdir(exist_ok=True)
    keep_awake(True)
    try:
        seen = {r["id"] for r in read_jsonl("observations.jsonl")}
        pacer = cm.Pacer(cm.PACE_S)
        log(f"démarrage : {len(seen)} marchés déjà observés")
        async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
            while True:
                started = time.monotonic()
                try:
                    await one_cycle(session, pacer, seen)
                except Exception as e:           # l'enregistreur doit survivre ; l'erreur est notée
                    log(f"ERREUR relevé : {type(e).__name__}: {e}")
                if once:
                    return
                await asyncio.sleep(max(60.0, PERIOD_S - (time.monotonic() - started)))
    finally:
        keep_awake(False)


# --------------------------------------------------------------------------- analyse
async def resolve(ids):
    out, pacer = {}, cm.Pacer(cm.PACE_S)
    async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
        for i in range(0, len(ids), 50):
            params = [("id", x) for x in ids[i:i + 50]] + [("closed", "true"), ("limit", "100")]
            for m in await cm.get_json(session, pacer, GAMMA_ONE, params) or []:
                try:
                    pay = [float(x) for x in json.loads(m["outcomePrices"])]
                except (KeyError, TypeError, ValueError):
                    continue
                if m.get("closed") and len(pay) == 2 and 0.99 <= sum(pay) <= 1.01:
                    out[str(m["id"])] = pay
    return out


def fee(ask, rate, exp):
    return rate * max(ask * (1 - ask), 0.0) ** exp


def report(name, bets, decides):
    if not bets:
        print(f"  {name:<8} aucun pari résolu")
        return None
    s = cm.cell_stats(bets)
    days = len({b["t"] // 86400 for b in bets})
    order = sorted(bets, key=lambda b: b["t"])
    halves = [sum(b["pnl"][-1] for b in part) for part in (order[:len(order) // 2], order[len(order) // 2:])]
    need_n, need_ev, need_days = THRESHOLDS[name]
    ready = s["n"] >= need_n and s["events"] >= need_ev and days >= need_days
    verdict = ("PISTE CANDIDATE" if s["low"] > 0 and min(halves) > 0 else "abandon") if ready else "provisoire"
    if not decides:
        verdict = "descriptif"
    print(f"  {name:<8} n={s['n']}/{need_n} ev={s['events']}/{need_ev} jours={days}/{need_days} | prix payé {s['q']:.3f} "
          f"gagne {s['win']:.3f} | gain/share {s['pnl2']:+.4f} | borne basse {s['low']:+.4f} | moitiés "
          f"{halves[0]:+.2f} / {halves[1]:+.2f} $ -> {verdict}")
    return s | {"groupe": name, "jours": days, "verdict": verdict}


def analyze():
    obs = read_jsonl("observations.jsonl")
    known = {r["id"]: r["pay"] for r in read_jsonl("resolutions.jsonl")}
    now = time.time()
    wanted = [str(o["id"]) for o in obs if str(o["id"]) not in known and now > o["ref"]
              and any(in_cell(s) for s in o["sides"])]
    if wanted:
        fresh = asyncio.run(resolve(wanted))
        with open(OUT / "resolutions.jsonl", "a", encoding="utf-8") as f:
            for i, pay in fresh.items():
                f.write(json.dumps({"id": i, "pay": pay}) + "\n")
        known.update(fresh)
    groups = {"principal": [], "gros volume": []}
    pending = late = 0
    for o in obs:
        eligible = [(i, s) for i, s in enumerate(o["sides"]) if in_cell(s)]
        if not eligible or o["vol"] < VOL_MAIN:
            continue
        pay = known.get(str(o["id"]))
        if pay is None:
            pending += len(eligible)
            late += len(eligible) if now > o["ref"] + 7 * 86400 else 0
            continue
        for i, s in eligible:
            net = pay[i] - s["ask"] - fee(s["ask"], o["rate"], o["exp"])
            bet = {"cat": o["cat"], "ev": o["ev"], "t": o["t"], "q": s["ask"], "pay": pay[i],
                   "pnl": [net, net, net], "cost": pay[i] - net, "days": (o["ref"] - o["t"]) / 86400}
            groups["principal"].append(bet)
            if o["vol"] >= VOL_HIGH:
                groups["gros volume"].append(bet)
    print(f"observés : {len(obs)} marchés | paris en attente de résolution : {pending} (dont {late} en retard de "
          f"plus de 7 j) | erreurs : {dict(cm.ERRORS) or 'aucune'}")
    rows = []
    for gname, bets in groups.items():
        print(f"\n{gname} (volume au moment du pari "
              f"{'>= 1 000 $, sert à la décision' if gname == 'principal' else '>= 10 000 $, descriptif seulement'})")
        for name in THRESHOLDS:
            r = report(name, [b for b in bets if name == "toutes" or b["cat"] == name], gname == "principal")
            if r:
                rows.append(r | {"volume": gname})
    if rows:
        Path("results").mkdir(exist_ok=True)
        path = Path("results") / f"calibration_temps_reel_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
        with open(path, "x", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\nDétail : {path}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("record", "analyze"))
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    if args.step == "analyze":
        analyze()
    else:
        try:
            asyncio.run(record(args.once))
        except KeyboardInterrupt:
            print("arrêt demandé")
