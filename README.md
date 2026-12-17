# Weather Aware Truck Routing

Plan a truck trip and see which route is safest to drive. You choose the origin, destination, departure time and load weight. The app then:

1. Fetches **three route options**.
2. Puts a **weather checkpoint every 10, 25 or 50 miles**.
3. Reads each checkpoint's forecast **for the time the truck will be there**.
4. Scores the forecast with the wind, rain, snow and load rules.
5. **Recommends a route**.

A map shows every route, checkpoint, ETA and risk level. A **0 to 48 hour heatmap** of the trip corridor comes with a time slider. Moving the slider also moves a truck marker along each route.

**Live app:** https://weather-aware-truck-routing-production-be403647.up.railway.app · **Walkthrough video:** _add your Loom link here_

Stack: Django 5 + Django REST Framework (API, planning logic), React 18 + TypeScript + Leaflet (UI), served as a single app.

---

## Run it

### Option A: Docker (one command)

```bash
docker build -t truck-routing .
docker run -p 8000:8000 truck-routing
# open http://localhost:8000
```

### Option B: two dev servers

```bash
# API (Python 3.11+)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
DJANGO_DEBUG=true python manage.py runserver        # http://127.0.0.1:8000

# UI (Node 20+), in a second terminal
cd frontend
npm install
npm run dev                                          # http://localhost:5173, proxies /api to :8000
```

### Offline mode (no internet needed)

```bash
DJANGO_DEBUG=true ROUTING_PROVIDER=fixture WEATHER_PROVIDER=demo GEOCODER=demo python manage.py runserver
```

`fixture` serves recorded Dallas to Denver routes. `demo` creates a storm that moves north-east. The UI marks demo weather with a yellow banner, so it is never mistaken for a real forecast.

### Tests

```bash
cd backend  && DJANGO_DEBUG=true python manage.py test     # 66 tests
cd frontend && npm test && npm run typecheck                # geometry and colour tests, strict TypeScript
```

### Deploy

The live app runs on Railway: New project, Deploy from GitHub repo, pick this repo. Railway builds the Dockerfile, and the app adds `RAILWAY_PUBLIC_DOMAIN` and Railway's health check host to `ALLOWED_HOSTS` on its own (health check path: `/api/health`). `render.yaml` is a Render blueprint for the same image, and the Dockerfile works on any container host. No settings are required: every value has a default (see `.env.example`). Set `DJANGO_SECRET_KEY` if you want a fixed secret key; otherwise each process makes its own, which is safe because the app stores no users, sessions or signed data.

---

## How a plan is built

The pipeline lives in `backend/routing/services/planner.py`. Each step has its own module.

| Step | Module | What happens |
|---|---|---|
| Places | `geocoding.py` | Photon (OpenStreetMap) search, biased to the US. Typing `lat, lon` skips the geocoder. |
| Routes | `routing.py` | OSRM, asked for 3 alternatives. Long trips often get only 2. The third route goes through a via point pushed sideways from the middle of the fastest route. It is kept only if it shares at most 75% of its length with the other routes and takes at most 60% longer. |
| Truck time | `routing.py`, `hos.py` | OSRM's car times are slowed to at most **65 mph** on every road segment. Optional **FMCSA driver breaks** (on by default) add a 30 min break after 8 h of driving and 10 h off duty after 11 h. ETAs are therefore real clock times, and the truck waits at each stop on the map. |
| Checkpoints | `planner.py`, `geo.py` | Mile 0, every N miles, and the destination. Each checkpoint's ETA is interpolated from the route's own segment times. |
| Weather | `weather.py` | Open-Meteo hourly forecast: sustained wind, gusts, rain + showers, snowfall, already converted to mph and inches. Locations go out in batches of 100 and are cached for 30 minutes. |
| Risk | `risk.py` | The brief's table and load rules (below). Overall risk is the worst of wind, rain and snow. |
| Ranking | `planner.py` | Fewest No Travel miles, then fewest Severe, then fewest High, then lowest average risk, then shortest time. |
| Heatmap | `planner.py`, `frontend/src/lib/heatLayer.ts` | A grid around the routes plus every checkpoint, scored for each hour from departure to +48 h. The browser draws it as a smooth field. |

### Risk rules

| | Low | Moderate | High | Severe | No Travel |
|---|---|---|---|---|---|
| Wind (mph) | < 25 | 25 to 34 | 35 to 44 | 45 to 54 | ≥ 55 |
| Rain (in/hr) | < 0.10 | 0.10 to 0.25 | 0.25 to 0.50 | 0.50 to 1.00 | > 1.00 |
| Snow (in/hr) | < 0.5 | 0.5 to 1.0 | 1.0 to 2.0 | 2.0 to 3.0 | > 3.0 |

Load rules:
- Wind of 55 mph or more is No Travel for any load.
- Wind of 45 to 54 mph is No Travel for loads **over** 30,000 lb.
- Wind of 35 to 44 mph is Severe for loads **over** 40,000 lb.

Every boundary has a test in `backend/routing/tests/test_risk.py`.

---

## Decisions and why

