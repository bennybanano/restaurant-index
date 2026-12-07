"""Source collectors. Each returns a list of normalised observation dicts:

{source, source_id, name, lat, lon, address, rating, scale (5 or 10), count,
 hist ([n1..n5] or None), url, categories [..], price (1-4 or None),
 closed (bool), aspects {food, service, value, atmosphere} or {}, extra {..}}
"""
from . import foodora, google, osm, tripadvisor, wolt  # noqa: F401

COLLECTORS = {
    "google": google.collect,
    "tripadvisor": tripadvisor.collect,
    "wolt": wolt.collect,
    "foodora": foodora.collect,
    "osm": osm.collect,
}
PAID = {"google", "tripadvisor"}
