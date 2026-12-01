# Real Estate Listing Deduplication Architecture 🧠🔍

This document details the multi-portal duplicate detection engine powering **Nitra Rental Bot**: from the **Parse-First, Deduplicate-Second** pipeline and financial normalization (`total_monthly_price`) to 64-bit perceptual image hashing (`dHash`), the 9-rule guardrail veto matrix, positive heuristic matchers, and **JEV Top-15 Probabilistic Gray-Zone Verification**.

---

## 📌 1. Problem Statement: Why Naive Deduplication Fails

In the Slovak rental real estate market (covering **Bazoš.sk**, **Nehnuteľnosti.sk**, and **Spolubývanie.sk**), listings present five distinct domain challenges:

1. **Base Rent vs. All-Inclusive Price Discrepancies:** An owner lists a 1-room flat on *Bazoš.sk* for **650 €** (*vrátane energií* — utilities included), while a real estate agency lists the exact same property on *Nehnuteľnosti.sk* for **500 €** in the price box and writes *"+ 150 € energie"* in the description. Comparing raw portal prices sees a 150 € (23%) gap and fails to merge them.
2. **Cross-Portal Agency Boilerplates:** The same agency posts a property on *Nehnuteľnosti.sk* with 30 lines of legal disclaimers, brokerage fees, and energy certificates, while posting three concise sentences on *Bazoš.sk*. Naive string similarity yields only 30–40%.
3. **False Merges in Multi-Unit Residential Complexes:** In major developments (*Zelené dvory*, *Novostavba Jelenecká*, *Rezidencia Tabáň*, *Trieda Andreja Hlinku*), dozens of distinct apartments are listed at identical price points (e.g. 650 €). Naive fuzzy matching collapses a 1-room flat on the 2nd floor into a 2-room flat on the 7th floor.
4. **Serial Reposters on Spolubývanie:** Individual room landlords repeatedly repost the identical room offer every few days, slightly rewording descriptions and varying prices by ±5 € (145 € $\leftrightarrow$ 150 €).
5. **Inflective Slovak Morphology:** Street and district names rarely appear in nominative singular form: *«byt na Chrenovej»*, *«v Čermáni»*, *«na Zobore»*, *«na Župnom námestí»*.

---

## 🏗 2. Parse-First, 3-Stage Deduplication Pipeline

To eliminate the *Base Rent vs. Total Rent* blind spot, the pipeline in [`bot/scheduler/jobs.py`](bot/scheduler/jobs.py) executes **64-bit perceptual image hashing (`dHash`)** and **3-layer AI feature extraction (`analyze_listing_with_ai`) BEFORE deduplication**.

Every incoming listing enters `find_duplicate_candidate()` with its reconciled `total_monthly_price`, canonical `subtype`, `area_m2`, `floor`, and `image_hash` already resolved:

```mermaid
flowchart TD
    A["New Scraped Listing (Raw HTML/RSS)"] --> B["Exact URL Check in DB (listing_exists)"]
    B -- "URL already in DB" --> C["Skip (Already Stored)"]
    B -- "New URL" --> D["Compute 64-bit Perceptual dHash (image_hash)"]
    
    D --> E["3-Layer AI & Regex Enrichment (analyze_listing_with_ai)<br/>Resolves total_monthly_price, subtype, area_m2, floor, street"]
    E --> F["SQL Candidate Pre-filter (PostgreSQL, <= 45 days)<br/>COALESCE(total_monthly_price, price) within 10% (5% rooms)<br/>OR exact image_hash match"]
    
    F --> G{"Stage 1: Guardrail Veto Matrix<br/>(compare_listings)"}
    G -- "Hard conflict (rooms, floor, area, street, gender, price)" --> H["VETO: Not a Match"]
    G -- "Zero contradictions" --> I{"Stage 2: Deterministic & Photo Matchers"}
    
    I -- "Match: same_phone / same_image_hash (dHash <= 5)<br/>same_street / title / text / text_price_drop" --> J["DUPLICATE (is_duplicate = 1)"]
    I -- "No deterministic match, but text_sim >= 48%" --> K{"Stage 3: JEV Top-15 Probabilistic Verifier<br/>(POST /v1/systemone)"}
    
    K -- "JEV Probability >= 80%" --> J
    K -- "Distinct Property (< 80%)" --> L["UNIQUE LISTING (is_duplicate = 0)"]
    H -- "All candidates vetoed" --> L
    
    J --> M["DB Write: Save full AI tags with is_duplicate = 1,<br/>link duplicate_of = root_id, bump original repost_count"]
    L --> N["DB Write: Save with is_duplicate = 0<br/>& Trigger Instant Telegram Alerts"]
```

