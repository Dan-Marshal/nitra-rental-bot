# Nitra Rental Bot & Market Analytics

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Power BI](https://img.shields.io/badge/Power_BI-Analytics-F2C811?logo=powerbi&logoColor=black)](https://powerbi.microsoft.com/)
[![Aiogram 3](https://img.shields.io/badge/Aiogram-3.x-2CA5E0?logo=telegram&logoColor=white)](https://docs.aiogram.dev/)

An automated data pipeline, Telegram notification service, and market analytics project for the long-term rental market in **Nitra, Slovakia**.

The system collects listings from three major Slovak real estate portals, filters out cross-portal duplicates, enriches records using AI, and provides a clean dataset for **Power BI** reporting while sending real-time alerts to Telegram users.

---

## 📊 Market Analysis & Key Findings (Power BI)

All metrics below are based on **491 verified, unique rental listings** (filtered from 752 raw scraped ads after removing **244 duplicate reposts** and 19 commercial/wanted ads).

![Nitra Rental Dashboard](docs/dashboard_preview.png)

### 1. Rental Price Overview by Property Type

| Category (`clean_category`) | Active Listings | Base Rent (Median) | Total Rent incl. Utilities (Median) | Min – Max Range | Market Context |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Room / Shared (`room`)** | 53 | **220 €** | **220 €** | 100 – 400 € | Split between shared student beds (150 €) and private rooms (270 €) |
| **Studio (`garsónka`)** | 36 | **465 €** | **490 €** | 390 – 550 € | Compact units, concentrated in Chrenová and Klokočina |
| **1-Room Flat (`1-izbový byt`)** | 99 | **580 €** | **600 €** | 420 – 850 € | Standard starter flats; 420 € listings are unrenovated panel units |
| **2-Room Flat (`2-izbový byt`)** | 188 | **700 €** | **730 €** | 450 – 1 200 € | Largest market segment (**38.3% of total supply**) |
| **3-Room Flat (`3-izbový byt`)** | 97 | **800 €** | **850 €** | 500 – 1 300 € | High price spread between older panel flats and new developments |
| **4-Room Flat (`4-izbový byt`)** | 9 | **1 150 €** | **1 200 €** | 650 – 1 300 € | Limited supply; 650 € listing advertised base rent without utilities |
| **Market Summary** | **491** | **590 €** | **620 €** | **100 – 1 300 €** | **Utilities add +30 € to +50 € to the median price** |

---

### 2. Key Market Insights

#### 🔍 Gender Supply Gap & Room Pricing Anomaly
At first glance, male-only rooms appear cheaper than female-only rooms (median **150 €** vs. **183 €**). A closer breakdown of the listings explains why:
* **Supply Imbalance:** There are **3.5x more listings for women** than for men (24 vs. 7). Local landlords strongly favor female students when renting out rooms.
* **Shared Beds vs. Private Rooms:** 71% of male-targeted ads (5 out of 7) are shared beds in 2-person student rooms (*2-lôžková izba*) at a fixed 150 € rate. In contrast, female listings include a broad selection of private, renovated rooms with balconies reaching 390 €.
* **Actual Cost for Men:** Male tenants looking for a private room generally rent from the gender-neutral (`any`) pool, where the median price is **255 €** (average **264 €**).

#### 🔍 Base Rent vs. Utilities (+150 € Price Gap)
Around **18% of landlords** publish base rent excluding utilities (*bez energií*), which creates artificially low headline prices (such as 2-room flats at 450 € or 4-room flats at 650 €). Modeling both `price` (advertised) and `total_price` (with utilities included) reveals that actual monthly tenant costs are **30 € to 50 € higher** at the median.

#### 🔍 Low Pet-Friendly Availability (5.3%)
Only **26 out of 491 properties (5.3%)** explicitly allow pets, with almost no availability in newly renovated apartments or the city center (*Staré Mesto*).

---

## 🏗 System Architecture & How It Works

```mermaid
---
config:
  flowchart:
    padding: 30
    nodeSpacing: 35
    rankSpacing: 40
---
flowchart TD
    subgraph S1["1. Data Collection (Every 10m)"]
        A1["Nehnuteľnosti"]
        A2["Bazoš"]
        A3["Spolubývanie"]
    end

    subgraph S2["2. Processing & Cleaning"]
        B1["Street & District<br/>Normalization"]
        B2["Deduplication<br/>Engine"]
        B3["AI Enrichment<br/>(DeepSeek)"]
        B1 --> B2
        B2 -->|"Unique (491)"| B3
    end

    subgraph S3["3. Storage & BI"]
        C1[("PostgreSQL")]
        C2["SQL View"]
        C3["Power BI"]
        C1 --> C2 --> C3
    end

    subgraph S4["4. User Delivery"]
        D1["Instant Alerts"]
        D2["Public Channel"]
        D3["Filter WebApp"]
    end

    A1 & A2 & A3 --> B1
    B2 -->|"Duplicates (244)"| C1
    B3 --> C1
    C1 --> D1 & D2
    D3 <--> C1
```

1. **Automated Data Collection ([`bot/parsers/`](bot/parsers/)):** Fetches new listings every 10 minutes from `nehnutelnosti.sk`, `bazos.sk`, and `spolubyvanie.sk` using asynchronous HTTP and RSS requests without heavy headless browsers.
2. **Cross-Portal Deduplication ([`bot/utils/dedup.py`](bot/utils/dedup.py)):** Real estate agencies often post identical flats across multiple portals or re-upload them every few days. The pipeline combines perceptual image hashing (`dHash`), price, area ($\text{m}^2$), normalized street names (160+ Nitra streets), and text similarity (`RapidFuzz`) to filter out **32.4% of duplicate ads**. Full logic is documented in [DEDUPLICATION.md](DEDUPLICATION.md).
3. **AI Processing & Database ([`bot/utils/ai.py`](bot/utils/ai.py), [`bot/db/`](bot/db/)):** Unique ads are translated (Slovak $\to$ Russian/Ukrainian) and tagged via the DeepSeek API, then saved to PostgreSQL (Supabase) secured with Row-Level Security (RLS). The `public.powerbi_listings` SQL view provides pre-cleaned data directly to Power BI.
4. **Telegram Notifications & Mini App ([`bot/handlers/`](bot/handlers/), [`bot/web/`](bot/web/)):** Paid subscribers get instant alerts matched to their custom filters (configured via a Telegram Mini App), while free users receive posts in `@NitraPrenajom` after a 45-minute delay.

---

## 🔮 Current Limitations & Scaling Roadmap (Jev AI)

### Current Limitations
* **Rule-Based Parsing Limits:** Extracting secondary fields—such as separate utility fees or distinguishing shared beds from private rooms—currently relies on SQL rules and regular expressions. While fast and free, regex rules can miss non-standard phrasing or confuse phone numbers and floor counts with rental prices.
* **Standard LLM Bottlenecks at Scale:** Calling a generative LLM works well for a single city like Nitra (~500 active listings). However, scaling the platform to **all of Slovakia** (Bratislava, Košice, Trnava, Žilina — **25,000+ active listings**) creates two issues: slow response times (2–4 seconds per ad due to sequential token generation) and high API token costs.

### Planned Upgrade: Structured Classification with Jev (TypeSafe AI)
To scale nationwide across Slovakia, the v2.0 roadmap replaces regex rules and slow text generation with **Jev** — a specialized classification model designed for fast, structured decisions rather than writing text:

```mermaid
---
config:
  flowchart:
    padding: 30
    nodeSpacing: 35
    rankSpacing: 40
---
flowchart TD
    A["Listing Text"] --> B["Extract Numbers<br/>(550, 150, 0908...)"]
    B --> C["Jev Model<br/>(<80ms Pass)"]
    
    subgraph Decisions["Typed Classification"]
        P1["Room Subtype:<br/>Bed vs Room"]
        P2["Utilities:<br/>Selects 150 €"]
        P3["Pet Friendly:<br/>True / False"]
    end
    
    C --> Decisions
    Decisions --> D[("PostgreSQL")]
```

### Why Jev is Ideal for Scaling to All of Slovakia:
* **⚡ High Speed (50–80 ms per listing):** Instead of generating text word-by-word, Jev evaluates the listing in a single pass (**30–50x faster** than standard LLMs). It can process thousands of morning listings from Bratislava in seconds without queue delays.
* **💰 Cost Efficiency (90%+ cheaper):** Because Jev returns structured selections with zero output text tokens, monthly API costs stay minimal even with 25,000+ listings across Slovakia.
* **🎯 Accuracy & Schema Safety:** Instead of relying on fragile scripts that might grab a phone number (`0908...`) as a price, all numbers found in the text are passed to Jev as candidate options (`Choice`). The model understands the Slovak context, selects `150` as the utility fee, ignores the phone number, and guarantees a valid output format without JSON parsing errors.

---

## 🛠 Tech Stack & Project Structure

| Component | Technologies |
| :--- | :--- |
| **Backend & Scraping** | Python 3.11+ (`asyncio`), `httpx`, `BeautifulSoup4`, `lxml` |
| **Deduplication** | `RapidFuzz` (text similarity), `Pillow` (64-bit `dHash` image matching) |
| **Database & BI** | PostgreSQL (Supabase), `asyncpg`, Power BI |
| **AI & Messaging** | DeepSeek API, `aiogram 3.x`, Telegram Stars API, `aiohttp` (Mini App) |

```text
nitra-rental-bot/
├── bot/
│   ├── db/                 # PostgreSQL schema, RLS, and parameterized SQL queries
│   ├── handlers/           # Telegram commands, filters, and Stars payments
│   ├── parsers/            # Scrapers for Nehnuteľnosti, Bazoš, and Spolubývanie
│   ├── scheduler/          # Background scraping and notification jobs (APScheduler)
│   ├── utils/              # Deduplication (dedup.py), AI client (ai.py), geo-mapper
│   ├── web/                # Telegram Mini App frontend (HTML/JS/CSS)
│   └── main.py             # Application entrypoint
├── data/
│   └── powerbi_listings.csv # Clean deduplicated dataset (491 records)
├── docs/                   # Documentation assets & dashboard screenshots
├── DEDUPLICATION.md        # Technical specification of the deduplication engine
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
DB_PATH=postgresql://user:password@host:5432/postgres
DEEPSEEK_API_KEY=your_deepseek_api_key
```

Start the service:
```bash
python -m bot.main
```

---

## 📄 Author

Developed and maintained by **Dan** ([@Dan-Marshal](https://github.com/Dan-Marshal)).
