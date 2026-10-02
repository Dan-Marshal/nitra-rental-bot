"""
Database query helpers using asyncpg for PostgreSQL.
"""

import logging
from datetime import datetime, timedelta, timezone
import asyncpg
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)

# Global DB pool configured during startup
db_pool = None

@asynccontextmanager
async def db_connection(db_path_or_pool=None):
    """Context manager to yield a db connection.
    Uses the global db_pool if initialized, otherwise connects to db_path_or_pool.
    """
    pool = db_pool or db_path_or_pool
    if isinstance(pool, str):
        conn = await asyncpg.connect(pool)
        try:
            yield conn
        finally:
            await conn.close()
    elif pool is not None:
        async with pool.acquire() as conn:
            yield conn
    else:
        raise ValueError("Database connection source is not initialized (db_pool is None and no db_path provided)")


# Helper function to convert asyncpg Record objects to dict
def to_dict(record):
    if record:
        return dict(record)
    return None

def to_dict_list(records):
    return [dict(r) for r in records]


# ── Listings ────────────────────────────────────────────────────────

async def add_listing(db_path: str, listing: dict) -> bool:
    """Insert a new listing. Returns True if the row was actually inserted
    (i.e. URL was not already in the DB)."""
    sql = """
        INSERT INTO listings
            (url, source, title, description, price, location,
             image_url, housing_type, girls_only, first_seen,
             is_duplicate, duplicate_of)
        VALUES
            ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
        ON CONFLICT (url) DO NOTHING
    """
    async with db_connection(db_path) as conn:
        status = await conn.execute(
            sql,
            listing["url"],
            listing["source"],
            listing["title"],
            listing["description"] or "",
            listing["price"] or 0,
            listing["location"] or "Nitra",
            listing["image_url"] or "",
            listing["housing_type"] or "unknown",
            listing["girls_only"] or 0,
            listing["first_seen"],
            listing.get("is_duplicate", 0),
            listing.get("duplicate_of", None)
        )
        inserted = status == "INSERT 0 1"

    if inserted:
        logger.debug("Nový inzerát uložený: %s (is_duplicate=%s)", listing.get("url"), listing.get("is_duplicate", 0))
    return inserted


async def update_listing_ai_data(db_path: str, url: str, ai_data: dict) -> None:
    """Updates listing translations and features extracted by AI."""
    sql = """
        UPDATE listings
        SET title_ru = $1,
            description_ru = $2,
            title_uk = $3,
            description_uk = $4,
            is_pets_allowed = $5,
            is_balcony = $6,
            is_demanded = $7,
            housing_type = $8,
            girls_only = $9,
            gender_requirement = $10
        WHERE url = $11
    """
    async with db_connection(db_path) as conn:
        await conn.execute(
            sql,
            ai_data.get("title_ru", ""),
            ai_data.get("description_ru", ""),
            ai_data.get("title_uk", ""),
            ai_data.get("description_uk", ""),
            1 if ai_data.get("pets_allowed") else 0,
            1 if ai_data.get("has_balcony") else 0,
            1 if ai_data.get("classification") in ("demand", "spam") else 0,
            ai_data.get("housing_type", "unknown"),
            1 if ai_data.get("gender_requirement") == "female" else 0,
            ai_data.get("gender_requirement", "any"),
            url
        )


async def listing_exists(db_path: str, url: str) -> bool:
    """Check if listing with given URL already exists in the database."""
    async with db_connection(db_path) as conn:
        row = await conn.fetchval("SELECT 1 FROM listings WHERE url = $1", url)
        return row is not None


