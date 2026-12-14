#!/usr/bin/env python3
"""
archive_prices.py - Sauvegarde les prix "Up" (pas d'environ 1 min) des marchés 15m SOL, BTC et ETH avant qu'ils
ne disparaissent (détail à 1 min disponible environ 7 jours). Lecture seule.

Chaque exécution écrit un NOUVEAU fichier data_prices/prices_<date UTC>.csv avec les seuls créneaux pas encore
archivés. ATTENTION à l'analyse : un point de résolution R > 0 couvre [t_rel, t_rel + R] ; le rejeter si cette
fenêtre dépasse l'instant de décision (sinon look-ahead).
"""
import asyncio
import csv
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

import audit_sol as a

ASSETS = ("sol", "btc", "eth")
DAYS = 7
OUT = Path("data_prices")
HEADER = ["asset", "ts", "up_won", "fee_rate", "t_rel", "price", "resolution_s"]


async def one(session, sem, asset, ts):
    data = await a.get_json(session, sem, a.GAMMA_URL, {"slug": f"{asset}-updown-15m-{ts}", "closed": "true"})
    if not data:
        return None
    m = data[0]
    outs = [str(o).lower() for o in a._j(m["outcomes"])]
    prices = [float(p) for p in a._j(m["outcomePrices"])]
    if max(prices) < 0.99:
        return None
    i = outs.index("up")
    d = await a.get_json(session, sem, a.PRICES_URL,
                         {"token_id": a._j(m["clobTokenIds"])[i], "start": ts, "end": ts + a.SLOT})
    pts = (d or {}).get("data") or []
    if not pts:
        return None
    fee = (m.get("feeSchedule") or {}).get("rate")
    return [[asset, ts, int(prices[i] >= 0.99), fee, p["timestamp"] - ts, p["price"], p.get("resolution_seconds")]
            for p in pts]


async def main():
    done = set()
    for f in OUT.glob("prices_*.csv"):
        with open(f, newline="", encoding="utf-8") as fh:
            done |= {(r["asset"], int(r["ts"])) for r in csv.DictReader(fh)}
    last = ((int(time.time()) - a.SLOT - 600) // a.SLOT) * a.SLOT
    todo = [(asset, last - k * a.SLOT) for asset in ASSETS for k in range(DAYS * 96)]
    todo = [x for x in todo if x not in done]
    sem = asyncio.Semaphore(3)                    # bas : les rafales coupaient la connexion
    connector = aiohttp.TCPConnector(ttl_dns_cache=600)
    async with aiohttp.ClientSession(connector=connector, headers={"User-Agent": "audit_sol/1.0"}) as session:
        results = await asyncio.gather(*(one(session, sem, *x) for x in todo))
    ok = [r for r in results if r]
    if ok:
        OUT.mkdir(exist_ok=True)
        path = OUT / f"prices_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
        with open(path, "x", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(HEADER)
            for r in ok:
                w.writerows(r)
        print(f"Archive : {path} ({len(ok)} marchés, {sum(map(len, ok))} points)")
    print(f"Archivage : {len(todo)} marchés à traiter, {len(ok)} archivés, {len(todo) - len(ok)} manquants, "
          f"{len(done)} déjà présents | requêtes échouées : {dict(a.ERRORS) or 'aucune'}")


if __name__ == "__main__":
    asyncio.run(main())
