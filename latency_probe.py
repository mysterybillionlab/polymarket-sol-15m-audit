#!/usr/bin/env python3
"""
latency_probe.py - Combien de temps Polymarket met-il à réagir à un saut de prix Binance ? (SOL 15m)

On compare les horodatages posés par les SERVEURS (Binance : heure du trade "T" ; Polymarket : "timestamp"),
donc la connexion du PC ne fausse pas le délai. Limite : les deux horloges serveur ne sont supposées
synchrones qu'à quelques millisecondes près. Lecture seule, aucun ordre.

Usage :  python latency_probe.py --hours 1.5          (enregistre puis analyse)
         python latency_probe.py --analyze <stamp>    (ré-analyse data_latency/*_<stamp>.csv)

Définitions FIXÉES avant de voir les données :
  * saut      : le dernier prix Binance s'écarte d'au moins JUMP_USD de sa valeur 100 ms plus tôt, sans autre
                saut dans la seconde précédente ; mid Up dans [0,15 ; 0,85] ; plus de 30 s avant la fin.
  * réaction  : première variation d'au moins 1 c du mid Up dans le sens du saut, dans les 2 s.
  * trade sur prix ancien : un taker trade dans le sens du saut entre le saut et la réaction.
"""
import argparse
import asyncio
import bisect
import csv
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import aiohttp
import numpy as np

from recorder_v4 import GAMMA_API, POLY_WS, SLOT, _j, keep_awake

SOURCES = {
    "spot": "wss://stream.binance.com:9443/stream?streams=solusdt@aggTrade",
    "futures": "wss://fstream.binance.com/market/stream?streams=solusdt@aggTrade",
}
JUMP_USD = 0.02
JUMP_LOOKBACK_MS = 100
REACT_MAX_MS = 2000
BN_HEADER = ["exch_ms", "recv_ms", "price"]
PM_HEADER = ["exch_ms", "recv_ms", "slot_ts", "kind", "token", "best_bid", "best_ask", "price", "size", "side"]
OUT = Path("data_latency")


def now_ms():
    return int(time.time() * 1000)


# --------------------------------------------------------------------------- enregistrement
class Sink:
    def __init__(self, path, header):
        self.f = open(path, "x", newline="", encoding="utf-8")       # "x" : jamais d'écrasement
        self.w = csv.writer(self.f)
        self.w.writerow(header)
        self.n = 0

    def row(self, r):
        self.w.writerow(r)
        self.n += 1


async def binance(session, name, sink, end, stats):
    while time.time() < end:
        try:
            async with session.ws_connect(SOURCES[name], heartbeat=20) as ws:
                while time.time() < end:
                    msg = await ws.receive(timeout=10)
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        break
                    d = json.loads(msg.data).get("data", {})
                    if "p" in d and "T" in d:
                        sink.row([d["T"], now_ms(), d["p"]])
        except Exception as e:  # noqa: BLE001
            print(f"[{name}] {type(e).__name__}: {e}")
        if time.time() < end:
            stats[name] += 1
            await asyncio.sleep(1.0)


def pm_rows(ev, ts, up, dn):
    """Lignes à écrire pour un événement Polymarket : meilleurs prix du token Up, trades des deux tokens."""
    kind, stamp = ev.get("event_type"), ev.get("timestamp")
    if kind == "book" and str(ev.get("asset_id")) == up:
        bids = [float(x["price"]) for x in ev.get("bids") or [] if float(x["size"]) > 0]
        asks = [float(x["price"]) for x in ev.get("asks") or [] if float(x["size"]) > 0]
        if bids and asks:
            yield [stamp, now_ms(), ts, "quote", "up", max(bids), min(asks), "", "", ""]
    elif kind == "price_change":
        last = None
        for ch in ev.get("price_changes") or []:
            if str(ch.get("asset_id")) == up and ch.get("best_bid") and ch.get("best_ask"):
                last = ch
        if last:
            yield [stamp, now_ms(), ts, "quote", "up", last["best_bid"], last["best_ask"], "", "", ""]
    elif kind == "last_trade_price":
        aid = str(ev.get("asset_id"))
        if aid in (up, dn):
            yield [stamp, now_ms(), ts, "trade", "up" if aid == up else "dn", "", "",
                   ev.get("price"), ev.get("size"), ev.get("side")]


