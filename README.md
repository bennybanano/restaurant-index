# Restaurant Index

A self-hosted guide that ranks restaurants, cafés and bars by combining their ratings on
Google, Tripadvisor, Wolt and foodora into one calibrated score. Each platform rates on its own
curve (a 4.4 on Google is ordinary, a 4.4 on Tripadvisor is good), so the app learns every
platform's scale from places rated on several of them, converts each rating to one common
scale, and weighs it by how much evidence it carries. The result is a score from 0 to 100
with an honest ± range.

Cities included: **Trondheim** and **Ålesund** (snapshot from 7 December 2026).

## Install on Unraid (over SSH)

Public repo:

```bash
curl -fsSL https://raw.githubusercontent.com/bennybanano/restaurant-index/main/scripts/install.sh | bash
```

Private repo (a fine-grained GitHub token with read-only "Contents" access to this repo; it is
asked for without echoing and remembered for updates):

```bash
read -rsp "GitHub token: " GH_TOKEN; echo; export GH_TOKEN
curl -fsSL -H "Authorization: Bearer $GH_TOKEN" https://raw.githubusercontent.com/bennybanano/restaurant-index/main/scripts/install.sh | bash
```

- Code: `/mnt/user/appdata/restaurant-index-src`, data: `/mnt/user/appdata/restaurant-index`
- Port: the first free one from 8082 (8081 is the deal app); remembered in `.port` in the data folder
- Run the same command again to update. Ratings, settings and history are kept.
- Runs as 99:100 (nobody:users) and restarts with the server.

Without Docker: `cd app && pip install -r requirements.txt && python -m ri serve` (port 8080, or set `PORT`).

## What it costs

Nothing, if you stay inside Apify's free $5 monthly credit.

| Source | How | Cost | Refresh |
|---|---|---|---|
| Wolt | public app API | free | weekly |
| foodora | public listing API | free | weekly |
| OpenStreetMap | Overpass API | free | off: Overpass refused the app's requests (Dec 2026); `"use_osm": true` in `settings.json` retries it |
| Google Maps | Apify `compass/crawler-google-places` | $0.004 per place | monthly |
| Tripadvisor | Apify `maxcopell/tripadvisor` | $0.005 per place | monthly |

The monthly refresh re-reads places it already knows by their Google id (about $1.30 for
Trondheim, $1.00 for Ålesund, plus $0.70 and $0.40 for Tripadvisor). A full Google search for
new places runs about every three months, and only when at least $2.50 of credit is left.
The app reads your real Apify balance before every paid run and never goes past it; it waits
for the credit to renew instead.

To turn on Google and Tripadvisor refreshes, paste your Apify token under **Sources**
(console.apify.com → Settings → API & Integrations). Without a token those two stay on the
bundled snapshot.

## Using it

- **Lenses**: best overall, best food, best value (score against price), hidden gems (few
  reviews but high), most consistent (few 1–2 star reviews), fine dining, casual, most reliable
  (two or more platforms agree), most improved (needs two monthly snapshots).
- **Distance**: pick a landmark (St. Olavs hospital, Torvet, Trondheim S …) and a walking time.
  "My location" appears when the page is opened over https.
- **Tune**: how much each platform counts, food/service/atmosphere/value emphasis,
  confidence (how hard thinly reviewed places are held back), minimum reviews.
- **Flags** explain anything unusual: almost no 1–3 star reviews (down-weighted), a platform
  that disagrees sharply with the others (down-weighted), delivery-only ratings, foodora
  showing Google's rating (counted once).

## Adding a city

Add an entry to `app/data/cities.json` (copy Trondheim's): centre, bounding box, areas,
landmarks, Wolt/foodora delivery points, a Google search polygon and the Tripadvisor
"Restaurants-g…" URL. Then press the refresh buttons under Sources, or run
`python -m ri collect <city>`.

## Command line

```
python -m ri serve                       web app + scheduler
python -m ri collect trondheim wolt,foodora
python -m ri collect trondheim google --budget google=1.5
python -m ri report trondheim            platform statistics and top lists
python -m ri seed-export trondheim       write the snapshot that ships with the code
python -m ri static-export out/          server-less copy of the site
```

## Layout

```
app/ri/sources/   one collector per platform
app/ri/match.py   pairs listings across platforms (name + distance, one-to-one)
app/ri/model.py   the rating model (see docs/METHODOLOGY.md)
app/ri/pipeline.py collect → match → fit → bundle
app/static/       the page (no build step; Leaflet vendored)
app/data/         cities and the bundled snapshot
tests/            python -m pytest tests
```

## Known gaps

- Restaurant Guru, Michelin, White Guide and Falstaff block the cloud server this was built
  on; they should be reachable from home and are the next sources to add.
- OpenStreetMap is off. It would only add opening hours and cuisine labels, not ratings.
- Trondheim's Google search covered the centre (Ila to Lademoen, Øya to Solsiden). Places
  outside it still appear through Tripadvisor, Wolt and foodora, flagged "No Google rating found".
- Review text is not read, so the food/service split comes only from Tripadvisor's sub-scores
  and the delivery apps.
