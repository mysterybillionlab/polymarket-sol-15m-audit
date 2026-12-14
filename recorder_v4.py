#!/usr/bin/env python3
"""
recorder_v4.py - Enregistreur Polymarket "Up/Down 15m" + Binance (un seul actif, SOL par défaut).

Ce qui change par rapport aux versions précédentes :
  * Horloge : décalage du PC mesuré contre l'heure serveur Binance (NTP-like) et corrigé partout.
  * Strike : TWAP des 60 s qui précèdent le créneau, récupéré UNE FOIS par créneau via l'API REST
    (kline 1 s). Il ne change pas à la reconnexion et marche même si le script démarre en cours de créneau.
  * Sigma : volatilité 1 s calculée en temps constant (fenêtres glissantes 300 s et 60 s), zéros inclus.
  * Échantillonnage régulier (4 lignes/s, 10 lignes/s sur les 90 dernières secondes) au lieu d'une ligne
    par message -> fichiers ~100x plus petits. Trades Polymarket dans un fichier séparé.
  * Watchdog : reconnexion si Polymarket n'envoie aucun événement de carnet pendant STALL_S secondes
    (+ "PING" texte toutes les 10 s). Chaque ligne indique l'âge de la dernière donnée Polymarket
    (pm_age_ms) pour pouvoir écarter les périodes figées.
  * Résultat officiel (up_won) enregistré automatiquement dans outcomes.csv.
  * Correctifs du 14/12/2026 : Gamma interrogé avec closed=true (sinon outcomes.csv restait vide) ; une tâche
    interne qui plante est journalisée et relancée ; les trous (veille du PC) sont signalés dans recorder.log ;
    Windows est prié de ne pas se mettre en veille pendant l'enregistrement (sans garantie sur batterie).

Sorties (dossier --out-dir, défaut data_v4) :
  snap_<ts>.csv    un fichier par créneau (carnet Up L1-L3 + Down L1, Binance, strike, sigma, âges)
  trades_<ts>.csv  trades Polymarket (last_trade_price)
  outcomes.csv     résultat de chaque créneau
  recorder.log     événements (reconnexions, horloge, erreurs)

Usage :  python recorder_v4.py --hours 6          (Ctrl+C pour arrêter plus tôt)
         python recorder_v4.py                    (tourne jusqu'à Ctrl+C)
Dépendances : aiohttp uniquement.
"""
import argparse
import asyncio
import csv
import json
import math
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import aiohttp

GAMMA_API = "https://gamma-api.polymarket.com/markets"
BINANCE_REST = "https://api.binance.com/api/v3"
BINANCE_WS_BASE = "wss://stream.binance.com:9443/stream?streams="
POLY_WS = "wss://ws-subscriptions-clob.polymarket.com/ws/market"
ASSETS = {"sol": "SOLUSDT", "btc": "BTCUSDT", "eth": "ETHUSDT"}
SLOT = 900
STALL_S = 20.0            # pas d'événement de carnet pendant 20 s -> reconnexion
PING_S = 10.0
OUTCOME_FIRST_WAIT = 20.0
OUTCOME_POLL = 10.0
OUTCOME_TRIES = 180       # ~30 min

SNAP_HEADER = [
    "t_srv_ms", "u_s", "slot_ts", "strike_twap", "strike_last", "strike_n",
    "bn_bid", "bn_ask", "bn_mid", "sigma_300", "sigma_60", "bn_age_ms",
    "up_b1", "up_bsz1", "up_b2", "up_bsz2", "up_b3", "up_bsz3",
    "up_a1", "up_asz1", "up_a2", "up_asz2", "up_a3", "up_asz3",
    "dn_b1", "dn_bsz1", "dn_a1", "dn_asz1",
    "pm_age_ms", "pm_events", "clock_offset_ms",
]
TRADE_HEADER = ["t_srv_ms", "exch_ts", "token", "price", "size", "side"]
NAN = float("nan")


def fnum(x, nd=4):
    return "" if (x is None or (isinstance(x, float) and math.isnan(x))) else round(x, nd)


