#!/usr/bin/env python3
"""
audit_sol.py - Audit des marchés Polymarket "SOL 15m Up/Down" sur 7 jours (672 créneaux).

Pour chaque créneau ts (multiple de 900 s) :
  - résolution officielle (Gamma API, slug=sol-updown-15m-{ts}, closed=true)
  - strike théorique  = TWAP 60 s Binance SOLUSDT  [ts-60, ts-1]
  - close théorique   = TWAP 60 s Binance SOLUSDT  [ts+840, ts+899]
  - sigma             = écart-type des rendements log 1 s sur [ts-900, ts-1] (par racine de seconde)
  - proba juste à t=14m00 (u=60 s restantes) d'un binaire réglé sur TWAP 60 s :
        TWAP ~ N( S_t , (S_t * sigma)^2 * (u/60)^2 * (u/3) )
  - prix marché "Up" à t=14m00 (Data API v2 /v2/prices-history, as_of=ts+840)
  - edge net après frais taker  fee = coeff * p * (1-p)   (coeff = 0.01 puis 0.07 en stress-test)

Usage :  python audit_sol.py [--slots 672] [--edge 0.03] [--concurrency 10] [--history audit_sol_history.csv]
Détail de chaque exécution : results/audit_sol_results_<date UTC>.csv (un nouveau fichier à chaque fois).
Historique : chaque exécution fusionne ses créneaux dans audit_sol_history.csv (dédoublonnés par ts) et affiche
le test cumulé du biais favori. À lancer au moins une fois tous les 6 jours (l'historique 1 min est limité à ~7 jours).
Variable d'env optionnelle : BINANCE_URL (ex. https://api.binance.us/api/v3/klines si api.binance.com est bloqué).
"""
import argparse
import asyncio
import csv
import json
import math
import os
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from urllib.parse import urlsplit

import aiohttp
import numpy as np

GAMMA_URL = "https://gamma-api.polymarket.com/markets"
PRICES_URL = "https://data-api.polymarket.com/v2/prices-history"   # remplace clob.../prices-history (HTTP 410)
BINANCE_URL = os.environ.get("BINANCE_URL", "https://api.binance.com/api/v3/klines")
SYMBOL = "SOLUSDT"
SLOT = 900          # durée d'un créneau (s)
WINDOW = 60         # fenêtre TWAP (s)
T_EVAL = 840        # t = 14m00 après ts
MAX_STALE = 120     # ancienneté max (s) du dernier prix CLOB utilisé
COEFFS = (0.01, 0.07)
ERRORS = Counter()  # requêtes définitivement échouées, par hôte


# --------------------------------------------------------------------------- réseau
async def get_json(session, sem, url, params, retries=6):
    """GET JSON avec retry/backoff (429, 418, 5xx, erreurs réseau). None si échec définitif."""
    for attempt in range(retries):
        try:
            async with sem, session.get(
                url, params=params, timeout=aiohttp.ClientTimeout(total=30)
            ) as r:
                if r.status == 200:
                    return await r.json(content_type=None)
                if r.status in (418, 429) or r.status >= 500:
                    wait = float(r.headers.get("Retry-After", 2 ** attempt))
                else:
                    break
        except (aiohttp.ClientError, asyncio.TimeoutError):
            wait = 2 ** attempt
        await asyncio.sleep(wait)
    ERRORS[urlsplit(url).netloc] += 1
    return None


async def preflight(session, sem):
    """Vérifie l'accès aux 3 hôtes avant de lancer 2000+ requêtes."""
    checks = {
        "gamma-api.polymarket.com": (GAMMA_URL, {"limit": 1}),
        "data-api.polymarket.com": (PRICES_URL, {"token_id": "0", "as_of": int(time.time())}),
        "binance": (BINANCE_URL, {"symbol": SYMBOL, "interval": "1s", "limit": 1}),
    }
    ok = True
    for name, (url, params) in checks.items():
        try:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=10)) as r:
                print(f"  [preflight] {name:<26} HTTP {r.status}")
                if r.status in (403, 410, 451):
                    ok = False
        except Exception as e:  # noqa: BLE001
            print(f"  [preflight] {name:<26} INJOIGNABLE ({type(e).__name__}: {e})")
            ok = False
    return ok


