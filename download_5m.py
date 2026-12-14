#!/usr/bin/env python3
"""
download_5m.py - Exécutions taker des 7 derniers jours de SOL 5m (sans aucune adresse), puis extremes.py 5m.
"""
import asyncio
import gzip
import json
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

import audit_sol as a
import wallets_study as ws

KEEP = ("side", "size", "price", "outcome_index", "timestamp")
FEES = Counter()


async def one_slot(session, sem, ts):
    d = await ws.get(session, sem, a.GAMMA_URL, {"slug": f"sol-updown-5m-{ts}", "closed": "true"})
    if not d:
        return None
    m = d[0]
    prices = [float(p) for p in a._j(m["outcomePrices"])]
    if max(prices) < 0.99:
        return None
    schedule = a._j(m.get("feeSchedule") or "{}")
    fee = float(schedule.get("rate", 0.01))
    FEES[fee if schedule else "absent (0,01 supposé)"] += 1
    rows, params = [], {"condition": m["conditionId"], "limit": 1000, "taker_only": "true"}
    while True:
        r = await ws.get(session, sem, ws.TRADES_URL, params)
        if r is None:
            return None
        rows += r.get("data") or []
        page = r.get("pagination") or {}
        if not page.get("has_more"):
            break
        params = {**params, "cursor": page["next_cursor"]}
    return {"ts": ts, "winner": int(np.argmax(prices)), "fee": fee, "taker": [{k: x[k] for k in KEEP} for x in rows]}


async def main():
    last = ((int(time.time()) - 1200) // 300) * 300
    ts_list = [last - k * 300 for k in range(2016)][::-1]
    sem = asyncio.Semaphore(3)
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ttl_dns_cache=600),
                                     headers={"User-Agent": "audit_sol/1.0"}) as session:
        slots = await asyncio.gather(*(one_slot(session, sem, t) for t in ts_list))
        missed = [i for i, s in enumerate(slots) if not s]
        if missed:
            await asyncio.sleep(60)
            for i, s in zip(missed, await asyncio.gather(*(one_slot(session, sem, ts_list[i]) for i in missed))):
                slots[i] = s
    got = [s for s in slots if s]
    print(f"Créneaux 5m : {len(got)}/2016 | requêtes échouées : {dict(a.ERRORS) or 'aucune'} | frais : {dict(FEES)}")
    if len(got) < 0.95 * 2016:
        print("Plus de 5 % de créneaux manquants : aucune conclusion.")
        return
    folder = Path("data_5m")
    folder.mkdir(exist_ok=True)
    with gzip.open(folder / f"slots5m_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json.gz", "xt", encoding="utf-8") as f:
        json.dump(got, f)
    sys.stdout.flush()
    subprocess.run([sys.executable, "-B", "extremes.py", "5m"], check=True)


if __name__ == "__main__":
    asyncio.run(main())
