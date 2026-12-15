#!/usr/bin/env python3
"""
meteo_temps_reel.py - Règle figée : regle_meteo_2026-12-15.md. Lecture seule, aucun ordre.

Usage :  python meteo_temps_reel.py record          (un relevé par heure jusqu'à Ctrl+C)
         python meteo_temps_reel.py record --once   (un seul relevé)
         python meteo_temps_reel.py fit             (UNE fois, à partir du 21/12/2026 00:00 UTC : fige b et sigma)
         python meteo_temps_reel.py analyze         (résolutions + bilan ; écrit dans results/)

Sorties dans data_meteo/ : observations.jsonl, resolutions.jsonl, stations.json, params.json, recorder.log
Prévisions : Open-Meteo (ensemble ECMWF IFS + GFS, licence CC BY 4.0, usage non commercial).
"""
import argparse
import asyncio
import csv
import json
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import aiohttp
import numpy as np

import calibration_marches as cm
from calibration_temps_reel import best, books_of, fee, resolve
from recorder_v4 import keep_awake

try:
    from scipy.special import ndtr
except ImportError:                                   # approximation d'Abramowitz-Stegun 26.2.17 (erreur < 1e-7)
    def ndtr(z):
        z = np.asarray(z, float)
        t = 1.0 / (1.0 + 0.2316419 * np.abs(z))
        poly = t * (0.319381530 + t * (-0.356563782 + t * (1.781477937 + t * (-1.821255978 + t * 1.330274429))))
        upper = np.exp(-0.5 * z * z) / np.sqrt(2 * np.pi) * poly
        return np.where(z >= 0, 1.0 - upper, upper)

OUT = Path("data_meteo")
OPEN_METEO = "https://ensemble-api.open-meteo.com/v1/ensemble"
AWC_STATIONS = "https://aviationweather.gov/api/data/stationinfo"
PERIOD_S = 3600
TOLERANCE_S = 3 * 3600
MIN_MEMBERS = 60
FIT_LAST, TEST_FIRST, TEST_LAST = date(2026, 12, 19), date(2026, 12, 21), date(2027, 1, 15)
FIT_AVAILABLE = datetime(2026, 12, 21, tzinfo=timezone.utc)
MARGIN, MIN_SIZE, ASK_RANGE = 0.05, 5.0, (0.02, 0.98)
DECISIVE_BETS, DECISIVE_DATES = 250, 8
SLUG = re.compile(r"^highest-temperature-in-(.+?)-on-([a-z]+)-(\d{1,2})-(\d{4})-(.+)$")


def log(msg):
    line = f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with open(OUT / "recorder.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def read_jsonl(name):
    path = OUT / name
    rows = []
    if path.exists():
        for text in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(text))
            except ValueError:
                continue
    return rows


# --------------------------------------------------------------------------- tranches et probabilités
def parse_bin(suffix):
    """(bas, haut, unité) en valeurs entières de l'unité ; bas/haut = None pour un bout ouvert."""
    sign = lambda s: -1 if s else 1
    m = re.fullmatch(r"(neg-)?(\d+)([cf])orbelow", suffix)
    if m:
        return None, sign(m[1]) * int(m[2]), m[3]
    m = re.fullmatch(r"(neg-)?(\d+)([cf])orhigher", suffix)
    if m:
        return sign(m[1]) * int(m[2]), None, m[3]
    m = re.fullmatch(r"(neg-)?(\d+)c", suffix)
    if m:
        v = sign(m[1]) * int(m[2])
        return v, v, "c"
    m = re.fullmatch(r"(neg-)?(\d+)-(neg-)?(\d+)f", suffix)
    if m:
        return sign(m[1]) * int(m[2]), sign(m[3]) * int(m[4]), "f"
    return None


def tiles(bins):
    """Les tranches (triées) recouvrent-elles tous les entiers sans trou ni chevauchement ?"""
    if bins[0][0] is not None or bins[-1][1] is not None:
        return False
    for a, b in zip(bins, bins[1:]):
        if a[1] is None or b[0] is None or b[0] != a[1] + 1:
            return False
    return True


def thresholds_c(bins, unit):
    """Bornes intérieures (°C) entre tranches consécutives : arrondi(Y) <= haut  <=>  Y < haut + 0,5."""
    conv = (lambda v: v) if unit == "c" else (lambda v: (v - 32.0) / 1.8)
    return np.array([conv(b[1] + 0.5) for b in bins[:-1]])