# --------------------------------------------------------------------------- Binance
async def fetch_binance(session, sem, base, n_seconds):
    """Retourne un tableau float64 de closes 1 s, index i <-> seconde base+i (NaN si trou)."""
    arr = np.full(n_seconds, np.nan)
    starts = list(range(0, n_seconds, 1000))

    async def chunk(off):
        n = min(1000, n_seconds - off)
        params = {
            "symbol": SYMBOL, "interval": "1s", "limit": 1000,
            "startTime": (base + off) * 1000, "endTime": (base + off + n) * 1000 - 1,
        }
        data = await get_json(session, sem, BINANCE_URL, params)
        if data is None:
            return off
        for k in data:
            idx = k[0] // 1000 - base
            if 0 <= idx < n_seconds:
                arr[idx] = float(k[4])
        return None

    failed = [o for o in await asyncio.gather(*(chunk(o) for o in starts)) if o is not None]
    if failed:
        print(f"  [binance] ATTENTION : {len(failed)}/{len(starts)} requêtes échouées, créneaux touchés exclus")
    n_gaps = int(np.isnan(arr).sum())
    # forward-fill des secondes sans trade
    idx = np.where(~np.isnan(arr), np.arange(n_seconds), 0)
    np.maximum.accumulate(idx, out=idx)
    arr = arr[idx]
    for off in failed:                       # une requête ratée n'est PAS une absence de trades : on ne comble pas
        arr[off:off + 1000] = np.nan
    return arr, n_gaps


# --------------------------------------------------------------------------- Polymarket
def _j(x):
    return json.loads(x) if isinstance(x, str) else x


async def fetch_market(session, sem, ts):
    data = await get_json(session, sem, GAMMA_URL, {"slug": f"sol-updown-15m-{ts}", "closed": "true"})
    if not data:
        return None
    m = data[0]
    try:
        outcomes = [str(o) for o in _j(m["outcomes"])]
        prices = [float(p) for p in _j(m["outcomePrices"])]
        tokens = _j(m["clobTokenIds"])
        i_win = int(np.argmax(prices))
        if prices[i_win] < 0.99:          # pas (encore) résolu proprement
            return None
        i_up = [o.lower() for o in outcomes].index("up")
        return {"up_won": i_win == i_up, "up_token": tokens[i_up]}
    except (KeyError, ValueError, TypeError, IndexError):
        return None


async def fetch_price_14m(session, sem, token, ts):
    """Dernier prix 'Up' observé à ts+840 ou avant (Data API v2, paramètre as_of).
    None si absent, trop ancien (> MAX_STALE s) ou agrégat > 60 s (risque de look-ahead)."""
    target = ts + T_EVAL
    d = await get_json(session, sem, PRICES_URL, {"token_id": token, "as_of": target})
    pts = (d or {}).get("data") or []
    if not pts:
        return None
    pt = pts[-1]
    if pt.get("resolution_seconds", 0) > 60 or target - pt["timestamp"] > MAX_STALE:
        return None
    return float(pt["price"])


# --------------------------------------------------------------------------- modèle
def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def fair_prob_up(spot, strike, sigma, u=60.0, twap_elapsed=0.0):
    """P(TWAP_60s >= strike) avec u secondes restantes dans la fenêtre.
    Variance restante : (spot*sigma)^2 * (u/60)^2 * (u/3). À u=60 : (spot*sigma)^2 * 20."""
    var_factor = (u / 60.0) ** 2 * (u / 3.0)
    mean_twap = ((WINDOW - u) / WINDOW) * twap_elapsed + (u / WINDOW) * spot
    sd = spot * sigma * math.sqrt(var_factor)
    if sd <= 0:
        return 1.0 if mean_twap >= strike else 0.0
    return phi((mean_twap - strike) / sd)


