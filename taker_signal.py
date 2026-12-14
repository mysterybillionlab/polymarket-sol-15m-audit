#!/usr/bin/env python3
"""
taker_signal.py - Règle figée : regle_signal_taker_2026-12-14.md.
Télécharge les prix Binance 1 s des deux semaines (gardés dans data_binance/), puis compare les trades.
"""
import asyncio
import math
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

import audit_sol as a
import big_winners as bw
import wallets_study as ws

WINDOWS = (("30 s avant  (T-33 à T-3)", -33, -3), ("10 s avant  (T-13 à T-3)", -13, -3),
           (" 5 s avant  (T-8 à T-3)", -8, -3), ("autour      (T-3 à T+1)", -3, 1),
           ("30 s après  (T+1 à T+31)", 1, 31))


async def binance(start, end):
    """Closes 1 s ; closes[i] = prix à la fin de la seconde start+i."""
    arr, sem = np.full(end - start, np.nan), asyncio.Semaphore(3)

    async def chunk(session, off):
        n = min(1000, len(arr) - off)
        data = await ws.get(session, sem, a.BINANCE_URL,
                            {"symbol": "SOLUSDT", "interval": "1s", "limit": 1000,
                             "startTime": (start + off) * 1000, "endTime": (start + off + n) * 1000 - 1})
        if data is None:
            return off
        for k in data:
            i = k[0] // 1000 - start
            if 0 <= i < len(arr):
                arr[i] = float(k[4])
        return None

    async with aiohttp.ClientSession(headers={"User-Agent": "audit_sol/1.0"}) as session:
        failed = [o for o in await asyncio.gather(*(chunk(session, o) for o in range(0, len(arr), 1000))) if o is not None]
    idx = np.where(~np.isnan(arr), np.arange(len(arr)), 0)        # secondes sans trade : dernier prix
    np.maximum.accumulate(idx, out=idx)
    arr = arr[idx]
    for off in failed:
        arr[off:off + 1000] = np.nan
    print(f"Binance : {len(arr)} secondes | requêtes échouées : {len(failed)}")
    return arr


def main_wallet(A, B):
    ga, gb = bw.per_wallet(A), bw.per_wallet(B)
    best, best_gain = None, -1e18
    for w in set(ga) | set(gb):
        x = np.array(list(ga.get(w, {}).values()) + list(gb.get(w, {}).values()))
        if len(x) >= 100 and x.std() > 0 and x.mean() / x.std(ddof=1) * np.sqrt(len(x)) > 3 and x.sum() > best_gain:
            best, best_gain = w, x.sum()
    return best, best_gain


