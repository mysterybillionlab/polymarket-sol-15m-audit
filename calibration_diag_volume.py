"""Diagnostic APRÈS coup (hors règle figée) : dans les mêmes événements, les marchés < 10 000 $, exclus de l'étude,
gagnent-ils autant que les autres ? À lancer après calibration_marches.py. Lecture seule, reprise possible
(cache data_calib/intra_cache.jsonl)."""
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

import aiohttp

import calibration_marches as cm

CACHE = cm.OUT / "intra_cache.jsonl"
N_METEO, N_AUTRES, CAP = 150, 200, 30


def cell_events():
    prices = cm.load_prices()
    events = {}
    for period in cm.PERIODS:
        rows, _, _ = cm.load_listing(period)
        for m in cm.sample(rows):
            bets, _ = cm.bets_of([m], prices)
            if any(b["hz"] == "1j" and b["k"] == 1 for b in bets) and not m["ev"].startswith("m"):
                events[m["ev"]] = m["cat"]
    meteo = sorted((e for e, c in events.items() if c == "Meteo"), key=cm.h)[:N_METEO]
    autres = sorted((e for e, c in events.items() if c != "Meteo"), key=cm.h)[:N_AUTRES]
    return {e: events[e] for e in meteo + autres}


async def main():
    todo = cell_events()
    done = {}
    if CACHE.exists():
        for line in CACHE.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[r["ev"]] = r
    pacer = cm.Pacer(cm.PACE_S)
    async with aiohttp.ClientSession(headers={"Accept": "application/json"}) as session:
        sem = asyncio.Semaphore(4)

        async def one(ev, cat, sink):
            async with sem:
                d = await cm.get_json(session, pacer, f"https://gamma-api.polymarket.com/events/{ev}", {})
                if d is None:
                    return
                markets = []
                for raw in d.get("markets", []):
                    if not raw.get("closed"):
                        continue
                    m, _ = cm.compact(raw)
                    if m and "1j" in cm.horizons_of(m):
                        m["ev"], m["cat"] = ev, cat
                        markets.append(m)
                markets = sorted(markets, key=lambda m: cm.h(m["id"]))[:CAP]
                recs = []
                for m in markets:
                    rec = await cm.fetch_price(session, pacer, m, "1j")
                    if rec:
                        recs.append(rec)
                row = {"ev": ev, "cat": cat, "markets": markets, "prices": recs}
                sink.write(json.dumps(row) + "\n")
                sink.flush()
                done[ev] = row
                if len(done) % 50 == 0:
                    print(f"événements : {len(done)}/{len(todo)} | erreurs {dict(cm.ERRORS)}", flush=True)

        with open(CACHE, "a", encoding="utf-8") as sink:
            await asyncio.gather(*(one(e, c, sink) for e, c in todo.items() if e not in done))

    print(f"\névénements voulus {len(todo)}, obtenus {sum(e in done for e in todo)} | erreurs : {dict(cm.ERRORS)}")
    markets, prices = [], {}
    for e in todo:
        if e in done:
            markets += done[e]["markets"]
            prices.update({(r["id"], r["hz"]): r for r in done[e]["prices"]})
    bets = []
    for m in markets:
        bs, _ = cm.bets_of([m], prices)
        for b in bs:
            if b["hz"] == "1j" and b["k"] == 1:
                b["vol"] = m["vol"]
                bets.append(b)
    print("marchés récupérés :", len(markets), "| dont >= 10 000 $ :", sum(m["vol"] >= 10000 for m in markets))
    for name, keep in (("toutes", lambda c: True), ("Meteo", lambda c: c == "Meteo"), ("hors Meteo", lambda c: c != "Meteo")):
        print(f"\n=== {name} : T-1j, prix 0.10-0.30, 2 côtés ===")
        for label, cond in (("tous les marchés", lambda v: True), ("volume >= 10 000 $ (comme l'étude)", lambda v: v >= 10000),
                            ("volume < 10 000 $ (exclus)", lambda v: v < 10000),
                            ("volume < 1 000 $", lambda v: v < 1000)):
            sel = [b for b in bets if keep(b["cat"]) and cond(b["vol"])]
            if len(sel) < 20:
                print(f"  {label:<36} n={len(sel)} (trop peu)")
                continue
            s = cm.cell_stats(sel)
            print(f"  {label:<36} n={s['n']:5d} ev={s['events']:4d} | prix {s['q']:.3f} gagne {s['win']:.3f} | "
                  f"gain 2c {s['pnl2']:+.4f} | borne basse {s['low']:+.4f}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    asyncio.run(main())
