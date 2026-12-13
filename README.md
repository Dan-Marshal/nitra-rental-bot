# Nitra Rental Bot & Market Analytics

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Render%2FSupabase-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![JEV TypeSafe AI](https://img.shields.io/badge/AI-JEV_SystemOne-10B981)](https://typesafe.ai/)
[![Power BI](https://img.shields.io/badge/Power_BI-Analytics-F2C811?logo=powerbi&logoColor=black)](https://powerbi.microsoft.com/)
[![Aiogram 3](https://img.shields.io/badge/Aiogram-3.x-2CA5E0?logo=telegram&logoColor=white)](https://docs.aiogram.dev/)

An automated real estate intelligence pipeline, Telegram notification service, and market analytics platform for the long-term rental market in **Nitra, Slovakia**.

The system scrapes listings from three major Slovak real estate portals (`Nehnuteľnosti.sk`, `Bazoš.sk`, `Spolubývanie.sk`), structures messy text via a **3-layer hybrid AI pipeline (Regex + JEV TypeSafe AI + Sanity Guardrails)**, eliminates cross-portal duplicates using **total monthly rent + 64-bit perceptual image hashing (`dHash`)**, and powers both real-time Telegram alerts and interactive market analytics.

> 🌐 **Live Interactive Dashboard:** **[Nitra Rental Market Analytics](https://nitra-rental-analytics.mr-danij.workers.dev)** (EN / SK / UA)  
> 📢 **Live Telegram Channel (Web Preview):** [@NitraPrenajom](https://t.me/s/NitraPrenajom) *(no Telegram account required)*

[![Nitra Rental Market Analytics Dashboard](docs/dashboard_preview.png)](https://nitra-rental-analytics.mr-danij.workers.dev)

---

## 📊 Market Analysis & Key Findings

All metrics below are computed directly from the production PostgreSQL database (snapshot: **December 2026**) across **623 unique residential rental offers** (filtered from **1,055 scraped ads** after removing **411 duplicate reposts (39.0%)** and **21 demand/spam/short-term/commercial ads**: $1055 - 411 - 21 = 623$).

### 1. Rental Price Overview by Property Subtype

| Subtype (`subtype`) | Active Offers ($n$) | Share of Supply | Total Rent incl. Utilities (Median) | Core Market `Q1 – Q3` (Total Rent) | Min – Max (Total Rent) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Shared Bed / Spot (`bed_in_room`)** | 67 | 10.8% | **150 €** | **145 – 228 €** | 100 – 400 € |
| **Private Room (`room`)** | 22 | 3.5% | **285 €** | **244 – 300 €** | 140 – 400 € |
| **Studio (`garsonka`)** | 55 | 8.8% | **450 €** | **430 – 480 €** | 300 – 550 € |
| **1-Room Flat (`1_izb` / `1_5_izb`)** | 122 | 19.6% | **580 €** | **550 – 600 €** | 350 – 850 € |
| **2-Room Flat (`2_izb`)** | 216 | 34.7% | **700 €** | **650 – 750 €** | 450 – 1 200 € |
| **3-Room Flat (`3_izb`)** | 115 | 18.5% | **800 €** | **750 – 900 €** | 500 – 1 300 € |
| **4-Room Flat (`4_izb`)** | 11 | 1.8% | **1 100 €** | **825 – 1 275 €** | 700 – 1 450 € |
| **Other / Houses (`apartment_generic`)** | 15 | 2.4% | **800 €** | **725 – 905 €** | 620 – 1 150 € |
| **Total / Market Summary** | **623** | **100.0%** | **650 €** | **520 – 750 €** | **100 – 1 450 €** |

---

### 2. Key Market Insights

#### 🔍 1. Bazoš vs. Nehnuteľnosti Price Myth (Sample Composition Disparity)
A common assumption in Slovakia is that private listings on free classifieds (`Bazoš.sk`) are cheaper than agency listings on paid portals (`Nehnuteľnosti.sk`).
* **Overall Aggregate:** Across all listings, the overall median on `Bazoš.sk` (**600 €**) appears **109 € lower** than on `Nehnuteľnosti.sk` (**709 €**).
* **Category-Level Reality:** When broken down by identical apartment subtypes (`total_monthly_price`), the gap nearly vanishes:
  * **1-Room Flats (`1_izb`):** **580 €** on Bazoš ($n=66$) vs. **575 €** on Nehnuteľnosti ($n=56$).
  * **2-Room Flats (`2_izb`):** **680 €** on Bazoš ($n=104$) vs. **700 €** on Nehnuteľnosti ($n=112$) once separate agency utility fees (`+ 100–170 € energie`) are added to base rent.
* **Why the Overall Median Lies:** Real estate agencies on paid `Nehnuteľnosti.sk` rarely list budget studios (`garsonka`) — **53 of 55 studios (96.4%)** are posted on `Bazoš.sk`, which pulls Bazoš's aggregate median down.

#### 🔍 2. Small Price Gap Between `2-izbový` and `3-izbový` Flats (+120 € vs. +100 €)
In Slovak real estate, room counts include the living room (`1-izbový` = 1 main room + separate kitchen; `2-izbový` = 1 bedroom + living room; `3-izbový` = 2 bedrooms + living room).
* Moving from a `garsonka` (**450 €**) to a `1-izbový` (**580 €**) adds **+130 €/mo**, and moving to a `2-izbový` (**700 €**) adds another **+120 €/mo**.
* Moving from a `2-izbový` (**700 €**) to a `3-izbový` (**800 €**) for a second isolated bedroom adds only **+100 €/mo (+14.3%)**.
* **Takeaway (Tenant Unit Economics):** Sharing a `3-izbový` flat between two students or colleagues (each gets an isolated bedroom + shared living room) costs **~400 € per person**, compared to **580 €** for a solo `1-izbový` flat.

#### 🔍 3. Shared Beds (`150 €`) vs. Private Rooms (`285 €`) & Per-Person Pricing Traps
Landlords in Nitra (a university city with UKF and SPU) frequently post student bed spots (*lôžko v 2-lôžkovej izbe*) or advertise a 3-room apartment at `220 €` in the portal price field while writing *"220 € / osoba / mesiac alebo 880 € celý byt"* in the description.
* **AI Resolution:** The JEV classifier (`room_or_spot` and `price_scope`) combined with Layer 3 sanity guards separates **shared beds (`bed_in_room`, $n=67$, median 150 €)** from **private non-walkthrough/walkthrough rooms (`room`, $n=22$, median 285 €)** and extracts full-apartment prices when multi-room flats are advertised at per-person rates.

#### 🔍 4. Reposting & Duplicate Rates by Source (39.0% Overall)
Out of **1,055** scraped ads, the deduplication engine flagged **411 duplicates**:
* **`Spolubývanie.sk` — 46.6% duplicates** (61 of 131 ads are repeated reposts of the same student rooms).
* **`Bazoš.sk` — 38.4% duplicates** (188 of 489 ads; landlords deleting and re-uploading listings every few days to bump search ranking).
* **`Nehnuteľnosti.sk` — 37.2% duplicates** (162 of 435 ads; multiple agencies listing the same property or re-uploading with base rent vs. total rent).

---

## 🏗 System Architecture & How It Works

The pipeline follows a **Parse-First, Deduplicate-Second** architecture: every new listing is enriched by the 3-layer AI pipeline *before* deduplication so that duplicate matching operates on reconciled `total_monthly_price` (base rent + utilities), canonical `subtype`, `area_m2`, and `floor`.

```mermaid
---
config:
  flowchart:
    padding: 25
    nodeSpacing: 30
    rankSpacing: 35
---
flowchart TD
    subgraph S1["1. Async Scraping & Image Hashing (Every 10m)"]
        A1["Nehnuteľnosti.sk<br/>(Cards + Next.js Detail)"]
        A2["Bazoš.sk<br/>(RSS + Detail Page)"]
        A3["Spolubývanie.sk"]
        IMG["64-bit Perceptual dHash<br/>(image_hash)"]
        A1 & A2 --> IMG
    end

    subgraph S2["2. 3-Layer AI & NLP Pipeline (bot/utils/ai.py)"]
        L1["Layer 1: Deterministic Regex & Geo<br/>(713 OSM Streets, m², Floor, Candidate €)"]
        L2["Layer 2: JEV TypeSafe AI (/v1/systemone)<br/>(16 Parallel Questions, Structured Choice/Noul)"]
        L3["Layer 3: Sanity Guardrails & Stitcher<br/>(total_monthly_price, per_person guard, RU/UK Text)"]
        L1 --> L2 --> L3
    end

    subgraph S3["3. Enriched 3-Stage Deduplication (bot/utils/dedup.py)"]
        D1["Stage 1: 9-Rule Veto Matrix<br/>(total_monthly_price, Rooms, m², Floor, Street)"]
        D2["Stage 2: Heuristics + Photo dHash<br/>(dHash <= 5 bits, Phone, RapidFuzz)"]
        D3["Stage 3: JEV Top-15 Verifier<br/>(Gray-Zone Probabilistic Match)"]
        D1 --> D2 --> D3
    end

    subgraph S4["4. Storage, Analytics & Delivery"]
        DB[("PostgreSQL<br/>(1,055 Ads / 623 Clean Offers)")]
        BI["Interactive Web Showcase<br/>& Power BI"]
        TG["Telegram Bot Alerts<br/>& Filter Mini App"]
    end

    IMG & A3 --> L1
    L3 --> D1
    D3 -->|"Unique (is_duplicate=0)"| DB
    D3 -->|"Duplicate (is_duplicate=1)"| DB
    DB --> BI & TG
```

### Core Pipeline Stages:

1. **Automated Data Collection ([`bot/parsers/`](bot/parsers/)):**
   * Fetches listings every 10 minutes from `nehnutelnosti.sk`, `bazos.sk`, and `spolubyvanie.sk` via async `httpx`.
   * On `Nehnuteľnosti.sk`, verifies canonical prices and descriptions directly from the detail page's Next.js state/DOM and handles thousand separators (`1 200 €`, `1.200 EUR`).
   * Downloads listing thumbnails to compute a 64-bit perceptual difference hash (`dHash`) for apartment listings (`image_hash`).

2. **3-Layer Hybrid AI Classification & Financial Decomposition ([`bot/utils/ai.py`](bot/utils/ai.py)):**
   * **Layer 1 (Deterministic Regex & OSM Geo-Mapper):** Extracts candidate euro amounts, area ($\text{m}^2$), floor (`poschodie` / `podlažie`), move-in dates, and amenities (with negation guards like *"bez balkóna"*), and maps **713 Nitra streets** from OpenStreetMap to exact coordinates and municipal districts (`nitra_streets.json`).
   * **Layer 2 (JEV TypeSafe AI — `POST /v1/systemone`):** Evaluates 16 structured questions (`choice` and `noul`) in a single parallel pass with calibrated confidence gating:
     * `classification`: `offer` vs. `short_term` (daily/weekend-only stays) vs. `demand` (tenant searching) vs. `spam` (furniture/commercial).
     * `property_kind` & `room_or_spot`: distinguishes `whole_unit`, `separate_room`, and `bed_in_room`.
     * `price_scope`: detects whether the listed price is `total_rent` for the entire unit or `per_person` (per student/bed).
     * `building_type`: `apartment_building` vs. `unit_in_house` (flat/studio inside a private family house) vs. `whole_house`.
     * Dynamic `utilities` & `deposit`: candidate euro amounts found in Layer 1 are injected as dynamic choice options (`extra_150`, `amount_600`) so JEV selects the exact utility fee and deposit without hallucinating numbers.
     * `furnished`, `condition`, `parking`, `availability`, `pets`, `gender`, `students_ok`, `couples_ok`, `non_smokers_only`.
   * **Layer 3 (Sanity Guardrails & Deterministic Localization):**
     * Reconciles `base_rent`, `utilities_fee`, and `total_monthly_price`.
     * Catches multi-room flats listed at `< 450 €` (either extracting the full apartment price from the text, e.g. `880 €` or `1 200 €`, or reclassifying per-person student ads to `bed_in_room`).
     * Deterministically stitches localized **Russian (`ru`)** and **Ukrainian (`uk`)** titles and descriptions from the validated tag dictionary.

3. **Enriched Cross-Portal Deduplication ([`bot/utils/dedup.py`](bot/utils/dedup.py), [`bot/db/queries.py`](bot/db/queries.py)):**
   * Operates *after* AI enrichment so an owner's all-inclusive ad on Bazoš (`650 € vrátane energií`) and an agency's split-price ad on Nehnuteľnosti (`500 € + 150 € energie`) compare as `total_monthly_price: 650 € == 650 €`.
   * Combines SQL candidate pre-filtering, a strict 9-rule Veto Matrix, perceptual photo matching (`dHash <= 5` bits — **270 duplicates matched with `image_hash`**), RapidFuzz text/title matchers, and **JEV Top-15 Probabilistic Gray-Zone Verification**. Full specification in [DEDUPLICATION.md](DEDUPLICATION.md).

4. **Telegram Bot, Mini App & Analytics Showcase ([`bot/handlers/`](bot/handlers/), [`bot/web/`](bot/web/)):**
   * Instant push alerts for subscribers matched by budget (`price_min` / `price_max`), housing type (`room` / `studio` / `apartment` / `shared`), gender restriction, and minus-words via a Telegram Mini App.
   * Delayed public broadcasting to `@NitraPrenajom`.

---

## 🛠 Tech Stack & Project Structure

| Component | Technologies |
| :--- | :--- |
| **Backend & Scraping** | Python 3.11+ (`asyncio`), `httpx`, `BeautifulSoup4`, `APScheduler` |
| **AI & NLP Pipeline** | **JEV TypeSafe AI** (`/v1/systemone`), morphological regexes, OSM street geo-coder |
| **Deduplication** | `RapidFuzz` (token set similarity), `Pillow` (64-bit `dHash` perceptual image matching), JEV Top-15 matcher |
| **Database & BI** | PostgreSQL (`asyncpg`), Interactive HTML/JS Analytics Showcase, Power BI |
| **Telegram & WebApp** | `aiogram 3.x`, Telegram Stars API, `aiohttp` (Mini App backend & healthchecks) |

```text
nitra-rental-bot/
├── bot/
│   ├── db/                 # PostgreSQL schema (models.py) and asyncpg queries (queries.py)
│   ├── handlers/           # Telegram commands, filters, and Stars payments
│   ├── parsers/            # Async scrapers for Nehnuteľnosti, Bazoš, and Spolubývanie
│   ├── scheduler/          # Parse-first -> Deduplicate -> Notify jobs (jobs.py)
│   ├── utils/              # 3-layer AI pipeline (ai.py), Deduplication (dedup.py), nitra_streets.json
│   ├── web/                # Telegram Mini App frontend (HTML/JS/CSS)
│   └── main.py             # Application entrypoint (aiogram + APScheduler + aiohttp)
├── portfolio/
│   └── rental_analysis/    # Standalone SQL/Python market analysis snapshot & charts
├── DEDUPLICATION.md        # Technical specification of the 3-stage deduplication engine
└── requirements.txt
```

---

## 🚀 Quick Start

```bash
git clone https://github.com/Dan-Marshal/nitra-rental-bot.git
cd nitra-rental-bot
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Configure `.env` based on `.env.example`:
```env
BOT_TOKEN=your_telegram_bot_token
CHANNEL_ID=@NitraPrenajom
DB_PATH=postgresql://user:password@host:5432/dbname
TYPESAFE_API_KEY=your_typesafe_jev_api_key
JEV_MODEL=jev-latest
FETCH_INTERVAL_MINUTES=10
PUBLISH_DELAY_MINUTES=45
```

Start the service:
```bash
python -m bot.main
```

---

## ⏱️ Time-to-Rent & Liveness Tracking (Data Lineage)

Starting **2026-12-13**, the pipeline runs a daily cluster liveness job (`check_listings_liveness`, every 24h) across all active listings from the last 60 days:

- **Active URL resolution (`active_url`):** Checks each listing cluster from newest repost to original so users are never routed to deleted older reposts.
- **Clean Time-to-Rent (`days_on_market`):** Tracks `last_alive_at`, `checked_at`, and `expired_at`. `days_on_market` (`expired_at - first_seen`, in days) is computed **only** when a listing had a previously confirmed `last_alive_at` (≤ 24h removal precision).
- **Historical cutoff note:** Listings marked inactive during the initial 2026-12-13 backfill intentionally leave `days_on_market = NULL` (right/interval-censored) so future survival / Time-to-Rent models are trained exclusively on clean post-**2026-12-13** observations.

---

## 📄 Author

Developed and maintained by **Danylo Hannotskyi** ([@Dan-Marshal](https://github.com/Dan-Marshal)).  
Licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0)** — see [LICENSE](LICENSE).
