#!/usr/bin/env python3
"""
maker_taker.py - Règle figée : regle_maker_taker_2026-12-14.md. Calcul local sur data_wallets/, aucun réseau.
"""
import gzip
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

FEE = 0.01


def fills(slot):
    """(portefeuille, rôle, gain, volume, seconde dans le créneau, prix payé pour l'issue réellement visée)."""
    key = lambda x: (x["transaction_hash"], x["proxy_wallet"], x["token_id"], x["side"], str(x["size"]), str(x["price"]))
    takers = Counter(key(x) for x in slot["taker"])
    for x in slot["all"]:
        size, price = float(x["size"]), float(x["price"])
        buy = x["side"] == "BUY"
        pay = 1.0 if int(x["outcome_index"]) == slot["winner"] else 0.0
        role = "maker"
        if takers[key(x)] > 0:
            takers[key(x)] -= 1
            role = "taker"
        gain = (pay - price if buy else price - pay) * size
        if role == "taker":
            gain -= FEE * price * (1 - price) * size
        # vendre une issue à p revient à acheter l'autre à 1-p
        yield x["proxy_wallet"], role, gain, size * price, int(x["timestamp"]) - slot["ts"], price if buy else 1 - price


def ci(series, days):
    pick = np.random.default_rng(1).integers(0, len(series), size=(3000, len(series)))
    return np.percentile(series[pick].sum(axis=1) / days, [2.5, 97.5])


def show(label, gain, vol, days):
    lo, hi = ci(gain, days)
    pct = 100 * gain.sum() / vol.sum() if vol.sum() else float("nan")
    print(f"  {label:<26}{gain.sum() / days:>+9.0f} $/j  IC95 [{lo:+6.0f}, {hi:+6.0f}]  "
          f"{pct:>+6.2f} % du volume ({vol.sum() / days:,.0f} $/j)")


def main():
    path = sorted(Path("data_wallets").glob("slots_*.json.gz"))[-1]
    with gzip.open(path, "rt", encoding="utf-8") as f:
        slots = sorted(json.load(f), key=lambda s: s["ts"])
    n, days = len(slots), len(slots) / 96
    data = [list(fills(s)) for s in slots]
    print(f"{path.name} : {n} créneaux, {sum(map(len, data))} exécutions")

    def series(keep):
        g, v = np.zeros(n), np.zeros(n)
        for i, rows in enumerate(data):
            for r in rows:
                if keep(r):
                    g[i] += r[2]
                    v[i] += r[3]
        return g, v

    print("\nQUESTION PRINCIPALE")
    for role in ("maker", "taker"):
        show(role, *series(lambda r: r[1] == role), days)
    total = series(lambda r: True)[0].sum()
    print(f"  contrôle : maker + taker = {total:+.0f} $ sur 7 jours (doit valoir moins les frais)")
    g, _ = series(lambda r: r[1] == "maker")
    print(f"  jours où les makers sont positifs : {sum(g[i:i + 96].sum() > 0 for i in range(0, n, 96))}/{-(-n // 96)}")

    half = 384
    count = defaultdict(set)
    for i in range(half):
        for r in data[i]:
            count[r[0]].add(i)
    regulars = {w for w, s in count.items() if len(s) >= 17}
    print(f"\nSECONDAIRE (exploratoire) : {len(regulars)} habitués définis sur 4 jours, mesurés sur les 3 suivants")
    for label, keep in (("habitués", lambda r: r[0] in regulars), ("autres", lambda r: r[0] not in regulars)):
        g, v = series(keep)
        show(label, g[half:], v[half:], (n - half) / 96)

    print("\nEXPLORATOIRE : gain des MAKERS par moment du créneau")
    for a, b in ((-10**9, 300), (300, 600), (600, 840), (840, 10**9)):
        label = f"t {max(a, 0):>3}-{min(b, 900):<3} s"
        show(label, *series(lambda r: r[1] == "maker" and a <= r[4] < b), days)
    print("\nEXPLORATOIRE : gain des MAKERS selon le prix (ramené à un achat)")
    for a, b in ((0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)):
        show(f"prix {a:.1f}-{min(b, 1):.1f}", *series(lambda r: r[1] == "maker" and a <= r[5] < b), days)


if __name__ == "__main__":
    sys.exit(main())
