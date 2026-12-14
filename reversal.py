#!/usr/bin/env python3
"""
reversal.py - Règle figée : regle_retournement_2026-12-14.md. Calcul local sur data_wallets/, aucun réseau.
"""
import gzip
import json
from pathlib import Path

import numpy as np

FEE = 0.01


def main():
    slots = {}
    for path in Path("data_wallets").glob("*.json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            slots.update({s["ts"]: s for s in json.load(f)})
    wins, prices, pnl, no_prev, no_price, follow = [], [], [], 0, 0, []
    for ts in sorted(slots):
        prev = slots.get(ts - 900)
        if prev is None:
            no_prev += 1
            continue
        s = slots[ts]
        side = 1 - prev["winner"]
        follow.append(s["winner"] == prev["winner"])
        buys = sorted((int(x["timestamp"]), float(x["price"])) for x in s["taker"]
                      if x["side"] == "BUY" and int(x["outcome_index"]) == side and 5 <= int(x["timestamp"]) - ts < 60)
        if not buys:
            no_price += 1
            continue
        p = buys[0][1]
        won = float(s["winner"] == side)
        wins.append(won)
        prices.append(p)
        pnl.append(won - p - FEE * p * (1 - p))
    pnl = np.array(pnl)
    se = pnl.std(ddof=1) / np.sqrt(len(pnl))
    print(f"Créneaux : {len(slots)} | sans précédent : {no_prev} | sans achat entre 5 et 60 s : {no_price}")
    print(f"Même sens que le précédent (résolutions officielles) : {100 * np.mean(follow):.1f} % (n={len(follow)})")
    print(f"n={len(pnl)} | gagne {100 * np.mean(wins):.1f} % | prix moyen {np.mean(prices):.3f} | "
          f"PnL {100 * pnl.mean():+.2f} c/share ± {100 * se:.2f} | "
          f"IC95 [{100 * (pnl.mean() - 1.96 * se):+.2f}, {100 * (pnl.mean() + 1.96 * se):+.2f}]")


if __name__ == "__main__":
    main()