- **Shared boundaries round towards caution.** The brief's ranges touch, for example rain "0.10 to 0.25" and "0.25 to 0.50". A value exactly on a shared edge goes to the higher level. The top of the Severe band is inclusive: 1.00 in/hr is Severe, because No Travel says "> 1.00". Wind bands are whole-mph, half-open intervals, so 34.9 mph is Moderate and 35.0 is High.
- **No Travel miles are ranked before Severe miles.** The brief's order starts at "fewest Severe miles". Read literally, a route with 10 No Travel miles and 0 Severe miles would beat one with 0 No Travel and 100 Severe. No Travel means the truck should not drive that stretch, so it is ranked first. The rule appears in the UI under the recommendation. Every recommendation also explains which criterion decided it against each other route.
- **How miles are counted per level.** Each checkpoint stands for the road halfway to its neighbours. A route's Low, Moderate, High, Severe and No Travel miles therefore add up exactly to its length. Average risk is the distance-weighted mean of the levels, from 0 (Low) to 4 (No Travel).
- **Weather is read at the ETA, at the right hour.** Sustained wind is an instant value, so it is interpolated between hours. Rain, snow and gusts are Open-Meteo totals or maxima for the *preceding* hour. A moment like 14:20 therefore reads the value stamped 15:00, which covers 14:00 to 15:00. The planner rounds `rain + showers` so that 0.01 + 0.09 does not come out as 0.0999 (Low).
- **Sustained wind drives the risk, not gusts.** The brief gives single wind thresholds, and sustained wind is the standard value for those. Gusts are shown next to it in the table and popups.
- **Heatmap time starts at departure.** Slider position +6 h means six hours after the truck leaves. The trucks on the map are where they would be at that moment. Route line colours show risk when the truck reaches each stretch. The heatmap shows risk everywhere at the slider time. The legend says which is which.
- **A smooth heatmap without misleading colours.** The browser takes a Gaussian-weighted average of nearby scores (kernel smoothing), then fades opacity with the total weight. There are no bull's-eyes and the corridor edge is soft. Each level's own colour sits in the middle of its band, so a Low area never turns Moderate yellow. Weights are rebuilt only on pan or zoom, so scrubbing the slider only re-mixes colours.
- **Staying inside the free API limits.** Open-Meteo allows 600 locations per minute. Nearby checkpoints share one forecast location, snapped to 0.05°, which is about the forecast model's grid. On very long trips the snapping gets coarser until a plan needs at most 450 locations, and the UI says so. The forecast window starts on a 6 hour boundary, so a small change to departure time reuses the cache. OSRM's demo server gets at most one request per second.
- **Failures are shown, not hidden.** If a provider fails, the user sees which service failed and why. Missing forecast values are counted and reported. There is no silent fallback to fake weather.

## API

`POST /api/plan`

```json
{
  "origin": { "label": "Dallas, Texas, USA", "lat": 32.7767, "lon": -96.797 },
  "destination": { "label": "Denver, Colorado, USA", "lat": 39.7392, "lon": -104.9903 },
  "departure": "2026-12-17T08:00:00-06:00",
  "load_lb": 38000,
  "interval_mi": 25,
  "hos": true
}
```

The response has:
- `routes[]`, each with:
  - `metrics`: distance, door-to-door and driving time, arrival, miles per risk level, average risk
  - `checkpoints[]`: mile, position, ETA, wind, gust, rain, snow, the level for each, and the reasons
  - `stretches[]`: risk per section of road
  - `stops[]`: driver breaks
  - `geometry`: `[lat, lon, mile, seconds after departure]`
- `recommendation`: route, order, rule, reasons, warning
- `heatmap`: points and 49 hourly frames of scores
- `meta`: providers, notes

`GET /api/geocode?q=denver` returns place suggestions. `GET /api/health` returns provider settings.

Validation:
- The departure needs a UTC offset and must fall between now and 7 days ahead.
- Load must be 0 to 80,000 lb.
- The interval must be 10, 25 or 50 miles.
- Errors come back as `{"error": "...", "fields": {...}}`. A third-party failure returns HTTP 502 with a readable message.

## Project layout

```
backend/
  config/                 settings (all from environment), urls, wsgi
  routing/
    services/             risk.py, hos.py, geo.py, routing.py, weather.py, geocoding.py, planner.py, http.py
    tests/                66 tests: rules, geometry, parsing, routing, planning, API
    fixtures/             recorded Dallas to Denver routes for offline mode
    views.py, serializers.py, urls.py
frontend/src/
  App.tsx                 state and layout
  components/             TripForm, PlaceInput, RouteCards, CheckpointTable, MapView, TimeSlider, Legend
  lib/                    heatLayer.ts (canvas heatmap), geometry.ts, risk.ts (colours), format.ts
Dockerfile, render.yaml, .env.example
```

## Known limits and next steps

- OSRM's public server uses a **car** profile. It knows nothing about truck restrictions such as low bridges, hazmat or weight limits. A truck profile (OpenRouteService `driving-hgv`, HERE, or a self-hosted OSRM truck profile) would slot into `routing.py`.
- Driver hours are simplified. The 14 hour on-duty window, the 60/70 hour weekly limits, and loading or fuel stops are not modelled.
- Weather is a forecast at each checkpoint. Lightning, visibility, ice and road closures are not included.
- The in-memory cache belongs to one process. With several workers, Redis would share it.