---

## 🛡 3. Stage 1: Guardrail Veto Matrix

Core architectural principle: **Never mark a distinct property as a duplicate (*Zero False Merges*)**.

Before evaluating positive text or photo rules, `compare_listings()` in [`bot/utils/dedup.py`](bot/utils/dedup.py) checks 9 physical and financial attributes. Any explicit contradiction immediately halts comparison with a `veto:*` verdict:

| Veto Rule | Trigger Condition in Code | Special Handling / Exceptions | Prevented Error Example |
|---|---|---|---|
| **Price (`veto:price`)** | $\frac{\|P_1 - P_2\|}{\max(P_1, P_2)} > \text{limit}$ on `total_monthly_price` | $\le 5\%$ for Spolubývanie; $\le 10\%$ for standard flats; expanded to **$\le 25\%$** when perceptual `image_hash` matches (`dHash <= 5` bits) | 650 € flat vs 750 € flat on same street |
| **Room Count (`veto:rooms`)** | $R_1 \ne R_2$ | **Studio (`0`) and 1-room (`1`) are compatible** (`{0, 1}` allowed; agencies use *garsónka* and *1-izbový* interchangeably) | 2-room flat (650 €) vs 1-room flat (650 €) on Jelenecká |
| **Spolubývanie Room Type (`veto:room_type`)** | $T_1 \ne T_2$ (`1L` vs `2L` vs `3L`) | Scoped to Spolubývanie listings; checks description first for *"v 2-lôžkovej izbe"* | 1-bed private room vs 2-bed shared room on Golianova |
| **Gender Policy (`veto:gender`)** | $G_1 \ne G_2$ (`female` vs `male` vs `any`) | Extracted from Spolubývanie requirement block | Female-only room never merged with male/any-gender room |
| **Floor (`veto:floor`)** | $F_1 \ne F_2$ | Extracted via AI + `\d+\s*\.\s*(?:posch\|podlaž)` regex | 2nd floor flat vs 7th floor flat in *Zelené dvory* |
| **Floor Area (`veto:area`)** | $\|\Delta A\| > \max(4.0, 0.15 \times \max(A_1, A_2))$ | Resolved from `area_m2` or regex (*výmera, plocha, rozloha*) | 48 $\text{m}^2$ flat never merged with 65 $\text{m}^2$ flat |
| **Street Conflict (`veto:street`)** | Both streets known and $S_1 \cap S_2 = \emptyset$ | Supports residential project aliases (*ORBIS*, *Tabáň*, *Zelené dvory*) | Potravinárska vs Kmeťova |
| **District Conflict (`veto:district`)** | Both districts known, $D_1 \cap D_2 = \emptyset$, and streets disagree | If street matches, district disagreement is ignored (safeguard against agency errors) | Diely vs Chrenová |
| **Location Column (`veto:location_column`)** | Meaningful raw location tokens disjoint | Strips postal codes and stopwords (*nitra, okres, ulica*) | `Klokočina` vs `Zobor` |

> [!IMPORTANT]
> **Fail-Open Policy:** If an attribute (e.g. floor or area) is omitted in either listing, the veto is **not triggered**. A veto requires explicit, mutually contradictory verified facts from both sources.

---

## 🎯 4. Stage 2: Deterministic & Perceptual Photo Matchers

If all veto checks pass, `compare_listings()` evaluates positive matchers in priority order:

