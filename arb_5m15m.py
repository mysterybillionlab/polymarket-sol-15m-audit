#!/usr/bin/env python3
"""
arb_5m15m.py - Mesure l'arbitrage entre le marché 15m et le dernier marché 5m qui finit au même instant.
Règle figée : regle_arbitrage_5m_15m_2026-12-14.md. Lecture seule, aucun ordre.

Usage :  python arb_5m15m.py record              (jusqu'à Ctrl+C ; écrit dans data_arb/)
         python arb_5m15m.py analyze             (applique la règle aux données enregistrées)
"""
import argparse
import asyncio
import bisect
import csv
import json
import time
from collections import Counter
from pathlib import Path

import aiohttp
import numpy as np

from recorder_v4 import BINANCE_REST, GAMMA_API, POLY_WS, Clock, CsvOut, _j, keep_awake

ASSETS = {"sol": "SOLUSDT", "btc": "BTCUSDT", "eth": "ETHUSDT"}
TOKENS = ("up15", "dn15", "up5", "dn5")
HEADER = ["t_srv_ms", "pm_age_ms"] + [f"{t}_{k}" for t in TOKENS for k in ("bid", "bsz", "ask", "asz")]
MARKET_HEADER = ["asset", "ts", "fee15", "fee5", "cond15", "cond5"]
MARGIN_BP = 5.0
DELAY_MS = 500
MIN_SIZE = 5.0


# --------------------------------------------------------------------------- enregistrement
async def get_market(session, slug):
    async with session.get(GAMMA_API, params={"slug": slug}, timeout=aiohttp.ClientTimeout(total=8)) as r:
        m = (await r.json())[0]
    outs = [str(o).lower() for o in _j(m["outcomes"])]
    toks = [str(t) for t in _j(m["clobTokenIds"])]
    return {"up": toks[outs.index("up")], "dn": toks[outs.index("down")],
            "fee": (m.get("feeSchedule") or {}).get("rate"), "cond": m.get("conditionId")}


class Books:
    def __init__(self, tokens):
        self.tokens = tokens                                   # asset_id -> nom (up15, dn15, up5, dn5)
        self.bids = {n: {} for n in TOKENS}
        self.asks = {n: {} for n in TOKENS}

    def apply(self, ev):
        kind, touched = ev.get("event_type"), False
        if kind == "book":
            name = self.tokens.get(str(ev.get("asset_id")))
            if name:
                self.bids[name] = {float(x["price"]): float(x["size"]) for x in ev.get("bids") or [] if float(x["size"]) > 0}
                self.asks[name] = {float(x["price"]): float(x["size"]) for x in ev.get("asks") or [] if float(x["size"]) > 0}
                touched = True
        elif kind == "price_change":
            for ch in ev.get("price_changes") or []:
                name = self.tokens.get(str(ch.get("asset_id")))
                if not name:
                    continue
                side = self.bids if str(ch.get("side", "")).upper() == "BUY" else self.asks
                price, size = float(ch["price"]), float(ch["size"])
                if size <= 0:
                    side[name].pop(price, None)
                else:
                    side[name][price] = size
                touched = True
        return touched

    def best(self):
        out = []
        for n in TOKENS:
            b = max(self.bids[n]) if self.bids[n] else None
            a = min(self.asks[n]) if self.asks[n] else None
            out += [b if b is not None else "", self.bids[n][b] if b is not None else "",
                    a if a is not None else "", self.asks[n][a] if a is not None else ""]
        return out


