"""Run from the repo root:  python -m pytest tests"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from ri import model  # noqa: E402
from ri.match import name_sim  # noqa: E402
from ri.normalize import is_food_place  # noqa: E402
from ri.pipeline import build_venues  # noqa: E402


def test_full_name_beats_shared_word():
    # Trondheim: foodora's "Sabrura ... Bakklandet" must pair with Google's Sabrura listing,
    # not with a 2-review "Bakklandet Restaurant AS" at the same address.
    exact = name_sim("Sabrura Sticks & Sushi Bakklandet", "Sabrura Sticks and Sushi Bakklandet")
    shared = name_sim("Bakklandet Restaurant As", "Sabrura Sticks and Sushi Bakklandet")
    assert exact == 100 and shared < exact


def test_branch_names_still_match():
    assert name_sim("Egon", "Egon Solsiden") >= 90
    assert name_sim("KōH i NōR", "Koh i nor") >= 95


def test_food_filter():
    assert is_food_place(["Coffee shop"])
    assert is_food_place(["Chinese takeaway", "Chinese bakery"])
    assert not is_food_place(["Student union", "Coffee shop", "Youth organization"])
    assert not is_food_place(["Permanent make-up clinic", "Eyebrow bar"])
    assert not is_food_place(["Bar", "Hotel", "Restaurant"], "Britannia Hotel")


def _obs(src, sid, name, rating, count, lat=63.43, lon=10.39, scale=5):
    return {"source": src, "source_id": sid, "name": name, "lat": lat, "lon": lon, "address": "",
            "rating": rating, "scale": scale, "count": count, "hist": None, "url": "",
            "categories": ["Restaurant"], "price": None, "closed": False, "aspects": {}, "extra": {}}


def test_foodora_copy_of_google_is_not_counted():
    city = {"id": "x", "bbox": [63.0, 10.0, 64.0, 11.0]}
    latest = {"google": [_obs("google", "g1", "Gurman", 4.9, 205)],
              "foodora": [_obs("foodora", "f1", "Gurman Grill og Gryte", 4.9, 205)]}
    v = build_venues(city, latest)[0]
    assert v["obs"]["foodora"]["rating"] is None and v["obs"]["foodora"]["copied_from"] == "google"


def test_model_recovers_quality_order():
    # Simulated city: two platforms with different scales and noise. The fitted consensus
    # must rank venues by their true quality better than either platform alone.
    rng = random.Random(1)
    venues = []
    for i in range(150):
        q = rng.gauss(0, 1)
        n1, n2 = rng.randint(20, 800), rng.randint(5, 150)
        g = min(5, max(1, 4.3 + 0.35 * q + rng.gauss(0, 0.12) + rng.gauss(0, 0.9) / n1 ** .5))
        t = min(5, max(1, 4.0 + 0.55 * q + rng.gauss(0, 0.2) + rng.gauss(0, 1.0) / n2 ** .5))
        venues.append({"id": str(i), "q": q, "obs": {
            "google": {"rating": round(g, 1), "count": n1, "hist": None, "scale": 5},
            "tripadvisor": {"rating": round(t * 2) / 2, "count": n2, "hist": None, "scale": 5}}})
    fitted = model.fit(venues, log=lambda *_: None)

    def rank_corr(xs, ys):
        rx = {i: r for r, i in enumerate(sorted(range(len(xs)), key=xs.__getitem__))}
        ry = {i: r for r, i in enumerate(sorted(range(len(ys)), key=ys.__getitem__))}
        n = len(xs)
        return 1 - 6 * sum((rx[i] - ry[i]) ** 2 for i in range(n)) / (n * (n * n - 1))

    q = [v["q"] for v in venues]
    both = rank_corr(list(fitted["theta"]), q)
    google_only = rank_corr([v["obs"]["google"]["rating"] for v in venues], q)
    assert both > google_only


def test_correlated_delivery_ratings_count_less_than_independent_ones():
    params = {"wolt": {"a": 8.6, "b": 0.25, "delta2": 0.08}, "foodora": {"a": 4.2, "b": 0.2, "delta2": 0.04}}
    sig = {"wolt": [9.4, 0.002, 250], "foodora": [4.9, 0.002, 110]}
    _, var_indep = model._posterior(sig, params)
    _, var_shared = model._posterior(sig, {**params, "_delivery_rho": 0.9})
    assert var_shared > var_indep  # less certainty when the two leans are shared