async def polymarket(session, sink, end, stats):
    while time.time() < end:
        ts = int(time.time() // SLOT) * SLOT
        stop = min(end, ts + SLOT)
        try:
            async with session.get(GAMMA_API, params={"slug": f"sol-updown-15m-{ts}"},
                                   timeout=aiohttp.ClientTimeout(total=8)) as r:
                m = (await r.json())[0]
            outs = [str(o).lower() for o in _j(m["outcomes"])]
            toks = [str(t) for t in _j(m["clobTokenIds"])]
            up, dn = toks[outs.index("up")], toks[outs.index("down")]
            async with session.ws_connect(POLY_WS, heartbeat=30) as ws:
                await ws.send_json({"assets_ids": [up, dn], "type": "market"})
                last_ev = last_ping = time.monotonic()
                while time.time() < stop and time.monotonic() - last_ev < 20:
                    if time.monotonic() - last_ping >= 10:
                        await ws.send_str("PING")
                        last_ping = time.monotonic()
                    try:
                        msg = await asyncio.wait_for(ws.receive(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    if msg.type != aiohttp.WSMsgType.TEXT:
                        break
                    if msg.data in ("PONG", "pong"):
                        continue
                    raw = json.loads(msg.data)
                    for ev in (raw if isinstance(raw, list) else [raw]):
                        for row in pm_rows(ev, ts, up, dn):
                            sink.row(row)
                            last_ev = time.monotonic()
        except Exception as e:  # noqa: BLE001
            print(f"[polymarket] {type(e).__name__}: {e}")
        if time.time() < stop:
            stats["polymarket"] += 1
            await asyncio.sleep(1.0)


async def record(hours, out):
    out.mkdir(parents=True, exist_ok=True)
    stamp = f"{datetime.now(timezone.utc):%Y%m%d_%H%M%S}"
    sinks = {n: Sink(out / f"{n}_{stamp}.csv", BN_HEADER) for n in SOURCES}
    sinks["polymarket"] = Sink(out / f"polymarket_{stamp}.csv", PM_HEADER)
    stats = {n: 0 for n in sinks}
    end = time.time() + hours * 3600
    keep_awake(True)
    print(f"Enregistrement {stamp} pendant {hours} h ...")

    async def report():
        k = 0
        while time.time() < end:
            await asyncio.sleep(2.0)
            for s in sinks.values():
                s.f.flush()
            k += 1
            if k % 150 == 1:
                print(" ", {n: s.n for n, s in sinks.items()}, "| reconnexions", stats)

    try:
        async with aiohttp.ClientSession() as session:
            await asyncio.gather(report(), polymarket(session, sinks["polymarket"], end, stats),
                                 *(binance(session, n, sinks[n], end, stats) for n in SOURCES))
    finally:
        keep_awake(False)
        for s in sinks.values():
            s.f.close()
    print("Lignes :", {n: s.n for n, s in sinks.items()}, "| reconnexions :", stats)
    return stamp


# --------------------------------------------------------------------------- analyse
def load_binance(path):
    a = np.loadtxt(path, delimiter=",", skiprows=1, ndmin=2)
    if not len(a):
        return None
    a = a[np.argsort(a[:, 0], kind="stable")]
    return a[:, 0].astype(np.int64), a[:, 2], a[:, 1] - a[:, 0]


def load_pm(path):
    quotes, trades, delay = [], [], []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t = int(r["exch_ms"])
            delay.append(int(r["recv_ms"]) - t)
            if r["kind"] == "quote":
                quotes.append((t, (float(r["best_bid"]) + float(r["best_ask"])) / 2, int(r["slot_ts"])))
            else:
                trades.append((t, r["token"], r["side"].upper()))
    quotes.sort(key=lambda x: x[0])
    trades.sort()
    return quotes, trades, np.array(delay)


def find_jumps(t, p):
    jumps, last = [], -10**15
    for i in range(1, len(t)):
        j = bisect.bisect_right(t, t[i] - JUMP_LOOKBACK_MS, 0, i) - 1
        if j < 0 or t[i] - t[j] > 5000:
            continue
        d = p[i] - p[j]
        if abs(d) >= JUMP_USD - 1e-9:
            if t[i] - last > 1000:
                jumps.append((int(t[i]), 1 if d > 0 else -1))
            last = t[i]
    return jumps


def react(jumps, quotes, trades):
    qt = [q[0] for q in quotes]
    tt = [x[0] for x in trades]
    delays, opposite, stale, n, seen_before = [], 0, 0, 0, 0
    for t0, sign in jumps:
        i = bisect.bisect_right(qt, t0) - 1
        if i < 0 or t0 - qt[i] > 5000:
            continue
        _, mid0, slot = quotes[i]
        if not 0.15 <= mid0 <= 0.85 or slot + SLOT - t0 / 1000 <= 30 or qt[-1] < t0 + REACT_MAX_MS:
            continue
        n += 1
        d = None
        k = i + 1
        while k < len(quotes) and qt[k] <= t0 + REACT_MAX_MS:
            move = (quotes[k][1] - mid0) * sign
            if move >= 0.01 - 1e-9:
                d = qt[k] - t0
                break
            if move <= -0.01 + 1e-9:
                opposite += 1
                break
            k += 1
        delays.append(d)
        # taker dans le sens du saut : achat Up / vente Down si hausse, l'inverse si baisse
        wanted = {("up", "BUY"), ("dn", "SELL")} if sign > 0 else {("up", "SELL"), ("dn", "BUY")}
        width = d if d is not None else 300
        a, b = bisect.bisect_right(tt, t0), bisect.bisect_left(tt, t0 + width)
        stale += any(trades[x][1:] in wanted for x in range(a, b))
        a, b = bisect.bisect_right(tt, t0 - width), bisect.bisect_left(tt, t0)
        seen_before += any(trades[x][1:] in wanted for x in range(a, b))
    return n, delays, opposite, stale, seen_before


def cross_corr(t, p, quotes):
    """Corrélation entre variations Binance et variations du mid Up décalées de L ms (cases de 10 ms)."""
    if len(quotes) < 100:
        return None
    t0 = max(int(t[0]), quotes[0][0])
    t1 = min(int(t[-1]), quotes[-1][0])
    size = (t1 - t0) // 10 + 1
    if size < 1000:
        return None
    b, m = np.zeros(size), np.zeros(size)
    for i in range(1, len(t)):
        if t0 <= t[i] <= t1:
            b[(t[i] - t0) // 10] += p[i] - p[i - 1]
    for (ta, ma, sa), (tb, mb, sb) in zip(quotes, quotes[1:]):
        if sa == sb and t0 <= tb <= t1 and 0.15 <= ma <= 0.85:
            m[(tb - t0) // 10] += mb - ma
    lags = np.arange(-50, 151)
    cc = np.array([b[max(0, -L):size - max(0, L)] @ m[max(0, L):size - max(0, -L)] for L in lags])
    return lags * 10, cc


def analyze(stamp, out):
    quotes, trades, pm_delay = load_pm(out / f"polymarket_{stamp}.csv")
    print(f"\n=== Analyse {stamp} : {len(quotes)} cotations Polymarket, {len(trades)} trades ===")
    if not quotes:
        print("Aucune cotation Polymarket : rien à analyser.")
        return
    print(f"Contrôle horloges, réception - horodatage serveur (médiane) : polymarket {np.median(pm_delay):.0f} ms")
    for name in SOURCES:
        data = load_binance(out / f"{name}_{stamp}.csv")
        if data is None:
            print(f"\n[{name}] AUCUNE donnée reçue : source non testée.")
            continue
        t, p, delay = data
        jumps = find_jumps(t, p)
        n, delays, opposite, stale, before = react(jumps, quotes, trades)
        print(f"\n[{name}] {len(t)} trades, réception - horodatage (médiane) {np.median(delay):.0f} ms | "
              f"sauts >= {JUMP_USD} $ : {len(jumps)}, exploitables : {n}")
        if n < 20:
            print("  Moins de 20 sauts exploitables : pas de conclusion.")
        else:
            got = np.array([d for d in delays if d is not None])
            print(f"  réaction dans le bon sens : {len(got)}/{n} | sens opposé : {opposite} | "
                  f"aucune en 2 s : {n - len(got) - opposite}")
            if len(got):
                q = np.percentile(got, [10, 25, 50, 75, 90])
                print("  délai (ms) des réactions : p10 %.0f | p25 %.0f | médiane %.0f | p75 %.0f | p90 %.0f" % tuple(q))
            for h in (50, 100, 150, 200, 300, 500):
                still = sum(d is None or d > h for d in delays) / n
                print(f"  mid Up encore inchangé {h:>3} ms après le saut : {100 * still:.0f} % "
                      f"(± {100 * (still * (1 - still) / n) ** 0.5:.0f})")
            print(f"  sauts avec un taker dans le bon sens AVANT la réaction : {stale}/{n} "
                  f"(même durée juste avant le saut, témoin : {before}/{n})")
        res = cross_corr(t, p, quotes)
        if res:
            lags, cc = res
            print(f"  corrélation croisée : pic à {lags[int(np.argmax(cc))]:+d} ms (positif = Polymarket après Binance)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--hours", type=float, default=1.5)
    ap.add_argument("--out-dir", default=str(OUT))
    ap.add_argument("--analyze", help="stamp d'un enregistrement existant")
    a = ap.parse_args()
    folder = Path(a.out_dir)
    analyze(a.analyze or asyncio.run(record(a.hours, folder)), folder)
