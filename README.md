# EcoHelper

Plant species name validation and functional trait retrieval for ecologists.

**Web app:** https://ecohelper.eu
**API docs:** https://api.ecohelper.eu/docs

EcoHelper does two things that otherwise require work when preparing a species list for analysis:

1. **Check names** – validates each name with [GNverifier](https://verifier.globalnames.org/) against Catalogue of Life, Integrated Taxonomic Information System, the GBIF Backbone and World Flora Online. Spelling is corrected, synonyms are resolved to the accepted name, and homonyms are listed as separate candidates ranked by how many sources support them.
2. **Traits** – returns per-species mean, standard deviation and sample size for seven functional traits, aggregated from the [TRY Plant Trait Database](https://www.try-db.org/): stem specific density, leaf nitrogen, seed mass, leaf dry matter content, plant height, leaf area and specific leaf area. The references of the underlying TRY datasets are included.

Both functions are available in the browser and as a REST API.

## Using the API

No authentication is required. Requests are rate-limited per IP address (10 per minute, 100 per hour, 1,000 per day).

### Endpoints

| Method | Path | Body | Limit |
|---|---|---|---|
| `POST` | `/species/batch` | `{"species": ["Festuca rubra", ...]}` | 1,000 names |
| `POST` | `/taxonomy/batch` | `{"species": ["festuca rubra", ...]}` | 1,000 names |

Interactive documentation with full response schemas: https://api.ecohelper.eu/docs

### R

```r
library(httr)
library(jsonlite)

resp <- POST("https://api.ecohelper.eu/species/batch",
             body = list(species = c("Festuca rubra", "Carex nigra", "Molinia caerulea")),
             encode = "json")
stop_for_status(resp)
api <- fromJSON(content(resp, "text", encoding = "UTF-8"))

api$found      # data frame: one row per species, columns <trait>_avg, <trait>_sd, <trait>_n
api$missing    # names not in the trait database
```

### Python

```python
import requests

r = requests.post("https://api.ecohelper.eu/species/batch",
                  json={"species": ["Festuca rubra", "Carex nigra"]})
r.raise_for_status()
data = r.json()
```

### curl

```bash
curl -X POST https://api.ecohelper.eu/taxonomy/batch \
  -H "Content-Type: application/json" \
  -d '{"species": ["Agrostis tenuis", "Carex nigra"]}'
```

### Response notes

- **Trait units:** SSD g/cm³, leaf nitrogen mg/g, seed mass mg, LDMC g/g, height m, leaf area mm², SLA mm²/mg.
- **Infraspecific names** (`subsp.`, `var.`) are looked up under their parent species.
- **Taxonomy results** contain a `best` candidate and up to four `alternatives`. `ambiguous` is `true` when the best candidate is not clearly better supported than the runner-up, e.g. for homonyms.

## Running it yourself

The stack is three containers managed by Docker Compose:

| Service | Image | Role |
|---|---|---|
| `api` | built from `Dockerfile` | FastAPI + uvicorn, port 8000 |
| `web` | same image | Streamlit app, port 8501 |
| `caddy` | `caddy:2` | Reverse proxy with automatic HTTPS |

```bash
git clone https://github.com/jacksonellison/EcoHelper.git
cd EcoHelper
curl -L -o database.sqlite \
  https://github.com/jacksonellison/EcoHelper/releases/latest/download/database.sqlite
docker compose up -d --build
```

The trait database is not tracked in git. Download it from the [latest release](https://github.com/jacksonellison/EcoHelper/releases/latest) as above, or build it yourself (see Data pipeline).

The API is then at `http://localhost:8000` and the web app at `http://localhost:8501`. The `caddy` service only matters for a public deployment - edit `Caddyfile` with your own domain or remove the service for local use.

To run the web app outside Docker:

```bash
pip install -r requirements.txt
ECOHELPER_API_URL=http://localhost:8000 streamlit run app.py
```

If `ECOHELPER_API_URL` is not set, the app uses the public API.

## Data pipeline

`database.sqlite` is built from a TRY data export with `pipeline.sql`, run in [DuckDB](https://duckdb.org/):

```bash
duckdb < pipeline.sql
```

The pipeline keeps observations for the selected trait and data IDs, drops rows with `ErrorRisk > 4` or no standardised value, excludes duplicated observations, and aggregates by `AccSpeciesName` into the `agg` table that the API queries. TRY data must be requested from https://www.try-db.org/ under their terms of use; the raw export is not part of this repository.

Each rebuild of the database is published as a [GitHub release](https://github.com/jacksonellison/EcoHelper/releases) tagged by year and month of the TRY export (e.g. `v2026.08`), so results can be reproduced against a specific version of the data.

## Project layout

```
app.py              Streamlit web app
main.py             FastAPI application
pipeline.sql        DuckDB script: TRY export -> database.sqlite
Dockerfile          Image for api and web
docker-compose.yml  api + web + caddy
Caddyfile           Reverse proxy configuration
requirements.txt    Python dependencies
```

## Citation

If you use trait values from EcoHelper, please cite TRY:

> Kattge, J. et al. (2020). TRY plant trait database – enhanced coverage and open access. *Global Change Biology*, 26, 119–188. https://doi.org/10.1111/gcb.14904

Name validation uses GNverifier (Global Names Architecture, https://verifier.globalnames.org/).

## Feedback

Bug reports and suggestions are welcome as [GitHub issues](https://github.com/jacksonellison/EcoHelper/issues).
