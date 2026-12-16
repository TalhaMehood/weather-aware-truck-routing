# Loom walkthrough plan (aim for 7 to 8 minutes)

Record with the live app in one tab and the repo in your editor in another. Speak in your own words; these are cues, not a script to read.

## 1. What it does (0:00 to 0:40)
- One sentence: plan a truck trip, compare three routes, and see where the weather is dangerous at the time the truck is actually there.
- Show the form: origin, destination, departure, load, checkpoint interval, driver breaks.

## 2. Live demo (0:40 to 3:30)
- Plan Dallas to Denver with 38,000 lb at 25 mi.
- Recommendation box: which route, and the reason lines ("fewer Severe miles (0 vs 40 mi)"). Point at the ranking rule under it.
- Route cards: distance, door to door time, driving time plus breaks, the stacked risk bar, Severe/High/No Travel miles, average risk.
- Click another route: the line recolours by risk, checkpoints appear, the table changes.
- Click a High checkpoint row: the map flies there, the popup shows wind, gust, rain, snow, the level for each, and why. The slider jumps to that ETA so the heatmap shows the same moment.
- Press play on the slider: the heatmap moves over 48 hours and the trucks drive their routes, pausing at the 30 min break and the 10 h rest.
- Change load to 45,000 lb and replan: show the load rule raising wind risk (35 to 44 mph becomes Severe, 45 to 54 becomes No Travel).
- Switch the interval to 10 mi to show more checkpoints.

## 3. How the logic works (3:30 to 6:00)
Open these files in order:
- `risk.py`: the table, how shared boundaries round towards caution, the load rules, and `score` (used only for heatmap colours; `int(score) == level` is tested).
- `planner.py`: checkpoints from the route's own segment times, weather read at each ETA, each checkpoint covering half way to its neighbours so miles add up to the route length, the ranking key, and the heatmap grid.
- `hos.py`: 30 min after 8 h, 10 h after 11 h; why it matters (on a 14 h trip the last checkpoints are 10 h later than a non-stop ETA, so they read a different forecast hour).
- `routing.py`: OSRM, the via point third route and the overlap/detour checks, the 65 mph truck cap.
- `weather.py`: one batched Open-Meteo call, rain plus showers, the preceding hour rule for rain/snow/gusts, caching and the 600 per minute limit.
- `heatLayer.ts`: kernel smoothing, weights rebuilt only on pan/zoom so scrubbing stays at 60 fps, colours centred in each band.

## 4. Quality and trade-offs (6:00 to 7:30)
- Tests: `python manage.py test` (66 tests: every threshold, load rules, ETA alignment, ranking, driver breaks, parsing, API validation and errors).
- Decisions worth calling out: No Travel ranked before Severe, sustained wind (gusts shown), heatmap time starts at departure, no silent fallback to fake weather.
- Limits: car routing profile (no truck restrictions), simplified hours of service, forecast only.
- What you would do next: a truck routing profile, suggesting a safer departure time, Redis cache.