async def main():
    A, B = bw.load("previousweek_*.json.gz"), bw.load("slots_*.json.gz")
    slots = sorted(A + B, key=lambda s: s["ts"])
    wallet, gain = main_wallet(A, B)
    print(f"Portefeuille étudié : {wallet} | gain sur 2 semaines {gain:+.0f} $")

    start, end = slots[0]["ts"] - a.SLOT, slots[-1]["ts"] + a.SLOT + 60
    closes = await binance(start, end)
    folder = Path("data_binance")
    folder.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    np.savez_compressed(folder / f"sol_1s_{stamp}.npz", start=start, closes=closes)
    at = lambda t: closes[t - 1 - start]                          # dernier prix connu à l'instant t

    rows, skipped = [], 0                                         # (créneau, est-lui, mouvements..., écart modèle, seconde)
    for n, s in enumerate(slots):
        ts = s["ts"]
        prev = closes[ts - a.SLOT - start:ts - start]
        if np.isnan(prev).any():
            skipped += 1
            continue
        strike, sigma = prev[-60:].mean(), np.diff(np.log(prev)).std(ddof=1)
        up = s["outs"].index("up")
        done = set()
        for x in s["taker"]:
            key = (x["transaction_hash"], x["proxy_wallet"])
            T = int(x["timestamp"])
            e = T - 3 - ts                                        # secondes écoulées au moment de la décision
            if key in done or not 1 <= e <= 896:
                continue
            done.add(key)
            price, buy = float(x["price"]), x["side"] == "BUY"
            outcome = int(x["outcome_index"]) if buy else 1 - int(x["outcome_index"])
            d, paid = (1 if outcome == up else -1), (price if buy else 1 - price)
            spot = at(T - 3)
            if e <= 840:
                p = a.phi((spot - strike) / (spot * sigma * math.sqrt(840 - e + 20)))
            else:
                elapsed = closes[ts + 840 - start:T - 3 - start].mean()
                p = a.fair_prob_up(spot, strike, sigma, u=900 - e, twap_elapsed=elapsed)
            moves = [d * (at(T + hi) / at(T + lo) - 1) * 1e4 for _, lo, hi in WINDOWS]
            edge = (p if d == 1 else 1 - p) - paid
            if np.isfinite(moves).all() and np.isfinite(edge):
                rows.append((n, x["proxy_wallet"] == wallet, *moves, edge, e))
            else:
                skipped += 1
    data = np.array(rows, dtype=float)
    mine = data[:, 1] == 1
    his_slots = np.unique(data[mine, 0])
    data = data[np.isin(data[:, 0], his_slots)]
    mine = data[:, 1] == 1
    print(f"Ses trades : {mine.sum()} | autres takers sur les mêmes {len(his_slots)} créneaux : {(~mine).sum()} "
          f"| écartés : {skipped}")
    print(f"Moment de ses trades (secondes dans le créneau) : p25 {np.percentile(data[mine, -1], 25):.0f} | "
          f"médiane {np.median(data[mine, -1]):.0f} | p75 {np.percentile(data[mine, -1], 75):.0f}")

    slot_id = np.searchsorted(his_slots, data[:, 0])
    pick = np.random.default_rng(1).integers(0, len(his_slots), size=(3000, len(his_slots)))

    def compare(col):
        sums = [np.bincount(slot_id[m], weights=data[m, col], minlength=len(his_slots)) for m in (mine, ~mine)]
        cnts = [np.bincount(slot_id[m], minlength=len(his_slots)).astype(float) for m in (mine, ~mine)]
        boot = sums[0][pick].sum(1) / cnts[0][pick].sum(1) - sums[1][pick].sum(1) / cnts[1][pick].sum(1)
        return data[mine, col].mean(), data[~mine, col].mean(), *np.percentile(boot, [2.5, 97.5])

    print("\nMouvement SOL dans le sens du pari, en points de base (1 pb = 0,01 %)")
    print(f"{'fenêtre':<28}{'lui':>7}{'autres':>8}   IC95 de la différence   | % de ses trades où SOL allait dans son sens")
    for j, (label, _, _) in enumerate(WINDOWS):
        me, others, lo, hi = compare(2 + j)
        m = data[mine, 2 + j]
        print(f"{label:<28}{me:>+7.2f}{others:>+8.2f}   [{lo:+.2f}, {hi:+.2f}]{'':<10}| {100 * np.mean(m[m != 0] > 0):.0f} %")
    me, others, lo, hi = compare(2 + len(WINDOWS))
    print(f"\nNotre modèle moins le prix payé : lui {100 * me:+.1f} c | autres {100 * others:+.1f} c | "
          f"IC95 de la différence [{100 * lo:+.1f}, {100 * hi:+.1f}] c")
    m = data[mine, 2 + len(WINDOWS)]
    print(f"Part de ses trades où notre modèle juge aussi le prix intéressant (> 0) : {100 * np.mean(m > 0):.0f} %")
    lo = compare(2)[2]
    print("Verdict selon la règle :", "il réagit à Binance" if lo > 0 else "pas de réaction à Binance démontrée")


if __name__ == "__main__":
    asyncio.run(main())
