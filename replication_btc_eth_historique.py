#!/usr/bin/env python3
"""
replication_btc_eth_historique.py - Règle figée : regle_btc_eth_historique_2026-12-16.md. Lecture seule, aucun ordre.
Rejoue sur BTC et ETH (01/10 au 06/12/2026) le favori taker, le maker au bid et l'arbitrage 5m/15m déjà testés sur SOL.

Usage :  python replication_btc_eth_historique.py download   (reprenable après une coupure ; ~1 h)
         python replication_btc_eth_historique.py analyze    (écrit results/btc_eth_historique_<horodatage>.csv)
Sorties : data_btc_hist/ et data_eth_hist/ (slots15.jsonl, slots5.jsonl, strikes.jsonl).
"""
import asyncio
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

import calibration_marches as cm
import favori_historique as fh
import historique_maker_arbitrage as h
import meteo_temps_reel as mt

ASSETS = {"btc": "BTCUSDT", "eth": "ETHUSDT"}
SLOTS = list(range(fh.T0, fh.TEST_END, fh.SLOT))
MONTHS = (("octobre", "2026-10-01", "2026-11-01"), ("novembre", "2026-11-01", "2026-12-01"), ("1-6 décembre", "2026-12-01", "2026-12-07"))
PACE = 0.15          # un seul rythme partagé par tous les téléchargements Polymarket


def out_dir(asset):
    return Path(f"data_{asset}_hist")


async def download():
    shared = cm.Pacer(PACE)
    mt.keep_awake(True)
    try:
        async with aiohttp.ClientSession(headers={"User-Agent": "audit_sol/1.0"}) as session:
            tasks = []
            for a, symbol in ASSETS.items():
                d = out_dir(a)
                d.mkdir(exist_ok=True)
                tasks += [h.download_markets(session, shared, f"{a}-updown-15m", SLOTS, 0, fh.KEEP, d / "slots15.jsonl", f"{a} 15m"),
                          h.download_markets(session, shared, f"{a}-updown-5m", SLOTS, 600, (590, 900), d / "slots5.jsonl", f"{a} 5m"),
                          h.download_strikes(session, SLOTS, symbol, d / "strikes.jsonl")]
            await asyncio.gather(*tasks)
    finally:
        mt.keep_awake(False)
    h.log(f"terminé | erreurs {dict(cm.ERRORS) or 'aucune'}")


# --------------------------------------------------------------------------- analyse
def fee_of(rec):
    """(taux, exposant) du feeSchedule du marché, ou None s'il manque."""
    f = rec.get("fee") or [None, None]
    return (float(f[0]), float(f[1] or 1)) if f[0] is not None else None


def fee(p, rate_exp):
    return rate_exp[0] * (p * (1 - p)) ** rate_exp[1]


