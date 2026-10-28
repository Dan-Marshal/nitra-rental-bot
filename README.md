# Nitra Rental Intelligence & Alert Platform

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Aiogram 3](https://img.shields.io/badge/Aiogram-3.x-2CA5E0?logo=telegram&logoColor=white)](https://docs.aiogram.dev/)
[![DeepSeek V3](https://img.shields.io/badge/LLM-DeepSeek%20V3-4D6BFE)](https://www.deepseek.com/)

An end-to-end real estate data pipeline, cross-portal deduplication engine, and automated Telegram alert service for the long-term rental market in **Nitra, Slovakia**.

The system continuously ingests listings from Slovakia's three primary rental portals, resolves cross-portal duplicates using perceptual image hashing (`dHash`) and Slovak morphological NLP, enriches records via **DeepSeek V3**, and delivers real-time filtered notifications to subscribers while feeding a clean analytical layer for **Power BI** and market research.

---

## 📊 Portfolio Highlights (For Reviewers & Hiring Managers)

* **[Deduplication Architecture & Evaluation (`DEDUPLICATION.md`)](DEDUPLICATION.md)** — Deep dive into the two-stage duplicate detection engine: 64-bit perceptual image hashing (`dHash`), Slovak inflectional street/district normalization (160+ streets mapped across locative and genitive cases), guardrail veto matrix, and recursive cluster flattening in PostgreSQL (**100.0% Precision, 98.2% Recall** on historical production data).
* **[Reproducible Market Analysis (`portfolio/rental_analysis/`)](portfolio/rental_analysis/README.md)** — Standalone analytical case study with documented data hygiene exclusions, SQL aggregations, price distribution charts, and explicit scope limitations. Runs locally without production credentials.

---

## 🏗 System Architecture

```mermaid
flowchart LR
    subgraph Sources["1. Data Ingestion (Every 10m)"]
        S1["Nehnuteľnosti.sk<br/>(Next.js RSC / JSON-LD)"]
        S2["Bazoš.sk<br/>(RSS + Proxy Failover)"]
        S3["Spolubývanie.sk<br/>(HTML Table Parser)"]
    end

    subgraph Pipeline["2. Processing & Enrichment"]
        D["Deduplication Engine<br/>(dHash + RapidFuzz + Veto Matrix)"]
        GEO["Slovak Geo-Normalizer<br/>(160+ Streets → 11 Districts)"]
        AI["DeepSeek V3 LLM<br/>(SK→RU/UK + Feature Extraction)"]
    end

    subgraph Storage["3. Persistence & BI Layer"]
        PG[("PostgreSQL (Supabase)<br/>RLS + Connection Pool")]
        VIEW["Analytical Views<br/>(powerbi_listings)"]
    end

    subgraph Delivery["4. Product & Monetization"]
        SUB["Paid Subscribers<br/>(Instant Push + Custom Filters)"]
        CHAN["Public Channel @NitraPrenajom<br/>(45-min Delayed Buffer)"]
        WEB["Telegram Mini App<br/>(HMAC-Authenticated Filter UI)"]
    end

    S1 & S2 & S3 --> GEO --> D
    D -- "Unique Listing" --> AI --> PG
    D -- "Duplicate / Repost" --> PG
    PG --> VIEW
    PG --> SUB & CHAN
    WEB <--> PG
```

---

## ✨ Key Engineering Features

### 1. Lightweight Multi-Source Scraping (Zero Browser Overhead)
* **`nehnutelnosti.sk` ([`bot/parsers/nehnutelnosti.py`](bot/parsers/nehnutelnosti.py)):** Queries category endpoints (`garzonky`, `1-izbove` through `4-izbove-byty`), cross-checks URLs against PostgreSQL first, and fetches detail pages *only* for unseen listings. Extracts full Slovak descriptions directly from Next.js React Server Components (RSC) streams and JSON-LD payloads via `httpx` without Playwright/Selenium memory overhead.
* **`bazos.sk` ([`bot/parsers/bazos.py`](bot/parsers/bazos.py)):** Ingests official RSS feeds for Nitra (`949 01` + 5 km radius) across room categories with automatic HTTP proxy rotation and failover.
* **`spolubyvanie.sk` ([`bot/parsers/spolubyvanie.py`](bot/parsers/spolubyvanie.py)):** Extracts shared room and flatmate offers, parsing room capacity (`1L`, `2L`) and gender preferences.

### 2. Multi-Modal Deduplication & Cluster Tracking
Real estate agencies frequently cross-post identical properties across portals with different text lengths, or repeatedly delete and re-upload listings to stay at the top of search results.
* **Perceptual Image Hashing:** Computes a 64-bit difference hash (`dHash` via Pillow) on listing thumbnails; detects identical apartments across portals even when images are resized or recompressed (Hamming distance $\le 5$).
* **Guardrail Veto Matrix:** Prevents false merges inside large residential complexes (*Rezidencia Tabáň*, *Zelené dvory*) by enforcing strict vetoes on room count, area ($\text{m}^2$), floor number, and street/district mismatches before evaluating `RapidFuzz` text similarity.
* **Lifecycle Tracking:** Reposts are linked via `duplicate_of` to the cluster root, incrementing `repost_count` and updating `last_seen` while preserving the original `first_seen` timestamp for time-on-market analysis.

### 3. LLM Structured Extraction (`DeepSeek V3`)
New unique listings are processed asynchronously via [`bot/utils/ai.py`](bot/utils/ai.py):
* Translates Slovak titles and descriptions into structured Russian and Ukrainian summaries.
* Extracts normalized boolean and categorical attributes: `housing_type` (`room`, `studio`, `apartment`, `shared`, `commercial`), `is_pets_allowed`, `is_balcony`, `gender_requirement` (`any`, `female`, `male`), and filters out `demand` ("looking for a flat") or `spam` posts.

### 4. Analytical Layer & Power BI Integration
* **Database Hygiene:** PostgreSQL schema secured with Row-Level Security (RLS), indexed foreign keys, and idempotent startup chain flattening ([`bot/db/models.py`](bot/db/models.py)).
* **BI Views (`public.powerbi_listings`):** Exposes pre-cleaned, deduplicated listings with native `timestamptz` and `boolean` types, normalized room categories (`clean_category`: *room, garsónka, 1-izbový* through *4-izbový byt*), and logical sort indices (`category_sort`) ready for direct import into Power BI.

### 5. Telegram Mini App & Freemium Monetization
* **Tiered Delivery ([`bot/scheduler/jobs.py`](bot/scheduler/jobs.py)):** Paid subscribers (via **Telegram Stars** in [`bot/handlers/subscription.py`](bot/handlers/subscription.py)) receive instant push notifications matched against their custom filters. Free users receive listings in the public channel after a configurable delay (`45 min`).
* **Interactive WebApp ([`bot/web/`](bot/web/)):** A responsive Mini App for configuring price bounds, housing types, gender rules, and custom negative keywords (*minus-words*).
* **API Security ([`bot/main.py`](bot/main.py)):**
  * Cryptographic validation of Telegram `initData` signatures (`safe_parse_webapp_init_data`).
  * Per-IP sliding-window rate limiting (`30 req/min`) on `/api/*` endpoints.
  * Strict `Content-Security-Policy` (CSP), `X-Content-Type-Options: nosniff`, and XSS-safe DOM rendering (`textContent`).
  * Connection pooling via `asyncpg.create_pool`.

---

## 📂 Project Structure

```text
nitra-rental-bot/
├── bot/
│   ├── db/
│   │   ├── models.py          # PostgreSQL schema initialization, migrations & cluster flattening
│   │   └── queries.py         # Asyncpg connection pool & parameterized SQL queries
│   ├── handlers/
│   │   ├── start.py           # Onboarding, /start, /help, language switching (SK/RU/UK)
│   │   ├── filters.py         # Inline filter controls & WebApp launcher
│   │   ├── subscription.py    # Telegram Stars payment lifecycle (pre-checkout & invoicing)
│   │   └── fallback.py        # Catch-all message handler
│   ├── parsers/
│   │   ├── base.py            # Shared text normalization, accent stripping & heuristic rules
│   │   ├── bazos.py           # Bazoš.sk RSS parser with proxy failover
│   │   ├── nehnutelnosti.py   # Nehnuteľnosti.sk parser (Next.js RSC & JSON-LD extractor)
│   │   └── spolubyvanie.py    # Spolubývanie.sk shared housing parser
│   ├── scheduler/
│   │   └── jobs.py            # APScheduler orchestrator (ingestion, dedup, AI, notifications)
│   ├── utils/
│   │   ├── ai.py              # DeepSeek V3 API client with retry & JSON validation
│   │   ├── dedup.py           # Multi-modal deduplication engine (dHash + RapidFuzz + Veto Matrix)
│   │   └── formatters.py      # Slovak street-to-district mapper & Telegram HTML post formatter
│   ├── web/
│   │   ├── index.html         # Telegram Mini App UI
│   │   ├── app.js             # Frontend state management & API client
│   │   └── style.css          # Glassmorphism UI styling
│   ├── config.py              # Environment configuration
│   ├── locales.py             # UI localization strings (RU, UK, SK)
│   ├── main.py                # Entrypoint: aiohttp server (API + WebApp) + Aiogram polling
│   └── publish_all.py         # CLI utility for batch channel publishing
├── portfolio/
│   └── rental_analysis/       # Reproducible market analysis case study (SQL, Python, charts)
├── DEDUPLICATION.md           # Technical specification of the deduplication algorithm
├── requirements.txt           # Python dependencies
├── setup_systemd.sh           # Systemd unit installer for Linux VPS deployment
└── .env.example               # Template for environment variables
```

---

## 🛠 Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Language & Runtime** | Python 3.11+ (`asyncio`) |
| **Bot & Payments** | `aiogram 3.x`, Telegram Stars API, Telegram Mini Apps (WebApp) |
| **Web Server & HTTP** | `aiohttp` (REST API + static hosting), `httpx` (async scraping) |
| **Database** | PostgreSQL (Supabase), `asyncpg` (binary protocol & connection pooling) |
| **Data & Deduplication** | `RapidFuzz` (token-set similarity), `Pillow` (64-bit `dHash`), `BeautifulSoup4` / `lxml` |
| **LLM Integration** | DeepSeek V3 API (`deepseek-chat` with structured JSON output) |
| **Scheduling & BI** | `APScheduler`, Power BI (via PostgreSQL views & CSV exports) |

---

## 🚀 Quick Start (Local Development)

### 1. Clone & Install Dependencies
```bash
git clone https://github.com/Dan-Marshal/nitra-rental-bot.git
cd nitra-rental-bot
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and populate your credentials:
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
On startup, the service initializes the PostgreSQL connection pool, ensures all tables and indexes exist, flattens any transitive duplicate chains, starts the `aiohttp` web server (serving `/ping`, `/webapp`, and `/api/filters`), and launches the `APScheduler` ingestion loop alongside Telegram polling.

---

## 📈 Key Market Findings (Nitra, Q3–Q4 2026)

Based on **490 deduplicated active listings** processed by the platform:

| Category (`clean_category`) | Active Listings | Median Rent | Min – Max Range |
| :--- | :---: | :---: | :---: |
| **Room / Shared (`room`)** | 53 | **220 €** | 100 – 400 € |
| **Studio (`garsónka`)** | 36 | **465 €** | 390 – 550 € |
| **1-Room Flat (`1-izbový byt`)** | 99 | **580 €** | 420 – 850 € |
| **2-Room Flat (`2-izbový byt`)** | 188 | **700 €** | 450 – 1 200 € |
| **3-Room Flat (`3-izbový byt`)** | 97 | **800 €** | 500 – 1 300 € |
| **4-Room Flat (`4-izbový byt`)** | 9 | **1 150 €** | 650 – 1 300 € |

---

## 📄 License & Author

Developed and maintained by **Dan** ([@Dan-Marshal](https://github.com/Dan-Marshal)).