def bin_probs(members, thr, bs, sigmas):
    """Probabilité de chaque tranche pour G couples (b, sigma). Renvoie un tableau (G, nb_tranches)."""
    bs, sigmas = np.atleast_1d(np.asarray(bs, float)), np.atleast_1d(np.asarray(sigmas, float))
    x = np.asarray(members, float)[None, :, None] + bs[:, None, None]
    cdf = ndtr((thr[None, None, :] - x) / sigmas[:, None, None]).mean(axis=1)       # (G, T)
    full = np.concatenate([np.zeros((len(bs), 1)), cdf, np.ones((len(bs), 1))], axis=1)
    return np.diff(full, axis=1)


def members_of(obs):
    return np.array(obs["fc"]["ecmwf"] + obs["fc"]["gefs"], float)


def obs_bins(obs):
    return [(b["lo"], b["hi"]) for b in obs["bins"]]


# --------------------------------------------------------------------------- relevés
async def list_events(session, pacer, now):
    """Événements « highest-temperature » ouverts, par jour de fin 12:00 UTC. Renvoie (événements, compteur d'écarts)."""
    skipped, markets = Counter(), []
    today = datetime.fromtimestamp(now, timezone.utc).date()
    for k in range(-1, 4):
        day = today + timedelta(days=k)
        base = {"closed": "false", "limit": 100, "include_tag": "true",
                "end_date_min": f"{day}T11:59:00Z", "end_date_max": f"{day}T12:01:00Z"}
        cursor, seen = None, set()
        while True:
            d = await cm.get_json(session, pacer, cm.GAMMA, {**base, "after_cursor": cursor} if cursor else base)
            if d is None:
                return None, skipped
            new = [m for m in d.get("markets", []) if m["id"] not in seen]
            seen.update(m["id"] for m in new)
            markets += [m for m in new if (m.get("slug") or "").startswith("highest-temperature-in-")]
            cursor = d.get("next_cursor")
            if not cursor or not new:
                break
    events, skipped = group_events(markets, True)
    return events, skipped


def group_events(markets, open_only):
    """Regroupe les marchés par événement. open_only=False pour l'historique (marchés clos)."""
    skipped = Counter()
    groups = defaultdict(list)
    for m in markets:
        if not m.get("events") or (open_only and (m.get("closed") or not m.get("acceptingOrders", True))):
            skipped["fermé"] += 1
            continue
        groups[str(m["events"][0]["id"])].append(m)
    events = {}
    for ev, ms in groups.items():
        parsed = []
        for m in ms:
            s = SLUG.match(m["slug"])
            pb = parse_bin(s[5]) if s else None
            try:
                tokens, outcomes = json.loads(m["clobTokenIds"]), json.loads(m["outcomes"])
            except (KeyError, TypeError, ValueError):
                tokens = outcomes = None
            if not s or pb is None or not tokens or len(tokens) != 2 or [str(o).lower() for o in outcomes] != ["yes", "no"]:
                parsed = None
                break
            sched = m.get("feeSchedule") or {}
            try:
                op = [float(x) for x in json.loads(m["outcomePrices"])]
            except (KeyError, TypeError, ValueError):
                op = None
            parsed.append({"id": m["id"], "slug": m["slug"], "lo": pb[0], "hi": pb[1], "unit": pb[2], "tokens": tokens,
                           "op": op, "created": cm.parse_time(m.get("createdAt")),
                           "vol": float(m.get("volumeNum") or 0),
                           "rate": float(sched.get("rate") or 0) if m.get("feesEnabled") else 0.0,
                           "exp": float(sched.get("exponent") or 1)})
        if parsed is None or len(parsed) != 11:
            skipped["tranches non reconnues ou incomplètes"] += 1
            continue
        parsed.sort(key=lambda b: (b["lo"] is not None, b["lo"] if b["lo"] is not None else 0))
        if len({b["unit"] for b in parsed}) != 1 or not tiles([(b["lo"], b["hi"]) for b in parsed]):
            skipped["tranches qui ne recouvrent pas tout"] += 1
            continue
        icao = re.search(r"ids=([A-Z0-9]{3,5})", ms[0].get("resolutionSource") or "")
        if not icao:
            skipped["sans station METAR"] += 1
            continue
        s = SLUG.match(ms[0]["slug"])
        try:
            day = datetime.strptime(f"{s[2]} {s[3]} {s[4]}", "%B %d %Y").date()
        except ValueError:
            skipped["date illisible"] += 1
            continue
        events[ev] = {"ev": ev, "city": s[1], "date": day, "station": icao[1], "unit": parsed[0]["unit"], "bins": parsed}
    return events, skipped


