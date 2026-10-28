# Nitra Rental Bot & Market Analytics

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Supabase-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Power BI](https://img.shields.io/badge/Power_BI-Analytics-F2C811?logo=powerbi&logoColor=black)](https://powerbi.microsoft.com/)
[![Aiogram 3](https://img.shields.io/badge/Aiogram-3.x-2CA5E0?logo=telegram&logoColor=white)](https://docs.aiogram.dev/)

A data pipeline and Telegram bot that collects rental listings in **Nitra, Slovakia** from three local real estate websites, filters out duplicates, translates descriptions with AI, and prepares a clean dataset for **Power BI** analysis.

---

## 📊 Market Analysis & Findings (Power BI)

All numbers below are calculated on **491 unique rental listings** (out of 752 total scraped ads, after removing **244 duplicates** and 19 commercial/wanted posts).

![Nitra Rental Dashboard](docs/dashboard_preview.png)

### 1. Rental Prices by Category

| Category | Active Ads | Base Price (Median) | Price with Utilities (Median) | Min – Max | Notes |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **Room (`room`)** | 53 | **220 €** | **220 €** | 100 – 400 € | Mix of student shared beds (150 €) and private rooms (270 €) |
| **Studio (`garsónka`)** | 36 | **465 €** | **490 €** | 390 – 550 € | Small flats, mostly in Chrenová and Klokočina |
| **1-Room (`1-izbový byt`)** | 99 | **580 €** | **600 €** | 420 – 850 € | 420 € flats are older unrenovated units |
| **2-Room (`2-izbový byt`)** | 188 | **700 €** | **730 €** | 450 – 1 200 € | Most common type on the market (38% of all ads) |
| **3-Room (`3-izbový byt`)** | 97 | **800 €** | **850 €** | 500 – 1 300 € | Wide price gap between panel flats and new builds |
| **4-Room (`4-izbový byt`)** | 9 | **1 150 €** | **1 200 €** | 650 – 1 300 € | Very small supply; 650 € ad had utilities excluded |
| **Total / Market Median** | **491** | **590 €** | **620 €** | **100 – 1 300 €** | **Utilities add +30 € to +50 € to the median** |

---

### 2. Main Insights from the Data

#### 💡 Why rooms for men look cheaper than rooms for women
At first glance, the median room price for men is **150 €**, while for women it is **183 €**. However, looking at the actual listings shows why:
* **3.5x more offers for women:** There are 24 room ads specifically for women and only 7 for men. Landlords in Nitra strongly prefer female students.
* **Shared beds vs. private rooms:** 5 out of 7 ads for men are just **shared beds in a 2-person student room** (*2-lôžková izba*) for 150 €. Meanwhile, women's listings include many private, renovated rooms with balconies up to 390 €.
* **Real cost for men:** Men looking for a normal private room rent from the general **"any gender" (`any`)** category, where the median price is **255 €** (average **264 €**).

#### 💡 Base Rent vs. Utilities (+150 € difference)
Around **18% of landlords** advertise base rent without utilities (*bez energií*). This explains why some 2-room flats appear at 450 € and 4-room flats at 650 €. Once utilities (+100 to +200 €) are added into `total_price`, the real median rent increases by **30–50 €**.

#### 💡 Pet-Friendly Flats are Rare (5.3%)
Only **26 out of 491 listings** allow pets. Almost none of them are in the city center (*Staré Mesto*) or newly built apartments.

---

## 🏗 How It Works

```mermaid
---
config:
  flowchart:
    padding: 30
    nodeSpacing: 35
    rankSpacing: 40
---
flowchart TD
    subgraph S1["1. Scrapers (Every 10 min)"]
        A1["Nehnuteľnosti"]
        A2["Bazoš"]
        A3["Spolubývanie"]
    end

    subgraph S2["2. Data Cleaning"]
        B1["Match Street<br/>& District"]
        B2["Remove<br/>Duplicates"]
        B3["AI Translation<br/>(DeepSeek)"]
        B1 --> B2
        B2 -->|"Unique (491)"| B3
    end

    subgraph S3["3. Database & BI"]
        C1[("PostgreSQL")]
        C2["SQL View"]
        C3["Power BI"]
        C1 --> C2 --> C3
    end

    subgraph S4["4. Telegram Bot"]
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

1. **Scraping (`bot/parsers/`):** Every 10 minutes, the script collects new ads from `nehnutelnosti.sk`, `bazos.sk`, and `spolubyvanie.sk` using plain HTTP requests (without running a heavy browser like Selenium/Playwright).
2. **Removing Duplicates (`bot/utils/dedup.py`):** Real estate agents often post the same apartment across all sites or re-upload it every few days. The bot checks photo hashes (`dHash`), price, area ($\text{m}^2$), street name, and text similarity to catch duplicates. It filters out **32.4% of raw ads** so they don't ruin the analytics or spam users.
3. **AI & Database (`bot/utils/ai.py`, `bot/db/`):** New unique ads are sent to DeepSeek API to translate the text (Slovak $\to$ Russian/Ukrainian) and tag basic info (housing type, balcony, pets, gender). Everything is stored in PostgreSQL (Supabase). A clean SQL view (`powerbi_listings`) feeds directly into Power BI.
4. **Telegram Bot & Mini App (`bot/handlers/`, `bot/web/`):** Subscribers get instant alerts filtered through a Telegram Mini App (price range, rooms, minus-words). Free users see the posts in `@NitraPrenajom` after a 45-minute delay.

---

## 🔮 Weaknesses & How to Improve (Scaling with Jev AI)

### Current Weaknesses
* **Regex limitations:** Right now, extra details (like utility costs or separating shared beds from private rooms) are parsed using SQL rules and regular expressions. Regex is fast and free, but it can make mistakes on unusual phrasing or confuse phone numbers and floor counts with prices.
* **Standard LLMs are slow and expensive at scale:** For Nitra alone (~500 ads), calling a chat LLM is fine. But if we scale this project to **all of Slovakia** (Bratislava, Košice, Trnava, Žilina — over **25,000 active listings**), standard LLMs become a bottleneck because they generate text word-by-word (2–4 seconds per ad) and cost too much in output tokens.

### How to Improve It: Using Jev (TypeSafe AI)
To scale across the whole country, the categorization logic should be moved from regex/chat-LLMs to **Jev** — a fast classification model built for structured decisions rather than writing text:

```mermaid
---
config:
  flowchart:
    padding: 30
    nodeSpacing: 35
    rankSpacing: 40
---
flowchart TD
    A["Listing Text"] --> B["Find Numbers<br/>(550, 150, 0908...)"]
    B --> C["Jev Model<br/>(<80ms Pass)"]
    
    subgraph Decisions["Structured Output"]
        P1["Room Type:<br/>Bed vs Room"]
        P2["Utilities:<br/>Picks 150 €"]
        P3["Pets Allowed:<br/>Yes / No"]
    end
    
    C --> Decisions
    Decisions --> D[("PostgreSQL")]
```

### Why Jev is a great fit for scaling to all of Slovakia:
* **⚡ Speed (50–80 ms per ad):** Jev doesn't generate text token-by-token. It evaluates the whole ad in a single pass, making it **30–50x faster** than standard LLMs. It can process thousands of morning listings from Bratislava in seconds without queues.
* **💰 Low Cost (90%+ cheaper):** Because Jev doesn't generate output tokens, API costs stay minimal even with 25,000+ listings across Slovakia.
* **🎯 Accuracy & No Broken JSON:** Instead of writing a script that might accidentally grab a phone number (`0908...`) as a price, we pass all found numbers to Jev as options (`Choice`). Jev reads the Slovak context, picks `150` as the utility cost, ignores the phone number, and guarantees a valid output format every time.

---

## 🛠 Tech Stack & Project Structure

* **Backend & Scraping:** Python 3.11+, `asyncio`, `httpx`, `BeautifulSoup4`
* **Deduplication:** `RapidFuzz` (text matching), `Pillow` (`dHash` image matching)
* **Database & Analytics:** PostgreSQL (Supabase), `asyncpg`, Power BI
* **AI & Bot:** DeepSeek API, `aiogram 3.x`, `aiohttp` (Telegram Mini App)

```text
nitra-rental-bot/
├── bot/
│   ├── db/                 # PostgreSQL schema, RLS, and SQL queries
│   ├── handlers/           # Telegram bot commands & Telegram Stars payments
│   ├── parsers/            # Scrapers for Nehnuteľnosti, Bazoš, Spolubývanie
│   ├── scheduler/          # Background scraping & notification jobs
│   ├── utils/              # Deduplication (dedup.py), AI (ai.py), geo-mapping
│   ├── web/                # Telegram Mini App (HTML/JS/CSS) for user filters
│   └── main.py             # App entrypoint
├── data/
│   └── powerbi_listings.csv # Clean deduplicated dataset (491 rows)
├── docs/                   # Dashboard screenshots
├── DEDUPLICATION.md        # Details on how duplicate detection works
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

Create a `.env` file from `.env.example`:
```env
BOT_TOKEN=your_telegram_bot_token
CHANNEL_ID=@NitraPrenajom
DB_PATH=postgresql://user:password@host:5432/postgres
DEEPSEEK_API_KEY=your_deepseek_api_key
```

Run the bot:
```bash
python -m bot.main
```

---

## 📄 Author

Developed by **Dan** ([@Dan-Marshal](https://github.com/Dan-Marshal)).
