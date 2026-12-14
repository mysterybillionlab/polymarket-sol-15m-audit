#!/usr/bin/env python3
"""
maker_prev_week.py - Règle figée : regle_maker_outsider_2026-12-14.md.
Télécharge la semaine précédant la fenêtre déjà étudiée (adresses remplacées par une empreinte) et teste la case.
"""
import asyncio
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

import audit_sol as a
import maker_taker as mt
import wallets_oos as wo
import wallets_study as ws


async def main():
    studied = sorted(Path("data_wallets").glob("slots_*.json.gz"))[0]
    with gzip.open(studied, "rt", encoding="utf-8") as f:
        first = min(s["ts"] for s in json.load(f))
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
    path = Path("data_wallets") / f"previousweek_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json.gz"
    with gzip.open(path, "xt", encoding="utf-8") as f:
        json.dump(got, f)

    n, days = len(got), len(got) / 96
    band, band_vol, total, total_vol = (np.zeros(n) for _ in range(4))
    for i, s in enumerate(got):
        for _, role, gain, vol, _, price in mt.fills(s):
            if role != "maker":
                continue
            total[i] += gain
            total_vol[i] += vol
            if 0.2 <= price < 0.4:
                band[i] += gain
                band_vol[i] += vol
    print(f"Exécutions gardées : {path}\n")
    mt.show("makers, prix 0,20-0,40", band, band_vol, days)
    mt.show("makers, tous prix", total, total_vol, days)
    lo, _ = mt.ci(band, days)
    print("Verdict selon la règle :", "CONFIRMÉ" if lo > 0 else "non confirmé, hasard probable")


if __name__ == "__main__":
    asyncio.run(main())