def analyse_slot(ts, closes, base):
    i = ts - base
    strike_w, close_w = closes[i - WINDOW:i], closes[i + T_EVAL:i + SLOT]
    prev = closes[i - SLOT:i]
    if (len(close_w) < WINDOW or len(prev) < SLOT or np.isnan(closes[i + T_EVAL - 1])
            or np.isnan(np.concatenate([strike_w, close_w, prev])).any()):
        return None
    rets = np.diff(np.log(prev))
    return {
        "strike": float(strike_w.mean()),
        "close": float(close_w.mean()),
        "spot14": float(closes[i + T_EVAL - 1]),
        "sigma": float(rets.std(ddof=1)),
        "strike_pt": float(closes[i - 1]),        # variante : prix ponctuel (close 1s)
        "close_pt": float(closes[i + SLOT - 1]),
    }


def evaluate(p_fair, p_mkt, up_won, coeff, thr):
    """Meilleur côté (Up ou Down) net de frais taker. Retourne (edge_net, trade|None)."""
    fee = coeff * p_mkt * (1 - p_mkt)     # symétrique : p(1-p) identique pour Up et Down
    edge_up = p_fair - p_mkt - fee
    edge_dn = p_mkt - p_fair - fee
    if edge_up >= edge_dn:
        side, edge, price, win = "Up", edge_up, p_mkt, up_won
    else:
        side, edge, price, win = "Down", edge_dn, 1 - p_mkt, not up_won
    if edge <= thr:
        return edge, None
    return edge, {"side": side, "win": win, "pnl": (1.0 if win else 0.0) - price - fee}


# --------------------------------------------------------------------------- main

# --------------------------------------------------------------------------- historique cumulatif
TRAIN_END_TS = 1797217200       # 2026-12-14 03:00 UTC : fin de la semaine ayant servi à choisir la bande ci-dessous
FAV_BAND = (0.65, 0.92)         # bande de prix du favori, FIGÉE avant le test hors échantillon
TARGET_TRADES = 450             # relevé de 150 à 450 le 15/12/2026 (à 12 trades hors échantillon) : détecte un gain net de 3-4 c
                                # (écart-type ~0.3 par trade ; avec 150 trades seul un gain net d'environ 5 c serait visible)


