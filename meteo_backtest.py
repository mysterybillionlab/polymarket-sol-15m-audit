#!/usr/bin/env python3
"""
meteo_backtest.py - Règle figée : regle_meteo_backtest_2026-12-15.md. Lecture seule, aucun ordre.

Usage :  python meteo_backtest.py download   (reprenable après une coupure ; environ 1 h)
         python meteo_backtest.py analyze    (écrit results/meteo_backtest_<horodatage>.csv)

Sorties dans data_meteo_bt/ : events.jsonl (une ligne par jour D), forecasts.json, prices.jsonl.
Prévisions : Open-Meteo Previous Runs API (CC BY 4.0, usage non commercial).
"""
import asyncio
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import aiohttp
import numpy as np

import calibration_marches as cm
import meteo_temps_reel as mt

OUT = Path("data_meteo_bt")
STATIONS = Path("data_meteo") / "stations.json"
D0, D1, CUT = date(2026, 10, 25), date(2026, 12, 14), date(2026, 11, 19)
PREV = "https://previous-runs-api.open-meteo.com/v1/forecast"
MODELS = ("ecmwf_ifs025", "gfs_seamless", "icon_seamless")
MAX_AGE = 6 * 3600
HALF_SPREADS = (0.02, 0.0, 0.01, 0.04)          # le premier est le spread décisif
MARGIN, ASK_RANGE, FEE_RATE = 0.05, (0.02, 0.98), 0.01
DECISIVE_BETS, DECISIVE_DATES = 250, 8


def log(msg):
    print(f"{datetime.now(timezone.utc):%H:%M:%S} {msg}", flush=True)


def read_jsonl(path):
    rows = []
    if path.exists():
        for text in path.read_text(encoding="utf-8").splitlines():
            try:
                rows.append(json.loads(text))
            except ValueError:
                continue
    return rows


# --------------------------------------------------------------------------- téléchargement
async def list_day(session, pacer, day):
    base = {"closed": "true", "limit": 100, "include_tag": "true",
            "end_date_min": f"{day}T11:59:00Z", "end_date_max": f"{day}T12:01:00Z"}
    out, cursor, seen = [], None, set()
    while True:
        d = await cm.get_json(session, pacer, cm.GAMMA, {**base, "after_cursor": cursor} if cursor else base)
        if d is None:
            return None
        new = [m for m in d.get("markets", []) if m["id"] not in seen]
        seen.update(m["id"] for m in new)
        out += [m for m in new if (m.get("slug") or "").startswith("highest-temperature-in-")]
        cursor = d.get("next_cursor")
        if not cursor or not new:
            return out


def winner_index(bins):
    pays = []
    for b in bins:
        op = b.get("op")
        if not op or len(op) != 2 or abs(op[0] + op[1] - 1) > 0.01 or min(abs(op[0]), abs(op[0] - 1)) > 0.01:
            return None
        pays.append(op[0])
    wins = [i for i, p in enumerate(pays) if p >= 0.99]
    return wins[0] if len(wins) == 1 else None


async def download_events(session, pacer):
    path = OUT / "events.jsonl"
    done = {r["day"] for r in read_jsonl(path)}
    day, skipped_all = D0, Counter()
    while day <= D1:
        if day.isoformat() not in done:
            markets = await list_day(session, pacer, day)
            if markets is None:
                log(f"{day} : liste incomplète, jour repris au prochain lancement")
            else:
                events, skipped = mt.group_events(markets, False)
                rows = []
                for e in events.values():
                    w = winner_index(e["bins"])
                    if w is None:
                        skipped["résultat ambigu"] += 1
                        continue
                    rows.append({"ev": e["ev"], "city": e["city"], "date": e["date"].isoformat(), "station": e["station"],
                                 "unit": e["unit"], "created": max(b["created"] or 0 for b in e["bins"]), "winner": w,
                                 "bins": [{k: b[k] for k in ("id", "lo", "hi", "tokens")} for b in e["bins"]]})
                with open(path, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"day": day.isoformat(), "events": rows, "skipped": dict(skipped)}) + "\n")
                skipped_all.update(skipped)
                log(f"{day} : {len(rows)} événements, écartés {dict(skipped) or 'aucun'}")
        day += timedelta(days=1)
    return skipped_all