```mermaid
flowchart LR
    subgraph R1["1. Phone & Photo Matchers"]
        P1["Same Phone Number<br/>(same_phone)"]
        P2["Same Image URL /<br/>64-bit dHash <= 5 bits<br/>(same_image_hash)"]
    end

    subgraph R2["2. Street & Text Matchers"]
        S1["Spolubývanie: Street/Loc +<br/>RoomType + Text >= 75%"]
        S2["Flats: Same Street +<br/>Price <= 6% + Text >= 75%"]
        S3["Flats: Same Street +<br/>Title >= 95% + Price <= 3%"]
    end

    subgraph R3["3. High Overlap Matchers"]
        T1["Title >= 90% +<br/>Text >= 60% + Price <= 3.5%"]
        T2["Text >= 82% +<br/>Title >= 70% + Price <= 6%"]
        T3["Copy-Paste Price Drop:<br/>Text >= 92% + Title >= 85% + Price <= 10%"]
    end
```

### Exact Heuristic Criteria in [`bot/utils/dedup.py`](bot/utils/dedup.py):

1. **Same Phone Number (`same_phone`):**
   * Shared normalized Slovak phone number (`09xx xxx xxx`) within $\le 3.5\%$ price diff on Spolubývanie, or $\le 6.0\%$ on apartments when corroborated by shared street, matching photo (`dHash <= 5`), or $\ge 40\%$ text/title similarity (prevents merging distinct flats managed by the same real estate broker).
2. **Perceptual Photo Hash & Image URL (`same_image_url`, `same_image_hash`):**
   * Applied to apartment portals (`Bazoš.sk` and `Nehnuteľnosti.sk`).
   * Computes a 64-bit difference hash (`compute_image_dhash`) on an $9 \times 8$ grayscale thumbnail grid.
   * If Hamming distance `image_hash_distance(h1, h2) <= 5` bits within a $\le 25\%$ price window, returns `True, 100.0, "same_image_hash"`.
   * *Impact:* Catches cross-portal agency reposts even when the title and description are completely rewritten (**270 duplicates in the database matched with `image_hash`**).
3. **Spolubývanie Room Match (`spolu:same_street_text`):**
   * Both listings on Spolubývanie + shared street or location tokens + identical `room_type` (`1L`/`2L`/`3L`) + price diff $\le 3.5\%$ + sanitized text similarity $\ge 75\%$.
4. **Confirmed Street + Text (`same_street`):**
   * Shared street or residential project alias + price diff $\le 6.0\%$ + sanitized text similarity $\ge 75\%$.
5. **Confirmed Street + Title (`same_street_title`):**
   * Shared street or project alias + title similarity $\ge 95\%$ + price diff $\le 3.0\%$.
6. **Near-Identical Title (`title`):**
   * Non-Spolubývanie pair + title similarity $\ge 90\%$ + price diff $\le 3.5\%$ + text similarity $\ge 60\%$.
7. **Deep Text Overlap (`text`):**
   * Non-Spolubývanie pair + sanitized text similarity $\ge 82\%$ + title similarity $\ge 70\%$ + price diff $\le 6.0\%$.
8. **Copy-Paste with Price Adjustment (`text_price_drop`):**
   * Sanitized text similarity $\ge 92\%$ + title similarity $\ge 85\%$ + price diff $\le 10.0\%$ (catches landlords re-uploading the exact same ad after lowering or raising the rent by 30–50 €).

---

## 🤖 5. Stage 3: JEV Top-15 Probabilistic Gray-Zone Verification

When a pair passes all Stage 1 vetoes (zero physical contradictions) and has meaningful text overlap ($\text{text\_sim} \ge 48\%$), but falls slightly below Stage 2's rigid deterministic thresholds (e.g., two agencies describing the same flat in different words), it is collected as a **gray-zone candidate**.