async def find_duplicate_candidate(
    db_path: str, source: str, title: str, description: str, price: int, location: str, days: int = 45
) -> tuple[bool, int | None, float]:
    """
    Checks if a newly scraped listing is a duplicate of any existing original listing.
    1. Sanitizes new listing text.
    2. Queries candidates from DB within price delta <= 30 EUR, within last `days` by COALESCE(last_seen, first_seen), and is_duplicate = 0.
    3. Analyzes titles, descriptions, and location entities (streets and districts).
    4. Detects duplicates based on:
       - Same street/district + high text or title similarity.
       - Near-identical titles (>= 80%) + price match.
       - High combined similarity (>= 82%) with reasonable title overlap and no conflicting streets.
    Returns (is_duplicate: bool, original_id: int | None, score: float).
    """
    from bot.utils.dedup import clean_listing_text, calculate_similarity, get_listing_streets_and_districts

    new_title = (title or "").strip()
    new_desc = (description or "").strip()
    new_loc = (location or "").strip()

    clean_new_full = clean_listing_text(source, new_title, new_desc)
    if len(clean_new_full) < 25:
        # Safety guardrail: text too short to safely evaluate similarity
        return False, None, 0.0

    target_price = price or 0
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    new_districts, new_streets = get_listing_streets_and_districts(new_title, new_desc, new_loc)

    sql = """
        SELECT id, source, title, description, price, location
        FROM listings
        WHERE is_duplicate = 0
          AND ABS(price - $1) <= 30
          AND COALESCE(last_seen, first_seen::timestamptz) >= $2
        ORDER BY id DESC
    """
    async with db_connection(db_path) as conn:
        candidates = await conn.fetch(sql, target_price, cutoff)

    for cand in candidates:
        cand_price = cand["price"] or 0
        p_diff = abs(target_price - cand_price)

        cand_title = (cand["title"] or "").strip()
        cand_desc = (cand["description"] or "").strip()
        cand_loc = (cand["location"] or "").strip()

        cand_districts, cand_streets = get_listing_streets_and_districts(cand_title, cand_desc, cand_loc)

        # Conflict check: skip if both listings explicitly mention DIFFERENT specific streets
        street_conflict = bool(new_streets and cand_streets and not (new_streets & cand_streets))
        if street_conflict:
            continue

        # District conflict check: skip if both mention DIFFERENT districts (and don't share same street)
        same_street = bool(new_streets and cand_streets and (new_streets & cand_streets))
        district_conflict = bool(new_districts and cand_districts and not (new_districts & cand_districts))
        if district_conflict and not same_street:
            continue

        cand_clean_full = clean_listing_text(cand["source"], cand_title, cand_desc)
        if len(cand_clean_full) < 25:
            continue

        t_sim = calculate_similarity(new_title, cand_title)
        c_sim = calculate_similarity(clean_new_full, cand_clean_full)

        # DUPLICATE DETECTION RULES:
        # 1. Same street + price delta <= 20 + good similarity
        if same_street and p_diff <= 20 and (c_sim >= 75.0 or t_sim >= 75.0):
            return True, cand["id"], max(t_sim, c_sim)

        # 2. Near-identical title (>= 80%) + price delta <= 15 + reasonable text overlap (>= 60%)
        if t_sim >= 80.0 and p_diff <= 15 and c_sim >= 60.0:
            return True, cand["id"], max(t_sim, c_sim)

        # 3. High combined similarity (>= 82%) + price delta <= 20 + reasonable title overlap (>= 70%)
        if c_sim >= 82.0 and p_diff <= 20 and t_sim >= 70.0:
            return True, cand["id"], max(t_sim, c_sim)

    return False, None, 0.0


async def update_original_repost_stats(db_path: str, original_id: int, new_price: int = 0) -> None:
    """Updates last_seen and increments repost_count on the original listing.
    Preserves original price so historical data is not lost (new price is stored on the duplicate row)."""
    sql = """
        UPDATE listings
        SET last_seen = NOW(),
            repost_count = repost_count + 1
        WHERE id = $1
    """
    async with db_connection(db_path) as conn:
        await conn.execute(sql, original_id)


async def get_unpublished_listings(
    db_path: str, delay_minutes: int
) -> list[dict]:
    """Return listings that haven't been posted to the channel yet, are not duplicates,
    and whose first_seen is older than *delay_minutes* ago (delayed publishing)."""
    cutoff = (
        datetime.now(timezone.utc) - timedelta(minutes=delay_minutes)
    ).isoformat()
    sql = """
        SELECT * FROM listings
        WHERE published_channel = 0 AND is_duplicate = 0 AND first_seen < $1
        ORDER BY first_seen ASC
    """
    async with db_connection(db_path) as conn:
        rows = await conn.fetch(sql, cutoff)
        return to_dict_list(rows)


