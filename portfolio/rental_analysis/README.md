# Nitra rental listing analysis

A reproducible exploratory analysis of data collected by my Telegram rental bot. The business question is: how do stored asking prices vary across the bot's housing categories, and what share of the collected offers falls below EUR 300, 500 and 700?

## Results

The 18 September 2026 snapshot contains **299 listing records** from Bazos (85), Nehnutelnosti (175) and Spolubyvanie (39). After scope and quality exclusions, **250 records** remain: 74 labelled `studio` and 176 labelled `apartment`.

| Bot housing label | Records | Median stored price | Mean stored price | At or below EUR 500 | At or below EUR 700 |
|---|---:|---:|---:|---:|---:|
| studio | 74 | EUR 550 | EUR 532.84 | 25 / 74 (33.8%) | 73 / 74 (98.6%) |
| apartment | 176 | EUR 720 | EUR 717.01 | 5 / 176 (2.8%) | 85 / 176 (48.3%) |

1. In the included records, the `studio` label has a EUR 170 lower median than `apartment`. These are bot categories, not independently verified dwelling classes.
2. EUR 500 captures one third of the `studio` records but only 2.8% of the `apartment` records. This supports starting a budget-oriented search with smaller units; it does not establish current availability or total monthly cost.
3. Four unusually cheap apartment-labelled records had shared/per-person pricing or insufficient descriptions. Excluding them prevents those records from being presented as verified whole-apartment bargains. No included record has a stored price at or below EUR 300; this is not evidence that such rentals do not exist in Nitra.

![Price distribution](results/01_price_distribution.png)
![Median prices](results/02_median_prices.png)
![Budget thresholds](results/03_budget_shares.png)

## Data and quality decisions

- Observation unit: one stored listing URL, **not one distinct physical property**. Reposts and cross-site duplicates may remain.
- Coverage: first detected dates range from 27 June to 18 September 2026. Collection has a known historical gap after 13 July and before the database migration on 20 August. This is not a continuous or representative market sample.
- The database snapshot was read in a repeatable-read, read-only transaction. The bot and its production data were not modified.
- Exclusions, in order: housing-wanted records (4); categories outside apartment/studio scope (41); two shared/per-person apartment-labelled offers; two apartment-labelled offers with insufficient descriptions to establish price basis. There were no additional canonical-URL duplicates or non-positive prices excluded.
- `studio` is the bot's combined category for studios and some one-room apartments. Other one-room listings can still be labelled `apartment`; therefore the categories must not be interpreted as a validated bedroom-count classification.
- Stored prices may include or exclude utilities. One reviewed record stores EUR 630 while its description quotes EUR 830 including utilities. Prices are deliberately not renamed “total monthly rent”. There was no full manual audit of all descriptions.
- `restored_archive` identifies recovered historical data. It does **not** indicate whether the offer has been rented, expired or remains available. Both cohorts are included: 76 restored and 174 other records.
- No contact details, descriptions, addresses, user/payment records or source URLs are distributed in the numeric snapshot. Anonymous duplicate-group hashes support sensitivity checks without publishing original text.

## Sensitivity checks

The full snapshot has 13 repeated normalized title-price-location groups (15 additional records). These are potential duplicates, not proven identical properties; they remain in the primary analysis. Keeping one record per group in the included sample leaves 240 records. Category means move from EUR 717.01 to EUR 715.20 for `apartment`, and EUR 532.84 to EUR 533.75 for `studio`.

Historical composition matters more: apartment-labelled records average EUR 559.41 in the recovered cohort (n=17) versus EUR 733.86 in the other cohort (n=159). This is **not** a price-growth estimate: both listing mix and classification differ. A time-trend or market-wide affordability claim would require better coverage and normalized unit definitions.

## Reproduce

Requires Python 3.10+ and SQLite 3.25+ (included with modern Python).

```sh
python -m venv .venv
# Activate the environment for your operating system.
python -m pip install -r requirements.txt
python analyze.py
```

Run these commands from this directory. The script reads `snapshot.json`, executes `analysis.sql` in an in-memory SQLite database, exports `results/summary.json` and regenerates all three charts. No database credentials or live scraping are needed. SQL medians and budget counts are independently checked against Python calculations.

## Files

- `snapshot.json`: sanitized listing-level numeric snapshot and exclusion flags.
- `snapshot_metadata.json`: snapshot provenance and private source checksum.
- `analysis.sql`: filtering, window functions for medians and conditional budget aggregation.
- `analyze.py`: reproducible execution, independent checks, visualizations and sensitivity analysis.
- `results/`: outputs generated from the snapshot.
- `INTERVIEW_NOTES_RU.md`: explanation and practice questions.

## Project context

The collection system is [Nitra Rental Bot](https://github.com/Dan-Marshal/nitra-rental-bot), with a [public Telegram channel](https://t.me/NitraPrenajom). The project includes scraping, PostgreSQL storage, categorization, user filters and Telegram notifications. Analysis and documentation were developed with AI assistance; all published calculations are reproducible. This case study makes no claim about investment returns, property valuations or achieved rental prices.
