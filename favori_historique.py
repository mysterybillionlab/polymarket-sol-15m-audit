#!/usr/bin/env python3
"""
favori_historique.py - Règle figée : regle_favori_historique_2026-12-15.md. Lecture seule, aucun ordre.

Usage :  python favori_historique.py download   (reprenable après une coupure)
         python favori_historique.py analyze    (écrit results/favori_historique_<horodatage>.csv)

Sorties dans data_favori_hist/slots.jsonl : un créneau par ligne, avec les échanges des 6 dernières minutes.
"""
import asyncio
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

import calibration_marches as cm
import meteo_temps_reel as mt

OUT = Path("data_favori_hist")
GAMMA_MARKETS = "https://gamma-api.polymarket.com/markets"
TRADES = "https://data-api.polymarket.com/v2/trades"
SLOT = 900
T0 = int(datetime(2026, 10, 1, tzinfo=timezone.utc).timestamp())
TEST_END = int(datetime(2026, 12, 7, tzinfo=timezone.utc).timestamp())          # exclu
T1 = int(datetime(2026, 12, 14, tzinfo=timezone.utc).timestamp())               # exclu (semaine de validation comprise)
BAND, FEE, MIN_TRADES = (0.65, 0.92), 0.01, 450
SPREADS = (0.02, 0.0, 0.01, 0.03, 0.04)
KEEP = (540, 900)          # secondes après le début du créneau conservées dans le fichier


def log(msg):
    print(f"{datetime.now(timezone.utc):%H:%M:%S} {msg}", flush=True)


def read_jsonl(path):
    rows = []
    if path.exists():
        for text in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(text))
            except ValueError:
                continue
    return rows


# --------------------------------------------------------------------------- téléchargement
async def fetch_trades(session, pacer, cond):
    rows, params = [], {"condition": cond, "limit": 1000, "taker_only": "true"}
    for _ in range(6):
        r = await cm.get_json(session, pacer, TRADES, params)
        if r is None:
            return None
        rows += r.get("data") or []
        page = r.get("pagination") or {}
        if not page.get("has_more"):
            return rows
        params = {**params, "cursor": page["next_cursor"]}
    return rows


async def download():
    OUT.mkdir(exist_ok=True)
    path = OUT / "slots.jsonl"
    done = {r["ts"] for r in read_jsonl(path)}
    todo = [ts for ts in range(T0, T1, SLOT) if ts not in done]
    log(f"créneaux à télécharger : {len(todo)} (déjà faits : {len(done)})")
    batches = [todo[i:i + 40] for i in range(0, len(todo), 40)]
    lock, stats = asyncio.Lock(), Counter()
    pacer = cm.Pacer(cm.PACE_S)
    mt.keep_awake(True)
    try:
        async with aiohttp.ClientSession(headers={"User-Agent": "audit_sol/1.0"}) as session:
            with open(path, "a", encoding="utf-8") as f:
                async def one(ts, m):
                    try:
                        outs = [str(o).lower() for o in json.loads(m["outcomes"])]
                        prices = [float(p) for p in json.loads(m["outcomePrices"])]
                    except (KeyError, TypeError, ValueError):
                        rec = {"ts": ts, "skip": "marché illisible"}
                    else:
                        if outs != ["up", "down"] or max(prices) < 0.99:
                            rec = {"ts": ts, "skip": "issue ambiguë"}
                        else:
                            rows = await fetch_trades(session, pacer, m["conditionId"])
                            if rows is None:
                                stats["échecs (repris au prochain lancement)"] += 1
                                return
                            keep = [[int(x["timestamp"]), int(x["outcome_index"]), x["side"], float(x["price"]), float(x["size"])]
                                    for x in rows if ts + KEEP[0] <= int(x["timestamp"]) <= ts + KEEP[1]]
                            rec = {"ts": ts, "winner": int(np.argmax(prices)), "n_all": len(rows), "trades": keep}
                    async with lock:
                        f.write(json.dumps(rec) + "\n")
                        f.flush()
                        stats["écrits"] += 1
                        if "skip" in rec:
                            stats[rec["skip"]] += 1
                        if stats["écrits"] % 500 == 0:
                            log(f"  {stats['écrits']} créneaux écrits | {dict(stats)} | erreurs {dict(cm.ERRORS) or 'aucune'}")

                for batch in batches:
                    params = [("slug", f"sol-updown-15m-{ts}") for ts in batch] + [("closed", "true"), ("limit", "100")]
                    ms = await cm.get_json(session, pacer, GAMMA_MARKETS, params)
                    if ms is None:
                        stats["lots Gamma en échec"] += 1
                        continue
                    by_ts = {}
                    for m in ms:
                        try:
                            by_ts[int(m["slug"].rsplit("-", 1)[1])] = m
                        except (KeyError, ValueError, IndexError):
                            continue
                    missing = [ts for ts in batch if ts not in by_ts]
                    stats["marché absent de Gamma"] += len(missing)
                    async with lock:
                        for ts in missing:
                            f.write(json.dumps({"ts": ts, "skip": "marché absent"}) + "\n")
                    await asyncio.gather(*(one(ts, m) for ts, m in by_ts.items()))
    finally:
        mt.keep_awake(False)
    log(f"terminé | {dict(stats)} | erreurs {dict(cm.ERRORS) or 'aucune'}")


