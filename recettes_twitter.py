#!/usr/bin/env python3
"""
recettes_twitter.py - Règle figée : regle_recettes_twitter_2026-12-14.md. Calcul local, aucun réseau.
"""
import gzip
import json
from pathlib import Path

import numpy as np

import maker_taker as mt

FEE = 0.01


def ci(x):
    x = np.asarray(x)
    se = x.std(ddof=1) / np.sqrt(len(x))
    return f"{100 * x.mean():+.2f} c ± {100 * se:.2f}  IC95 [{100 * (x.mean() - 1.96 * se):+.2f}, {100 * (x.mean() + 1.96 * se):+.2f}]"


def both_sides(slot, agg=np.median):
    # horodatage à la seconde : un seul prix par seconde et par issue (médian, ou le pire), jamais le moins cher
    seen = {}
    for x in slot["taker"]:
        if x["side"] == "BUY" and slot["ts"] <= int(x["timestamp"]) < slot["ts"] + 900:
            seen.setdefault((int(x["timestamp"]), int(x["outcome_index"])), []).append(float(x["price"]))
    buys = sorted((t, s, float(agg(v))) for (t, s), v in seen.items())
    nxt = lambda side, after: next(((t, p) for t, s, p in buys if s == side and t >= after), None)
    for t, side, p in buys:
        if p <= 0.35:
            first = nxt(side, t + 1)
            break
    else:
        return None
    if not first:
        return None
    t1, p1 = first
    pnl = (1.0 if slot["winner"] == side else 0.0) - p1 - FEE * p1 * (1 - p1)
    for t, s, p in buys:
        if s != side and t > t1 and p1 + p <= 0.99:
            second = nxt(s, t + 1)
            if second:
                p2 = second[1]
                return True, pnl + (1.0 if slot["winner"] == s else 0.0) - p2 - FEE * p2 * (1 - p2), p1 + p2
    return False, pnl, p1


def main():
    slots = {}
    for path in Path("data_wallets").glob("*.json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            slots.update({s["ts"]: s for s in json.load(f)})
    slots = [slots[t] for t in sorted(slots)]

    for name, agg in (("prix médian de la seconde", np.median), ("pire prix de la seconde", np.max)):
        report(slots, name, agg)
    late_maker(slots)


def report(slots, name, agg):
    res = [r for r in (both_sides(s, agg) for s in slots) if r]
    done = [r for r in res if r[0]]
    alone = [r for r in res if not r[0]]
    print(f"A. Les deux côtés ({name}) : {len(res)} créneaux sur {len(slots)}")
    print(f"   couverts : {len(done)} ({100 * len(done) / len(res):.0f} %) | coût total moyen de la paire "
          f"{np.mean([r[2] for r in done]):.3f} | PnL {ci([r[1] for r in done])}")
    print(f"   jamais couverts : {len(alone)} ({100 * len(alone) / len(res):.0f} %) | PnL {ci([r[1] for r in alone])}")
    print(f"   TOTAL par créneau : {ci([r[1] for r in res])}")



def late_maker(slots):
    print("B. Maker en fin de créneau, achat entre 0,90 et 0,95")
    for label, since in (("10 dernières secondes", 890), ("60 dernières secondes", 840)):
        per_slot, price_sum, wins, n = [], 0.0, 0, 0
        for s in slots:
            gain = shares = 0.0
            fill_iter = mt.fills(s)
            for x, (_, role, g, vol, sec, price) in zip(s["all"], fill_iter):
                if role == "maker" and since <= sec < 900 and 0.90 <= price <= 0.95:
                    size = float(x["size"])
                    gain += g
                    shares += size
                    price_sum += price
                    wins += g > 0
                    n += 1
            if shares:
                per_slot.append((gain, shares))
        g, w = np.array(per_slot).T
        mean = g.sum() / w.sum()
        se = np.sqrt(((g - mean * w) ** 2).sum() * len(g) / (len(g) - 1)) / w.sum()
        print(f"   {label} : {n} exécutions, {len(g)} créneaux | prix moyen {price_sum / n:.3f}, gagne "
              f"{100 * wins / n:.1f} % | PnL/share {100 * mean:+.2f} c ± {100 * se:.2f}  "
              f"IC95 [{100 * (mean - 1.96 * se):+.2f}, {100 * (mean + 1.96 * se):+.2f}]")


if __name__ == "__main__":
    main()