async def ensure_stations(session, pacer, icaos):
    path = OUT / "stations.json"
    st = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    missing = sorted(i for i in icaos if i not in st or "off" not in st[i])
    if missing:
        info = {}
        for i in range(0, len(missing), 25):
            d = await cm.get_json(session, pacer, AWC_STATIONS, {"ids": ",".join(missing[i:i + 25]), "format": "json"})
            for s in d or []:
                info[s.get("icaoId") or s.get("id")] = s
        for icao in missing:
            if icao not in info:
                continue
            d = await cm.get_json(session, pacer, OPEN_METEO, {"latitude": info[icao]["lat"], "longitude": info[icao]["lon"],
                                                               "hourly": "temperature_2m", "models": "ecmwf_ifs025",
                                                               "forecast_days": 1, "timezone": "auto"})
            if d and "utc_offset_seconds" in d:
                st[icao] = {"lat": info[icao]["lat"], "lon": info[icao]["lon"], "off": d["utc_offset_seconds"],
                            "tz": d.get("timezone")}
        path.write_text(json.dumps(st, indent=1), encoding="utf-8")
    return st


def decision_time(day, off):
    d = day - timedelta(days=1)
    return datetime(d.year, d.month, d.day, 12, tzinfo=timezone.utc).timestamp() - off


async def forecast_of(session, pacer, station, day):
    d = await cm.get_json(session, pacer, OPEN_METEO, {"latitude": station["lat"], "longitude": station["lon"],
                                                       "hourly": "temperature_2m", "models": "ecmwf_ifs025,gfs025",
                                                       "forecast_days": 4, "timezone": "auto"})
    if not d or "hourly" not in d:
        return None
    h = d["hourly"]
    idx = [i for i, t in enumerate(h["time"]) if t.startswith(day.isoformat())]
    if len(idx) != 24:
        return None
    out = {"ecmwf": [], "gefs": []}
    for key, vals in h.items():
        if not key.startswith("temperature_2m"):
            continue
        day_vals = [vals[i] for i in idx]
        if any(v is None for v in day_vals):
            continue
        out["ecmwf" if "ecmwf" in key else "gefs"].append(max(day_vals))
    return out if len(out["ecmwf"]) + len(out["gefs"]) >= MIN_MEMBERS else None


async def one_cycle(session, pacer, pacer_fc, seen):
    now = time.time()
    events, skipped = await list_events(session, pacer, now)
    if events is None:
        log(f"liste indisponible, relevé manqué | erreurs : {dict(cm.ERRORS)}")
        return
    stations = await ensure_stations(session, pacer_fc, {e["station"] for e in events.values()})
    due, late, unknown = [], 0, 0
    for e in events.values():
        if e["ev"] in seen:
            continue
        st = stations.get(e["station"])
        if not st:
            unknown += 1
            continue
        t_dec = decision_time(e["date"], st["off"])
        if t_dec <= now <= t_dec + TOLERANCE_S:
            due.append((e, st, t_dec))
        elif now > t_dec + TOLERANCE_S:
            late += 1
    forecasts = {}
    for e, st, _ in due:
        forecasts[e["ev"]] = await forecast_of(session, pacer_fc, st, e["date"])
    ready = [(e, st, t) for e, st, t in due if forecasts.get(e["ev"])]
    books, failed = await books_of(session, pacer, [t for e, _, _ in ready for b in e["bins"] for t in b["tokens"]])
    written = 0
    if failed == 0:
        with open(OUT / "observations.jsonl", "a", encoding="utf-8") as f:
            for e, st, t_dec in ready:
                rows = []
                for b in e["bins"]:
                    sides = [best(books.get(t, {"bids": [], "asks": []})) for t in b["tokens"]]
                    rows.append({**{k: b[k] for k in ("id", "slug", "lo", "hi", "tokens", "vol", "rate", "exp")},
                                 "yes": sides[0], "no": sides[1]})
                f.write(json.dumps({"ev": e["ev"], "city": e["city"], "station": e["station"], "date": e["date"].isoformat(),
                                    "unit": e["unit"], "t": int(time.time()), "t_dec": int(t_dec), "off": st["off"],
                                    "fc": forecasts[e["ev"]], "bins": rows}) + "\n")
                seen.add(e["ev"])
                written += 1
    by_date = Counter(e["date"].isoformat() for e in events.values())
    log(f"relevé : {len(events)} événements {dict(sorted(by_date.items()))} | à observer maintenant {len(due)}, "
        f"écrits {written}, prévision absente {len(due) - len(ready)}, carnets manqués {failed} | hors fenêtre {late}, "
        f"station inconnue {unknown} | écartés {dict(skipped) or 'aucun'} | total observés {len(seen)} | erreurs "
        f"{dict(cm.ERRORS) or 'aucune'}")


