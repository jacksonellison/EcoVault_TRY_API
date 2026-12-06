-- Step 1: Import
CREATE OR REPLACE TABLE import AS
SELECT *
FROM read_csv('try_export.txt', delim = '\t', header = true,
              quote = '', ignore_errors = true);

-- Step 2: Clean
CREATE OR REPLACE TABLE clean AS
SELECT *
FROM import
WHERE TraitID IN (4, 14, 26, 47, 3106, 3110, 3112, 3116, 3117)
  AND DataID  IN (4, 2568, 15, 30, 177, 258, 19, 448, 504, 9946,
                  6577, 6579, 6583, 6584)
  AND StdValue IS NOT NULL 
  AND UnitName IS NOT NULL
  AND (ErrorRisk IS NULL OR ErrorRisk <= 4)
  AND OrigObsDataID IS NULL;

-- Step 3: Aggregate
CREATE OR REPLACE TABLE aggregate AS
SELECT
    AccSpeciesName species,
    round(avg(StdValue)           FILTER (WHERE TraitID = 4), 3)              AS ssd_avg,
    round(stddev_samp(StdValue)   FILTER (WHERE TraitID = 4), 3)              AS ssd_sd,
    count(*)                      FILTER (WHERE TraitID = 4)                  AS ssd_n,
    round(exp(StdValue)           FILTER (WHERE TraitID = 14), 2)             AS leaf_n_avg,
    round(stddev_samp(StdValue)   FILTER (WHERE TraitID = 14), 2)             AS leaf_n_sd,
    count(*)                      FILTER (WHERE TraitID = 14)                 AS leaf_n_n,
    round(avg(StdValue)           FILTER (WHERE TraitID = 26), 3)             AS seed_mass_avg,
    round(stddev_samp(StdValue)   FILTER (WHERE TraitID = 26), 3)             AS seed_mass_sd,
    count(*)                      FILTER (WHERE TraitID = 26)                 AS seed_mass_n,
    round(avg(StdValue)           FILTER (WHERE TraitID = 47), 3)             AS ldmc_avg,
    round(stddev_samp(StdValue)   FILTER (WHERE TraitID = 47), 3)             AS ldmc_sd,
    count(*)                      FILTER (WHERE TraitID = 47)                 AS ldmc_n,
    round(avg(StdValue)           FILTER (WHERE TraitID = 3106), 3)           AS height_avg,
    round(stddev_samp(StdValue)   FILTER (WHERE TraitID = 3106), 3)           AS height_sd,
    count(*)                      FILTER (WHERE TraitID = 3106)               AS height_n,
    round(avg(StdValue)           FILTER (WHERE TraitID IN (3110, 3112)), 1)  AS leaf_area_avg,
    round(stddev_samp(StdValue)   FILTER (WHERE TraitID IN (3110, 3112)), 1)  AS leaf_area_sd,
    count(*)                      FILTER (WHERE TraitID IN (3110, 3112))      AS leaf_area_n,
    round(avg(StdValue)           FILTER (WHERE TraitID IN (3116, 3117)), 2)  AS sla_avg,
    round(stddev_samp(StdValue)   FILTER (WHERE TraitID IN (3116, 3117)), 2)  AS sla_sd,
    count(*)                      FILTER (WHERE TraitID IN (3116, 3117))      AS sla_n,
    to_json(array_agg(DISTINCT reference ORDER BY reference)) AS reference_json
FROM clean
GROUP BY species;

-- Step 4: Export
ATTACH 'database.sqlite' AS out (TYPE sqlite);
CREATE OR REPLACE TABLE out.agg AS SELECT * FROM aggregate;
DETACH out;