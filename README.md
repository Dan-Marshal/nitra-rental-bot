# Nitra Rental Intelligence & Alert Platform

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Power BI](https://img.shields.io/badge/Power_BI-Dashboard-F2C811?logo=powerbi&logoColor=black)](https://powerbi.microsoft.com/)
[![Aiogram 3](https://img.shields.io/badge/Aiogram-3.x-2CA5E0?logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![DeepSeek V3](https://img.shields.io/badge/LLM-DeepSeek%20V3-4D6BFE)](https://www.deepseek.com/)

An end-to-end real estate data pipeline, cross-portal deduplication engine, and market intelligence platform for the rental housing market in **Nitra, Slovakia**.

The system ingests listings across Slovakia's primary rental portals, filters cross-portal duplicates via perceptual hashing (`dHash`) and morphological NLP, enriches records via **DeepSeek V3**, and surfaces verified market analytics in **Power BI** while dispatching low-latency alerts through an automated Telegram service.

---

## 📊 Market Intelligence & Key Findings (Power BI Layer)

> *The analysis is computed strictly on **491 verified, deduplicated active listings** (filtered from 752 raw ingested records; 244 cross-portal duplicates and 19 commercial/demand posts excluded).*

![Nitra Rental Intelligence Dashboard](docs/dashboard_preview.png)
*(Interactive Power BI dashboard tracking category distribution, district pricing tiers, utility spreads, and liquidity metrics)*

### 1. Market Pricing & Room Category Matrix

| Category (`clean_category`) | Clean Listings | Base Rent (Median) | All-Inclusive Rent (Median) | Min – Max Range | Key Drivers |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Room / Shared (`room`)** | 53 | **220 €** | **220 €** | 100 – 400 € | Bimodal split: 150 € student beds vs 270 € private rooms |
| **Studio (`garsónka`)** | 36 | **465 €** | **490 €** | 390 – 550 € | High liquidity, urban center / Chrenová concentration |
| **1-Room Flat (`1-izbový byt`)** | 99 | **580 €** | **600 €** | 420 – 850 € | Core starter flats; 420 € baseline reflects older panel builds |
| **2-Room Flat (`2-izbový byt`)** | 188 | **700 €** | **730 €** | 450 – 1 200 € | **38.3% of entire market**; high dispersion between old & new builds |
| **3-Room Flat (`3-izbový byt`)** | 97 | **800 €** | **850 €** | 500 – 1 300 € | Family rentals; older units on Klokočina vs luxury on Zobor |
| **4-Room Flat (`4-izbový byt`)** | 9 | **1 150 €** | **1 200 €** | 650 – 1 300 € | Rare inventory; 650 € outlier was unrenovated unit excl. utilities |
| **Entire Market Summary** | **491** | **590 €** | **620 €** | **100 – 1 300 €** | **Median utility gap: +30 € to +50 €** |

---

### 2. Analytical Deep-Dive: Market Paradoxes & Anomalies

#### 🔍 Paradox #1: The Room Gender Inversion (Simpson's Paradox & Composition Bias)
* **High-Level Observation:** Male-designated rooms appear cheaper than female rooms (median **150 €** vs **183 €**).
* **Root Cause Discovery:** 
  * **Supply Imbalance:** 45% of room ads require females (`female`: 24 ads), while only 13% target males (`male`: 7 ads). Landlords historically associate female students with lower property wear.
  * **Composition Bias:** 71% of male listings (5 of 7) are strictly **shared dormitory-style beds** (*podnájom lôžka v 2-lôžkovej izbe*) at 150 €/mo. Female listings span the full spectrum up to 390 € for private master bedrooms with balconies.
  * **Real Male Rental Cost:** Males seeking an isolated private room must compete in the unrestricted `any` pool, where the median price jumps to **255 €** (average **264 €**).

#### 🔍 Paradox #2: The Hidden Utility Gap (The +150 € Advertised Distortion)
* Over **18% of listings** advertise baseline net rent (*"nájom bez energií"*), requiring tenants to pay energy costs separately (*"podľa spotreby"*).
* This creates deceptive market lows (e.g., 2-room flats listed at 450 € and 4-room flats at 650 €). Modeling dual pricing (`price` vs `total_price`) normalizes true tenant expenditure, shifting the true median cost up by **+30 € to +50 €** across standard multi-room apartments.

#### 🔍 Paradox #3: Severe Pet-Friendly Scarcity (5.3% Market Acceptance)
* Only **26 out of 491 units (5.3%)** explicitly permit pets (*"zviera povolené"*).
* Pet-friendly inventory is virtually absent in newly renovated 1-room and 2-room apartments in Staré Mesto, forcing pet owners into older, higher-deposit units on the city periphery (Klokočina, Dolné Krškany).

---

## 🏗 System Architecture & Engineering Pipeline

```mermaid
flowchart LR
    subgraph Ingestion["1. Headless Data Ingestion (Every 10m)"]
        S1["Nehnuteľnosti.sk<br/>(Next.js RSC Stream / JSON-LD)"]
        S2["Bazoš.sk<br/>(RSS Feed + Proxy Failover)"]
        S3["Spolubývanie.sk<br/>(HTML Table Scraper)"]
    end

    subgraph Processing["2. Deduplication & NLP Layer"]
        GEO["Slovak Geo-Normalizer<br/>(160+ Streets → 11 Districts)"]
        D["Multi-Modal Deduplication<br/>(dHash + RapidFuzz + Veto Matrix)"]
        AI["DeepSeek V3 LLM<br/>(Feature Extraction & Clean Categorization)"]
    end

    subgraph Persistence["3. Analytics & Storage Layer"]
        PG[("PostgreSQL (Supabase)<br/>RLS + Indexed Foreign Keys")]
        VIEW["Analytical View<br/>(public.powerbi_listings)"]
        BI["Power BI<br/>(Automated Dashboard Refresh)"]
    end

    subgraph Alerts["4. Product & Delivery Layer"]
        SUB["Paid Subscribers<br/>(Instant Alerts via Telegram Stars)"]
        CHAN["Public Channel @NitraPrenajom<br/>(45-Min Delayed Buffer)"]
        WEB["Telegram Mini App<br/>(HMAC-Validated Filter UI)"]
    end

    S1 & S2 & S3 --> GEO --> D
    D -- "Unique Listing (491)" --> AI --> PG
    D -- "Duplicate (244)" --> PG
    PG --> VIEW --> BI
    PG --> SUB & CHAN
    WEB <--> PG
```

### Core Pipeline Capabilities

1. **Zero-Browser Headless Ingestion ([`bot/parsers/`](bot/parsers/)):**
   * Eliminates Playwright/Selenium memory overhead.
   * `nehnutelnosti.sk` streams parsed via HTTP client unpacking raw Next.js React Server Components (RSC) and JSON-LD payloads.
   * `bazos.sk` parsed via RSS feeds with automatic HTTP proxy failover.

2. **Multi-Modal Deduplication Engine ([`bot/utils/dedup.py`](bot/utils/dedup.py)):**
   * Agencies cross-post across portals and re-upload daily to game search rankings.
   * **64-bit Perceptual Hash (`dHash`):** Matches resized/recompressed thumbnails with Hamming distance $\le 5$.
   * **Guardrail Veto Matrix:** Enforces hard vetoes on room count, square meters, floor number, and normalized street before evaluating token-set text similarity (`RapidFuzz`).
   * **Result:** **32.4% duplicate filter rate** with **0 duplicate leakage** into the Power BI analytical layer. Detailed specs in [DEDUPLICATION.md](DEDUPLICATION.md).

3. **Database & Analytical Modeling ([`bot/db/models.py`](bot/db/models.py)):**
   * PostgreSQL (Supabase) hardened with Row-Level Security (RLS) on all tables, foreign key indexing, and secure invoker views (`v_powerbi_rentals`, `powerbi_listings`).
   * Clean dual-pricing calculations (`price`, `utilities_cost`, `total_price`, `utilities_status`) and unified category sorting (`category_sort`).

---

## 🔮 Known Limitations & Future Architecture (Roadmap v2.0)

### Current Trade-offs
* **Heuristic/Regex Extraction Limits:** Financial fields and room subtyping rely on deterministic regex rules and SQL heuristics. While instantaneous and zero-cost, regex rules struggle with ambiguous free-text patterns (e.g., distinguishing between a landlord's phone number vs deposit amount, or identifying shared room capacity when described conversationally).
* **Generative LLM Latency & Cost:** Calling traditional generative LLMs (DeepSeek/GPT-4) on every raw listing introduces a 2–4 second inference latency and requires defensive JSON validation routines to safeguard against malformed responses.

### The v2.0 Evolution: Discriminative "System 1" AI (Jev / TypeSafe)
Rather than using heavy generative LLMs for simple classification, the next architectural iteration targets integration of **non-autoregressive, discriminative models (e.g. TypeSafe Jev)**:

```mermaid
flowchart TD
    Raw["Raw Slovak Listing Description"] --> Extract["Candidate Extraction (Regex / Spans)"]
    Extract --> Jev["System 1 Model (TypeSafe Jev)"]
    
    subgraph DecisionPrims["Single Forward Pass (<100ms)"]
        P1["Choice: Room Subtype [shared_bed | private_room]"]
        P2["Choice: Select True Utility Cost from Candidates"]
        P3["Noul: Pet Friendly (Calibrated Probability)"]
    end
    
    Jev --> DecisionPrims
    DecisionPrims --> DB[("100% Type-Safe PostgreSQL Insert")]
```

* **Sub-100ms Forward Pass:** Evaluates classification in a single forward pass without autoregressive token generation.
* **100% Type-Safe Execution:** Outputs are constrained directly to predefined schemas (`Choice`, `Noul`), eliminating format hallucinations and `try/except json.loads` boilerplate.
* **Dynamic Candidate Resolution:** Extracts candidate figures (rent, utilities, deposit, phone numbers) and uses semantic choice criteria to select the true utility cost without accidentally ingesting phone numbers or floor counts.

---

## 📂 Project Structure

```text
nitra-rental-bot/
├── bot/
│   ├── db/
│   │   ├── models.py          # PostgreSQL schema initialization, RLS, and cluster flattening
│   │   └── queries.py         # Asyncpg connection pooling & parameterized queries
│   ├── handlers/
│   │   ├── start.py           # Onboarding, /start, /help, language switching (SK/RU/UK)
│   │   ├── filters.py         # Inline filter controls & WebApp launcher
│   │   └── subscription.py    # Telegram Stars payment lifecycle (pre-checkout & invoicing)
│   ├── parsers/
│   │   ├── base.py            # Text normalization, accent stripping & heuristic rules
│   │   ├── bazos.py           # Bazoš.sk RSS parser with proxy failover
│   │   ├── nehnutelnosti.py   # Nehnuteľnosti.sk parser (Next.js RSC & JSON-LD)
│   │   └── spolubyvanie.py    # Spolubývanie.sk shared housing parser
│   ├── scheduler/
│   │   └── jobs.py            # APScheduler orchestrator (ingestion, dedup, notifications)
│   ├── utils/
│   │   ├── ai.py              # DeepSeek V3 API client with structured JSON output
│   │   ├── dedup.py           # Multi-modal deduplication engine (dHash + RapidFuzz + Veto)
│   │   └── formatters.py      # Slovak street-to-district mapper & Telegram HTML formatters
│   ├── web/
│   │   ├── index.html         # Telegram Mini App UI
│   │   ├── app.js             # Frontend state management & API client
│   │   └── style.css          # Glassmorphism UI styling
│   ├── config.py              # Environment configuration
│   └── main.py                # Service entrypoint (aiohttp server + Aiogram polling)
├── data/
│   └── powerbi_listings.csv   # Clean, deduplicated analytical dataset (491 records)
├── docs/                      # Documentation assets & dashboard screenshots
├── portfolio/
│   └── rental_analysis/       # Reproducible market analysis case study
├── DEDUPLICATION.md           # Technical specification of the deduplication algorithm
├── requirements.txt           # Python dependencies
└── .env.example               # Template for environment variables
```

---

## 🛠 Tech Stack

| Layer | Technology | Key Role |
| :--- | :--- | :--- |
| **Language & Async** | Python 3.11+ (`asyncio`) | Core execution runtime |
| **Data Ingestion** | `httpx`, `BeautifulSoup4`, `lxml` | Asynchronous scraping without browser overhead |
| **Deduplication** | `RapidFuzz`, `Pillow` (64-bit `dHash`) | Token-set similarity & perceptual image hashing |
| **Database & BI** | PostgreSQL (Supabase), `asyncpg`, Power BI | Relational store with RLS, connection pool, and BI view |
| **LLM Enrichment** | DeepSeek V3 API | Multilingual translation & structured extraction |
| **Bot & Monetization** | `aiogram 3.x`, Telegram Stars, Mini Apps | Automated alerts, tiered subscriptions, filter WebApp |
| **Web Server** | `aiohttp` | REST API for WebApp and health-check endpoints |

---

## 🚀 Quick Start (Local Reproduction)

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/Dan-Marshal/nitra-rental-bot.git
cd nitra-rental-bot
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and configure your credentials:
```env
BOT_TOKEN=your_telegram_bot_token
CHANNEL_ID=@NitraPrenajom
DB_PATH=postgresql://user:password@host:5432/postgres
FETCH_INTERVAL_MINUTES=10
PUBLISH_DELAY_MINUTES=45
DEEPSEEK_API_KEY=your_deepseek_api_key_here
```

### 3. Run the Service
```bash
python -m bot.main
```

---

## 📄 License & Author

Developed and maintained by **Dan** ([@Dan-Marshal](https://github.com/Dan-Marshal)).
