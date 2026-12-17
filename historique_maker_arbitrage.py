#!/usr/bin/env python3
"""
historique_maker_arbitrage.py - Règles figées : regle_maker_historique_2026-12-15.md et regle_arbitrage_historique_2026-12-15.md.
Lecture seule, aucun ordre. Réutilise data_favori_hist/slots.jsonl (créneaux 15m SOL et leurs échanges).

Usage :  python historique_maker_arbitrage.py download   (marchés 5m, strikes Binance, créneaux du carnet réel ; reprenable)
         python historique_maker_arbitrage.py maker      (écrit results/maker_historique_<horodatage>.csv)
         python historique_maker_arbitrage.py arbitrage (écrit results/arbitrage_historique_<horodatage>.csv)
"""
import asyncio
import bisect
import csv
import glob
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

import calibration_marches as cm
import favori_historique as fh
import meteo_temps_reel as mt

OUT = Path("data_arb_hist")
BINANCE = "https://api.binance.com/api/v3/klines"
BAND, FEE, BID_SPREAD_MAX, EPS = (0.65, 0.92), 0.01, 0.05, 1e-6
MIN_FILLS, MIN_PAIRS, MARGIN_BP, MIN_SIZE = 150, 30, 5.0, 5.0
RECORDER_FROM = 1797250500        # 14/12/2026 12:15 UTC : début du carnet réel exploitable


def log(msg):
    print(f"{datetime.now(timezone.utc):%H:%M:%S} {msg}", flush=True)


def load_slots(path=None):
    rows = fh.read_jsonl(path or fh.OUT / "slots.jsonl")
    return {r["ts"]: r for r in rows if "skip" not in r}


# --------------------------------------------------------------------------- téléchargement
async def download_markets(session, pacer, slug_prefix, ts_list, offset, keep, path, tag):
    """Un enregistrement par marché : {ts (créneau 15m parent), winner, n_all, trades dans [ts+keep[0], ts+keep[1]]}."""
    done = {r["ts"] for r in fh.read_jsonl(path)}
    todo = [ts for ts in ts_list if ts not in done]
    log(f"[{tag}] à télécharger : {len(todo)} (déjà faits : {len(done)})")
    stats, lock = Counter(), asyncio.Lock()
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
                    rows = await fh.fetch_trades(session, pacer, m["conditionId"])
                    if rows is None:
                        stats["échecs (repris au prochain lancement)"] += 1
                        return
                    trades = [[int(x["timestamp"]), int(x["outcome_index"]), x["side"], float(x["price"]), float(x["size"])]
                              for x in rows if ts + keep[0] <= int(x["timestamp"]) <= ts + keep[1]]
                    fs = m.get("feeSchedule") or {}
                    rec = {"ts": ts, "winner": int(np.argmax(prices)), "n_all": len(rows), "trades": trades,
                           "fee": [fs.get("rate"), fs.get("exponent")]}
            async with lock:
                f.write(json.dumps(rec) + "\n")
                f.flush()
                stats["écrits"] += 1
                if "skip" in rec:
                    stats[rec["skip"]] += 1
                if stats["écrits"] % 500 == 0:
                    log(f"  [{tag}] {stats['écrits']} écrits | {dict(stats)} | erreurs {dict(cm.ERRORS) or 'aucune'}")

        for i in range(0, len(todo), 40):
            batch = todo[i:i + 40]
            params = [("slug", f"{slug_prefix}-{ts + offset}") for ts in batch] + [("closed", "true"), ("limit", "100")]
            ms = await cm.get_json(session, pacer, fh.GAMMA_MARKETS, params)
            if ms is None:
                stats["lots Gamma en échec"] += 1
                continue
            by_ts = {}
            for m in ms:
                try:
                    by_ts[int(m["slug"].rsplit("-", 1)[1]) - offset] = m
                except (KeyError, ValueError, IndexError):
                    continue
            missing = [ts for ts in batch if ts not in by_ts]
            stats["marché absent de Gamma"] += len(missing)
            async with lock:
                for ts in missing:
                    f.write(json.dumps({"ts": ts, "skip": "marché absent"}) + "\n")
            await asyncio.gather(*(one(ts, m) for ts, m in by_ts.items()))
    log(f"[{tag}] terminé | {dict(stats)}")