def _j(x):
    return json.loads(x) if isinstance(x, str) else x


def keep_awake(on):
    """Demande à Windows de ne pas se mettre en veille tant que le script tourne (aucun réglage modifié)."""
    if sys.platform == "win32":
        import ctypes
        es_continuous, es_system_required = 0x80000000, 0x00000001
        ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | (es_system_required if on else 0))


# --------------------------------------------------------------------------- briques
class Clock:
    """Heure serveur Binance estimée = time.time() + offset."""

    def __init__(self):
        self.offset = 0.0
        self.rtt = None

    def now(self):
        return time.time() + self.offset

    async def sync(self, session, n=5):
        best = None
        for _ in range(n):
            t0 = time.time()
            try:
                async with session.get(f"{BINANCE_REST}/time", timeout=aiohttp.ClientTimeout(total=5)) as r:
                    data = await r.json()
                t1 = time.time()
                server_s = data["serverTime"] / 1000.0      # réponse d'erreur (429...) -> pas de serverTime
            except Exception:  # noqa: BLE001
                continue
            rtt = t1 - t0
            off = server_s - (t0 + t1) / 2.0
            if best is None or rtt < best[0]:
                best = (rtt, off)
            await asyncio.sleep(0.1)
        if best:
            self.rtt, self.offset = best
        return best


class RollingStd:
    def __init__(self, n):
        self.n, self.q, self.s, self.s2 = n, deque(), 0.0, 0.0

    def push(self, x):
        self.q.append(x)
        self.s += x
        self.s2 += x * x
        if len(self.q) > self.n:
            y = self.q.popleft()
            self.s -= y
            self.s2 -= y * y

    def std(self):
        k = len(self.q)
        if k < 10:
            return NAN
        var = (self.s2 - self.s * self.s / k) / (k - 1)
        return math.sqrt(var) if var > 0 else 0.0


class Spot:
    """Prix Binance : dernier mid de chaque seconde -> rendements 1 s -> sigma glissant (temps constant)."""

    def __init__(self):
        self.bid = self.ask = self.mid = NAN
        self.cur_sec = None
        self.cur_mid = None
        self.last_close = None
        self.sig300 = RollingStd(300)
        self.sig60 = RollingStd(60)

    def _close_second(self, mid):
        if self.last_close and mid > 0:
            r = math.log(mid / self.last_close)
            self.sig300.push(r)
            self.sig60.push(r)
        self.last_close = mid

    def prefill(self, rows):
        """rows = [(sec, close), ...] ; le dernier point devient la seconde courante."""
        for sec, close in rows[:-1]:
            self._close_second(close)
        if rows:
            self.cur_sec, self.cur_mid = rows[-1]
            self.mid = self.cur_mid

    def on_quote(self, bid, ask, sec):
        mid = (bid + ask) / 2.0
        self.bid, self.ask, self.mid = bid, ask, mid
        if self.cur_sec is None:
            self.cur_sec, self.cur_mid = sec, mid
            return
        if sec > self.cur_sec:
            self._close_second(self.cur_mid)
            for _ in range(min(sec - self.cur_sec - 1, 60)):      # secondes sans message : on reporte le dernier prix
                self._close_second(self.cur_mid)
            self.cur_sec = sec
        self.cur_mid = mid


class Book:
    def __init__(self):
        self.reset()

    def reset(self):
        self.up_b, self.up_a, self.dn_b, self.dn_a = {}, {}, {}, {}

    def set_snapshot(self, is_up, bids, asks):
        if is_up:
            self.up_b, self.up_a = bids, asks
        else:
            self.dn_b, self.dn_a = bids, asks

    def change(self, is_up, is_buy, price, size):
        if is_up:
            target = self.up_b if is_buy else self.up_a
        else:
            target = self.dn_b if is_buy else self.dn_a
        if size <= 0:
            target.pop(price, None)
        else:
            target[price] = size


def top(d, reverse, n):
    items = sorted(d.items(), key=lambda kv: kv[0], reverse=reverse)[:n]
    out = []
    for p, sz in items:
        out += [round(p, 4), round(sz, 2)]
    return out + [""] * (2 * n - len(out))


