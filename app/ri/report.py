"""Plain-text report: platform distributions, calibration and top lists (default settings)."""
from __future__ import annotations

import json

from . import db, model


def rank(venues, params, lens=None, k=0.5, min_reviews=0, exclude=("closed",)):
    mult = model.lens_mult(lens or {"overall": 1}, {})
    out = []
    for v in venues:
        if any(f in v["flags"] for f in exclude) or v["reviews"] < min_reviews:
            continue
        sig = {p: tuple(x) for p, x in v["sig"].items()}
        if not any(p in sig for p in model.OVERALL):
            continue
        rob = {p: w for p, w in v["robust"].items() if not p.startswith("_")}
        m, sd, _ = model.posterior(sig, params, mult, rob)
        out.append((m - k * sd, m, sd, v))
    out.sort(key=lambda t: -t[0])
    return out


def report(city_id: str):
    b = json.loads(db.get_bundle(db.connect(), city_id))
    P, V = b["params"], b["venues"]
    print(f"== {b['city']['name']}: {len(V)} venues, built {b['generated']}")
    for s, info in b["sources"].items():
        print(f"   {s:12s} {info['venues']:4d} listings  collected {info['collected']}  ${info['cost_usd']:.2f}")
    print("\n== Platform distributions (venues with 10+ reviews)")
    print(f"{'platform':12s} {'venues':>6s} {'reviews':>8s} {'med n':>6s} {'mean':>5s} {'sd':>5s}  "
          f"{'p10':>5s} {'p50':>5s} {'p90':>5s} {'top%':>5s}  {'a':>6s} {'b':>6s} {'delta':>6s} {'n_sat':>6s}")
    for p, x in b["stats"]["platforms"].items():
        q = x["quantiles"] or [None] * 5
        print(f"{p:12s} {x['venues']:6d} {x['reviews']:8d} {x['median_reviews']:6d} {x['mean_rating']:5.2f} "
              f"{x['sd_rating']:5.2f}  {q[0]:5.2f} {q[2]:5.2f} {q[4]:5.2f} {100*x['share_top']:5.1f}  "
              f"{x['calib_a']:6.3f} {x['calib_b']:6.3f} {x['delta']:6.3f} {str(x['n_saturation']):>6s}")
        if x["star_hist"]:
            tot = sum(x["star_hist"])
            print(f"{'':12s} star mix 1-5: " + " ".join(f"{100*c/tot:4.1f}%" for c in x["star_hist"]))
    for p in model.ASPECTS:
        if p in P:
            print(f"{p:12s} a={P[p]['a']:.3f} b={P[p]['b']:.3f} delta={P[p]['delta2']**.5:.3f} n={P[p]['n_venues']}")
    print("\n== Agreement between platforms (Pearson r, shared venues with 10+ reviews each)")
    for k, x in b["stats"]["pairs"].items():
        print(f"   {k:24s} r={x['r']:.2f}  n={x['n']}")
    for title, lens, k, minr in [("Best overall", {"overall": 1}, 0.5, 0), ("Best food", {"food": 1}, 0.5, 0),
                                 ("Hidden gems (bold, <150 reviews)", {"overall": 1}, 0.0, 0),
                                 ("Most reliable (strict)", {"overall": 1}, 1.64, 0)]:
        rows = rank(V, P, lens, k, minr)
        if "gems" in title:
            rows = [r for r in rows if r[3]["reviews"] < 150]
        print(f"\n== {title}")
        for i, (key, m, sd, v) in enumerate(rows[:15], 1):
            plat = " ".join(f"{p[:2]}:{v['obs'][p]['rating']}/{v['obs'][p]['count']}" for p in
                            ("google", "tripadvisor", "wolt", "foodora") if p in v["obs"] and v["obs"][p].get("rating"))
            print(f"{i:3d}. {model.to_score(m):5.1f} ±{15*sd:4.1f}  {v['name'][:32]:32s} {v['type']:10s} {plat}"
                  + (f"  [{','.join(v['flags'])}]" if v["flags"] else ""))