async def record(once):
    OUT.mkdir(exist_ok=True)
    keep_awake(True)
    try:
        seen = {r["ev"] for r in read_jsonl("observations.jsonl")}
        pacer, pacer_fc = cm.Pacer(cm.PACE_S), cm.Pacer(0.3)
        log(f"démarrage : {len(seen)} événements déjà observés")
        async with aiohttp.ClientSession(headers={"Accept": "application/json", "User-Agent": "research-client"}) as session:
            while True:
                started = time.monotonic()
                try:
                    await one_cycle(session, pacer, pacer_fc, seen)
                except Exception as e:           # l'enregistreur doit survivre ; l'erreur est notée
                    log(f"ERREUR relevé : {type(e).__name__}: {e}")
                if once:
                    return
                await asyncio.sleep(max(60.0, PERIOD_S - (time.monotonic() - started)))
    finally:
        keep_awake(False)


# --------------------------------------------------------------------------- résolution, ajustement, analyse
def resolve_events(obs):
    """Complète resolutions.jsonl pour les événements dont le jour est passé. Renvoie {id de tranche: [oui, non]}."""
    known = {r["id"]: r["pay"] for r in read_jsonl("resolutions.jsonl")}
    today = datetime.now(timezone.utc).date()
    wanted = [str(b["id"]) for o in obs if date.fromisoformat(o["date"]) < today for b in o["bins"]
              if str(b["id"]) not in known]
    if wanted:
        fresh = asyncio.run(resolve(wanted))
        with open(OUT / "resolutions.jsonl", "a", encoding="utf-8") as f:
            for i, pay in fresh.items():
                f.write(json.dumps({"id": i, "pay": pay}) + "\n")
        known.update(fresh)
    return known


def winner_of(o, known):
    """Indice de la tranche gagnante, ou None si l'événement n'est pas entièrement résolu."""
    pays = [known.get(str(b["id"])) for b in o["bins"]]
    if any(p is None for p in pays):
        return None
    wins = [i for i, p in enumerate(pays) if p[0] >= 0.99]
    return wins[0] if len(wins) == 1 else None