async def record_window(session, clock, asset, ts, out, markets, start_offset, stop_at):
    m15 = await get_market(session, f"{asset}-updown-15m-{ts}")
    m5 = await get_market(session, f"{asset}-updown-5m-{ts + 600}")
    markets.row([asset, ts, m15["fee"], m5["fee"], m15["cond"], m5["cond"]])
    markets.flush()
    tokens = {m15["up"]: "up15", m15["dn"]: "dn15", m5["up"]: "up5", m5["dn"]: "dn5"}
    await asyncio.sleep(max(0.0, ts + start_offset - clock.now()))
    sink = CsvOut(out / f"{asset}_{ts}.csv", HEADER)
    end = min(ts + 900, stop_at)
    try:
        while clock.now() < end:
            try:
                async with session.ws_connect(POLY_WS, heartbeat=30) as ws:
                    books = Books(tokens)
                    await ws.send_json({"assets_ids": list(tokens), "type": "market"})
                    last_ev = last_ping = time.monotonic()
                    last_row, written, flushed = None, 0.0, 0.0
                    pending = None
                    while clock.now() < end and time.monotonic() - last_ev < 20:
                        if time.monotonic() - last_ping >= 10:
                            await ws.send_str("PING")
                            last_ping = time.monotonic()
                        pending = pending or asyncio.ensure_future(ws.receive())
                        await asyncio.wait({pending}, timeout=0.1)
                        if pending.done():
                            msg, pending = pending.result(), None
                            if msg.type != aiohttp.WSMsgType.TEXT:
                                break
                            if msg.data not in ("PONG", "pong"):
                                raw = json.loads(msg.data)
                                for ev in (raw if isinstance(raw, list) else [raw]):
                                    if books.apply(ev):
                                        last_ev = time.monotonic()
                        now = time.monotonic()
                        if now - written < 0.1:                # 10 lignes/s au plus
                            continue
                        row = books.best()
                        # une ligne si ça a changé, et au moins une par seconde (preuve que le flux vit)
                        if row != last_row or now - written >= 1.0:
                            sink.row([int(clock.now() * 1000), int((now - last_ev) * 1000)] + row)
                            last_row, written = row, now
                            if now - flushed >= 1.0:
                                sink.flush()
                                flushed = now
                    if pending:
                        pending.cancel()
            except Exception as e:  # noqa: BLE001
                print(f"[{asset} {ts}] {type(e).__name__}: {e}")
            if clock.now() < end:
                await asyncio.sleep(1.0)
    finally:
        sink.close()


async def asset_loop(session, clock, asset, out, markets, start_offset, stop_at):
    last = None
    while clock.now() < stop_at:
        ts = int(clock.now() // 900) * 900
        if ts == last:
            await asyncio.sleep(1.0)
            continue
        try:
            await record_window(session, clock, asset, ts, out, markets, start_offset, stop_at)
            last = ts
            print(f"{time.strftime('%H:%M:%S')} {asset} {ts} enregistré")
        except Exception as e:  # noqa: BLE001
            print(f"[{asset} {ts}] {type(e).__name__}: {e} -> nouvel essai")
            await asyncio.sleep(5.0)
            if clock.now() > ts + 890:
                last = ts


async def record(out, hours, start_offset):
    out.mkdir(parents=True, exist_ok=True)
    markets = CsvOut(out / "markets.csv", MARKET_HEADER)
    clock = Clock()
    keep_awake(True)
    try:
        async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ttl_dns_cache=600)) as session:
            await clock.sync(session)
            stop_at = clock.now() + hours * 3600 if hours else float("inf")
            print(f"Enregistrement 5m/15m ({', '.join(ASSETS)}) dans {out}, horloge {clock.offset * 1000:+.0f} ms")

            async def resync():                                # l'horloge du PC dérive de plusieurs centaines de ms/h
                while True:
                    await asyncio.sleep(300)
                    await clock.sync(session, n=3)

            syncing = asyncio.create_task(resync())
            try:
                await asyncio.gather(*(asset_loop(session, clock, a, out, markets, start_offset, stop_at)
                                       for a in ASSETS))
            finally:
                syncing.cancel()
    finally:
        keep_awake(False)
        markets.close()


# --------------------------------------------------------------------------- analyse
async def get_json(session, url, params):
    for attempt in range(5):
        try:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status == 200:
                    return await r.json(content_type=None)
        except (aiohttp.ClientError, asyncio.TimeoutError):
            pass
        await asyncio.sleep(2 ** attempt)
    return None


async def twap_before(session, symbol, t):
    k = await get_json(session, f"{BINANCE_REST}/klines",
                       {"symbol": symbol, "interval": "1s", "limit": 60, "startTime": (t - 60) * 1000,
                        "endTime": t * 1000 - 1})
    return sum(float(x[4]) for x in k) / len(k) if k and len(k) >= 50 else None


async def outcome(session, slug):
    d = await get_json(session, GAMMA_API, {"slug": slug, "closed": "true"})
    if not d:
        return None
    outs = [str(o).lower() for o in _j(d[0]["outcomes"])]
    prices = [float(p) for p in _j(d[0]["outcomePrices"])]
    return None if max(prices) < 0.99 else prices[outs.index("up")] >= 0.99