def merge_history(rows, path):
    old = {}
    if os.path.exists(path):
        with open(path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                try:
                    old[int(float(r["ts"]))] = r
                except (KeyError, ValueError):
                    continue
    for r in rows:
        new = {k: ("" if v is None else v) for k, v in r.items()}
        k = int(new["ts"])
        if k not in old or str(old[k].get("p_mkt", "")) == "" or str(new.get("p_mkt", "")) != "":
            old[k] = new
    keys = sorted({c for r in old.values() for c in r}, key=lambda c: (c != "ts", c))
    tmp = path + ".tmp"                      # écriture puis remplacement : un plantage ne détruit pas l'historique
    with open(tmp, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        for k in sorted(old):
            w.writerow(old[k])
    os.replace(tmp, path)
    return len(old)


def _fav_line(label, q, w, spread=0.0, coeff=0.01):
    n = len(q)
    if n < 3:
        print(f"  {label:<44} n={n} (trop peu)")
        return None
    pnl = w - q - coeff * q * (1 - q) - spread
    se = pnl.std(ddof=1) / np.sqrt(n)
    rng = np.random.default_rng(1)
    lo, hi = np.percentile(rng.choice(pnl, size=(3000, n)).mean(axis=1), [2.5, 97.5])
    z = pnl.mean() / se if se > 0 else float("nan")
    print(f"  {label:<44} n={n:4d} | prix {q.mean():.3f} | win {w.mean():.3f} | "
          f"PnL/share {pnl.mean():+.4f} ± {se:.4f} (z={z:+.1f}) | IC95 [{lo:+.3f}, {hi:+.3f}]")
    return lo


def report_history(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return
    ts = np.array([int(float(r["ts"])) for r in rows])
    up = np.array([str(r["poly_up"]).strip().lower() in ("1", "true") for r in rows]).astype(float)
    mt = np.array([str(r.get("match", "")).strip().lower() in ("1", "true") for r in rows])
    pm = np.array([float(r["p_mkt"]) if str(r.get("p_mkt", "")) not in ("", "nan") else np.nan for r in rows])
    d = lambda t: datetime.fromtimestamp(int(t), timezone.utc).strftime("%Y-%m-%d")
    oos = ts >= TRAIN_END_TS
    print("\n" + "=" * 70)
    print(f"HISTORIQUE CUMULÉ ({path})")
    print("=" * 70)
    print(f"Créneaux : {len(ts)} ({d(ts.min())} -> {d(ts.max())}) | hors échantillon (après le 14/12 03:00 UTC) : "
          f"{int(oos.sum())} soit ~{oos.sum() / 96:.1f} jours")
    print(f"Concordance TWAP Binance / Polymarket (tout l'historique) : {mt.mean() * 100:.2f} %")
    ok = ~np.isnan(pm) & (pm > 0) & (pm < 1)
    q = np.where(pm >= 0.5, pm, 1 - pm)
    w = np.where(pm >= 0.5, up, 1 - up)
    band = ok & (q >= FAV_BAND[0]) & (q <= FAV_BAND[1])
    print(f"\nTest FAVORI à t=14m00 : acheter le côté favori si son prix est dans [{FAV_BAND[0]}, {FAV_BAND[1]}] (frais 0.01)")
    print("RÈGLE FIXÉE D'AVANCE : conclure seulement à partir de ~%d trades hors échantillon ; l'edge n'est candidat que si la\n"
          "borne basse de l'IC95 reste > 0 avec un spread de 2 c. Sinon on abandonne la piste." % TARGET_TRADES)
    _fav_line("Tout l'historique (biaisé : inclut la semaine d'origine)", q[band], w[band])
    m = band & oos
    for s in (0.0, 0.01, 0.02):
        lo = _fav_line(f"HORS ÉCHANTILLON, spread {s:.2f}", q[m], w[m], s)
    n_oos_slots = int((ok & oos).sum())
    n_tr = int(m.sum())
    if n_oos_slots:
        rate = n_tr / n_oos_slots
        left = max(TARGET_TRADES - n_tr, 0)
        print(f"\nAvancement : {n_tr}/{TARGET_TRADES} trades hors échantillon" +
              (f" (≈ {left / (rate * 96):.0f} jours restants au rythme actuel)" if left and rate > 0 else " -> seuil atteint, lis le verdict ci-dessus"))
    else:
        print("\nAvancement : aucun créneau hors échantillon pour l'instant (relance dans quelques jours).")


async def main(args):
    now = int(time.time())
    last_ts = ((now - SLOT - 120) // SLOT) * SLOT       # dernier créneau clos depuis > 2 min
    slots = [last_ts - k * SLOT for k in range(args.slots)][::-1]
    base = slots[0] - SLOT
    n_sec = (slots[-1] + SLOT) - base
    print(f"Période : {datetime.fromtimestamp(slots[0], timezone.utc):%Y-%m-%d %H:%M} -> "
          f"{datetime.fromtimestamp(slots[-1] + SLOT, timezone.utc):%Y-%m-%d %H:%M} UTC ({len(slots)} créneaux)")

    sem = asyncio.Semaphore(args.concurrency)
    async with aiohttp.ClientSession(headers={"User-Agent": "audit_sol/1.0"}) as session:
        if not await preflight(session, sem):
            print("\nERREUR : au moins un hôte est injoignable/bloqué depuis cet environnement. Arrêt.")
            return 2

        print("Téléchargement Binance 1s ...")
        closes, n_gaps = await fetch_binance(session, sem, base, n_sec)
        print(f"  {n_sec} secondes, {n_gaps} trous forward-fillés")

        print("Marchés Polymarket (résolutions) ...")
        markets = await asyncio.gather(*(fetch_market(session, sem, ts) for ts in slots))

        print("Historique de prix CLOB à t=14m00 ...")
        async def px(ts, m):
            return await fetch_price_14m(session, sem, m["up_token"], ts) if m else None
        prices = await asyncio.gather(*(px(ts, m) for ts, m in zip(slots, markets)))

    rows, n_market, n_conc, n_conc_pt, mism = [], 0, 0, 0, []
    stats = {c: {"edge_gt": 0, "trades": [], "n": 0} for c in COEFFS}
    for ts, m, p_mkt in zip(slots, markets, prices):
        if m is None:
            continue
        n_market += 1
        a = analyse_slot(ts, closes, base)
        if a is None:
            continue
        bin_up = a["close"] >= a["strike"]               # égalité => Up
        match = bin_up == m["up_won"]
        n_conc += match
        bin_up_pt = a["close_pt"] >= a["strike_pt"]
        n_conc_pt += bin_up_pt == m["up_won"]
        if not match:
            mism.append((ts, a["strike"], a["close"], m["up_won"]))
        p_fair = fair_prob_up(a["spot14"], a["strike"], a["sigma"])
        row = {"ts": ts, "utc": datetime.fromtimestamp(ts, timezone.utc).isoformat(), **a,
               "binance_up": bin_up, "poly_up": m["up_won"], "match": match,
               "p_fair": p_fair, "p_mkt": p_mkt}
        if p_mkt is not None and 0 < p_mkt < 1:
            for c in COEFFS:
                edge, trade = evaluate(p_fair, p_mkt, m["up_won"], c, args.edge)
                row[f"edge_net_{c}"] = edge
                stats[c]["n"] += 1
                stats[c]["edge_gt"] += edge > args.edge
                if trade:
                    stats[c]["trades"].append(trade)
        rows.append(row)

    n_ok = len(rows)
    out = os.path.join("results", f"audit_sol_results_{datetime.now(timezone.utc):%Y%m%d_%H%M%S}.csv")
    if rows:
        os.makedirs("results", exist_ok=True)
        keys = sorted({k for r in rows for k in r}, key=lambda k: (k != "ts", k))
        with open(out, "x", newline="", encoding="utf-8") as f:       # "x" : jamais d'écrasement
            w = csv.DictWriter(f, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)

    print("\n" + "=" * 70)
    print(f"Créneaux demandés            : {len(slots)}")
    print(f"Marchés résolus trouvés      : {n_market}")
    print(f"Avec données Binance complètes: {n_ok}")
    print(f"Marchés absents / non résolus : {len(slots) - n_market}")
    print(f"Sans prix t=14m (marché ok)   : {sum(m is not None and p is None for m, p in zip(markets, prices))}")
    print(f"Requêtes échouées par hôte    : {dict(ERRORS) if ERRORS else 'aucune'}")
    if n_ok:
        print(f"\n[1] Concordance TWAP Binance vs résolution Polymarket : "
              f"{n_conc}/{n_ok} = {100 * n_conc / n_ok:.2f} %")
        print(f"    Variante prix ponctuel (close 1s à ts-1 vs ts+899) : "
              f"{n_conc_pt}/{n_ok} = {100 * n_conc_pt / n_ok:.2f} %")
        for ts, k, c, up in mism[:10]:
            print(f"    écart {datetime.fromtimestamp(ts, timezone.utc):%m-%d %H:%M} "
                  f"strike={k:.4f} close={c:.4f} (Δ={c - k:+.4f}) Polymarket={'Up' if up else 'Down'}")
        if len(mism) > 10:
            print(f"    ... {len(mism) - 10} autres (voir {out})")
    for c in COEFFS:
        s, t = stats[c], stats[c]["trades"]
        tag = "base" if c == COEFFS[0] else "stress-test"
        print(f"\n[2-3] Frais coeff={c} ({tag}) - créneaux avec prix t=14m : {s['n']}")
        print(f"    Créneaux avec edge net > {args.edge * 100:.0f}c : {s['edge_gt']}")
        if t:
            wins = sum(x["win"] for x in t)
            pnl = np.array([x["pnl"] for x in t])
            print(f"    Win rate : {wins}/{len(t)} = {100 * wins / len(t):.2f} %")
            print(f"    PnL théorique / share : moyen {pnl.mean():+.4f} $  | total {pnl.sum():+.2f} $  "
                  f"| écart-type {pnl.std(ddof=1) if len(t) > 1 else 0:.3f}")
        else:
            print("    Aucun trade au-dessus du seuil.")
    if rows:
        print(f"\nDétail par créneau : {out}")
        n_hist = merge_history(rows, args.history)
        print(f"Historique mis à jour : {args.history} ({n_hist} créneaux au total)")
        report_history(args.history)
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slots", type=int, default=672)
    ap.add_argument("--edge", type=float, default=0.03)
    ap.add_argument("--concurrency", type=int, default=10)
    ap.add_argument("--history", default="audit_sol_history.csv")
    sys.exit(asyncio.run(main(ap.parse_args())))
