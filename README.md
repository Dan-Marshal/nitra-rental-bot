# Nitra Rental Bot & Market Analytics

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Power BI](https://img.shields.io/badge/Power_BI-Analytics-F2C811?logo=powerbi&logoColor=black)](https://powerbi.microsoft.com/)
[![Aiogram 3](https://img.shields.io/badge/Aiogram-3.x-2CA5E0?logo=telegram&logoColor=white)](https://docs.aiogram.dev/)

An automated data pipeline, Telegram notification service, and market analytics project for the long-term rental market in **Nitra, Slovakia**.

The system collects listings from three major Slovak real estate portals, filters out cross-portal duplicates, enriches records using AI, and provides a clean dataset for **Power BI** reporting while sending real-time alerts to Telegram users.

---

## 📊 Market Analysis & Key Findings (Power BI)

All metrics below are based on **491 unique rental listings** (filtered from 752 raw scraped ads after removing **244 duplicate reposts** and 17 commercial/wanted ads: 752 − 244 − 17 = 491).

![Nitra Rental Dashboard](docs/dashboard_preview.png)

### 1. Rental Price Overview by Property Type

| Category (`clean_category`) | Active Listings ($n$) | Share of Supply | Base Rent (Median) | Total Rent incl. Utilities (Median) | Core Market `Q1 – Q3` (incl. Utilities) | Min – Max Base | Min – Max incl. Utilities |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Room / Shared (`room`)** | 53 | 10.8% | **220 €** | **220 €** | **150 – 270 €** | 100 – 400 € | 100 – 400 € |
| **Studio (`garsónka`)** | 36 | 7.3% | **465 €** | **465 €** | **450 – 490 €** | 390 – 550 € | 390 – 550 € |
| **1-Room Flat (`1-izbový byt`)** | 100 | 20.4% | **580 €** | **580 €** | **550 – 600 €** | 420 – 850 € | 420 – 850 € |
| **2-Room Flat (`2-izbový byt`)** | 189 | 38.5% | **700 €** | **750 €** | **700 – 800 €** | 450 – 1 200 € | **500 – 1 200 €** |
| **3-Room Flat (`3-izbový byt`)** | 98 | 20.0% | **800 €** | **800 €** | **750 – 880 €** | 500 – 1 300 € | **630 – 1 300 €** |
| **4-Room Flat (`4-izbový byt`)** | 9 | 1.8% | **1 150 €** | **1 250 €** | **910 – 1 300 €** | 650 – 1 300 € | **747 – 1 410 €** |
| **Other / Houses (`Iné`)** | 6 | 1.2% | **805 €** | **805 €** | **723 – 895 €** | 680 – 950 € | 680 – 950 € |
| **Total / Market Summary** | **491** | **100.0%** | **650 €** | **700 €** | **550 – 800 €** | **100 – 1 300 €** | **100 – 1 410 €** |

---

### 2. Key Market Insights

#### 🔍 1. Bazoš vs. Nehnuteľnosti Price Myth (Sample Composition Disparity)
A common assumption in Slovakia is that private listings on free classifieds (`Bazoš.sk`) are cheaper than agency listings on paid portals (`Nehnuteľnosti.sk`).
* **Overall Aggregate:** Across all listings, the median rent on `Bazoš.sk` is **635 €**, compared to **700 €** on `Nehnuteľnosti.sk` (appearing 65 € cheaper).
* **Category-Level Reality:** When broken down by identical apartment types (`total_price`), the price difference disappears completely:
  * **1-Room Flats (`1-izbový byt`):** **580 €** on Bazoš ($n=49$) vs. **580 €** on Nehnuteľnosti ($n=51$).
  * **2-Room Flats (`2-izbový byt`):** **750 €** on Bazoš ($n=90$) vs. **750 €** on Nehnuteľnosti ($n=99$).
* **Why the Overall Median Lies:** The 65 € gap is caused entirely by listing composition. Real estate agencies on paid `Nehnuteľnosti.sk` rarely list budget housing (`garsónka`: only **2 ads** vs. **34 ads** on Bazoš; `room`: only **3 ads** vs. **15 ads** on Bazoš). In total, low-cost units make up **21.6% of Bazoš supply** vs. just **2.2% of Nehnuteľnosti**, while `Nehnuteľnosti.sk` lists nearly twice as many larger `3-izbový+` apartments (**74 ads** vs. **39 ads**).
* **Takeaway:** Searching only on `Bazoš.sk` hoping to save money is pointless for standard 1-room and 2-room flats. However, for budget rooms and studios (`garsónka`), `Bazoš.sk` is essential since it holds the overwhelming majority of entry-level inventory.

#### 🔍 2. Small Price Gap Between `2-izbový` and `3-izbový` Flats (+170 € vs. +50 €)
In Slovak real estate, room counts include the living room (`1-izbový` = 1 main room; `2-izbový` = 1 bedroom + living room; `3-izbový` = 2 bedrooms + living room).
* Moving from a `1-izbový` (**580 €**) to a `2-izbový` (**750 €**) to get a separate bedroom adds **+170 €/mo (+29.3%)** at the median.
* Moving from a `2-izbový` (**750 €**) to a `3-izbový` (**800 €**) for a second bedroom and larger floor area adds only **+50 €/mo (+6.7%)**.
* High demand for `2-izbový` apartments (the largest segment at **38.5% of supply**) pushes their prices close to `3-izbový` units in residential districts like Klokočina and Chrenová.
* **Takeaway (Tenant Unit Economics):** Renting a `2-izbový` flat solo or as a couple offers poor value relative to space. The optimal value-for-money strategy for two students or colleagues is sharing a `3-izbový` flat (each gets an isolated bedroom + shared living room): paying just +50–100 € more for the apartment brings the cost to **~400 € per person**, compared to **580 €** for a solo `1-izbový` flat.

#### 🔍 3. Reposting & Duplicate Rates by Source (32.4% Overall)
Out of 752 scraped ads, the deduplication engine flagged **244 duplicates**, with sharp differences across portals:
* **`Spolubývanie.sk` — 62.5% duplicates** (65 of 104 ads are repeated reposts of the same rooms).
* **`Nehnuteľnosti.sk` — 29.4% duplicates** (96 of 327 ads; multiple agencies listing the same property).
* **`Bazoš.sk` — 25.9% duplicates** (84 of 324 ads; landlords deleting and re-uploading listings to bump them to the top of search results).
* **Product Impact:** Without a deduplication engine, users waste a third of their time viewing the same apartments reposted by different agents, while market analytics become skewed toward multi-listed agency properties on `Nehnuteľnosti.sk`.

---

### 3. Ambiguous Metrics & Data Limitations

* **Room Pricing by Gender (`150 €` vs. `183 €` vs. `255 €`):** Raw data shows a median room price of **150 €** for men ($n=7$), **183 €** for women ($n=24$), and **255 €** for unrestricted rooms ($n=22$). However, this metric is inconclusive on its own: the sample size for male-only rooms is very small ($n=7$), and the database schema stores both **shared dormitory beds** (*lôžko v zdieľanej izbe*) and **private isolated rooms** (*samostatná izba*) under a single `room` tag without distinguishing what exact living arrangement is being offered.
* **Incomplete Utility Cost Data (`price` vs. `total_price`):** Around **18% of listings** state utility fees as a separate euro amount in the description, which is parsed and added into `total_price` (shifting the overall market median from **650 € to 700 €**). However, the true all-inclusive cost is not known for every listing: many ads either do not mention utilities at all or write *"plus utilities by consumption" (plus energie podľa spotreby)* without specifying a number.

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
