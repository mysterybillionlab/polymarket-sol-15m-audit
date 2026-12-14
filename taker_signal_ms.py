#!/usr/bin/env python3
"""
taker_signal_ms.py - Règle figée : regle_signal_ms_2026-12-14.md.
"""
import asyncio
import bisect
import csv
import glob
import time

import aiohttp
import numpy as np

import audit_sol as a
import wallets_oos as wo
import wallets_study as ws

WALLET = "a0f717238174"
AGG_URL = "https://api.binance.com/api/v3/aggTrades"
WINDOWS = (("2 s avant", -2000, 0), ("500 ms avant", -500, 0), ("200 ms avant", -200, 0),
           ("200 ms après", 0, 200), ("500 ms après", 0, 500), ("2 s après", 0, 2000))


async def ticks(session, sem, ts):
    """Toutes les transactions agrégées SOLUSDT du créneau (avec 5 s de marge) : (temps ms, prix)."""
    out, params = [], {"symbol": "SOLUSDT", "startTime": (ts - 5) * 1000, "endTime": (ts + 905) * 1000, "limit": 1000}
    while True:
        d = await ws.get(session, sem, AGG_URL, params)
        if d is None:
            return None
        out += [(x["T"], float(x["p"]), x["a"]) for x in d if x["T"] <= (ts + 905) * 1000]
        if len(d) < 1000 or d[-1]["T"] > (ts + 905) * 1000:
            break
        params = {"symbol": "SOLUSDT", "fromId": d[-1]["a"] + 1, "limit": 1000}
    return [t for t, _, _ in out], [p for _, p, _ in out]


async def main():
    sem, rows, used, missed = asyncio.Semaphore(3), [], 0, 0
    now = time.time()
    async with aiohttp.ClientSession(headers={"User-Agent": "audit_sol/1.0"}) as session:
        for path in sorted(glob.glob(r"data_v4\trades_*.csv")):
            ts = int(path.rsplit("_", 1)[1][:-4])
            with open(path, encoding="utf-8") as f:
                live = list(csv.DictReader(f))
            if not live or ts + 1000 > now:
                continue
            slot = await ws.one_slot(session, sem, ts)
            tape = await ticks(session, sem, ts) if slot else None
            if not tape:
                missed += 1
                continue
            used += 1
            times, prices = tape
            at = lambda t: prices[max(bisect.bisect_right(times, t) - 1, 0)]
            slot = wo.anonymise(slot)
            up = slot["outs"].index("up")
            index = {}
            for x in slot["taker"]:
                key = (slot["outs"][int(x["outcome_index"])], round(float(x["price"]), 4),
                       round(float(x["size"]), 4), x["side"])
                index.setdefault(key, []).append(x)
            done = set()
            for r in live:
                t = int(r["exch_ts"])
                found = [x for x in index.get((r["token"], round(float(r["price"]), 4),
                                               round(float(r["size"]), 4), r["side"]), [])
                         if -1 <= int(x["timestamp"]) - t / 1000 <= 3]
                if len(found) != 1 or found[0]["transaction_hash"] in done:
                    continue
                x = found[0]
                done.add(x["transaction_hash"])
                d = 1 if (int(x["outcome_index"]) == up) == (x["side"] == "BUY") else -1
                rows.append((used, x["proxy_wallet"] == WALLET,
                             *[d * (at(t + hi) / at(t + lo) - 1) * 1e4 for _, lo, hi in WINDOWS]))
    print(f"Créneaux utilisés : {used} | manqués : {missed} | requêtes échouées : {dict(a.ERRORS) or 'aucune'}")
    data = np.array(rows, dtype=float)
    mine = data[:, 1] == 1
    print(f"Trades reliés : lui {mine.sum()} | autres takers {(~mine).sum()}")
    if mine.sum() < 30:
        print("Moins de 30 trades : aucune conclusion.")
        if not mine.sum():
            return
    ids = np.unique(data[:, 0])
    slot_id = np.searchsorted(ids, data[:, 0])
    pick = np.random.default_rng(1).integers(0, len(ids), size=(3000, len(ids)))
    print("\nMouvement SOL dans le sens du pari (points de base)")
    print(f"{'fenêtre':<16}{'lui':>7}{'autres':>8}   IC95 de la différence | part dans son sens / contre (lui)")
    for j, (label, _, _) in enumerate(WINDOWS):
        col = data[:, 2 + j]
        s = [np.bincount(slot_id[m], weights=col[m], minlength=len(ids)) for m in (mine, ~mine)]
        c = [np.bincount(slot_id[m], minlength=len(ids)).astype(float) for m in (mine, ~mine)]
        with np.errstate(invalid="ignore"):
            boot = s[0][pick].sum(1) / c[0][pick].sum(1) - s[1][pick].sum(1) / c[1][pick].sum(1)
        lo, hi = np.nanpercentile(boot, [2.5, 97.5])
        m = col[mine]
        print(f"{label:<16}{m.mean():>+7.2f}{col[~mine].mean():>+8.2f}   [{lo:+.2f}, {hi:+.2f}]{'':<8}| "
              f"{100 * np.mean(m > 0):.0f} % / {100 * np.mean(m < 0):.0f} %")


if __name__ == "__main__":
    asyncio.run(main())