async def download_strikes(session, ts_list, symbol="SOLUSDT", path=None):
    """K15 = moyenne des 60 clôtures 1 s avant ts ; K5 = idem avant ts+600 (même calcul que arb_5m15m.twap_before)."""
    path = path or OUT / "strikes.jsonl"
    done = {r["ts"] for r in fh.read_jsonl(path)}
    todo = [ts for ts in ts_list if ts not in done]
    log(f"[strikes] à télécharger : {len(todo)} (déjà faits : {len(done)})")
    pacer, stats, lock = cm.Pacer(0.12), Counter(), asyncio.Lock()
    queue = asyncio.Queue()
    for ts in todo:
        queue.put_nowait(ts)
    with open(path, "a", encoding="utf-8") as f:
        async def worker():
            while True:
                try:
                    ts = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                k = await cm.get_json(session, pacer, BINANCE, {"symbol": symbol, "interval": "1s", "limit": 1000,
                                                                "startTime": (ts - 60) * 1000, "endTime": (ts + 600) * 1000 - 1})
                if k is None:
                    stats["échecs (repris au prochain lancement)"] += 1
                    continue
                by_open = {int(x[0]) // 1000: float(x[4]) for x in k}
                w15 = [by_open[t] for t in range(ts - 60, ts) if t in by_open]
                w5 = [by_open[t] for t in range(ts + 540, ts + 600) if t in by_open]
                rec = {"ts": ts, "k15": sum(w15) / len(w15) if len(w15) >= 50 else None,
                       "k5": sum(w5) / len(w5) if len(w5) >= 50 else None}
                async with lock:
                    f.write(json.dumps(rec) + "\n")
                    f.flush()
                    stats["écrits"] += 1
                    stats["strike manquant"] += rec["k15"] is None or rec["k5"] is None
                    if stats["écrits"] % 1000 == 0:
                        log(f"  [strikes] {stats['écrits']} écrits | {dict(stats)} | erreurs {dict(cm.ERRORS) or 'aucune'}")
        await asyncio.gather(*(worker() for _ in range(6)))
    log(f"[strikes] terminé | {dict(stats)}")


async def download():
    OUT.mkdir(exist_ok=True)
    base = sorted(load_slots())
    test = [ts for ts in base if ts < fh.TEST_END]
    now = int(datetime.now(timezone.utc).timestamp())
    recorder = list(range(RECORDER_FROM, (now - 3600) // fh.SLOT * fh.SLOT, fh.SLOT))
    mt.keep_awake(True)
    try:
        async with aiohttp.ClientSession(headers={"User-Agent": "audit_sol/1.0"}) as session:
            await asyncio.gather(
                download_markets(session, cm.Pacer(cm.PACE_S), "sol-updown-5m", test, 600, (590, 900), OUT / "slots5.jsonl", "5m"),
                download_strikes(session, test),
                download_markets(session, cm.Pacer(cm.PACE_S), "sol-updown-15m", recorder, 0, fh.KEEP, OUT / "slots15_recorder.jsonl", "15m recorder"))
    finally:
        mt.keep_awake(False)
    log(f"terminé | erreurs {dict(cm.ERRORS) or 'aucune'}")


# --------------------------------------------------------------------------- maker
def book_at(trades, ts):
    """Meilleur bid / ask du jeton Haut déduits des échanges de ]ts+750 ; ts+840]. Retourne (bid, ask) ou (None, raison)."""
    bids, asks = [], []
    for t, oi, side, price, _ in trades:
        if not ts + 750 < t <= ts + 840:
            continue
        sell = side.upper() == "SELL"
        if oi == 0:
            (bids if sell else asks).append((t, price))
        else:
            (asks if sell else bids).append((t, round(1 - price, 6)))
    if not bids:
        return None, "sans preuve de bid"
    if not asks:
        return None, "sans preuve d'ask"
    tb = max(t for t, _ in bids)
    ta = max(t for t, _ in asks)
    bid = max(p for t, p in bids if t == tb)
    ask = min(p for t, p in asks if t == ta)
    if ask < bid:
        return None, "carnet croisé (ask < bid)"
    if ask - bid > BID_SPREAD_MAX + EPS:
        return None, "spread > 5 c"
    return (bid, ask), None


def maker_orders(slots, shift=0.0, coeff=FEE):
    """Retourne (ordres, compteurs). Un ordre = dict avec 'filled', 'pnl' (gain si exécuté), 'ev', 'date', 't'."""
    orders, stats = [], Counter()
    for s in slots:
        ts = s["ts"]
        book, why = book_at(s["trades"], ts)
        if book is None:
            stats[f"écarté : {why}"] += 1
            continue
        bid, ask = book
        mid = (bid + ask) / 2
        fav, mid_f, b = (0, mid, bid) if mid >= 0.5 else (1, 1 - mid, round(1 - ask, 6))
        if not BAND[0] <= mid_f <= BAND[1]:
            stats["hors bande"] += 1
            continue
        b = round(b - shift, 6)
        stats["retenus"] += 1
        filled = any(ts + 840 < t <= ts + 870 and ((oi == fav and p < b - EPS) or (oi != fav and p > 1 - b + EPS))
                     for t, oi, _, p, _ in s["trades"])
        win = float(s["winner"] == fav)
        orders.append({"ev": ts, "date": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d"), "t": ts, "ask": b,
                       "pay": win, "pnl": win - b - coeff * b * (1 - b), "filled": filled})
    return orders, stats


def show(name, bets, decides=None):
    if len(bets) < 5:
        print(f"  {name:<46} {len(bets)} : trop peu")
        return None
    s = mt.stats(bets)
    verdict = "descriptif" if decides is None else decides(s)
    print(f"  {name:<46} n={s['n']:>4} jours={s['dates']:>2} | prix {s['price']:.3f} paiement {s['win']:.3f} | gain "
          f"{s['pnl']:+.4f} (±{s['se']:.4f}) | borne basse {s['low']:+.4f} (créneaux {s['low_ev']:+.4f}, jours {s['low_day']:+.4f}) "
          f"| moitiés {s['half1']:+.1f} / {s['half2']:+.1f} $ -> {verdict}")
    return {"groupe": name, **s, "verdict": verdict}


def write_results(prefix, rows):
    if not rows:
        return
    Path("results").mkdir(exist_ok=True)
    path = Path("results") / f"{prefix}_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
    with open(path, "x", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"\nDétail : {path}")


def maker():
    slots = [s for s in load_slots().values() if s["ts"] < fh.TEST_END]
    print(f"créneaux 15m du test : {len(slots)} | erreurs : {dict(cm.ERRORS) or 'aucune'}")
    orders, st = maker_orders(slots)
    print("Compteurs :", dict(st))
    filled, unfilled = [o for o in orders if o["filled"]], [o for o in orders if not o["filled"]]
    print(f"Ordres : {len(orders)} retenus, {len(filled)} exécutés ({len(filled) / max(1, len(orders)):.0%})\n")

    def verdict(s):
        if s["n"] < MIN_FILLS:
            return f"insuffisant (moins de {MIN_FILLS} exécutions)"
        return "PISTE CANDIDATE" if s["low"] > 0 else "non confirmé : abandon"

    rows = []
    print("RÉSULTATS (créneaux du 01/10 au 06/12, bande 0,65-0,92, bid reconstruit)")
    for r in (show("exécutés, coefficient 0,01 (DÉCISIF)", filled, verdict),
              show("NON exécutés (sélection adverse), coef. 0,01", unfilled)):
        if r:
            rows.append(r)
    print("\nDescriptif")
    o7, _ = maker_orders(slots, coeff=0.07)
    o1, _ = maker_orders(slots, shift=0.01)
    for name, lst in (("exécutés, coefficient 0,07 (stress)", [o for o in o7 if o["filled"]]),
                      ("exécutés, ordre à bid - 1 c", [o for o in o1 if o["filled"]])):
        r = show(name, lst)
        if r:
            rows.append(r)
    print("Par mois (exécutés, coefficient 0,01)")
    for label, lo, hi in (("octobre", "2026-10-01", "2026-11-01"), ("novembre", "2026-11-01", "2026-12-01"), ("1-6 décembre", "2026-12-01", "2026-12-07")):
        r = show(label, [o for o in filled if lo <= o["date"] < hi])
        if r:
            rows.append(r)
    check_reconstruction()
    write_results("maker_historique", rows)


def snapshot_book(ts):
    path = Path("data_v4") / f"snap_{ts}.csv"
    if not path.exists() or path.stat().st_size == 0:
        return None
    t = (ts + 840) * 1000
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    times = [int(r["t_srv_ms"]) for r in rows]
    i = bisect.bisect_right(times, t) - 1
    if i < 0 or t - times[i] > 1000:
        return None
    r = rows[i]
    if not (r["up_b1"] and r["up_a1"] and r["pm_age_ms"]) or int(r["pm_age_ms"]) > 2000:
        return None
    return float(r["up_b1"]), float(r["up_a1"])


def check_reconstruction():
    path = OUT / "slots15_recorder.jsonl"
    rec = [r for r in fh.read_jsonl(path) if "skip" not in r]
    pairs, stats = [], Counter()
    for s in rec:
        real = snapshot_book(s["ts"])
        if real is None:
            stats["sans carnet enregistré à t"] += 1
            continue
        est, why = book_at(s["trades"], s["ts"])
        if est is None:
            stats[f"non reconstruit : {why}"] += 1
            continue
        pairs.append((*est, *real))
    print(f"\nContrôle de la reconstruction sur le carnet réel enregistré : {len(rec)} créneaux téléchargés, {len(pairs)} comparés | "
          f"{dict(stats) or 'aucun écart de couverture'}")
    if len(pairs) < 10:
        return
    a = np.array(pairs)
    d_bid, d_ask = a[:, 0] - a[:, 2], a[:, 1] - a[:, 3]
    mid_e, mid_r = (a[:, 0] + a[:, 1]) / 2, (a[:, 2] + a[:, 3]) / 2
    print(f"  bid : écart moyen {d_bid.mean():+.4f}, écart absolu moyen {np.abs(d_bid).mean():.4f}, à 1 c près {np.mean(np.abs(d_bid) <= 0.0105):.0%}")
    print(f"  ask : écart moyen {d_ask.mean():+.4f}, écart absolu moyen {np.abs(d_ask).mean():.4f}, à 1 c près {np.mean(np.abs(d_ask) <= 0.0105):.0%}")
    print(f"  mid : corrélation {np.corrcoef(mid_e, mid_r)[0, 1]:.3f}, même côté favori {np.mean((mid_e >= 0.5) == (mid_r >= 0.5)):.1%}")
    print(f"  spread réel moyen {np.mean(a[:, 3] - a[:, 2]):.4f} contre {np.mean(a[:, 1] - a[:, 0]):.4f} reconstruit")


# --------------------------------------------------------------------------- arbitrage
def leg_costs(trades, ts, token):
    """Preuves d'un prix d'achat du jeton `token` (0 = Haut, 1 = Bas) : [(t, coût, taille)], t dans ]ts+602 ; ts+895]."""
    out = []
    for t, oi, side, price, size in trades:
        if not ts + 602 < t <= ts + 895 or size < MIN_SIZE:
            continue
        sell = side.upper() == "SELL"
        if oi == token and not sell:
            out.append((t, price, size))
        elif oi != token and sell:
            out.append((t, round(1 - price, 6), size))
    return out


def fee(c):
    return FEE * c * (1 - c)


def arbitrage():
    s15, s5 = load_slots(), load_slots(OUT / "slots5.jsonl")
    strikes = {r["ts"]: r for r in fh.read_jsonl(OUT / "strikes.jsonl")}
    stats, mins, pairs = Counter(), [], []
    for ts in sorted(s15):
        if ts >= fh.TEST_END:
            continue
        a, b, k = s15[ts], s5.get(ts), strikes.get(ts)
        if b is None or k is None or k["k15"] is None or k["k5"] is None:
            stats["données manquantes (5m, strike)"] += 1
            continue
        stats["observés"] += 1
        if abs(k["k5"] - k["k15"]) / k["k15"] * 1e4 < MARGIN_BP:
            stats["exclus : départs trop proches"] += 1
            continue
        low15 = k["k15"] < k["k5"]
        # jambe A = Haut sur le marché au strike le plus bas ; jambe B = Bas sur l'autre marché
        leg_a = leg_costs(a["trades"] if low15 else b["trades"], ts, 0)
        leg_b = leg_costs(b["trades"] if low15 else a["trades"], ts, 1)
        if not leg_a or not leg_b:
            stats["sans preuve de prix sur une jambe"] += 1
            continue
        cand = [(max(ta, tb), ca + cb + fee(ca) + fee(cb), min(za, zb)) for ta, ca, za in leg_a for tb, cb, zb in leg_b if abs(ta - tb) <= 1]
        if not cand:
            stats["sans paire d'échanges à 1 s près"] += 1
            continue
        stats["retenus"] += 1
        mins.append(min(c[1] for c in cand))
        good = sorted(c for c in cand if c[1] < 1)
        if not good:
            continue
        stats["avec occasion"] += 1
        t, cost, size = good[0]
        win15, win5 = a["winner"], b["winner"]
        pay = (win15 == 0) + (win5 == 1) if low15 else (win5 == 0) + (win15 == 1)
        pairs.append({"ev": ts, "date": datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d"), "t": ts, "ask": cost,
                      "pay": float(pay), "pnl": pay - cost, "size": size})
    print("Créneaux :", dict(stats), "| erreurs :", dict(cm.ERRORS) or "aucune")
    if mins:
        print("Coût minimal d'une paire par créneau (frais compris) : p1 %.3f | p10 %.3f | médiane %.3f" % tuple(np.percentile(mins, [1, 10, 50])))
    if not pairs:
        print("Aucune occasion : abandon.")
        return
    pays = Counter(int(p["pay"]) for p in pairs)
    print(f"Paires achetées : {len(pairs)} | paiements 0/1/2 : {pays[0]}/{pays[1]}/{pays[2]}")
    print(f"Gain total : {sum(p['pnl'] for p in pairs):+.2f} $ pour 1 share par paire ; avec la taille des échanges : "
          f"{sum(p['pnl'] * p['size'] for p in pairs):+.2f} $")

    def verdict(s):
        if s["n"] < MIN_PAIRS:
            return f"moins de {MIN_PAIRS} occasions : abandon"
        return "PISTE CANDIDATE" if s["low"] > 0 else "non confirmé : abandon"

    rows = [r for r in (show("paires (DÉCISIF)", pairs, verdict),) if r]
    for label, lo, hi in (("octobre", "2026-10-01", "2026-11-01"), ("novembre", "2026-11-01", "2026-12-01"), ("1-6 décembre", "2026-12-01", "2026-12-07")):
        r = show(label, [p for p in pairs if lo <= p["date"] < hi])
        if r:
            rows.append(r)
    write_results("arbitrage_historique", rows)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2 or sys.argv[1] not in ("download", "maker", "arbitrage"):
        sys.exit(__doc__)
    {"download": lambda: asyncio.run(download()), "maker": maker, "arbitrage": arbitrage}[sys.argv[1]]()
