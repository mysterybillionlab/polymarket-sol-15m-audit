#!/usr/bin/env python3
"""
wallets_profile.py - Profile les portefeuilles SOL 15m (7 jours) selon regle_profils_2026-12-14.md.
Lecture seule de données publiques. Les adresses sont remplacées par une empreinte dans les fichiers écrits.
"""
import asyncio
import bisect
import csv
import hashlib
import os
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

import aiohttp
import numpy as np

import audit_sol as a
import wallets_study as ws

ACTIVITY_URL = "https://data-api.polymarket.com/v2/activity"
MIN_SLOTS = 30


def profile(slots):
    stats = defaultdict(lambda: {"slots": 0, "gain": 0.0, "vol": 0.0, "sh": 0.0, "tk": 0.0, "bought": 0.0,
                                 "matched": 0.0, "pair_cost_x": 0.0, "pairs": 0.0, "both": 0, "late": 0.0,
                                 "mo": 0.0, "mo_w": 0.0, "pair_gain": 0.0, "buy_px": []})
    for s in slots:
        ts = s["ts"]
        key = lambda x: (x["transaction_hash"], x["proxy_wallet"], x["token_id"], x["side"], str(x["size"]), str(x["price"]))
        takers = Counter(key(x) for x in s["taker"])
        tape = defaultdict(list)                                  # token -> [(temps, prix)]
        for x in s["all"]:
            tape[x["token_id"]].append((int(x["timestamp"]), float(x["price"])))
        for v in tape.values():
            v.sort()
        buys = defaultdict(lambda: [[0.0, 0.0], [0.0, 0.0]])     # portefeuille -> [issue][shares, $]
        for x in s["all"]:
            w, size, price, t = stats[x["proxy_wallet"]], float(x["size"]), float(x["price"]), int(x["timestamp"])
            is_taker = takers[key(x)] > 0
            if is_taker:
                takers[key(x)] -= 1
                series = tape[x["token_id"]]
                i, j = bisect.bisect_left(series, (t + 20, -1.0)), bisect.bisect_right(series, (t + 40, 2.0))
                if j > i:
                    later = float(np.median([p for _, p in series[i:j]]))
                    w["mo"] += size * (later - price) * (1 if x["side"] == "BUY" else -1)
                    w["mo_w"] += size
            if t - ts >= 840:
                w["late"] += size
            if x["side"] == "BUY":
                leg = buys[x["proxy_wallet"]][int(x["outcome_index"])]
                leg[0] += size
                leg[1] += size * price
                w["buy_px"].append(price)
        for addr, (gain, vol, sh, tk) in ws.slot_pnl(s).items():
            w = stats[addr]
            w["slots"] += 1
            w["gain"] += gain
            w["vol"] += vol
            w["sh"] += sh
            w["tk"] += tk
        for addr, (up, dn) in buys.items():
            w = stats[addr]
            w["bought"] += up[0] + dn[0]
            pairs = min(up[0], dn[0])
            if pairs > 0:
                cost = up[1] / up[0] + dn[1] / dn[0]
                w["both"] += 1
                w["matched"] += 2 * pairs
                w["pairs"] += pairs
                w["pair_cost_x"] += pairs * cost
                w["pair_gain"] += pairs * (1 - cost)
    return stats


def classify(w):
    maker = 1 - w["tk"] / w["sh"] if w["sh"] else 0
    matched = w["matched"] / w["bought"] if w["bought"] else 0
    cost = w["pair_cost_x"] / w["pairs"] if w["pairs"] else float("nan")
    both = w["both"] / w["slots"]
    late = w["late"] / w["sh"] if w["sh"] else 0
    markout = w["mo"] / w["mo_w"] if w["mo_w"] else float("nan")
    if matched >= 0.7 and cost < 1:
        kind = "arbitrage de paires"
    elif maker >= 0.7 and both >= 0.5:
        kind = "teneur de marché"
    elif late >= 0.6:
        kind = "fin de créneau"
    elif maker < 0.3 and matched < 0.3 and markout > 0.01:
        kind = "taker informé"
    elif maker < 0.3 and matched < 0.3:
        kind = "taker sans avance visible"
    else:
        kind = "mixte"
    return {"type": kind, "maker": maker, "matched": matched, "pair_cost": cost, "both": both, "late": late,
            "markout": markout}


