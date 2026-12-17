#!/usr/bin/env python3
"""
extra_arbitrage_delai_2026-12-17.py - ANALYSE EXPLORATOIRE, hors règle figée, ne décide rien.
Question : l'arbitrage 5m/15m reconstruit (SOL, BTC, ETH, 01/10-06/12) survit-il si la 2e jambe n'est exécutée que d secondes
après la 1re ? Même détection que replication_btc_eth_historique.arb_pairs, mais l'écart entre les deux preuves de prix
doit être compris entre d et d+1 s (d = 0 : identique au test principal).
Lecture seule. Usage : python extra_arbitrage_delai_2026-12-17.py
"""
import sys
from collections import Counter
from pathlib import Path

import favori_historique as fh
import historique_maker_arbitrage as h
import replication_btc_eth_historique as r
import meteo_temps_reel as mt

DELAYS = (0, 1, 2, 3, 5)


def load(asset):
    if asset == "sol":
        s15, s5 = h.load_slots(), h.load_slots(h.OUT / "slots5.jsonl")
        strikes = {x["ts"]: x for x in fh.read_jsonl(h.OUT / "strikes.jsonl")}
        for s in list(s15.values()) + list(s5.values()):
            s.setdefault("fee", [0.01, 1])
        s15 = {t: s for t, s in s15.items() if t < fh.TEST_END}
    else:
        d = r.out_dir(asset)
        s15 = {x["ts"]: x for x in fh.read_jsonl(d / "slots15.jsonl") if "skip" not in x}
        s5 = {x["ts"]: x for x in fh.read_jsonl(d / "slots5.jsonl") if "skip" not in x}
        strikes = {x["ts"]: x for x in fh.read_jsonl(d / "strikes.jsonl")}
    return s15, s5, strikes


def pairs_with_delay(s15, s5, strikes, d):
    out = []
    for ts in sorted(s15):
        a, b, k = s15[ts], s5.get(ts), strikes.get(ts)
        if b is None or k is None or k["k15"] is None or k["k5"] is None:
            continue
        fa, fb = r.fee_of(a), r.fee_of(b)
        if fa is None or fb is None or abs(k["k5"] - k["k15"]) / k["k15"] * 1e4 < h.MARGIN_BP:
            continue
        low15 = k["k15"] < k["k5"]
        up_m, up_f = (a, fa) if low15 else (b, fb)
        dn_m, dn_f = (b, fb) if low15 else (a, fa)
        la, lb = h.leg_costs(up_m["trades"], ts, 0), h.leg_costs(dn_m["trades"], ts, 1)
        cand = [(max(ta, tb), ca + cb + r.fee(ca, up_f) + r.fee(cb, dn_f), min(za, zb))
                for ta, ca, za in la for tb, cb, zb in lb if d <= abs(ta - tb) <= d + 1]
        good = sorted(c for c in cand if c[1] < 1)      # comme le test principal : la PREMIÈRE occasion du créneau, pas la moins chère
        if good:
            _, cost, size = good[0]
            w15, w5 = a["winner"], b["winner"]
            pay = (w15 == 0) + (w5 == 1) if low15 else (w5 == 0) + (w15 == 1)
            out.append({"ev": ts, "date": r.day_of(ts), "t": ts, "ask": cost, "pay": float(pay), "pnl": pay - cost, "size": size})
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(__doc__)
    rows = []
    for asset in ("sol", "btc", "eth"):
        s15, s5, strikes = load(asset)
        print(f"\n== {asset.upper()} ==  créneaux 15m {len(s15)}, 5m {len(s5)}")
        for d in DELAYS:
            p = pairs_with_delay(s15, s5, strikes, d)
            if len(p) < 5:
                print(f"  délai {d}-{d + 1} s : {len(p)} occasions (trop peu)")
                continue
            s = mt.stats(p)
            usd = sum(x["pnl"] * x["size"] for x in p)
            print(f"  délai {d}-{d + 1} s : {s['n']:>3} occasions | coût moyen {s['price']:.3f} | gain {s['pnl']:+.3f} $/paire (±{s['se']:.3f}) "
                  f"| borne basse {s['low']:+.3f} | avec tailles {usd:+7.1f} $ en 67 j ({usd / 67:+.2f} $/j)")
            rows.append({"actif": asset, "delai_s": d, **{k: s[k] for k in ("n", "price", "pnl", "se", "low")}, "usd_67j": round(usd, 2)})
    h.write_results("extra_arbitrage_delai", rows)