def day_of(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d")


def fav_bets(slots, spread, st):
    bets = []
    for s in slots:
        p = fh.p_up(s)
        if p is None or not 0 < p < 1:
            continue
        q = max(p, 1 - p)
        if not fh.BAND[0] <= q <= fh.BAND[1]:
            continue
        fe = fee_of(s)
        if fe is None:
            st["frais absents"] += 1
            continue
        win = float(s["winner"] == (0 if p >= 0.5 else 1))
        bets.append({"ev": s["ts"], "date": day_of(s["ts"]), "t": s["ts"], "ask": q + spread, "pay": win,
                     "pnl": win - q - fee(q, fe) - spread})
    return bets


def maker_orders(slots, st, shift=0.0, stress=False):
    orders = []
    for s in slots:
        ts = s["ts"]
        book, why = h.book_at(s["trades"], ts)
        if book is None:
            st[f"écarté : {why}"] += 1
            continue
        bid, ask = book
        mid = (bid + ask) / 2
        fav, mid_f, b = (0, mid, bid) if mid >= 0.5 else (1, 1 - mid, round(1 - ask, 6))
        if not h.BAND[0] <= mid_f <= h.BAND[1]:
            st["hors bande"] += 1
            continue
        fe = fee_of(s)
        if fe is None:
            st["frais absents"] += 1
            continue
        b = round(b - shift, 6)
        st["retenus"] += 1
        filled = any(ts + 840 < t <= ts + 870 and ((oi == fav and p < b - h.EPS) or (oi != fav and p > 1 - b + h.EPS))
                     for t, oi, _, p, _ in s["trades"])
        win = float(s["winner"] == fav)
        cost = 0.07 * b * (1 - b) if stress else fee(b, fe)
        orders.append({"ev": ts, "date": day_of(ts), "t": ts, "ask": b, "pay": win, "pnl": win - b - cost, "filled": filled})
    return orders


def arb_pairs(s15, s5, strikes, st):
    pairs, mins = [], []
    for ts in sorted(s15):
        a, b, k = s15[ts], s5.get(ts), strikes.get(ts)
        if b is None or k is None or k["k15"] is None or k["k5"] is None:
            st["données manquantes (5m, strike)"] += 1
            continue
        fa, fb = fee_of(a), fee_of(b)
        if fa is None or fb is None:
            st["frais absents"] += 1
            continue
        st["observés"] += 1
        if abs(k["k5"] - k["k15"]) / k["k15"] * 1e4 < h.MARGIN_BP:
            st["exclus : départs trop proches"] += 1
            continue
        low15 = k["k15"] < k["k5"]
        up_m, up_f = (a, fa) if low15 else (b, fb)           # jambe « Haut » : marché au strike le plus bas
        dn_m, dn_f = (b, fb) if low15 else (a, fa)           # jambe « Bas » : l'autre marché
        la, lb = h.leg_costs(up_m["trades"], ts, 0), h.leg_costs(dn_m["trades"], ts, 1)
        if not la or not lb:
            st["sans preuve de prix sur une jambe"] += 1
            continue
        cand = [(max(ta, tb), ca + cb + fee(ca, up_f) + fee(cb, dn_f), min(za, zb))
                for ta, ca, za in la for tb, cb, zb in lb if abs(ta - tb) <= 1]
        if not cand:
            st["sans paire d'échanges à 1 s près"] += 1
            continue
        st["retenus"] += 1
        mins.append(min(c[1] for c in cand))
        good = sorted(c for c in cand if c[1] < 1)
        if not good:
            continue
        st["avec occasion"] += 1
        _, cost, size = good[0]
        w15, w5 = a["winner"], b["winner"]
        pay = (w15 == 0) + (w5 == 1) if low15 else (w5 == 0) + (w15 == 1)
        pairs.append({"ev": ts, "date": day_of(ts), "t": ts, "ask": cost, "pay": float(pay), "pnl": pay - cost, "size": size})
    return pairs, mins


def v_fav(s):
    if s["n"] < fh.MIN_TRADES:
        return f"insuffisant (moins de {fh.MIN_TRADES} trades)"
    return "CANDIDATE PROVISOIRE" if s["low"] > 0 and min(s["half1"], s["half2"]) > 0 else "non confirmé : abandon"


def v_maker(s):
    if s["n"] < h.MIN_FILLS:
        return f"insuffisant (moins de {h.MIN_FILLS} exécutions)"
    return "CANDIDATE PROVISOIRE" if s["low"] > 0 else "non confirmé : abandon"


def v_arb(s):
    if s["n"] < h.MIN_PAIRS:
        return f"moins de {h.MIN_PAIRS} occasions : abandon"
    return "CANDIDATE PROVISOIRE" if s["low"] > 0 else "non confirmé : abandon"


def analyze():
    rows = []

    def add(name, bets, decides=None):
        r = h.show(name, bets, decides)
        if r:
            rows.append(r)

    for a in ASSETS:
        d = out_dir(a)
        raw15 = fh.read_jsonl(d / "slots15.jsonl")
        s15 = {r["ts"]: r for r in raw15 if "skip" not in r}
        s5 = {r["ts"]: r for r in fh.read_jsonl(d / "slots5.jsonl") if "skip" not in r}
        strikes = {r["ts"]: r for r in fh.read_jsonl(d / "strikes.jsonl")}
        skips = Counter(r["skip"] for r in raw15 if "skip" in r)
        slots = [s15[t] for t in sorted(s15)]
        fees = Counter(tuple(s.get("fee") or ()) for s in slots)
        priced = sum(fh.p_up(s) is not None for s in slots)
        print(f"\n================ {a.upper()} ================")
        print(f"créneaux 15m : {len(slots)} valides sur {len(SLOTS)} (écartés au listing : {dict(skips) or 'aucun'}) | marchés 5m : {len(s5)} | "
              f"avec un échange dans les 90 s avant 14 min : {priced} ({priced / max(1, len(slots)):.0%}) | erreurs : {dict(cm.ERRORS) or 'aucune'}")
        print(f"frais (taux, exposant) des marchés 15m : {dict(fees)}")

        print("\nFAVORI TAKER (bande 0,65-0,92, hors échantillon pour cet actif)")
        for sp in fh.SPREADS:
            st = Counter()
            add(f"{a} favori, spread {sp:.2f}" + (" (DÉCISIF)" if sp == fh.SPREADS[0] else ""), fav_bets(slots, sp, st), v_fav if sp == fh.SPREADS[0] else None)
        print("  par mois (spread 0,02) :")
        for label, lo, hi in MONTHS:
            add(f"{a} favori {label}", [b for b in fav_bets(slots, 0.02, Counter()) if lo <= b["date"] < hi])

        print("\nMAKER AU BID (carnet reconstruit)")
        st = Counter()
        orders = maker_orders(slots, st)
        filled = [o for o in orders if o["filled"]]
        print(f"  compteurs : {dict(st)} | {len(orders)} ordres, {len(filled)} exécutés ({len(filled) / max(1, len(orders)):.0%})")
        add(f"{a} maker exécutés (DÉCISIF)", filled, v_maker)
        add(f"{a} maker NON exécutés", [o for o in orders if not o["filled"]])
        add(f"{a} maker exécutés, frais 0,07", [o for o in maker_orders(slots, Counter(), stress=True) if o["filled"]])
        add(f"{a} maker exécutés, bid - 1 c", [o for o in maker_orders(slots, Counter(), shift=0.01) if o["filled"]])
        for label, lo, hi in MONTHS:
            add(f"{a} maker {label}", [o for o in filled if lo <= o["date"] < hi])

        print("\nARBITRAGE 5m/15m")
        st = Counter()
        pairs, mins = arb_pairs(s15, s5, strikes, st)
        print(f"  compteurs : {dict(st)}")
        if mins:
            print("  coût minimal d'une paire par créneau (frais compris) : p1 %.3f | p10 %.3f | médiane %.3f" % tuple(np.percentile(mins, [1, 10, 50])))
        if pairs:
            pays = Counter(int(p["pay"]) for p in pairs)
            print(f"  paires : {len(pairs)} | paiements 0/1/2 : {pays[0]}/{pays[1]}/{pays[2]} | gain total {sum(p['pnl'] for p in pairs):+.2f} $ "
                  f"(1 share par paire) ; avec la taille des échanges {sum(p['pnl'] * p['size'] for p in pairs):+.2f} $ "
                  f"soit {sum(p['pnl'] * p['size'] for p in pairs) / ((fh.TEST_END - fh.T0) / 86400):+.2f} $/jour")
        add(f"{a} arbitrage paires (DÉCISIF)", pairs, v_arb)
        for label, lo, hi in MONTHS:
            add(f"{a} arbitrage {label}", [p for p in pairs if lo <= p["date"] < hi])
    h.write_results("btc_eth_historique", rows)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2 or sys.argv[1] not in ("download", "analyze"):
        sys.exit(__doc__)
    asyncio.run(download()) if sys.argv[1] == "download" else analyze()
