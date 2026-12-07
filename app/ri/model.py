"""Consensus scoring model.

Every venue v has one latent quality theta_v ~ N(0, 1) (0 = a typical venue in the city,
1 = one standard deviation better). Each rating signal p (Google, Tripadvisor, Wolt,
foodora, Tripadvisor's food/service/value/atmosphere sub-scores) is modelled as

    y_pv = a_p + b_p * theta_v + noise,   noise ~ N(0, e_pv + delta_p^2)

a_p, b_p   platform calibration: where the platform's "typical" sits and how many of its
           rating points one SD of real quality is worth (fixes "4.5 on Tripadvisor is
           rarer than 4.5 on Google").
e_pv       sampling noise of the average: within-venue star variance / number of reviews
           (shrinks with more reviews = platform size per venue).
delta_p    platform-specific disagreement that more reviews cannot remove (delivery-only
           experience, tourist mix, platform bias). It caps how much a single platform
           can dominate, however many reviews it has.

a, b, delta are fitted by EM on the venues that appear on several platforms (empirical
Bayes). The posterior for theta is a precision-weighted average of the calibrated
signals plus the prior, which is exactly a Bayesian average: few reviews -> pulled to
the typical venue. A Huber step down-weights a signal that disagrees strongly with the
rest (possible manipulation or a stale listing) and records it as a flag.
"""
from __future__ import annotations

import math

import numpy as np

OVERALL = ["google", "tripadvisor", "wolt", "foodora"]
ASPECTS = ["ta_food", "ta_service", "ta_value", "ta_atmosphere"]
SIGNALS = OVERALL + ASPECTS
ROUND_VAR = {5: 0.1 ** 2 / 12, 10: 0.1 ** 2 / 12}  # displayed averages are rounded to 0.1
HIST_SHRINK_K = 10  # pseudo-reviews pulling a venue's own star variance to the platform's
HUBER_C = 2.5
MIN_DELTA_RATIO = 0.3   # delta_p >= 0.3 * b_p: no platform explains more than ~92% of quality
PERFECT_P = 0.02        # binomial tail below which "too few low ratings" is flagged
PERFECT_WEIGHT = 0.4    # evidence weight kept for such a listing

# How much each signal counts toward each ranking lens (multiplies its precision).
LENS_WEIGHTS = {
    "overall":    {"google": 1, "tripadvisor": 1, "wolt": 1, "foodora": 1},
    "food":       {"google": 1, "tripadvisor": 0.5, "wolt": 1.5, "foodora": 1.5, "ta_food": 2},
    "service":    {"google": 1, "tripadvisor": 1, "wolt": 0.3, "foodora": 0.3, "ta_service": 2},
    "value":      {"google": 0.7, "tripadvisor": 0.7, "wolt": 0.7, "foodora": 0.7, "ta_value": 2},
    "atmosphere": {"google": 1, "tripadvisor": 1, "ta_atmosphere": 2},
}


def hist_stats(hist):
    n = sum(hist)
    if not n:
        return None
    mean = sum((k + 1) * c for k, c in enumerate(hist)) / n
    var = sum(((k + 1) - mean) ** 2 * c for k, c in enumerate(hist)) / n
    return n, mean, var


def build_signals(venue: dict, pools: dict) -> dict:
    """venue['obs'][platform] -> {signal: (y, e, n)} using platform pooled variances."""
    out = {}
    for p in OVERALL:
        o = venue["obs"].get(p)
        if not o or not o.get("rating") or not o.get("count"):
            continue
        n, y, rv = o["count"], float(o["rating"]), ROUND_VAR[o.get("scale", 5)]
        s2 = pools.get(p, {}).get("s2")
        hs = hist_stats(o["hist"]) if o.get("hist") else None
        if hs and hs[0] >= 0.8 * n:
            n, y, var_h = hs
            rv = 0.0
            s2 = (n * var_h + HIST_SHRINK_K * (s2 or var_h)) / (n + HIST_SHRINK_K)
        if s2 is None:
            continue
        out[p] = (y, s2 / n + rv, n)
    ta = venue["obs"].get("tripadvisor")
    if ta and ta.get("aspects") and ta.get("count"):
        s2 = pools.get("tripadvisor", {}).get("s2", 1.0)
        n_eff = max(1.0, 0.35 * ta["count"])  # only part of reviewers rate sub-aspects
        for a in ("food", "service", "value", "atmosphere"):
            if ta["aspects"].get(a):
                out["ta_" + a] = (float(ta["aspects"][a]), s2 / n_eff + ROUND_VAR[5], n_eff)
    return out


