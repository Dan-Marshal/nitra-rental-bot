-- SQLite 3.25+; used by analyze.py. Snapshot is read-only and local.
CREATE VIEW clean AS
SELECT * FROM listings WHERE exclusion_reason = 'included';

CREATE VIEW price_summary AS
WITH ranked AS (
 SELECT housing_type, advertised_price_eur,
 ROW_NUMBER() OVER (PARTITION BY housing_type ORDER BY advertised_price_eur) AS rn,
 COUNT(*) OVER (PARTITION BY housing_type) AS total
 FROM clean
)
SELECT housing_type, COUNT(*) AS n,
 ROUND(AVG(advertised_price_eur),2) AS mean_eur,
 AVG(CASE WHEN rn IN ((total+1)/2, (total+2)/2) THEN advertised_price_eur END) AS median_eur,
 MIN(advertised_price_eur) AS min_eur,MAX(advertised_price_eur) AS max_eur
FROM ranked GROUP BY housing_type;

CREATE VIEW budget_summary AS
WITH thresholds(budget) AS (VALUES (300),(500),(700))
SELECT housing_type,budget,
 SUM(CASE WHEN advertised_price_eur <= budget THEN 1 ELSE 0 END) AS offers,
 COUNT(*) AS total,
 ROUND(100.0*SUM(CASE WHEN advertised_price_eur <= budget THEN 1 ELSE 0 END)/COUNT(*),1) AS share_pct
FROM clean CROSS JOIN thresholds GROUP BY housing_type,budget;
