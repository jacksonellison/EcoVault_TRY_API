import json
from typing import List
from fastapi import FastAPI, Request, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text, bindparam
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import requests as http

GN_URL = "https://verifier.globalnames.org/api/v1/verifications"
GN_SOURCES = {
    1:   "CoL",
    3:   "ITIS",
    11:  "GBIF",
    196: "WFO",
}
MAX_ALTERNATIVES = 4

connection_string = "sqlite:///database.sqlite"
engine = create_engine(connection_string, connect_args={"check_same_thread": False})

app = FastAPI(title="EcoHelper API")
limiter = Limiter(key_func=get_remote_address)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

@app.get("/")
def root():
    return "EcoHelper"

# Models
class SpeciesAgg(BaseModel):
    species: str
    ssd_avg: float | None = None
    ssd_sd: float | None = None
    ssd_n: int | None = None
    leaf_n_avg: float | None = None
    leaf_n_sd: float | None = None
    leaf_n_n: int | None = None
    seed_mass_avg: float | None = None
    seed_mass_sd: float | None = None
    seed_mass_n: int | None = None
    ldmc_avg: float | None = None
    ldmc_sd: float | None = None
    ldmc_n: int | None = None
    height_avg: float | None = None
    height_sd: float | None = None
    height_n: int | None = None
    leaf_area_avg: float | None = None
    leaf_area_sd: float | None = None
    leaf_area_n: int | None = None
    sla_avg: float | None = None
    sla_sd: float | None = None
    sla_n: int | None = None
    references: List[str] = []

class SpeciesBatchRequest(BaseModel):
    species: List[str] = Field(..., min_length=1, max_length=1000)

class SpeciesBatchResponse(BaseModel):
    found: List[SpeciesAgg]
    missing: List[str]

class Taxon(BaseModel):
    accepted_name: str | None = None
    accepted_scientific_name: str | None = None
    matched_name: str | None = None
    scientific_name: str | None = None
    status: str | None = None
    is_synonym: bool = False
    match_type: str | None = None
    confidence: float | None = None
    edit_distance: int | None = None
    sources: List[str] = []
    kingdom: str | None = None
    phylum: str | None = None
    class_name: str | None = None
    order: str | None = None
    family: str | None = None
    genus: str | None = None

class TaxonomyResult(BaseModel):
    input_name: str
    match_type: str
    best: Taxon | None = None
    alternatives: List[Taxon] = []
    ambiguous: bool = False

class TaxonomyBatchRequest(BaseModel):
    species: List[str] = Field(..., min_length=1, max_length=1000)

class TaxonomyBatchResponse(BaseModel):
    results: List[TaxonomyResult]


# Query
@app.post("/species/batch", response_model=SpeciesBatchResponse)
@limiter.limit("10/minute")
@limiter.limit("100/hour")
@limiter.limit("1000/day")
def get_species_batch(
    request: Request,
    payload: SpeciesBatchRequest,
):
    seen = set()
    clean = [s.strip() for s in payload.species if (s2 := s.strip()) and not (s2 in seen or seen.add(s2))]
    if not clean:
        return {"found": [], "missing": payload.species}

    sql = text("""
        SELECT
            species,
            ssd_avg, ssd_sd, ssd_n,
            leaf_n_avg, leaf_n_sd, leaf_n_n,
            seed_mass_avg, seed_mass_sd, seed_mass_n,
            ldmc_avg, ldmc_sd, ldmc_n,
            height_avg, height_sd, height_n,
            leaf_area_avg, leaf_area_sd, leaf_area_n,
            sla_avg, sla_sd, sla_n,
            reference_json
        FROM agg
        WHERE LOWER(species) IN :species_list
    """).bindparams(bindparam("species_list", expanding=True))

    binomial = {s: " ".join(s.split()[:2]).lower() for s in clean}

    with engine.begin() as conn:
        rows = conn.execute(sql, {"species_list": list(set(binomial.values()))}).mappings().all()

    found = []
    for r in rows:
        record = dict(r)
        reference_json = record.pop("reference_json", None)
        record["references"] = json.loads(reference_json) if reference_json else []
        found.append(record)

    found_names_lower = {r["species"].lower() for r in found}
    missing = [s for s in clean if binomial[s] not in found_names_lower]

    return {"found": found, "missing": missing}


def _parse_gn_result(r: dict) -> Taxon:
    ranks = r.get("classificationRanks", "").split("|")
    path  = r.get("classificationPath", "").split("|")
    clf   = dict(zip(ranks, path))

    return Taxon(
        accepted_name   = r.get("currentCanonicalSimple"),
        accepted_scientific_name = r.get("currentName"),
        matched_name    = r.get("matchedCanonicalSimple"),
        scientific_name = r.get("matchedName"),
        status          = r.get("taxonomicStatus"),
        is_synonym      = bool(r.get("isSynonym", False)),
        match_type      = r.get("matchType"),
        confidence      = r.get("sortScore"),
        edit_distance   = r.get("editDistance"),
        sources         = [GN_SOURCES.get(r.get("dataSourceId"), r.get("dataSourceTitleShort"))],
        kingdom         = clf.get("kingdom"),
        phylum          = clf.get("phylum") or clf.get("division"),
        class_name      = clf.get("class"),
        order           = clf.get("order"),
        family          = clf.get("family"),
        genus           = clf.get("genus"),
    )


def _rank_candidates(results: List[dict]) -> List[Taxon]:
    merged: dict[str, Taxon] = {}
    for r in results:
        key = (r.get("currentCanonicalSimple") or "").lower()
        if not key:
            continue
        if key in merged:
            src = _parse_gn_result(r).sources[0]
            if src not in merged[key].sources:
                merged[key].sources.append(src)
        else:
            merged[key] = _parse_gn_result(r)

    return sorted(
        merged.values(),
        key=lambda t: (-len(t.sources), t.is_synonym, -(t.confidence or 0)),
    )


def _is_ambiguous(cands: List[Taxon]) -> bool:
    if len(cands) < 2:
        return False
    best, second = cands[0], cands[1]
    return best.is_synonym or len(best.sources) <= len(second.sources)


@app.post("/taxonomy/batch", response_model=TaxonomyBatchResponse)
@limiter.limit("10/minute")
@limiter.limit("100/hour")
@limiter.limit("1000/day")
def get_taxonomy_batch(
    request: Request,
    payload: TaxonomyBatchRequest,
):
    names = [n.strip().capitalize() for n in payload.species if n.strip()]
    if not names:
        return {"results": []}
    try:
        resp = http.post(GN_URL, json={
            "nameStrings": names,
            "dataSources": list(GN_SOURCES.keys()),
            "withAllMatches": True,
        }, timeout=30)
        resp.raise_for_status()
        gn_names = resp.json().get("names", [])
    except http.RequestException as e:
        raise HTTPException(502, f"GNverifier request failed: {e}")
    results = []
    for name, entry in zip(names, gn_names):
        candidates = _rank_candidates(entry.get("results", []))
        if entry.get("matchType") in (None, "NoMatch", "PartialExact", "PartialFuzzy") or not candidates:
            results.append(TaxonomyResult(input_name=name, match_type="NoMatch"))
            continue

        results.append(TaxonomyResult(
            input_name   = name,
            match_type   = entry["matchType"],
            best         = candidates[0],
            alternatives = candidates[1:1 + MAX_ALTERNATIVES],
            ambiguous    = _is_ambiguous(candidates),
        ))

    return {"results": results}