def daily_max(h, key):
    by_day = defaultdict(list)
    for t, v in zip(h["time"], h[key]):
        by_day[t[:10]].append(v)
    return {d: max(v) for d, v in by_day.items() if len(v) == 24 and all(x is not None for x in v)}


async def download_forecasts(session, pacer, stations, icaos):
    path = OUT / "forecasts.json"
    fc = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for icao in sorted(icaos):
        st = stations.get(icao)
        if not st:
            continue
        fc.setdefault(icao, {})
        for model in MODELS:
            if fc[icao].get(model):
                continue
            d = await cm.get_json(session, pacer, PREV, {
                "latitude": st["lat"], "longitude": st["lon"], "models": model, "timezone": "auto",
                "hourly": "temperature_2m_previous_day1,temperature_2m_previous_day2",
                "start_date": (D0 - timedelta(days=1)).isoformat(), "end_date": D1.isoformat()})
            if not d or "hourly" not in d:
                log(f"prévision absente : {icao} {model}")
                continue
            m1, m2 = daily_max(d["hourly"], "temperature_2m_previous_day1"), daily_max(d["hourly"], "temperature_2m_previous_day2")
            fc[icao][model] = {day: {"1": m1[day], "2": m2[day]} for day in m1 if day in m2}
        path.write_text(json.dumps(fc), encoding="utf-8")
    return fc


def x_of(fc, e, n, models=MODELS):
    d = fc.get(e["station"], {})
    vals = []
    for m in models:
        v = d.get(m, {}).get(e["date"])
        if v is None:
            return None
        vals.append(v[str(n)])
    return float(np.mean(vals))


def t_dec_of(e, stations):
    return int(mt.decision_time(date.fromisoformat(e["date"]), stations[e["station"]]["off"]))


def plan_prices(events, fc, stations):
    todo, skipped = {}, Counter()
    for e in events:
        if e["station"] not in stations:
            skipped["station inconnue"] += 1
            continue
        xs = [x_of(fc, e, n) for n in (1, 2)]
        if None in xs:
            skipped["prévision incomplète"] += 1
            continue
        t = t_dec_of(e, stations)
        if e["created"] > t:
            skipped["créé après T_dec"] += 1
            continue
        thr = mt.thresholds_c([(b["lo"], b["hi"]) for b in e["bins"]], e["unit"])
        idx = [int(np.searchsorted(thr, x)) for x in xs]
        for k in range(max(0, min(idx) - 2), min(10, max(idx) + 2) + 1):
            todo[e["bins"][k]["tokens"][0]] = t
    return todo, skipped


async def download_prices(session, pacer, todo):
    path = OUT / "prices.jsonl"
    have = {r["tok"] for r in read_jsonl(path)}
    queue = [(tok, t) for tok, t in todo.items() if tok not in have]
    log(f"prix à télécharger : {len(queue)} (déjà faits : {len(have)})")
    lock, count = asyncio.Lock(), [0, 0]

    async def worker(f):
        while queue:
            tok, t = queue.pop()
            d = await cm.get_json(session, pacer, cm.PRICES, {"token_id": tok, "as_of": t})
            if d is None:
                count[1] += 1
                continue
            rec = {"tok": tok, "t": t, "p": None}
            for pt in reversed(d.get("data") or []):
                end = pt["timestamp"] + pt.get("resolution_seconds", 0)
                if end <= t:
                    if t - end <= MAX_AGE:
                        rec.update(p=float(pt["price"]), age=t - end, res=pt.get("resolution_seconds"))
                    break
            async with lock:
                f.write(json.dumps(rec) + "\n")
                f.flush()
                count[0] += 1
                if count[0] % 500 == 0:
                    log(f"  {count[0]} prix téléchargés, {len(queue)} restants, échecs {count[1]}, erreurs {dict(cm.ERRORS) or 'aucune'}")

    with open(path, "a", encoding="utf-8") as f:
        await asyncio.gather(*(worker(f) for _ in range(6)))
    log(f"prix terminés : {count[0]} écrits, {count[1]} échecs (repris au prochain lancement) | erreurs {dict(cm.ERRORS) or 'aucune'}")


