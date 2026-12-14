#!/usr/bin/env python3
"""
replication_btc_eth.py - Applique à BTC et ETH la règle figée dans regle_replication_btc_eth_2026-12-14.md.
Sortie : results/replication_btc_eth_<date UTC>.csv (nouveau fichier à chaque fois). Lecture seule.
"""
import asyncio
import csv
import os
import sys
import time
from datetime import datetime, timezone

import aiohttp
import numpy as np

import audit_sol as a

ASSETS = ("btc", "eth")
CONCURRENCY = 4          # volontairement bas : les rafales de requêtes coupaient la connexion


async def fetch_market(session, sem, asset, ts):
    data = await a.get_json(session, sem, a.GAMMA_URL, {"slug": f"{asset}-updown-15m-{ts}", "closed": "true"})
    if not data:
        return None
    m = data[0]
    outs = [str(o).lower() for o in a._j(m["outcomes"])]
    prices = [float(p) for p in a._j(m["outcomePrices"])]
    if max(prices) < 0.99:
        return None
    i_up = outs.index("up")
    fees = m.get("feeSchedule") or {}
    return {"up_won": prices[i_up] >= 0.99, "token": a._j(m["clobTokenIds"])[i_up], "fee_rate": fees.get("rate")}


async def one(session, sem, asset, ts):
    m = await fetch_market(session, sem, asset, ts)
    p = await a.fetch_price_14m(session, sem, m["token"], ts) if m else None
    return {"asset": asset, "ts": ts, "up_won": None if m is None else int(m["up_won"]),
            "p_mkt": p, "fee_rate": None if m is None else m["fee_rate"]}


def report(label, rows):
    sel = []
    for r in rows:
        p = r["p_mkt"]
        if r["up_won"] is None or p is None or not 0 < p < 1:
            continue
        q, w = (p, r["up_won"]) if p >= 0.5 else (1 - p, 1 - r["up_won"])
        if a.FAV_BAND[0] <= q <= a.FAV_BAND[1]:
            sel.append((r["ts"], q, w))
    print(f"\n{label} : {len(sel)} trades")
    if len(sel) < 3:
        return
    ts, q, w = (np.array(x, dtype=float) for x in zip(*sel))
    _, group = np.unique(ts, return_inverse=True)
    for spread in (0.0, 0.01, 0.02):
        pnl = w - q - 0.01 * q * (1 - q) - spread
        sums, counts = np.bincount(group, weights=pnl), np.bincount(group)
        rng = np.random.default_rng(1)
        pick = rng.integers(0, len(counts), size=(3000, len(counts)))
        boot = sums[pick].sum(axis=1) / counts[pick].sum(axis=1)
        lo, hi = np.percentile(boot, [2.5, 97.5])
        print(f"  spread {spread:.2f} | prix {q.mean():.3f} | win {w.mean():.3f} | "
              f"PnL/share {pnl.mean():+.4f} ± {boot.std(ddof=1):.4f} | IC95 [{lo:+.3f}, {hi:+.3f}]")


async def main():
    last = ((int(time.time()) - a.SLOT - 120) // a.SLOT) * a.SLOT
    slots = [last - k * a.SLOT for k in range(672)][::-1]
    sem = asyncio.Semaphore(CONCURRENCY)
    connector = aiohttp.TCPConnector(ttl_dns_cache=600)
    async with aiohttp.ClientSession(connector=connector, headers={"User-Agent": "audit_sol/1.0"}) as session:
        rows = await asyncio.gather(*(one(session, sem, asset, ts) for asset in ASSETS for ts in slots))
    os.makedirs("results", exist_ok=True)
    out = os.path.join("results", f"replication_btc_eth_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv")
    with open(out, "x", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    d = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%d/%m %H:%M")
    print(f"Période : {d(slots[0])} -> {d(slots[-1] + a.SLOT)} UTC | détail : {out}")
    print(f"Créneaux demandés par actif : {len(slots)}")
    for asset in ASSETS:
        mine = [r for r in rows if r["asset"] == asset]
        print(f"  {asset} : marchés absents {sum(r['up_won'] is None for r in mine)}, sans prix "
              f"{sum(r['up_won'] is not None and r['p_mkt'] is None for r in mine)}, "
              f"taux de frais déclarés {sorted({r['fee_rate'] for r in mine if r['fee_rate'] is not None})}")
    print(f"Requêtes échouées par hôte : {dict(a.ERRORS) or 'aucune'}")
    for asset in ASSETS:
        report(asset.upper(), [r for r in rows if r["asset"] == asset])
    report("BTC+ETH", rows)


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
