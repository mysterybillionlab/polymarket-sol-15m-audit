#!/usr/bin/env python3
"""
wallets_oos.py - Règle figée : regle_profils_horsechantillon_2026-12-14.md.
Classe les portefeuilles sur 4 jours, mesure le gain de chaque type sur les 3 jours suivants.
Les exécutions téléchargées sont gardées (adresses remplacées par une empreinte) dans data_wallets/.
"""
import asyncio
import gzip
import hashlib
import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

import audit_sol as a
import wallets_profile as wp
import wallets_study as ws

KEEP = ("transaction_hash", "proxy_wallet", "token_id", "side", "size", "price", "outcome_index", "timestamp")
MIN_TRAIN_SLOTS = 17


def anonymise(slot):
    for part in ("all", "taker"):
        slot[part] = [{**{k: x[k] for k in KEEP},
                       "proxy_wallet": hashlib.sha256(x["proxy_wallet"].encode()).hexdigest()[:12]}
                      for x in slot[part]]
    return slot


async def download():
    last = ((int(time.time()) - a.SLOT - 900) // a.SLOT) * a.SLOT
    ts_list = [last - k * a.SLOT for k in range(672)][::-1]
    sem = asyncio.Semaphore(3)
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ttl_dns_cache=600),
                                     headers={"User-Agent": "audit_sol/1.0"}) as session:
        slots = await asyncio.gather(*(ws.one_slot(session, sem, t) for t in ts_list))
        missed = [i for i, s in enumerate(slots) if not s]
        if missed:
            await asyncio.sleep(60)
            for i, s in zip(missed, await asyncio.gather(*(ws.one_slot(session, sem, ts_list[i]) for i in missed))):
                slots[i] = s
    return ts_list, [anonymise(s) for s in slots if s]


async def main():
    ts_list, slots = await download()
    print(f"Créneaux : {len(slots)}/672 | requêtes échouées : {dict(a.ERRORS) or 'aucune'}")
    if len(slots) < 0.95 * 672:
        print("Plus de 5 % de créneaux manquants : aucune conclusion.")
        return
    folder = Path("data_wallets")
    folder.mkdir(exist_ok=True)
    path = folder / f"slots_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.json.gz"
    with gzip.open(path, "xt", encoding="utf-8") as f:
        json.dump(slots, f)
    print(f"Exécutions gardées : {path}")

    train = [s for s in slots if s["ts"] < ts_list[384]]
    test = [s for s in slots if s["ts"] >= ts_list[384]]
    kinds = {w: wp.classify(v)["type"] for w, v in wp.profile(train).items() if v["slots"] >= MIN_TRAIN_SLOTS}

    per_slot = defaultdict(lambda: np.zeros(len(test)))
    per_wallet = defaultdict(float)
    for i, s in enumerate(test):
        for w, (gain, *_) in ws.slot_pnl(s).items():
            if w in kinds:
                per_slot[kinds[w]][i] += gain
                per_wallet[w] += gain
    days = len(test) / 96
    pick = np.random.default_rng(1).integers(0, len(test), size=(3000, len(test)))
    print(f"\nClassés sur {len(train)} créneaux, mesurés sur les {len(test)} suivants")
    print(f"{'type':<28}{'classés':>8}{'en test':>8}{'gagnants':>9}{'gain $/j':>10}   IC95 $/j")
    for kind in sorted(set(kinds.values())):
        members = [w for w, k in kinds.items() if k == kind]
        seen = [w for w in members if w in per_wallet]
        series = per_slot[kind]
        lo, hi = np.percentile(series[pick].sum(axis=1) / days, [2.5, 97.5])
        wins = sum(per_wallet[w] > 0 for w in seen)
        print(f"{kind:<28}{len(members):>8}{len(seen):>8}{wins:>9}{series.sum() / days:>+10.0f}   [{lo:+.0f}, {hi:+.0f}]")
        if kind == "taker informé":
            ok = lo > 0 and seen and wins / len(seen) >= 0.6
            print(f"{'':<4}-> verdict selon la règle : {'CONFIRMÉ' if ok else 'non confirmé'}")


if __name__ == "__main__":
    asyncio.run(main())