def pooled_within_var(venues: list[dict], platform: str) -> dict:
    """Within-venue rating variance for a platform.

    With star histograms (Google, Tripadvisor) it is measured directly. Without them
    (Wolt, foodora) it is estimated by method of moments: across venues,
    E[(y - mu)^2] = tau^2 + s^2 / n, so regressing squared deviations on 1/n gives the
    between-venue variance tau^2 (intercept) and within-venue variance s^2 (slope).
    """
    ys, ns, vs = [], [], []
    for v in venues:
        o = v["obs"].get(platform)
        if not o or not o.get("rating") or not o.get("count"):
            continue
        ys.append(float(o["rating"]))
        ns.append(o["count"])
        if o.get("hist"):
            hs = hist_stats(o["hist"])
            if hs:
                vs.append((hs[0], hs[2]))
    if len(ys) < 5:
        return {}
    ys, ns = np.array(ys), np.array(ns, float)
    if vs:
        tot = sum(n for n, _ in vs)
        s2 = sum(n * var for n, var in vs) / tot
        return {"s2": float(s2), "method": "histograms"}
    w = ns / (ns + 5)
    mu = float(np.sum(w * ys) / np.sum(w))
    d2 = (ys - mu) ** 2
    X = np.column_stack([np.ones_like(ns), 1 / ns])
    W = np.sqrt(np.minimum(ns, 200))[:, None]
    coef, *_ = np.linalg.lstsq(X * W, d2 * W[:, 0], rcond=None)
    tau2, s2 = coef
    scale = 10 if platform == "wolt" else 5
    fallback = 1.0 if scale == 5 else 4.0
    if not (s2 > 0) or s2 > fallback * 4:
        return {"s2": fallback, "method": "fallback"}
    return {"s2": float(s2), "tau2_mom": float(max(tau2, 0)), "method": "moments"}


DELIVERY = ("wolt", "foodora")


def _terms(sig: dict, params: dict, mult: dict | None = None, robust: dict | None = None,
           skip: str | None = None) -> list:
    """Evidence per signal as (platform, implied theta, precision).

    Wolt and foodora share a lean of their own (both rate delivered food: in Trondheim they
    agree with each other at r = 0.64 but with Google only at 0.36), so their errors are
    correlated (params["_delivery_rho"]). They are combined by generalised least squares:
    two delivery ratings count for less than two independent witnesses."""
    out, block = [], []
    rho = params.get("_delivery_rho") or 0.0
    for p, (y, e, _n) in sig.items():
        if p == skip or p not in params or p.startswith("_"):
            continue
        a, b, d2 = params[p]["a"], params[p]["b"], params[p]["delta2"]
        u = (mult.get(p, 0.0) if mult is not None else 1.0) * (robust or {}).get(p, 1.0)
        if u <= 0:
            continue
        z, noise, lean = (y - a) / b, e / (b * b) / u, d2 / (b * b) / u
        if rho > 0 and p in DELIVERY:
            block.append((p, z, noise, lean))
        else:
            out.append((p, z, 1.0 / (noise + lean)))
    if len(block) == 1:
        p, z, noise, lean = block[0]
        out.append((p, z, 1.0 / (noise + lean)))
    elif len(block) == 2:
        (p1, z1, n1, l1), (p2, z2, n2, l2) = block
        v1, v2, c = n1 + l1, n2 + l2, rho * math.sqrt(l1 * l2)
        w1 = max(0.0, min(1.0, (v2 - c) / (v1 + v2 - 2 * c)))
        w2 = 1.0 - w1
        var = w1 * w1 * v1 + w2 * w2 * v2 + 2 * w1 * w2 * c
        out += [(p1, z1, w1 / var), (p2, z2, w2 / var)]
    return out


def _posterior(sig: dict, params: dict, mult: dict | None = None, robust: dict | None = None,
               skip: str | None = None):
    prec, num = 1.0, 0.0
    for _p, z, pi in _terms(sig, params, mult, robust, skip):
        prec += pi
        num += pi * z
    return num / prec, 1.0 / prec