async def download():
    OUT.mkdir(exist_ok=True)
    if not STATIONS.exists():
        sys.exit("data_meteo/stations.json manquant : lancer d'abord meteo_temps_reel.py record --once.")
    stations = json.loads(STATIONS.read_text(encoding="utf-8"))
    mt.keep_awake(True)
    try:
        async with aiohttp.ClientSession(headers={"Accept": "application/json", "User-Agent": "research-client"}) as session:
            gamma_pacer, weather_pacer, price_pacer = cm.Pacer(cm.PACE_S), cm.Pacer(0.4), cm.Pacer(cm.PACE_S)
            skipped = await download_events(session, gamma_pacer)
            events = [e for r in read_jsonl(OUT / "events.jsonl") for e in r["events"]]
            log(f"événements : {len(events)} | écartés au listing {dict(skipped) or 'rien de nouveau'}")
            fc = await download_forecasts(session, weather_pacer, stations, {e["station"] for e in events})
            todo, skipped = plan_prices(events, fc, stations)
            log(f"événements retenus : {len({t for t in todo})} jetons | écartés {dict(skipped) or 'aucun'}")
            await download_prices(session, price_pacer, todo)
    finally:
        mt.keep_awake(False)


# --------------------------------------------------------------------------- analyse
def center_c(e):
    b = e["bins"][e["winner"]]
    if b["lo"] is None or b["hi"] is None:
        return None
    c = (b["lo"] + b["hi"]) / 2
    return c if e["unit"] == "c" else (c - 32.0) / 1.8


def fit_models(train, x_of_event):
    """Renvoie {'A': (b, sigma), 'B': (b_station, b_global, sigma)} ajustés sur les événements d'ajustement."""
    rows = [(x_of_event(e), mt.thresholds_c([(b["lo"], b["hi"]) for b in e["bins"]], e["unit"]), e["winner"], e) for e in train]
    rows = [r for r in rows if r[0] is not None]

    def loglik(bs, sg, per_event_b=None):
        total = np.zeros(len(sg))
        for i, (x, thr, w, _) in enumerate(rows):
            b = bs if per_event_b is None else np.full(len(sg), per_event_b[i])
            total +=np.log(np.maximum(mt.bin_probs([x], thr, b, sg)[:, w], 1e-6))
        return total

    gb, gs = np.meshgrid(np.arange(-3.0, 3.01, 0.25), np.arange(0.3, 4.01, 0.25))
    ll = loglik(gb.ravel(), gs.ravel())
    b0, s0 = gb.ravel()[ll.argmax()], gs.ravel()[ll.argmax()]
    gb, gs = np.meshgrid(np.arange(b0 - 0.25, b0 + 0.251, 0.05), np.arange(max(0.3, s0 - 0.25), s0 + 0.251, 0.05))
    ll = loglik(gb.ravel(), gs.ravel())
    model_a = (float(gb.ravel()[ll.argmax()]), float(gs.ravel()[ll.argmax()]))

    resid = defaultdict(list)
    for x, _, _, e in rows:
        c = center_c(e)
        if c is not None:
            resid[e["station"]].append(c - x)
    b_global = float(np.mean([r for v in resid.values() for r in v]))
    b_st = {s: (len(v) / (len(v) + 10.0)) * float(np.mean(v)) + (1 - len(v) / (len(v) + 10.0)) * b_global for s, v in resid.items()}
    sg = np.arange(0.3, 4.01, 0.05)
    ll = loglik(None, sg, per_event_b=[b_st.get(e["station"], b_global) for _, _, _, e in rows])
    return {"A": model_a, "B": (b_st, b_global, float(sg[ll.argmax()])), "n": len(rows)}