def fit():
    if (OUT / "params.json").exists():
        sys.exit("params.json existe déjà : l'ajustement est unique et figé.")
    if datetime.now(timezone.utc) < FIT_AVAILABLE:
        sys.exit(f"Trop tôt : l'ajustement n'est autorisé qu'à partir du {FIT_AVAILABLE:%d/%m/%Y %H:%M} UTC.")
    obs = [o for o in read_jsonl("observations.jsonl") if date.fromisoformat(o["date"]) <= FIT_LAST]
    known = resolve_events(read_jsonl("observations.jsonl"))
    rows = []
    for o in obs:
        w = winner_of(o, known)
        if w is None:
            sys.exit(f"Événement non résolu dans l'ensemble d'ajustement : {o['city']} {o['date']}. Réessayer plus tard.")
        rows.append((members_of(o), thresholds_c(obs_bins(o), o["unit"]), w))
    if len(rows) < 100:
        sys.exit(f"Seulement {len(rows)} événements d'ajustement (minimum 100) : on n'ajuste pas.")

    def loglik(bs, sg):
        total = np.zeros(len(bs))
        for mem, thr, w in rows:
            total += np.log(np.maximum(bin_probs(mem, thr, bs, sg)[:, w], 1e-6))
        return total

    gb, gs = np.meshgrid(np.arange(-2.0, 2.01, 0.25), np.arange(0.3, 4.01, 0.25))
    ll = loglik(gb.ravel(), gs.ravel())
    b0, s0 = gb.ravel()[ll.argmax()], gs.ravel()[ll.argmax()]
    gb, gs = np.meshgrid(np.arange(b0 - 0.25, b0 + 0.251, 0.05), np.arange(max(0.3, s0 - 0.25), s0 + 0.251, 0.05))
    ll = loglik(gb.ravel(), gs.ravel())
    b, sigma = float(gb.ravel()[ll.argmax()]), float(gs.ravel()[ll.argmax()])
    ll0 = float(loglik(np.array([0.0]), np.array([1.0]))[0])
    out = {"b": round(b, 3), "sigma": round(sigma, 3), "n_events": len(rows), "loglik": float(ll.max()),
           "loglik_b0_sigma1": ll0, "fit_through": FIT_LAST.isoformat(), "created_utc": f"{datetime.now(timezone.utc):%Y-%m-%d %H:%M:%S}"}
    with open(OUT / "params.json", "x", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
    print("paramètres figés :", out)


def choose_bet(o, probs, margin):
    best_bet = None
    for k, b in enumerate(o["bins"]):
        for side, (q, bk) in enumerate(((probs[k], b["yes"]), (1.0 - probs[k], b["no"]))):
            a = bk["ask"]
            if a is None or not ASK_RANGE[0] <= a <= ASK_RANGE[1] or bk["ask_size"] < MIN_SIZE:
                continue
            edge = q - a - fee(a, b["rate"], b["exp"])
            if best_bet is None or edge > best_bet["edge"]:
                best_bet = {"k": k, "side": side, "ask": a, "q": float(q), "edge": float(edge),
                            "fee": fee(a, b["rate"], b["exp"])}
    return best_bet if best_bet and best_bet["edge"] >= margin else None


def market_probs(o):
    mids = []
    for b in o["bins"]:
        y = b["yes"]
        if y["ask"] is None:
            return None
        mids.append(y["ask"] / 2 if y["bid"] is None else (y["bid"] + y["ask"]) / 2)
    mids = np.array(mids)
    return mids / mids.sum()


def stats(bets):
    """Gain moyen par share et borne basse (la plus basse de : bootstrap par événement, bootstrap par jour D)."""
    pnl = np.array([b["pnl"] for b in bets])
    rng = np.random.default_rng(1)

    def boot(keys):
        groups = defaultdict(lambda: [0.0, 0])
        for k, v in zip(keys, pnl):
            groups[k][0] += v
            groups[k][1] += 1
        arr = np.array(list(groups.values()))
        idx = rng.integers(0, len(arr), size=(3000, len(arr)))
        return float(np.percentile(arr[:, 0][idx].sum(axis=1) / arr[:, 1][idx].sum(axis=1), 2.5))

    lo_ev, lo_day = boot([b["ev"] for b in bets]), boot([b["date"] for b in bets])
    order = sorted(bets, key=lambda b: b["t"])
    halves = [sum(b["pnl"] for b in part) for part in (order[:len(order) // 2], order[len(order) // 2:])]
    return {"n": len(bets), "dates": len({b["date"] for b in bets}), "win": float(np.mean([b["pay"] for b in bets])),
            "price": float(np.mean([b["ask"] for b in bets])), "pnl": float(pnl.mean()),
            "se": float(pnl.std(ddof=1) / np.sqrt(len(pnl))) if len(pnl) > 1 else float("nan"),
            "low_ev": lo_ev, "low_day": lo_day, "low": min(lo_ev, lo_day), "half1": halves[0], "half2": halves[1]}


def bets_for(events, known, params, margin):
    bets = []
    for o in events:
        w = winner_of(o, known)
        if w is None:
            continue
        probs = bin_probs(members_of(o), thresholds_c(obs_bins(o), o["unit"]), params["b"], params["sigma"])[0]
        bet = choose_bet(o, probs, margin)
        if bet is None:
            continue
        pay = known[str(o["bins"][bet["k"]]["id"])][bet["side"]]
        bets.append({"ev": o["ev"], "date": o["date"], "t": o["t"], "ask": bet["ask"], "pay": pay,
                     "pnl": pay - bet["ask"] - bet["fee"], "city": o["city"], "side": bet["side"]})
    return bets


def line(name, s):
    return (f"  {name:<28} n={s['n']:>4} dates={s['dates']:>2} | prix payé {s['price']:.3f} gagne {s['win']:.3f} | "
            f"gain/share {s['pnl']:+.4f} (±{s['se']:.4f}) | borne basse {s['low']:+.4f} (événements {s['low_ev']:+.4f}, "
            f"jours {s['low_day']:+.4f}) | moitiés {s['half1']:+.2f} / {s['half2']:+.2f} $")


def analyze():
    obs = read_jsonl("observations.jsonl")
    known = resolve_events(obs)
    resolved = [o for o in obs if winner_of(o, known) is not None]
    print(f"observés : {len(obs)} événements, résolus : {len(resolved)} | erreurs : {dict(cm.ERRORS) or 'aucune'}")
    by_date = Counter(o["date"] for o in obs)
    print("par jour D :", dict(sorted(by_date.items())))
    path = OUT / "params.json"
    if not path.exists():
        print("\nAjustement pas encore fait (`python meteo_temps_reel.py fit`, possible à partir du 21/12/2026 00:00 UTC).")
        return
    params = json.loads(path.read_text(encoding="utf-8"))
    print(f"\nparamètres figés : b = {params['b']:+.2f} °C, sigma = {params['sigma']:.2f} °C "
          f"({params['n_events']} événements, jusqu'au {params['fit_through']})")
    test = [o for o in resolved if TEST_FIRST <= date.fromisoformat(o["date"]) <= TEST_LAST]
    pre = [o for o in resolved if date.fromisoformat(o["date"]) <= FIT_LAST]
    print(f"événements de test résolus : {len(test)} (du {TEST_FIRST} au {TEST_LAST})")
    rows = []
    for name, group, margin, decides in (("TEST marge 0,05 (décisif)", test, MARGIN, True),
                                         ("test marge 0,03 (descriptif)", test, 0.03, False),
                                         ("test marge 0,08 (descriptif)", test, 0.08, False),
                                         ("ajustement marge 0,05 (en échantillon)", pre, MARGIN, False)):
        bets = bets_for(group, known, params, margin)
        if len(bets) < 5:
            print(f"  {name:<28} {len(bets)} paris : trop peu")
            continue
        s = stats(bets)
        ready = s["n"] >= DECISIVE_BETS and s["dates"] >= DECISIVE_DATES
        verdict = "descriptif"
        if decides:
            over = datetime.now(timezone.utc).date() > TEST_LAST + timedelta(days=2)
            if ready or over:
                verdict = "PISTE CANDIDATE" if ready and s["low"] > 0 and min(s["half1"], s["half2"]) > 0 else \
                    ("abandon" if ready else "abandon (seuil non atteint à l'horizon)")
            else:
                verdict = "provisoire"
        print(line(name, s) + f" -> {verdict}")
        rows.append({"groupe": name, **s, "verdict": verdict})
    if test:
        diff = []
        for o in test:
            mk = market_probs(o)
            if mk is None:
                continue
            p = bin_probs(members_of(o), thresholds_c(obs_bins(o), o["unit"]), params["b"], params["sigma"])[0]
            w = winner_of(o, known)
            diff.append(np.log(max(p[w], 1e-4)) - np.log(max(mk[w], 1e-4)))
        if len(diff) > 1:
            d = np.array(diff)
            print(f"\n  score logarithmique modèle - marché : {d.mean():+.4f} (±{d.std(ddof=1) / np.sqrt(len(d)):.4f}) "
                  f"sur {len(d)} événements (>0 : le modèle est meilleur ; descriptif)")
    if rows:
        Path("results").mkdir(exist_ok=True)
        csv_path = Path("results") / f"meteo_temps_reel_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
        with open(csv_path, "x", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\nDétail : {csv_path}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=("record", "fit", "analyze"))
    ap.add_argument("--once", action="store_true")
    args = ap.parse_args()
    OUT.mkdir(exist_ok=True)
    if args.step == "fit":
        fit()
    elif args.step == "analyze":
        analyze()
    else:
        try:
            asyncio.run(record(args.once))
        except KeyboardInterrupt:
            print("arrêt demandé")