class CsvOut:
    def __init__(self, path, header):
        new = not path.exists() or path.stat().st_size == 0
        self.f = open(path, "a", newline="", encoding="utf-8")
        self.w = csv.writer(self.f)
        if new:
            self.w.writerow(header)

    def row(self, r):
        self.w.writerow(r)

    def flush(self):
        self.f.flush()

    def close(self):
        self.f.close()


# --------------------------------------------------------------------------- enregistreur
class Recorder:
    def __init__(self, asset="sol", out_dir="data_v4", hz=4.0, hz_end=10.0):
        self.asset, self.symbol = asset, ASSETS[asset]
        self.out = Path(out_dir)
        self.out.mkdir(parents=True, exist_ok=True)
        self.hz, self.hz_end = hz, hz_end
        self.running = True
        self.session = None
        self.clock, self.spot, self.book = Clock(), Spot(), Book()
        self.slot = None
        self.snap = self.trades = None
        self.pm_last_mono = None
        self.spot_last_mono = None
        self.pm_events = 0
        self.bg = set()
        self.logf = open(self.out / "recorder.log", "a", encoding="utf-8")
        self.outcomes = CsvOut(self.out / "outcomes.csv", ["slot_ts", "up_won", "recorded_utc"])

    def log(self, msg):
        line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} {msg}"
        print(line)
        try:
            self.logf.write(line + "\n")
            self.logf.flush()
        except (OSError, ValueError) as e:
            print(f"recorder.log non écrit : {e}")

    def spawn(self, coro):
        t = asyncio.create_task(coro)
        self.bg.add(t)
        t.add_done_callback(self.bg.discard)

    async def supervise(self, factory):
        """Relance une tâche permanente qui plante, au lieu de continuer en silence sans elle."""
        while self.running:
            try:
                await factory()
                return
            except Exception as e:  # noqa: BLE001
                self.log(f"ERREUR tâche {factory.__name__} ({type(e).__name__}: {e}) -> relance dans 1 s")
                await asyncio.sleep(1.0)

    # ---- démarrage
    async def bootstrap(self, session):
        best = await self.clock.sync(session)
        if best:
            self.log(f"Horloge : PC en décalage de {self.clock.offset * 1000:+.0f} ms par rapport à Binance "
                     f"(RTT {best[0] * 1000:.0f} ms) -> corrigé automatiquement")
            if abs(self.clock.offset) > 1.0:
                self.log("ATTENTION : l'horloge de ton PC est désynchronisée de plus d'1 s (corrigée ici, mais pense à la resynchroniser).")
        else:
            self.log("ATTENTION : synchronisation d'horloge impossible, on utilise l'heure du PC.")
        try:
            async with session.get(f"{BINANCE_REST}/klines", timeout=aiohttp.ClientTimeout(total=10),
                                   params={"symbol": self.symbol, "interval": "1s", "limit": 300,
                                           "endTime": int(self.clock.now() * 1000)}) as r:
                rows = await r.json()
            self.spot.prefill([(int(k[0]) // 1000, float(k[4])) for k in rows])
            self.log(f"Sigma initialisé avec {len(rows)} bougies 1 s")
        except Exception as e:  # noqa: BLE001
            self.log(f"Initialisation sigma impossible ({e}) : il se remplira en ~1 min")

    # ---- créneau
    async def find_market(self, session, ts):
        slug = f"{self.asset}-updown-15m-{ts}"
        while self.running and self.clock.now() < ts + SLOT:
            try:
                async with session.get(GAMMA_API, params={"slug": slug}, timeout=aiohttp.ClientTimeout(total=8)) as r:
                    if r.status == 200:
                        data = await r.json()
                        if data:
                            m = data[0]
                            outs = [str(o).lower() for o in _j(m["outcomes"])]
                            toks = _j(m["clobTokenIds"])
                            return {"ts": ts, "up": str(toks[outs.index("up")]), "dn": str(toks[outs.index("down")])}
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(1.0)
        return None

    def begin_slot(self, mkt):
        ts = mkt["ts"]
        self.slot = {"ts": ts, "end": ts + SLOT, "up": mkt["up"], "dn": mkt["dn"],
                     "strike_twap": None, "strike_last": None, "strike_n": 0, "reconnects": 0}
        self.book.reset()
        self.pm_events, self.pm_last_mono = 0, None
        self.snap = CsvOut(self.out / f"snap_{ts}.csv", SNAP_HEADER)
        self.trades = CsvOut(self.out / f"trades_{ts}.csv", TRADE_HEADER)
        self.spawn(self.fetch_strike(ts))

    def end_slot(self):
        s = self.slot
        if not s:
            return
        for f in (self.snap, self.trades):
            if f:
                f.flush()
                f.close()
        self.snap = self.trades = None
        self.slot = None
        self.log(f"Créneau {s['ts']} terminé (reconnexions Polymarket : {s['reconnects']})")
        self.spawn(self.fetch_outcome(s["ts"]))

    async def fetch_strike(self, ts):
        await asyncio.sleep(max(0.0, ts + 2 - self.clock.now()))
        for _ in range(30):
            if not self.slot or self.slot["ts"] != ts:
                return
            try:
                async with self.session.get(f"{BINANCE_REST}/klines", timeout=aiohttp.ClientTimeout(total=8),
                                            params={"symbol": self.symbol, "interval": "1s", "limit": 60,
                                                    "startTime": (ts - 60) * 1000, "endTime": ts * 1000 - 1}) as r:
                    rows = await r.json() if r.status == 200 else []
            except Exception:  # noqa: BLE001
                rows = []
            closes = [float(k[4]) for k in rows]
            if len(closes) >= 50 and self.slot and self.slot["ts"] == ts:
                self.slot.update(strike_twap=sum(closes) / len(closes), strike_last=closes[-1], strike_n=len(closes))
                self.log(f"Strike {ts} : TWAP 60 s = {self.slot['strike_twap']:.4f} (n={len(closes)}), dernier = {closes[-1]:.4f}")
                return
            await asyncio.sleep(2.0)
        self.log(f"Strike {ts} indisponible")

    async def fetch_outcome(self, ts):
        slug = f"{self.asset}-updown-15m-{ts}"
        await asyncio.sleep(OUTCOME_FIRST_WAIT)
        for _ in range(OUTCOME_TRIES):
            try:
                async with self.session.get(GAMMA_API, params={"slug": slug, "closed": "true"},
                                            timeout=aiohttp.ClientTimeout(total=8)) as r:
                    data = await r.json() if r.status == 200 else None
                if data:
                    m = data[0]
                    outs = [str(o).lower() for o in _j(m["outcomes"])]
                    prices = [float(x) for x in _j(m["outcomePrices"])]
                    i = max(range(len(prices)), key=lambda k: prices[k])
                    if prices[i] >= 0.99:
                        self.outcomes.row([ts, int(outs[i] == "up"), datetime.now(timezone.utc).isoformat()])
                        self.outcomes.flush()
                        return
            except Exception:  # noqa: BLE001
                pass
            await asyncio.sleep(OUTCOME_POLL)
        self.log(f"Résultat du créneau {ts} non obtenu (à récupérer plus tard via Gamma)")

    # ---- Polymarket
    def handle_pm_event(self, ev):
        s = self.slot
        et = ev.get("event_type")
        up, dn = s["up"], s["dn"]
        if et == "book":
            aid = str(ev.get("asset_id"))
            if aid not in (up, dn):
                return False
            bids = {float(x["price"]): float(x["size"]) for x in ev.get("bids") or [] if float(x["size"]) > 0}
            asks = {float(x["price"]): float(x["size"]) for x in ev.get("asks") or [] if float(x["size"]) > 0}
            self.book.set_snapshot(aid == up, bids, asks)
        elif et == "price_change":
            touched = False
            for ch in ev.get("price_changes") or []:
                aid = str(ch.get("asset_id"))
                if aid in (up, dn):
                    self.book.change(aid == up, str(ch.get("side", "")).upper() == "BUY",
                                     float(ch["price"]), float(ch["size"]))
                    touched = True
            if not touched:
                return False
        elif et == "last_trade_price":
            aid = str(ev.get("asset_id"))
            if aid not in (up, dn):
                return False
            self.trades.row([int(self.clock.now() * 1000), ev.get("timestamp", ""), "up" if aid == up else "dn",
                             ev.get("price", ""), ev.get("size", ""), ev.get("side", "")])
        else:
            return False
        self.pm_last_mono = time.monotonic()
        self.pm_events += 1
        return True

    async def run_slot_ws(self):
        s = self.slot
        while self.running and self.clock.now() < s["end"]:
            try:
                async with self.session.ws_connect(POLY_WS, heartbeat=30) as ws:
                    self.book.reset()
                    await ws.send_json({"assets_ids": [s["up"], s["dn"]], "type": "market"})
                    last_ev = last_ping = time.monotonic()
                    while self.running and self.clock.now() < s["end"]:
                        if time.monotonic() - last_ping >= PING_S:
                            await ws.send_str("PING")
                            last_ping = time.monotonic()
                        try:
                            msg = await asyncio.wait_for(ws.receive(), timeout=1.0)
                        except asyncio.TimeoutError:
                            msg = None
                        if time.monotonic() - last_ev > STALL_S:
                            self.log(f"Watchdog Polymarket : aucun événement de carnet depuis {STALL_S:.0f} s -> reconnexion")
                            s["reconnects"] += 1
                            break
                        if msg is None:
                            continue
                        if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSING,
                                        aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            self.log("Polymarket WS fermé -> reconnexion")
                            s["reconnects"] += 1
                            break
                        if msg.type != aiohttp.WSMsgType.TEXT or msg.data in ("PONG", "pong"):
                            continue
                        try:
                            raw = json.loads(msg.data)
                        except ValueError:
                            continue
                        for ev in (raw if isinstance(raw, list) else [raw]):
                            try:
                                if isinstance(ev, dict) and self.handle_pm_event(ev):
                                    last_ev = time.monotonic()
                            except (ValueError, KeyError, TypeError) as e:
                                self.log(f"Événement ignoré ({type(e).__name__}: {e})")
            except Exception as e:  # noqa: BLE001
                self.log(f"Polymarket WS erreur ({type(e).__name__}: {e}) -> nouvelle tentative")
                s["reconnects"] += 1
                await asyncio.sleep(1.0)

    async def slot_loop(self):
        last_ts = None
        while self.running:
            ts = int(self.clock.now() // SLOT) * SLOT
            if ts == last_ts:
                await asyncio.sleep(0.2)
                continue
            last_ts = ts
            mkt = await self.find_market(self.session, ts)
            if not mkt:
                self.log(f"Marché introuvable pour le créneau {ts}")
                continue
            self.begin_slot(mkt)
            self.log(f"Créneau {ts} démarré (fin dans {ts + SLOT - self.clock.now():.0f} s)")
            try:
                await self.run_slot_ws()
            finally:
                self.end_slot()

    # ---- Binance
    async def binance_task(self):
        url = f"{BINANCE_WS_BASE}{self.symbol.lower()}@bookTicker"
        while self.running:
            try:
                async with self.session.ws_connect(url, heartbeat=20) as ws:
                    self.log("Binance WS connecté")
                    last = time.monotonic()
                    while self.running:
                        try:
                            msg = await asyncio.wait_for(ws.receive(), timeout=1.0)
                        except asyncio.TimeoutError:
                            if time.monotonic() - last > 10:
                                self.log("Watchdog Binance -> reconnexion")
                                break
                            continue
                        if msg.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSING,
                                        aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.ERROR):
                            break
                        if msg.type != aiohttp.WSMsgType.TEXT:
                            continue
                        last = time.monotonic()
                        d = json.loads(msg.data).get("data", {})
                        if "b" in d and "a" in d:
                            self.spot.on_quote(float(d["b"]), float(d["a"]), int(self.clock.now()))
                            self.spot_last_mono = last
            except Exception as e:  # noqa: BLE001
                self.log(f"Binance WS erreur ({type(e).__name__}: {e})")
            await asyncio.sleep(1.0)

    # ---- écriture
    def write_snapshot(self, u):
        s, sp, b = self.slot, self.spot, self.book
        now = time.monotonic()
        pm_age = "" if self.pm_last_mono is None else int((now - self.pm_last_mono) * 1000)
        bn_age = "" if self.spot_last_mono is None else int((now - self.spot_last_mono) * 1000)
        self.snap.row([
            int(self.clock.now() * 1000), round(u, 3), s["ts"],
            fnum(s["strike_twap"], 5), fnum(s["strike_last"], 5), s["strike_n"],
            fnum(sp.bid, 4), fnum(sp.ask, 4), fnum(sp.mid, 5), fnum(sp.sig300.std(), 7), fnum(sp.sig60.std(), 7), bn_age,
            *top(b.up_b, True, 3), *top(b.up_a, False, 3), *top(b.dn_b, True, 1), *top(b.dn_a, False, 1),
            pm_age, self.pm_events, int(self.clock.offset * 1000),
        ])

    async def sampler(self):
        while self.running:
            if self.slot is None or self.clock.now() >= self.slot["end"]:
                await asyncio.sleep(0.05)
                continue
            u = self.slot["end"] - self.clock.now()
            self.write_snapshot(u)
            await asyncio.sleep(1.0 / (self.hz_end if u <= 90 else self.hz))

    async def flush_loop(self):
        last = time.time()
        while self.running:
            await asyncio.sleep(2.0)
            gap, last = time.time() - last, time.time()
            if gap > 10:
                self.log(f"TROU de {gap:.0f} s dans l'enregistrement (veille du PC ou script bloqué)")
            for f in (self.snap, self.trades):
                if f:
                    f.flush()

    async def resync_loop(self):
        while self.running:
            for _ in range(300):
                if not self.running:
                    return
                await asyncio.sleep(1.0)
            old = self.clock.offset
            if await self.clock.sync(self.session, n=3) and abs(self.clock.offset - old) > 0.2:
                self.log(f"Décalage d'horloge mis à jour : {old * 1000:+.0f} -> {self.clock.offset * 1000:+.0f} ms")


async def run(rec, duration_s=0.0):
    async with aiohttp.ClientSession() as session:
        rec.session = session
        keep_awake(True)
        await rec.bootstrap(session)
        tasks = [asyncio.create_task(rec.supervise(f)) for f in (
            rec.binance_task, rec.slot_loop, rec.sampler, rec.flush_loop, rec.resync_loop)]
        try:
            if duration_s > 0:
                await asyncio.sleep(duration_s)
            else:
                await asyncio.Event().wait()
        finally:
            rec.running = False
            rec.log("Arrêt demandé : finalisation...")
            await asyncio.wait(tasks, timeout=10)
            for t in tasks:
                t.cancel()
            rec.end_slot()
            if rec.bg:
                rec.log(f"Attente des résultats officiels ({len(rec.bg)} en cours, 2 min max)...")
                await asyncio.wait(list(rec.bg), timeout=120)
                for t in list(rec.bg):
                    t.cancel()
            rec.outcomes.close()
            keep_awake(False)
            rec.log("Terminé.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--asset", default="sol", choices=list(ASSETS))
    ap.add_argument("--hours", type=float, default=0.0, help="durée (0 = jusqu'à Ctrl+C)")
    ap.add_argument("--out-dir", default="data_v4")
    ap.add_argument("--hz", type=float, default=4.0, help="lignes/s hors dernière minute et demie")
    ap.add_argument("--hz-end", type=float, default=10.0, help="lignes/s sur les 90 dernières secondes")
    a = ap.parse_args()
    try:
        asyncio.run(run(Recorder(a.asset, a.out_dir, a.hz, a.hz_end), a.hours * 3600))
    except KeyboardInterrupt:
        pass