async def main():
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
        got = [s for s in slots if s]
        print(f"Créneaux : {len(got)}/672 | requêtes échouées : {dict(a.ERRORS) or 'aucune'}")
        if len(got) < 0.95 * 672:
            print("Plus de 5 % de créneaux manquants : aucune conclusion.")
            return

        stats = profile(got)
        active = {k: v for k, v in stats.items() if v["slots"] >= MIN_SLOTS}
        rows = {k: {**v, **classify(v)} for k, v in active.items()}
        kinds = defaultdict(list)
        for r in rows.values():
            kinds[r["type"]].append(r)
        days = len(got) / 96
        print(f"\n{len(rows)} portefeuilles actifs (>= {MIN_SLOTS} créneaux) sur {len(stats)}")
        print(f"{'type':<28}{'n':>4}{'gagnants':>9}{'gain $/j':>10}{'dont paires':>12}{'dont direct.':>13}{'volume $/j':>11}")
        for kind, group in sorted(kinds.items(), key=lambda kv: -sum(r["gain"] for r in kv[1])):
            gain, pair = sum(r["gain"] for r in group), sum(r["pair_gain"] for r in group)
            print(f"{kind:<28}{len(group):>4}{sum(r['gain'] > 0 for r in group):>9}{gain / days:>+10.1f}"
                  f"{pair / days:>+12.1f}{(gain - pair) / days:>+13.1f}{sum(r['vol'] for r in group) / days:>11.0f}")

        top = sorted(rows, key=lambda k: -rows[k]["gain"])[:15]
        print("\n15 plus gros gagnants :")
        print(f"{'#':>2} {'type':<26}{'gain $/j':>9}{'paires':>8}{'cr./j':>6}{'maker':>6}{'appar.':>7}{'coût p.':>8}"
              f"{'fin':>5}{'markout':>9}{'px médian':>10}")
        for i, k in enumerate(top, 1):
            r = rows[k]
            print(f"{i:>2} {r['type']:<26}{r['gain'] / days:>+9.1f}{r['pair_gain'] / days:>+8.1f}{r['slots'] / days:>6.0f}"
                  f"{r['maker']:>6.0%}{r['matched']:>7.0%}{r['pair_cost']:>8.3f}{r['late']:>5.0%}{r['markout']:>+9.3f}"
                  f"{float(np.median(r['buy_px'])) if r['buy_px'] else float('nan'):>10.2f}")

        print("\nActivité complète récente des 15 (500 dernières opérations) :")
        for i, k in enumerate(top, 1):
            d = await ws.get(session, sem, ACTIVITY_URL, {"user": k, "limit": 500})
            items = (d or {}).get("data") or []
            types = Counter(str(x.get("type")) for x in items)
            slugs = Counter(str(x.get("slug", "")).rsplit("-", 1)[0] for x in items)
            print(f"{i:>2} {dict(types)} | marchés : {dict(slugs.most_common(4))}")

    os.makedirs("results", exist_ok=True)
    path = os.path.join("results", f"profils_sol_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv")
    cols = ["type", "slots", "gain", "pair_gain", "vol", "maker", "matched", "pair_cost", "both", "late", "markout"]
    with open(path, "x", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["wallet"] + cols)
        for k, r in rows.items():
            w.writerow([hashlib.sha256(k.encode()).hexdigest()[:12]] + [r[c] for c in cols])
    print(f"Détail anonymisé : {path}")


if __name__ == "__main__":
    asyncio.run(main())