def delivery_rho(sigs: list, params: dict) -> float:
    """Correlation of the Wolt and foodora leans, from places also rated on Google/Tripadvisor.

    With t = the estimate from the other platforms, cov(z_wolt - t, z_foodora - t) equals the
    shared lean plus var(t); subtract var(t) and scale by the two lean SDs."""
    if not all(p in params for p in DELIVERY):
        return 0.0
    lw = params["wolt"]["delta2"] / params["wolt"]["b"] ** 2
    lf = params["foodora"]["delta2"] / params["foodora"]["b"] ** 2
    prods, vts = [], []
    for s in sigs:
        if not all(p in s for p in DELIVERY):
            continue
        other = [t for t in _terms({k: v for k, v in s.items() if k in ("google", "tripadvisor")}, params)]
        prec = sum(pi for _p, _z, pi in other)
        if prec < 4:           # needs a well-measured reference (sd under 0.5)
            continue
        t = sum(pi * z for _p, z, pi in other) / prec
        zw = (s["wolt"][0] - params["wolt"]["a"]) / params["wolt"]["b"]
        zf = (s["foodora"][0] - params["foodora"]["a"]) / params["foodora"]["b"]
        prods.append((zw - t) * (zf - t))
        vts.append(1.0 / prec)
    if len(prods) < 20:
        return 0.0
    rho = (float(np.mean(prods)) - float(np.mean(vts))) / math.sqrt(lw * lf)
    return float(min(0.9, max(0.0, rho)))


def fit(venues: list[dict], iters: int = 3000, log=print) -> dict:
    pools = {p: pooled_within_var(venues, p) for p in OVERALL}
    sigs = [build_signals(v, pools) for v in venues]
    params = {}
    # init each signal by its weighted mean/sd
    for p in SIGNALS:
        ys = np.array([s[p][0] for s in sigs if p in s])
        if len(ys) >= 8:
            params[p] = {"a": float(ys.mean()), "b": float(ys.std() or 0.3) * 0.8,
                         "delta2": float(ys.var()) * 0.3, "n_venues": int(len(ys))}
    core = [p for p in OVERALL if p in params]
    m = np.zeros(len(venues))
    V = np.ones(len(venues))

    def em():
        for it in range(iters):
            # E-step on core signals
            for i, s in enumerate(sigs):
                m[i], V[i] = _posterior({k: s[k] for k in core if k in s}, params)
            # M-step per core signal
            old = {p: dict(params[p]) for p in core}
            for p in core:
                _mstep(p, sigs, m, V, params)
            delta = max(abs(params[p]["a"] - old[p]["a"]) + abs(params[p]["b"] - old[p]["b"]) for p in core)
            if delta < 1e-6:
                break
        return it + 1

    n1 = em()
    # second pass with the Wolt/foodora shared lean, estimated from the first fit
    rho = delivery_rho(sigs, params)
    params["_delivery_rho"] = round(rho, 4)
    n2 = em() if rho > 0 else 0
    log(f"  model: EM converged after {n1}+{n2} iterations (Wolt/foodora lean correlation {rho:.2f})")
    # aspect signals: calibrate against the fitted consensus (theta held fixed)
    for p in ASPECTS:
        if p in params:
            for _ in range(50):
                _mstep(p, sigs, m, V, params)
    perfect = perfect_cutoffs(venues)
    # robust (Huber) weights from leave-one-out residuals
    robust = []
    for i, s in enumerate(sigs):
        rw = {}
        for p, p0 in perfect.items():
            o = venues[i]["obs"].get(p)
            if o and o.get("hist") and sum(o["hist"]) >= 20:
                n, low = sum(o["hist"]), sum(o["hist"][:3])
                pv = binom_cdf(low, n, p0)
                if pv < PERFECT_P:
                    rw[p] = PERFECT_WEIGHT
                    rw["_perfect_" + p] = round(pv, 4)
        present = [k for k in core if k in s]
        if len(present) >= 2:
            for p in present:
                mo, vo = _posterior({k: s[k] for k in present}, params, skip=p)
                a, b, d2 = params[p]["a"], params[p]["b"], params[p]["delta2"]
                y, e, _ = s[p]
                z = (y - a - b * mo) / math.sqrt(e + d2 + b * b * vo)
                if abs(z) > HUBER_C:
                    rw[p] = round(min(rw.get(p, 1.0), HUBER_C / abs(z)), 3)
                    rw["_z_" + p] = round(z, 2)
        robust.append(rw)
    for p in [k for k in params if not k.startswith("_")]:
        params[p] = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in params[p].items()}
        if p in pools:
            params[p].update({"s2": round(pools[p]["s2"], 5), "s2_method": pools[p]["method"]})
        s2 = params[p].get("s2", pools.get("tripadvisor", {}).get("s2", 1.0))
        d2 = params[p]["delta2"]
        # reviews at which sampling noise equals the platform's own disagreement:
        params[p]["n_saturation"] = int(round(s2 / d2)) if d2 > 0 else None
    params["_perfect_p0"] = {p: round(x, 4) for p, x in perfect.items()}
    return {"params": params, "pools": pools, "signals": sigs, "robust": robust,
            "theta": m.tolist(), "theta_var": V.tolist()}