def load_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def scan(rows, ts, legs, fees):
    """legs = ((token_1, taux), (token_2, taux)). Retourne (occasion brute, coût min, (coût, taille) exécutable ou None)."""
    times = [int(r["t_srv_ms"]) for r in rows]

    def quote(i, t):
        r = rows[i]
        if t - times[i] > 2000 or not r["pm_age_ms"] or int(r["pm_age_ms"]) > 2000:
            return None
        cost, size = 0.0, float("inf")
        for name, rate in zip(legs, fees):
            if not r[f"{name}_ask"]:
                return None
            p = float(r[f"{name}_ask"])
            cost += p + rate * p * (1 - p)
            size = min(size, float(r[f"{name}_asz"]))
        return cost, size

    raw, cheapest, done = False, None, None
    for i, t in enumerate(times):
        if not (ts + 602) * 1000 <= t <= (ts + 895) * 1000:
            continue
        now = quote(i, t)
        if now is None:
            continue
        cheapest = now[0] if cheapest is None else min(cheapest, now[0])
        if now[0] < 1:
            raw = True
            j = bisect.bisect_right(times, t + DELAY_MS) - 1
            later = quote(j, t + DELAY_MS) if times[-1] >= t + DELAY_MS else None
            if done is None and later and later[0] < 1 and later[1] >= MIN_SIZE:
                done = later
    return raw, cheapest, done


async def analyze(out):
    meta = {(r["asset"], int(r["ts"])): r for r in load_rows(out / "markets.csv")}
    stats, mins, trades = Counter(), [], []
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=4)) as session:
        for (asset, ts), m in sorted(meta.items()):
            path = out / f"{asset}_{ts}.csv"
            if not path.exists() or time.time() < ts + 1200:
                stats["ignorés (incomplets ou trop récents)"] += 1
                continue
            k15 = await twap_before(session, ASSETS[asset], ts)
            k5 = await twap_before(session, ASSETS[asset], ts + 600)
            if k15 is None or k5 is None or not m["fee15"] or not m["fee5"]:
                stats["strike ou frais manquants"] += 1
                continue
            stats["observés"] += 1
            if abs(k5 - k15) / k15 * 1e4 < MARGIN_BP:
                stats["exclus : départs trop proches"] += 1
                continue
            low15 = k15 < k5
            legs = ("up15", "dn5") if low15 else ("up5", "dn15")
            fees = (float(m["fee15"]), float(m["fee5"])) if low15 else (float(m["fee5"]), float(m["fee15"]))
            raw, cheapest, done = scan(load_rows(path), ts, legs, fees)
            if cheapest is None:
                stats["sans carnet exploitable"] += 1
                continue
            stats["retenus"] += 1
            stats["avec occasion brute"] += raw
            mins.append(cheapest)
            if done:
                stats["avec occasion exécutable"] += 1
                up15 = await outcome(session, f"{asset}-updown-15m-{ts}")
                up5 = await outcome(session, f"{asset}-updown-5m-{ts + 600}")
                if up15 is None or up5 is None:
                    stats["exécutables sans résultat officiel"] += 1
                    continue
                pay = (int(up15) + int(not up5)) if low15 else (int(up5) + int(not up15))
                trades.append((ts, asset, pay, done[0], done[1]))
    print("Créneaux :", dict(stats))
    if mins:
        print("Coût minimal par créneau (frais compris) : p1 %.3f | p10 %.3f | médiane %.3f" %
              tuple(np.percentile(mins, [1, 10, 50])))
    if not trades:
        print("Aucune paire exécutable avec résultat officiel.")
        return
    ts, _, pay, cost, size = zip(*trades)
    pnl = np.array(pay) - np.array(cost)
    _, group = np.unique(ts, return_inverse=True)
    sums, counts = np.bincount(group, weights=pnl), np.bincount(group)
    pick = np.random.default_rng(1).integers(0, len(counts), size=(3000, len(counts)))
    boot = sums[pick].sum(axis=1) / counts[pick].sum(axis=1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    print(f"Paires achetées : {len(pnl)} | paiements 0/1/2 : {pay.count(0)}/{pay.count(1)}/{pay.count(2)}")
    print(f"Gain par paire : {pnl.mean():+.4f} ± {boot.std(ddof=1):.4f} | IC95 [{lo:+.4f}, {hi:+.4f}]")
    print(f"Gain total avec la taille au meilleur prix : {float(np.sum(pnl * np.array(size))):+.2f} $")
    print("Décision seulement après 7 jours et au moins 30 occasions exécutables (voir la règle).")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=("record", "analyze"))
    ap.add_argument("--out-dir", default="data_arb")
    ap.add_argument("--hours", type=float, default=0.0, help="durée (0 = jusqu'à Ctrl+C)")
    ap.add_argument("--start-offset", type=int, default=598, help="début d'enregistrement après ts (test : 0)")
    a = ap.parse_args()
    try:
        if a.mode == "record":
            asyncio.run(record(Path(a.out_dir), a.hours, a.start_offset))
        else:
            asyncio.run(analyze(Path(a.out_dir)))
    except KeyboardInterrupt:
        pass