async def mark_published(db_path: str, listing_id: int) -> None:
    """Mark a listing as published to the free channel."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        UPDATE listings
        SET published_channel = 1, published_at = $1
        WHERE id = $2
    """
    async with db_connection(db_path) as conn:
        await conn.execute(sql, now, listing_id)


# ── Users ───────────────────────────────────────────────────────────

async def get_or_create_user(
    db_path: str, user_id: int, username: str, first_name: str
) -> dict:
    """Return existing user row or create a new one."""
    async with db_connection(db_path) as conn:
        row = await conn.fetchrow("SELECT * FROM users WHERE user_id = $1", user_id)
        if row:
            return to_dict(row)

        now = datetime.now(timezone.utc).isoformat()
        # BIGINT user_id in ON CONFLICT handles duplicate start commands
        await conn.execute(
            """
            INSERT INTO users (user_id, username, first_name, joined_at)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (user_id) DO NOTHING
            """,
            user_id, username or "", first_name or "", now
        )
        row = await conn.fetchrow("SELECT * FROM users WHERE user_id = $1", user_id)
        return to_dict(row)


async def get_user_id_by_username(db_path: str, username: str) -> int | None:
    """Find user_id by username (case-insensitive). Returns None if not found."""
    clean_username = username.lstrip("@").strip().lower()
    if not clean_username:
        return None
    sql = "SELECT user_id FROM users WHERE LOWER(username) = $1 LIMIT 1"
    async with db_connection(db_path) as conn:
        row = await conn.fetchval(sql, clean_username)
        return row


# ── Subscriptions ───────────────────────────────────────────────────

async def has_active_subscription(db_path: str, user_id: int) -> bool:
    """Check whether the user has at least one non-expired subscription."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        SELECT 1 FROM subscriptions
        WHERE user_id = $1 AND is_active = 1 AND expires_at > $2
        LIMIT 1
    """
    async with db_connection(db_path) as conn:
        row = await conn.fetchrow(sql, user_id, now)
        return row is not None


async def add_subscription(
    db_path: str,
    user_id: int,
    stars_paid: int,
    payload: str,
    duration_days: int = 30,
) -> None:
    """Record a new Stars subscription for the user, extending existing active subscription if present."""
    now = datetime.now(timezone.utc)
    
    async with db_connection(db_path) as conn:
        # Check if user already has an active subscription
        latest_sub = await conn.fetchrow("""
            SELECT expires_at FROM subscriptions
            WHERE user_id = $1 AND is_active = 1 AND expires_at > $2
            ORDER BY expires_at DESC LIMIT 1
        """, user_id, now.isoformat())
        
        if latest_sub and latest_sub["expires_at"]:
            try:
                current_expires = datetime.fromisoformat(latest_sub["expires_at"])
                # Extend from current expiration so remaining days are never lost!
                start_base = max(current_expires, now)
            except Exception:
                start_base = now
        else:
            start_base = now
            
        expires = start_base + timedelta(days=duration_days)
        sql = """
            INSERT INTO subscriptions
                (user_id, started_at, expires_at, stars_paid, payload, is_active)
            VALUES ($1, $2, $3, $4, $5, 1)
        """
        await conn.execute(
            sql,
            user_id, now.isoformat(), expires.isoformat(), stars_paid, payload
        )
    logger.info(
        "Predplatné vytvorené/predĺžené: user=%s, stars=%s, do=%s",
        user_id, stars_paid, expires.isoformat(),
    )


# ── User filters ───────────────────────────────────────────────────