# --------------------------------------------------------------------------- analyse
def p_up(slot, mode="last"):
    ts = slot["ts"]
    lo = ts + (780 if mode == "vwap60" else 750)
    tr = [t for t in slot["trades"] if lo < t[0] <= ts + 840]
    if not tr:
        return None
    if mode == "last":
        tmax = max(t[0] for t in tr)
        tr = [t for t in tr if t[0] == tmax]
    num = sum((t[3] if t[1] == 0 else 1 - t[3]) * t[4] for t in tr)
    den = sum(t[4] for t in tr)
    return num / den if den > 0 else None


def make_bets(slots, spread, mode="last"):
    bets = []
    for s in slots:
        p = p_up(s, mode)
        if p is None or not 0 < p < 1:
            continue
        q = max(p, 1 - p)
        if not BAND[0] <= q <= BAND[1]:
            continue
        fav = 0 if p >= 0.5 else 1
        win = float(s["winner"] == fav)
        day = datetime.fromtimestamp(s["ts"], timezone.utc).strftime("%Y-%m-%d")
        bets.append({"ev": s["ts"], "date": day, "t": s["ts"], "ask": q + spread, "pay": win,
                     "pnl": win - q - FEE * q * (1 - q) - spread})
    return bets


def show(name, bets, decides=False):
    if len(bets) < 5:
        print(f"  {name:<40} {len(bets)} trades : trop peu")
        return None
    s = mt.stats(bets)
    verdict = "descriptif"
    if decides:
        if s["n"] < MIN_TRADES:
            verdict = f"insuffisant (moins de {MIN_TRADES} trades)"
        else:
            verdict = "PISTE CANDIDATE" if s["low"] > 0 and min(s["half1"], s["half2"]) > 0 else "non confirmé hors échantillon : abandon"
    print(f"  {name:<40} n={s['n']:>4} jours={s['dates']:>2} | prix {s['price']:.3f} gagne {s['win']:.3f} | gain/share "
          f"{s['pnl']:+.4f} (±{s['se']:.4f}) | borne basse {s['low']:+.4f} (créneaux {s['low_ev']:+.4f}, jours {s['low_day']:+.4f}) "
          f"| moitiés {s['half1']:+.1f} / {s['half2']:+.1f} $ -> {verdict}")
    return {"groupe": name, **s, "verdict": verdict}


def analyze():
    slots = [r for r in read_jsonl(OUT / "slots.jsonl") if "skip" not in r]
    skips = Counter(r["skip"] for r in read_jsonl(OUT / "slots.jsonl") if "skip" in r)
    test = [s for s in slots if s["ts"] < TEST_END]
    valid = [s for s in slots if s["ts"] >= TEST_END]
    with_price = [s for s in test if p_up(s) is not None]
    print(f"créneaux : test {len(test)} valides sur {(TEST_END - T0) // SLOT} possibles (écartés au listing : {dict(skips) or 'aucun'}) | "
          f"avec un échange dans les 90 s avant 14 min : {len(with_price)} ({len(with_price) / max(1, len(test)):.0%}) | "
          f"erreurs : {dict(cm.ERRORS) or 'aucune'}")
    rows = []
    print("\nRÉSULTATS HORS ÉCHANTILLON (créneaux du 01/10 au 06/12, bande 0,65-0,92)")
    for sp in SPREADS:
        r = show(f"dernier échange, spread {sp:.2f}" + (" (DÉCISIF)" if sp == SPREADS[0] else ""), make_bets(test, sp), sp == SPREADS[0])
        if r:
            rows.append(r)
    r = show("moyenne pondérée 60 s, spread 0,02", make_bets(test, 0.02, "vwap60"))
    if r:
        rows.append(r)
    print("\nPar période (dernier échange, spread 0,02)")
    for label, lo, hi in (("octobre", T0, int(datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp())),
                          ("novembre", int(datetime(2026, 11, 1, tzinfo=timezone.utc).timestamp()),
                           int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp())),
                          ("1-6 décembre", int(datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()), TEST_END)):
        r = show(label, make_bets([s for s in test if lo <= s["ts"] < hi], 0.02))
        if r:
            rows.append(r)
    hist = Path("audit_sol_history.csv")
    if hist.exists():
        with open(hist, newline="", encoding="utf-8") as f:
            ref = {int(float(x["ts"])): x for x in csv.DictReader(f)}
        pairs = []
        for s in valid:
            x = ref.get(s["ts"])
            p = p_up(s)
            try:
                pm = float(x["p_mkt"]) if x and x.get("p_mkt") not in (None, "", "nan") else None
            except ValueError:
                pm = None
            if p is not None and pm is not None:
                pairs.append((p, pm))
        if len(pairs) > 5:
            a = np.array(pairs)
            same_side = np.mean((a[:, 0] >= 0.5) == (a[:, 1] >= 0.5))
            print(f"\nValidation sur la semaine du 07 au 13/12 ({len(a)} créneaux communs) : corrélation prix échanges / prix à la "
                  f"minute {np.corrcoef(a[:, 0], a[:, 1])[0, 1]:.3f}, écart absolu moyen {np.mean(np.abs(a[:, 0] - a[:, 1])):.3f}, "
                  f"même côté favori {same_side:.1%}")
            print("  même règle sur cette semaine (en échantillon, pour comparer seulement) :")
            r = show("  dernier échange, spread 0,02", make_bets(valid, 0.02))
    if rows:
        Path("results").mkdir(exist_ok=True)
        path = Path("results") / f"favori_historique_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
        with open(path, "x", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\nDétail : {path}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2 or sys.argv[1] not in ("download", "analyze"):
        sys.exit(__doc__)
    if sys.argv[1] == "download":
        asyncio.run(download())
    else:
        analyze()