def _mstep(p, sigs, m, V, params):
    rows = [(i, s[p]) for i, s in enumerate(sigs) if p in s]
    if len(rows) < 8:
        return
    d2 = params[p]["delta2"]
    idx = np.array([i for i, _ in rows])
    y = np.array([r[0] for _, r in rows])
    e = np.array([r[1] for _, r in rows])
    mi, Vi = m[idx], V[idx]
    w = 1.0 / (e + d2)
    S0, S1, S2 = w.sum(), (w * mi).sum(), (w * (mi * mi + Vi)).sum()
    T0, T1 = (w * y).sum(), (w * y * mi).sum()
    det = S0 * S2 - S1 * S1
    a = (T0 * S2 - S1 * T1) / det
    b = (S0 * T1 - S1 * T0) / det
    b = max(b, 1e-3)
    r2 = (y - a - b * mi) ** 2 + b * b * Vi
    w2 = w * w
    d2_new = float(max((MIN_DELTA_RATIO * b) ** 2, np.sum(w2 * (r2 - e)) / np.sum(w2)))
    params[p].update({"a": float(a), "b": float(b), "delta2": d2_new})


def posterior(sig: dict, params: dict, mult: dict | None = None, robust: dict | None = None):
    """Posterior mean and SD of theta plus each signal's share of the evidence."""
    terms = _terms(sig, params, mult, robust)
    ev = sum(pi for _p, _z, pi in terms)
    mean = sum(pi * z for _p, z, pi in terms) / (1.0 + ev)
    contrib = {p: {"implied": z, "share": (pi / ev) if ev > 0 else 0.0} for p, z, pi in terms}
    return mean, math.sqrt(1.0 / (1.0 + ev)), contrib


def lens_mult(lens_mix: dict, platform_weights: dict) -> dict:
    """Blend lens weight tables by the user's lens sliders, then apply platform sliders."""
    tot = sum(lens_mix.values()) or 1.0
    mult = {}
    for lens, s in lens_mix.items():
        for p, w in LENS_WEIGHTS[lens].items():
            mult[p] = mult.get(p, 0.0) + s / tot * w
    for p in mult:
        base = p if p in OVERALL else "tripadvisor"
        mult[p] *= platform_weights.get(base, 1.0)
    return mult


def to_score(theta: float) -> float:
    """Display scale: 60 = a typical venue in the city, +15 per standard deviation."""
    return max(0.0, min(100.0, 60.0 + 15.0 * theta))


def binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p), computed in log space."""
    if p <= 0:
        return 1.0
    tot = 0.0
    for i in range(0, k + 1):
        tot += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1)
                        + i * math.log(p) + (n - i) * math.log1p(-p))
    return min(1.0, tot)


def perfect_cutoffs(venues: list[dict]) -> dict:
    """Expected share of 1-3 star reviews for genuinely top venues on each platform:
    the 25th percentile among venues averaging 4.5+ with 50+ reviews. A venue with far
    fewer low ratings than that is statistically unusual (review solicitation/gating)."""
    out = {}
    for p in ("google", "tripadvisor"):
        shares = []
        for v in venues:
            o = v["obs"].get(p)
            hs = hist_stats(o["hist"]) if o and o.get("hist") else None
            if hs and hs[0] >= 50 and hs[1] >= 4.5:
                shares.append(sum(o["hist"][:3]) / hs[0])
        if len(shares) >= 6:
            out[p] = max(0.01, float(np.percentile(shares, 25)))
    return out
