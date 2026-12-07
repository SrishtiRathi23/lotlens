# Data: sources, licences, and what is real vs simulated

LotLens runs on one fictional dealership, **Demo Motors**, built from real public used-car listings
in the Chicago metro area. What no public dataset has (shopper behaviour and lot dates) comes from a
seeded simulator with known causes, so the diagnosis can be scored. Every simulated value carries a
"Simulated" badge in the app.

## Sources

| Source | What LotLens uses | Licence | Real or simulated |
| --- | --- | --- | --- |
| [Cars.com US used-car market snapshot](https://huggingface.co/datasets/KTHESAT/usa-used-car-market-cars-com) (1.6M listings with VINs, Oct 2026) | VIN, year, make, model, trim, body, mileage, asking price, colour, drivetrain, photo count; price and photo-count comparables | CC BY 4.0 | Real |
| [Rebrowser CarGurus sample](https://huggingface.co/datasets/rebrowser/carguruscom-dataset) (30 days, Oct–Nov 2026) | Only distributions: real description lengths, feature-mention rates, peer word counts (VIN and price are locked in the free sample) | CC BY-NC 4.0 | Real |
| [NHTSA vPIC](https://vpic.nhtsa.dot.gov/api/) | VIN decode: drive type, body, engine, fuel, driver-assist fields → the car's known features | Public (US government) | Real |
| [US Census 2024 ZCTA gazetteer](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html) | ZIP code → latitude/longitude, to pick the region | Public domain | Real |
| Seeded simulator (`ml/simulate.py`, seed 42) | Purchase, repair, photo, listing and sale dates; daily search views, listing views, leads, test drives; photo angles, blur, lighting; description text written from each car's real features; ground-truth fault flags | — | Simulated |

The PRD's original choice, the Kaggle *US Used Cars Dataset* (CarGurus, 3M rows), needs a Kaggle
account. The pipeline still supports it: download `used_cars_data.csv` into `data/raw/` and run
`python ml/build_dataset.py --source kaggle`. The default `--source open` downloads the open data
above automatically (no account needed).

Real dealer names in the source data are read only to drop them; the app only ever shows
"Demo Motors (fictional)".

## Files in this folder

| File | What it is |
| --- | --- |
| `lotlens_app.db` | Compact app database the deployed app reads: the 1,500 cars bought in the last four months (799 since sold, 701 still on the lot), their diagnoses and peer statistics, funnel totals, daily funnel rows for the 10 demo cars, 30,000 trimmed market listings and the VIN-decode cache. Rebuilt by `make app-db`. |
| `sample_inventory.csv` | 800 of those 1,500 cars (all 10 demo cars included) with their real facts and simulated dates, for reading without SQLite. |
| `hero_overrides.yaml` | The 10 demo ("hero") cars: which real listing each uses and which scenario it shows. #4521 is pinned to the Stage 2 deck's numbers; pinned values stay badged "Simulated". |
| `llm_cache_seed.json` | Pre-warmed Gemini responses (empty when no API key was available at build time; the app then uses template drafts). |
| `hero_photos/` | Optional real photos for the demo cars (see its README). |
| `raw/`, `build/` | Downloads and the full build database. Not committed; recreated by `make data`. |

## Simulator calibration (from the last build)

- Median days to sell for fault-free cars: 26 days (target 25–35).
- Median days to sell over all sold cars: 36 days.
- Share of the 1,500 cars bought in the last four months still unsold on Dec 4, 2026: 46.7% (701).
  This is above the 30–40% aimed for, because the listing faults measured from the real data are
  common (27% of cars are priced 5%+ above comparables) and the PRD's fault multipliers are fixed.
- Exact numbers are in `docs/evaluation_results.json` (`provenance.simulation`).