def event_probs(e, x, model, params):
    thr = mt.thresholds_c([(b["lo"], b["hi"]) for b in e["bins"]], e["unit"])
    if model == "A":
        b, sigma = params["A"]
    else:
        b_st, b_global, sigma = params["B"]
        b = b_st.get(e["station"], b_global)
    return mt.bin_probs([x], thr, b, sigma)[0]


def make_bets(events, x_of_event, model, params, prices, stations, half_spread, margin=MARGIN):
    bets = []
    for e in events:
        x = x_of_event(e)
        if x is None or e["station"] not in stations:
            continue
        probs = event_probs(e, x, model, params)
        best = None
        for k, b in enumerate(e["bins"]):
            rec = prices.get(b["tokens"][0])
            if not rec or rec["p"] is None:
                continue
            for side, (q, ask) in enumerate(((probs[k], rec["p"] + half_spread), (1 - probs[k], (1 - rec["p"]) + half_spread))):
                if not ASK_RANGE[0] <= ask <= ASK_RANGE[1]:
                    continue
                fee = mt.fee(ask, FEE_RATE, 1.0)
                edge = q - ask - fee
                if best is None or edge > best["edge"]:
                    pay = float((k == e["winner"]) if side == 0 else (k != e["winner"]))
                    best = {"edge": edge, "ask": ask, "pay": pay, "pnl": pay - ask - fee}
        if best and best["edge"] >= margin:
            bets.append({"ev": e["ev"], "date": e["date"], "t": t_dec_of(e, stations), "ask": best["ask"], "pay": best["pay"],
                         "pnl": best["pnl"]})
    return bets


def show(name, bets, decides=False):
    if len(bets) < 5:
        print(f"  {name:<44} {len(bets)} paris : trop peu")
        return None
    s = mt.stats(bets)
    ready = s["n"] >= DECISIVE_BETS and s["dates"] >= DECISIVE_DATES
    verdict = "descriptif"
    if decides:
        verdict = ("à confirmer en temps réel" if s["low"] > 0 and min(s["half1"], s["half2"]) > 0 else "abandon") if ready \
            else "insuffisant (moins de 250 paris ou 8 jours)"
    print(f"  {name:<44} n={s['n']:>4} jours={s['dates']:>2} | achat {s['price']:.3f} gagne {s['win']:.3f} | gain/share "
          f"{s['pnl']:+.4f} (±{s['se']:.4f}) | borne basse {s['low']:+.4f} (événements {s['low_ev']:+.4f}, jours {s['low_day']:+.4f}) "
          f"| moitiés {s['half1']:+.1f} / {s['half2']:+.1f} $ -> {verdict}")
    return {"groupe": name, **s, "verdict": verdict}


