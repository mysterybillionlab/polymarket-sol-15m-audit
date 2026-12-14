#!/usr/bin/env python3
"""
big_winners.py - Règle figée : regle_gros_gagnants_2026-12-14.md. Calcul local sur data_wallets/, aucun réseau.
"""
import gzip
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

import maker_taker as mt
import wallets_profile as wp
import wallets_study as ws


def load(pattern):
    with gzip.open(sorted(Path("data_wallets").glob(pattern))[0], "rt", encoding="utf-8") as f:
        return sorted(json.load(f), key=lambda s: s["ts"])


def per_wallet(slots):
    out = defaultdict(dict)                                   # portefeuille -> {ts: gain}
    for s in slots:
        for w, (gain, *_) in ws.slot_pnl(s).items():
            out[w][s["ts"]] = gain
    return out


def main():
    A, B = load("previousweek_*.json.gz"), load("slots_*.json.gz")
    ga, gb = per_wallet(A), per_wallet(B)
    total = lambda g, w: sum(g.get(w, {}).values())

    eligible = [w for w in ga if len(ga[w]) >= 30]
    top = sorted(eligible, key=lambda w: -total(ga, w))[:20]
    series = np.array([sum(gb.get(w, {}).get(s["ts"], 0.0) for w in top) for s in B])
    pick = np.random.default_rng(1).integers(0, len(B), size=(3000, len(B)))
    lo, hi = np.percentile(series[pick].sum(axis=1), [2.5, 97.5])
    seen = [w for w in top if w in gb]
    wins = sum(total(gb, w) > 0 for w in seen)
    print(f"Top 20 de la semaine A : {sum(total(ga, w) for w in top):+,.0f} $ en A, puis {series.sum():+,.0f} $ en B "
          f"IC95 [{lo:+,.0f}, {hi:+,.0f}]")
    print(f"Présents en B : {len(seen)}/20 | gagnants en B : {wins}")
    print("Verdict selon la règle :", "gagnants persistants" if lo > 0 and seen and wins >= 0.6 * len(seen)
          else "pas de persistance démontrée pour le groupe")

    both = [w for w in eligible if len(gb.get(w, {})) >= 30]
    rank = lambda x: ws.ranks(np.array(x))
    rho = np.corrcoef(rank([total(ga, w) for w in both]), rank([total(gb, w) for w in both]))[0, 1]
    print(f"Corrélation de rang A/B sur {len(both)} portefeuilles : {rho:+.2f}")
    a_win = [w for w in both if total(ga, w) > 0]
    print(f"Gagnants en A encore gagnants en B : {sum(total(gb, w) > 0 for w in a_win)}/{len(a_win)} | "
          f"perdants en A gagnants en B : {sum(total(gb, w) > 0 for w in both if total(ga, w) <= 0)}/{len(both) - len(a_win)}")

    # régularité sur les deux semaines : t = gain moyen par créneau / erreur-type
    tstat = {}
    for w in set(ga) | set(gb):
        x = np.array(list(ga.get(w, {}).values()) + list(gb.get(w, {}).values()))
        if len(x) >= 100 and x.std() > 0:
            tstat[w] = x.mean() / x.std(ddof=1) * np.sqrt(len(x))
    t = np.array(list(tstat.values()))
    print(f"\nRégularité (>= 100 créneaux, n={len(t)}) : t > 3 : {(t > 3).sum()} | t < -3 : {(t < -3).sum()} "
          f"| par pur hasard on attendrait environ {0.00135 * len(t):.1f} de chaque côté")

    regular = sorted((w for w, v in tstat.items() if v > 3), key=lambda w: -(total(ga, w) + total(gb, w)))
    both_top = [w for w in top if total(gb, w) > 0]
    chosen = list(dict.fromkeys(regular[:8] + sorted(both_top, key=lambda w: -(total(ga, w) + total(gb, w)))[:6]))
    slots = A + B
    stats = wp.profile(slots)
    by_role = defaultdict(lambda: defaultdict(float))
    minted, played = defaultdict(int), defaultdict(int)
    for s in slots:
        for w, role, gain, _, sec, _ in mt.fills(s):
            if w in chosen:
                by_role[w][role] += gain
                by_role[w]["début" if sec < 300 else "milieu" if sec < 840 else "dernière minute"] += gain
        bal = defaultdict(lambda: [0.0, 0.0])
        for x in s["all"]:
            if x["proxy_wallet"] in chosen:
                bal[x["proxy_wallet"]][int(x["outcome_index"])] += float(x["size"]) * (1 if x["side"] == "BUY" else -1)
        for w, b in bal.items():
            played[w] += 1
            minted[w] += min(b) < -1

    days = len(slots) / 96
    print("\nAnatomie (2 semaines, $ par jour) - choisis après coup, descriptif seulement")
    print(f"{'#':>2} {'t':>5}{'total':>8}{'sem.A':>8}{'sem.B':>8}{'maker':>8}{'taker':>8}{'paires':>8}{'début':>8}"
          f"{'milieu':>8}{'fin':>7}{'%maker':>8}{'vend>achète':>12}{'cr./j':>7}{'markout':>9}")
    for i, w in enumerate(chosen, 1):
        r = by_role[w]
        c = wp.classify(stats[w])
        print(f"{i:>2} {tstat.get(w, float('nan')):>5.1f}{(total(ga, w) + total(gb, w)) / days:>+8.0f}"
              f"{total(ga, w) / (len(A) / 96):>+8.0f}{total(gb, w) / (len(B) / 96):>+8.0f}{r['maker'] / days:>+8.0f}"
              f"{r['taker'] / days:>+8.0f}{stats[w]['pair_gain'] / days:>+8.0f}{r['début'] / days:>+8.0f}"
              f"{r['milieu'] / days:>+8.0f}{r['dernière minute'] / days:>+7.0f}{c['maker']:>8.0%}"
              f"{minted[w] / played[w]:>12.0%}{played[w] / days:>7.0f}{c['markout']:>+9.3f}")


if __name__ == "__main__":
    main()
