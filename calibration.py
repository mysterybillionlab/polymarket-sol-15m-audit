#!/usr/bin/env python3
"""
calibration.py - Étude DESCRIPTIVE : le prix Polymarket est-il une bonne probabilité ? (données de data_prices/)
Aucune règle de trading n'en est tirée. Aucun réseau.

Pour chaque marché et chaque instant : dernier point dont la fenêtre [t, t+résolution] finit avant l'instant
(anti look-ahead), vieux de 120 s au plus. On regarde le FAVORI (prix >= 0,5).
IC95 par rééchantillonnage des créneaux (SOL, BTC, ETH d'un même créneau sont corrélés).
"""
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np

INSTANTS = (300, 600, 840)
BANDS = ((0.5, 0.65), (0.65, 0.8), (0.8, 0.92), (0.92, 1.0001))


def load():
    markets = defaultdict(lambda: {"pts": []})
    for f in sorted(Path("data_prices").glob("prices_*.csv")):
        with open(f, newline="", encoding="utf-8") as fh:
            for r in csv.DictReader(fh):
                m = markets[(r["asset"], int(r["ts"]))]
                m["up"] = int(r["up_won"])
                m["pts"].append((int(r["t_rel"]), int(float(r["resolution_s"] or 0)), float(r["price"])))
    return markets


def price_at(pts, t):
    ok = [(s + res, p) for s, res, p in pts if s + res <= t and t - (s + res) <= 120]
    return max(ok)[1] if ok else None


def line(label, rows):
    if len(rows) < 30:
        print(f"  {label:<14} n={len(rows):>4} (trop peu)")
        return
    ts, q, w = (np.array(x, dtype=float) for x in zip(*rows))
    d = w - q
    _, g = np.unique(ts, return_inverse=True)
    sums, counts = np.bincount(g, weights=d), np.bincount(g)
    pick = np.random.default_rng(1).integers(0, len(counts), size=(2000, len(counts)))
    boot = sums[pick].sum(axis=1) / counts[pick].sum(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    print(f"  {label:<14} n={len(rows):>4} | prix {q.mean():.3f} | arrivé {w.mean():.3f} | écart {d.mean():+.3f} "
          f"± {boot.std(ddof=1):.3f} | IC95 [{lo:+.3f}, {hi:+.3f}]")


def main():
    markets = load()
    print(f"{len(markets)} marchés archivés")
    for t in INSTANTS:
        data, missing = [], 0
        for (asset, ts), m in markets.items():
            p = price_at(m["pts"], t)
            if p is None or not 0 < p < 1:
                missing += 1
                continue
            q, w = (p, m["up"]) if p >= 0.5 else (1 - p, 1 - m["up"])
            data.append((asset, ts, q, w))
        print(f"\nÀ t = {t // 60} min (sans prix : {missing}) - Brier {np.mean([(q - w) ** 2 for *_, q, w in data]):.4f}")
        for lo, hi in BANDS:
            line(f"{lo:.2f}-{min(hi, 1):.2f}", [(ts, q, w) for _, ts, q, w in data if lo <= q < hi])
        for asset in ("sol", "btc", "eth"):
            line(f"{asset} (tous)", [(ts, q, w) for x, ts, q, w in data if x == asset])


if __name__ == "__main__":
    main()
