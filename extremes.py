#!/usr/bin/env python3
"""
extremes.py 15m|5m - Règle figée : regle_extremes_2026-12-14.md. Calcul local, aucun réseau.
"""
import gzip
import json
import sys
from pathlib import Path

import numpy as np

SETUPS = {
    "15m": (900, "data_wallets", ((900, 600, "15-10 min"), (600, 300, "10-5 min"), (300, 120, "5-2 min"),
                                  (120, 60, "2-1 min"), (60, 30, "60-30 s"), (30, 5, "30-5 s"))),
    "5m": (300, "data_5m", ((300, 180, "5-3 min"), (180, 120, "3-2 min"), (120, 60, "2-1 min"),
                            (60, 30, "60-30 s"), (30, 5, "30-5 s"))),
}


def wilson(wins, n, z=1.96):
    p = wins / n
    mid = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return mid - half, mid + half


def stats(trades):
    n = len(trades)
    won, price, cost = map(np.array, zip(*trades))
    lo, hi = wilson(won.sum(), n)
    return n, won.mean(), price.mean(), won.mean() - cost.mean(), lo - cost.mean(), hi - cost.mean()


def main():
    dur, folder, windows = SETUPS[sys.argv[1]]
    slots = {}
    for path in Path(folder).glob("*.json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            slots.update({s["ts"]: s for s in json.load(f)})
    order = sorted(slots)
    half = order[len(order) // 2]
    cells = {(x, w[2]): [] for x in (0.95, 0.05) for w in windows}
    for ts in order:
        s, seen = slots[ts], {}
        for r in s["taker"]:
            t = int(r["timestamp"])
            if r["side"] == "BUY" and ts <= t < ts + dur:
                seen.setdefault((t, int(r["outcome_index"])), []).append(float(r["price"]))
        buys = sorted((t, side, float(np.median(v))) for (t, side), v in seen.items())
        fee = s.get("fee", 0.01)
        for x, w in cells:
            hi, lo, _ = next(v for v in windows if v[2] == w)
            trig = next(((t, side) for t, side, p in buys
                         if lo < ts + dur - t <= hi and abs(p - x) <= 0.01 + 1e-9), None)
            if not trig:
                continue
            fill = next((p for t, side, p in buys if side == trig[1] and t >= trig[0] + 1), None)
            if fill is not None and fill <= x + 0.02 + 1e-9:
                cells[(x, w)].append((float(s["winner"] == trig[1]), fill, fill + fee * fill * (1 - fill), ts))

    print(f"SOL {sys.argv[1]} : {len(order)} créneaux ({len(order) * dur / 86400:.0f} jours)")
    kept = []
    for x in (0.95, 0.05):
        print(f"\nAcheter à {100 * x:.0f} c")
        print(f"  {'temps restant':<14}{'n':>5}{'gagne':>8}{'payé':>7}{'PnL c/share':>13}   IC95            "
              f"| 1re moitié | 2e moitié")
        for _, _, w in windows:
            rows = cells[(x, w)]
            if len(rows) < 10:
                print(f"  {w:<14}{len(rows):>5}   trop peu de trades")
                continue
            n, win, price, pnl, lo, hi = stats([r[:3] for r in rows])
            halves = [[r[:3] for r in rows if (r[3] < half) == first] for first in (True, False)]
            h = [stats(v) if len(v) >= 10 else None for v in halves]
            print(f"  {w:<14}{n:>5}{100 * win:>7.1f}%{100 * price:>6.1f}c{100 * pnl:>+13.2f}   "
                  f"[{100 * lo:+6.2f}, {100 * hi:+6.2f}] | " +
                  " | ".join(f"{100 * v[3]:+10.2f}" if v else "         -" for v in h))
            if all(v and v[4] > 0 for v in h):
                kept.append(f"{100 * x:.0f} c à {w}")
    print("\nCases retenues selon la règle :", ", ".join(kept) or "aucune")


if __name__ == "__main__":
    main()