`verify_top_candidates_with_jev()` in [`bot/utils/dedup.py`](bot/utils/dedup.py#L599-L726) resolves up to **15 candidates in a single parallel API call** (`POST https://api.typesafe.ai/v1/systemone`):

* **Structured State Payload:** Passes the target listing and up to 15 candidates with their structured attributes (`source`, `price_eur`, `rooms`, `area_m2`, `floor`, `streets`, `districts`, `title`, `clean_text`, `fuzzy_score`).
* **Parallel `noul` + `choice` Evaluation:**
  * Evaluates `dup_<id>` (`type: "noul"`) for each candidate to obtain an calibrated probability $[0, 1]$ that both ads represent the exact same physical unit.
  * Evaluates `best_match` (`type: "choice"`) across all candidate keys plus `"none"`.
* **Decision Threshold:** Marks the listing as a duplicate of the highest-probability candidate if JEV confidence is **$\ge 80\%$ (`threshold = 0.80`)**.

---

## 🔤 6. Text Normalization & Slovak Morphology

Effective feature extraction and fuzzy comparison rely on domain-specific normalization in [`bot/utils/dedup.py`](bot/utils/dedup.py):

1. **Agency Boilerplate Stripping (`AGENCY_BOILERPLATE_PATTERNS`):**
   * Truncates legal footers, broker signatures, and energy certificate disclaimers (*«zabezpečujeme kompletný právny servis»*, *«energetický certifikát»*, *«maklér:»*, *«obhliadky sú možné»*) before computing RapidFuzz token sets.
2. **Slovak Street Declension Handling (`_street_pattern`):**
   * Feminine street adjectives ending in *-a/-á* dynamically compile into case endings `(?:á|a|ej|ou|u|ú)`, matching *Potravinárska* $\rightarrow$ *Potravinárskej*, *Štúrova* $\rightarrow$ *Štúrovej*.
3. **Residential Project Aliases (`_STREET_ALIASES`):**
   * Maps development names to canonical streets: *Dúhové bývanie* $\rightarrow$ *Potravinárska*, *ORBIS* $\rightarrow$ *Piaristická*, *Rezidencia Tabáň* $\rightarrow$ *Palánok*, *Zelené dvory* $\rightarrow$ *Hornostavská*, *Slnečná pláň* $\rightarrow$ *Na slnečnej pláni*.
4. **Nitra District & OSM Geo-Mapping (`NEIGHBORHOOD_PATTERNS` & `nitra_streets.json`):**
   * Matches Nitra districts in locative/genitive cases (*na Chrenovej*, *v Čermáni*, *na Zobore*) and resolves **713 streets** from OpenStreetMap to exact coordinates (`lat`, `lon`) and districts.

---

## 📊 7. Production Database Verification & Metrics

Current production PostgreSQL statistics (snapshot: **December 2026**) across **1,055 total scraped listings**:

| Metric | Production Value | Notes |
|---|:---:|---|
| **Total Scraped Listings** | **1,055** | Across `Bazoš.sk` (489), `Nehnuteľnosti.sk` (435), `Spolubývanie.sk` (131) |
| **Detected Duplicates (`is_duplicate = 1`)** | **411 (39.0%)** | Caught via `dHash`, `total_monthly_price`, RapidFuzz & JEV Top-15 |
| **Duplicates Matched with `image_hash`** | **270** | Cross-portal & reposted flats caught via 64-bit perceptual `dHash` |
| **Demanded / Spam / Short-Term / Commercial Filtered** | **21** | Filtered via JEV `classification` (`demand`/`spam`/`short_term`) & `property_kind` |
| **Clean Unique Residential Offers** | **623** | Active deduplicated residential dataset |
| **False Merges (False Positives)** | **0** | Protected by the 9-rule Stage 1 Guardrail Veto Matrix |

---

## 💻 8. Source Code References

* **[bot/utils/dedup.py](bot/utils/dedup.py)** — 64-bit perceptual `compute_image_dhash()`, feature builder `build_features()`, Stage 1+2 `compare_listings()`, and Stage 3 `verify_top_candidates_with_jev()`.
* **[bot/utils/ai.py](bot/utils/ai.py)** — 3-layer enrichment pipeline (`extract_deterministic_features`, `call_jev_classifier`, `merge_tags`) computing `total_monthly_price` and `price_scope` prior to deduplication.
* **[bot/db/queries.py](bot/db/queries.py)** — `find_duplicate_candidate()` SQL pre-filtering on `COALESCE(total_monthly_price, price)` and `image_hash`, plus cluster root resolution (`_ROOT_SQL`).
* **[bot/scheduler/jobs.py](bot/scheduler/jobs.py)** — Orchestrator `fetch_all_sources()` running image hashing $\rightarrow$ AI enrichment $\rightarrow$ deduplication $\rightarrow$ subscriber notifications.