def analyze():
    stations = json.loads(STATIONS.read_text(encoding="utf-8"))
    events = [e for r in read_jsonl(OUT / "events.jsonl") for e in r["events"]]
    fc = json.loads((OUT / "forecasts.json").read_text(encoding="utf-8"))
    prices = {r["tok"]: r for r in read_jsonl(OUT / "prices.jsonl")}
    train = [e for e in events if date.fromisoformat(e["date"]) <= CUT]
    test = [e for e in events if date.fromisoformat(e["date"]) > CUT]
    valid = sum(1 for r in prices.values() if r["p"] is not None)
    print(f"événements : {len(events)} (ajustement {len(train)}, confirmation {len(test)}) | prix : {len(prices)} dont "
          f"{valid} valides ({valid / max(1, len(prices)):.0%}) | erreurs : {dict(cm.ERRORS) or 'aucune'}")
    rows = []
    params = {}
    for n in (2, 1):
        fx = lambda e, n=n: x_of(fc, e, n)
        params[n] = fit_models(train, fx)
        a = params[n]["A"]
        b_st, b_g, sg = params[n]["B"]
        vals = np.array(list(b_st.values()))
        print(f"\nvariante N={n} ({params[n]['n']} événements d'ajustement) : modèle A b={a[0]:+.2f} sigma={a[1]:.2f} | "
              f"modèle B sigma={sg:.2f}, biais global {b_g:+.2f}, biais par station de {vals.min():+.2f} à {vals.max():+.2f} °C")
        err = [center_c(e) - fx(e) for e in test if fx(e) is not None and center_c(e) is not None]
        print(f"  erreur de prévision en confirmation (centre de la tranche gagnante - x) : moyenne {np.mean(err):+.2f}, "
              f"écart type {np.std(err):.2f} °C ({len(err)} événements)")
    print("\nRÉSULTATS (confirmation, D du 20/11 au 14/12 ; prix d'achat = dernier prix + spread supposé)")
    fx2, fx1 = (lambda e: x_of(fc, e, 2)), (lambda e: x_of(fc, e, 1))
    for hs in HALF_SPREADS:
        label = f" spread {hs:.2f}"
        decides = hs == HALF_SPREADS[0]
        for model, n, fx, name in (("B", 2, fx2, "B N=2"), ("B", 1, fx1, "B N=1"), ("A", 2, fx2, "A N=2"), ("A", 1, fx1, "A N=1")):
            if hs != HALF_SPREADS[0] and (model, n) != ("B", 2):
                continue
            r = show(f"{name}{label}" + (" (DÉCISIF)" if decides and (model, n) == ("B", 2) else ""),
                     make_bets(test, fx, model, params[n], prices, stations, hs), decides and (model, n) == ("B", 2))
            if r:
                rows.append(r)
    print("\nEn échantillon (ajustement, D du 25/10 au 19/11) : B N=2 spread 0,02")
    r = show("B N=2 en échantillon", make_bets(train, fx2, "B", params[2], prices, stations, 0.02))
    if r:
        rows.append(r)
    print("\nChaque modèle de prévision seul (B refit non refait : paramètres de la moyenne, N=2, spread 0,02)")
    for m in MODELS:
        fm = lambda e, m=m: x_of(fc, e, 2, (m,))
        r = show(f"{m} seul", make_bets(test, fm, "B", params[2], prices, stations, 0.02))
        if r:
            rows.append(r)
    top = [0, 0, 0]
    for e in test:
        x = fx2(e)
        recs = [prices.get(b["tokens"][0]) for b in e["bins"]]
        got = [k for k, r in enumerate(recs) if r and r["p"] is not None]
        if x is None or e["winner"] not in got or len(got) < 3:
            continue
        probs = event_probs(e, x, "B", params[2])
        top[0] += 1
        top[1] += max(got, key=lambda k: recs[k]["p"]) == e["winner"]
        top[2] += max(got, key=lambda k: probs[k]) == e["winner"]
    if top[0]:
        print(f"\nTranche gagnante parmi les tranches téléchargées ({top[0]} événements où elle est présente) : le marché choisit "
              f"la bonne dans {top[1] / top[0]:.1%} des cas, le modèle B (N=2) dans {top[2] / top[0]:.1%}")
    if rows:
        Path("results").mkdir(exist_ok=True)
        path = Path("results") / f"meteo_backtest_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv"
        with open(path, "x", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(f"\nDétail : {path}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2 or sys.argv[1] not in ("download", "analyze"):
        sys.exit(__doc__)
    if sys.argv[1] == "download":
        asyncio.run(download())
    else:
        analyze()
