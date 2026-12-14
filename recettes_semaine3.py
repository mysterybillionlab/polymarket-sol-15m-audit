#!/usr/bin/env python3
"""
recettes_semaine3.py - Confirmation de regle_recettes_twitter_2026-12-14.md sur la semaine précédant toutes celles
déjà téléchargées (données jamais utilisées). Seule la recette B (60 dernières secondes) avait passé la règle.
"""
import asyncio
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

import audit_sol as a
import recettes_twitter as rt
import wallets_oos as wo
import wallets_study as ws


async def main():
    first = None
    for path in Path("data_wallets").glob("*.json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            t = min(s["ts"] for s in json.load(f))
        first = t if first is None else min(first, t)
    ts_list = [first - k * a.SLOT for k in range(672, 0, -1)]
    sem = asyncio.Semaphore(3)
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ttl_dns_cache=600),
                                     headers={"User-Agent": "audit_sol/1.0"}) as session:
        slots = await asyncio.gather(*(ws.one_slot(session, sem, t) for t in ts_list))
        missed = [i for i, s in enumerate(slots) if not s]
        if missed:
            await asyncio.sleep(60)
            for i, s in zip(missed, await asyncio.gather(*(ws.one_slot(session, sem, ts_list[i]) for i in missed))):
                slots[i] = s
    got = [wo.anonymise(s) for s in slots if s]
    day = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%d/%m %H:%M")
    print(f"Semaine {day(ts_list[0])} -> {day(first)} UTC | créneaux {len(got)}/672 | "
          f"requêtes échouées : {dict(a.ERRORS) or 'aucune'}")
    if len(got) < 0.95 * 672:
        print("Plus de 5 % de créneaux manquants : aucune conclusion.")
        return
    path = Path("data_wallets") / f"week3_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json.gz"
    with gzip.open(path, "xt", encoding="utf-8") as f:
        json.dump(got, f)
    print(f"Exécutions gardées : {path}\n")
    rt.late_maker(got)


if __name__ == "__main__":
    asyncio.run(main())