async def get_user_filters(db_path: str, user_id: int) -> dict:
    """Return the user's filter row, or a safe dict of default values."""
    async with db_connection(db_path) as conn:
        row = await conn.fetchrow("SELECT * FROM user_filters WHERE user_id = $1", user_id)
        if row:
            res = to_dict(row)
            # Deserialize comma-separated string from DB into Python list
            mw = res.get("minus_words")
            if mw:
                res["minus_words"] = [w.strip() for w in mw.split(",") if w.strip()]
            else:
                res["minus_words"] = []

            # Normalize NULLs to safe consistent defaults
            res["price_min"] = 0 if res.get("price_min") is None else res["price_min"]
            res["price_max"] = 600 if res.get("price_max") is None else res["price_max"]
            res["gender_filter"] = "any" if not res.get("gender_filter") else res["gender_filter"]
            return res
        
    return {
        "user_id": user_id,
        "price_min": 0,
        "price_max": 600,
        "housing_type": None,
        "minus_words": [],
        "gender_filter": "any",
    }


_ALLOWED_FILTER_FIELDS = {
    "price_min", "price_max", "housing_type", "minus_words", "gender_filter"
}


async def update_user_filter(
    db_path: str, user_id: int, field: str, value
) -> None:
    """Upsert a single filter field for the user."""
    if field not in _ALLOWED_FILTER_FIELDS:
        raise ValueError(f"Nepovolené pole filtra: {field}")

    # Serialize list to comma-separated string for DB text storage
    if field == "minus_words" and isinstance(value, list):
        value = ",".join(w.strip() for w in value if w.strip())

    async with db_connection(db_path) as conn:
        # Ensure row exists first
        await conn.execute(
            "INSERT INTO user_filters (user_id) VALUES ($1) ON CONFLICT (user_id) DO NOTHING",
            user_id
        )
        
        # Use query formatting safely since the field is validated against whitelist
        await conn.execute(
            f"UPDATE user_filters SET {field} = $1 WHERE user_id = $2",  # noqa: S608
            value, user_id
        )


# ── Sending tracking ───────────────────────────────────────────────

async def get_unsent_for_user(db_path: str, user_id: int) -> list[dict]:
    """Return listings that have NOT yet been sent to this specific user."""
    sql = """
        SELECT l.* FROM listings l
        WHERE l.is_duplicate = 0 AND l.id NOT IN (
            SELECT listing_id FROM sent_to_user WHERE user_id = $1
        )
        ORDER BY l.first_seen DESC
    """
    async with db_connection(db_path) as conn:
        rows = await conn.fetch(sql, user_id)
        return to_dict_list(rows)


async def mark_sent_to_user(
    db_path: str, user_id: int, listing_id: int
) -> None:
    """Record that a listing has been forwarded to a user."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        INSERT INTO sent_to_user (user_id, listing_id, sent_at)
        VALUES ($1, $2, $3)
        ON CONFLICT (user_id, listing_id) DO NOTHING
    """
    async with db_connection(db_path) as conn:
        await conn.execute(sql, user_id, listing_id, now)


async def get_active_subscribers(db_path: str) -> list[dict]:
    """Return all users with a currently active (non-expired) subscription."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        SELECT DISTINCT u.* FROM users u
        JOIN subscriptions s ON u.user_id = s.user_id
        WHERE s.is_active = 1 AND s.expires_at > $1
    """
    async with db_connection(db_path) as conn:
        rows = await conn.fetch(sql, now)
        return to_dict_list(rows)


async def get_user_language(db_path: str, user_id: int) -> str:
    """Return user's preferred language code ('ru', 'uk', or 'sk'). Defaults to 'ru'."""
    async with db_connection(db_path) as conn:
        row = await conn.fetchrow("SELECT language FROM users WHERE user_id = $1", user_id)
        return row["language"] if (row and row["language"]) else "ru"


async def update_user_language(db_path: str, user_id: int, language: str) -> None:
    """Update user's preferred language."""
    if language not in ["ru", "uk", "sk"]:
        raise ValueError(f"Unsupported language code: {language}")
        
    async with db_connection(db_path) as conn:
        await conn.execute("UPDATE users SET language = $1 WHERE user_id = $2", language, user_id)


async def get_latest_listings(db_path: str, limit: int = 100) -> list[dict]:
    """Get the latest listings sorted by first_seen desc."""
    sql = "SELECT * FROM listings ORDER BY first_seen DESC LIMIT $1"
    async with db_connection(db_path) as conn:
        rows = await conn.fetch(sql, limit)
        return to_dict_list(rows)
