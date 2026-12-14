#!/usr/bin/env python3
"""
wallets_study.py - Qui gagne de l'argent sur SOL 15m ? Règle figée : regle_portefeuilles_2026-12-14.md.
Lecture seule de données publiques. Les adresses sont remplacées par une empreinte ; aucun nom n'est conservé.
"""
import asyncio
import csv
import hashlib
import os
import time
from collections import defaultdict
from datetime import datetime, timezone

import aiohttp
import numpy as np

import audit_sol as a

TRADES_URL = "https://data-api.polymarket.com/v2/trades"
FEE = 0.01


PACE_S = 0.25                      # 4 requêtes/s au plus : les rafales coupaient la connexion
_next = [0.0]


async def get(session, sem, url, params):
    now = time.monotonic()
    _next[0] = max(_next[0] + PACE_S, now)
    await asyncio.sleep(_next[0] - now)
    return await a.get_json(session, sem, url, params)


async def one_slot(session, sem, ts):
    d = await get(session, sem, a.GAMMA_URL, {"slug": f"sol-updown-15m-{ts}", "closed": "true"})
    if not d:
        return None
    m = d[0]
    outs = [str(o).lower() for o in a._j(m["outcomes"])]
    prices = [float(p) for p in a._j(m["outcomePrices"])]
    if max(prices) < 0.99:
        return None
    winner = int(np.argmax(prices))                      # indice du token gagnant
    fills = {}
    for taker_only in ("false", "true"):
        rows, params = [], {"condition": m["conditionId"], "limit": 1000, "taker_only": taker_only}
        while True:
            r = await get(session, sem, TRADES_URL, params)
            if r is None:
                return None
            rows += r.get("data") or []
            page = r.get("pagination") or {}
            if not page.get("has_more"):
                break
            params = {**params, "cursor": page["next_cursor"]}     # pagination par curseur uniquement
        fills[taker_only] = rows
    return {"ts": ts, "winner": winner, "outs": outs, "all": fills["false"], "taker": fills["true"]}


def slot_pnl(slot):
    """portefeuille -> (gain, volume $, shares, shares en tant que taker)."""
    key = lambda x: (x["transaction_hash"], x["proxy_wallet"], x["token_id"], x["side"], str(x["size"]), str(x["price"]))
    takers = defaultdict(int)
    for x in slot["taker"]:
        takers[key(x)] += 1
    book = defaultdict(lambda: {"cash": 0.0, "bal": [0.0, 0.0], "vol": 0.0, "sh": 0.0, "tk": 0.0})
    for x in slot["all"]:
        w, size, price = book[x["proxy_wallet"]], float(x["size"]), float(x["price"])
        sign = 1 if x["side"] == "BUY" else -1
        w["cash"] -= sign * size * price
        w["bal"][int(x["outcome_index"])] += sign * size
        w["vol"] += size * price
        w["sh"] += size
        if takers[key(x)] > 0:
            takers[key(x)] -= 1
            w["tk"] += size
            w["cash"] -= FEE * price * (1 - price) * size
    out = {}
    for addr, w in book.items():
        split = max(0.0, -w["bal"][0], -w["bal"][1])
        gain = w["cash"] - split + w["bal"][slot["winner"]] + split
        out[addr] = (gain, w["vol"], w["sh"], w["tk"])
    return out


def aggregate(slots):
    agg = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0, 0])     # gain, volume, shares, shares taker, créneaux
    for s in slots:
        for addr, (g, v, sh, tk) in s["pnl"].items():
            t = agg[addr]
            t[0] += g
            t[1] += v
            t[2] += sh
            t[3] += tk
            t[4] += 1
    return agg


def ranks(x):
    r = np.empty(len(x))
    r[np.argsort(x)] = np.arange(len(x))
    return r


async def main():
    last = ((int(time.time()) - a.SLOT - 900) // a.SLOT) * a.SLOT
    ts_list = [last - k * a.SLOT for k in range(672)][::-1]
    sem = asyncio.Semaphore(3)
    connector = aiohttp.TCPConnector(ttl_dns_cache=600)
    async with aiohttp.ClientSession(connector=connector, headers={"User-Agent": "audit_sol/1.0"}) as session:
        slots = await asyncio.gather(*(one_slot(session, sem, ts) for ts in ts_list))
        missed = [i for i, s in enumerate(slots) if not s]
        if missed:                                       # seconde passe après une pause (coupure réseau)
            print(f"{len(missed)} créneaux manqués, nouvelle tentative dans 60 s ...")
            await asyncio.sleep(60)
            again = await asyncio.gather(*(one_slot(session, sem, ts_list[i]) for i in missed))
            for i, s in zip(missed, again):
                slots[i] = s
    got = [s for s in slots if s]
    print(f"Créneaux : {len(got)}/{len(ts_list)} | requêtes échouées : {dict(a.ERRORS) or 'aucune'}")
    if len(got) < 0.95 * len(ts_list):
        print("Plus de 5 % de créneaux manquants : aucune conclusion, relancer plus tard.")
        return
    for s in got:
        s["pnl"] = slot_pnl(s)

    everyone = aggregate(got)
    gains = np.array([t[0] for t in everyone.values()])
    vols = np.array([sum(v for _, v, _, _ in s["pnl"].values()) / 2 for s in got])
    days = len(got) / 96
    fees = sum(FEE * float(x["price"]) * (1 - float(x["price"])) * float(x["size"]) for s in got for x in s["taker"])
    print(f"\nMarché : volume médian par créneau ~{np.median(vols):.0f} $ | ~{vols.sum() / days:.0f} $ par jour")
    print(f"Contrôle : somme des gains {gains.sum():+.0f} $ (attendu : environ {-fees:+.0f} $ de frais)")
    pos = np.sort(gains[gains > 0])[::-1]
    print(f"Portefeuilles : {len(gains)} | gagnants : {len(pos)} ({100 * len(pos) / len(gains):.0f} %) | "
          f"total des gains des gagnants : {pos.sum():.0f} $ sur {days:.1f} jours")
    print("Gain par jour des 1er, 3e, 10e, 30e : " +
          " | ".join(f"{pos[i] / days:.1f} $" for i in (0, 2, 9, 29) if i < len(pos)))

    train, test = aggregate([s for s in got if s["ts"] < ts_list[384]]), aggregate([s for s in got if s["ts"] >= ts_list[384]])
    top = sorted((w for w, t in train.items() if t[4] >= 30), key=lambda w: -train[w][0])[:10]
    print(f"\nTop 10 choisi sur les 4 premiers jours, puis suivi sur les 3 derniers :")
    print("  rang | sélection $ | TEST $ | créneaux test | % taker | gain/volume en test")
    still = 0
    for i, w in enumerate(top, 1):
        t = test.get(w, [0.0, 0.0, 0.0, 0.0, 0])
        still += t[0] > 0
        taker = 100 * (train[w][3] + t[3]) / (train[w][2] + t[2])
        ratio = f"{100 * t[0] / t[1]:+.1f} %" if t[1] else "-"
        print(f"  {i:>4} | {train[w][0]:>+11.0f} | {t[0]:>+6.0f} | {t[4]:>13} | {taker:>5.0f} % | {ratio}")
    both = [w for w, t in train.items() if t[4] >= 30 and w in test and test[w][4] >= 20]
    rho = None
    if len(both) >= 10:
        rho = float(np.corrcoef(ranks(np.array([train[w][0] for w in both])),
                                ranks(np.array([test[w][0] for w in both])))[0, 1])
    print(f"\nEncore gagnants en test : {still}/{len(top)} | corrélation de rang sur {len(both)} portefeuilles : "
          f"{'trop peu' if rho is None else f'{rho:+.2f}'}")
    ok = rho is not None and still >= 7 and rho > 0.2
    print("Verdict selon la règle :", "il existe un savoir-faire persistant" if ok else "pas de savoir-faire démontré")

    os.makedirs("results", exist_ok=True)
    path = os.path.join("results", f"wallets_sol_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv")
    with open(path, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ts", "wallet", "gain", "volume", "shares", "shares_taker"])
        for s in got:
            for addr, v in s["pnl"].items():
                w.writerow([s["ts"], hashlib.sha256(addr.encode()).hexdigest()[:12], *[round(x, 4) for x in v]])
    print(f"Détail anonymisé : {path}")


if __name__ == "__main__":
    asyncio.run(main())
