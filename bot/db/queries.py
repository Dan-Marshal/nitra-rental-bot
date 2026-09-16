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
             image_url, housing_type, girls_only, first_seen)
        VALUES
            ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)
        ON CONFLICT (url) DO NOTHING
    """
    async with db_connection(db_path) as conn:
        # execute() returns a status string like "INSERT 0 1" or "INSERT 0 0"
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
            listing["first_seen"]
        )
        inserted = status == "INSERT 0 1"

    if inserted:
        logger.debug("Nový inzerát uložený: %s", listing.get("url"))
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


async def is_duplicate_listing(
    db_path: str, source: str, title: str, description: str, price: int, days: int = 14
) -> bool:
    """Checks if a functionally duplicate listing (repost) already exists in recent history based on description."""
    import re
    from bot.parsers.base import strip_accents

    clean_desc = re.sub(r'\W+', '', strip_accents((description or "").lower()))
    if len(clean_desc) < 30:
        return False

    desc_sample = clean_desc[:120]
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    sql = """
        SELECT description FROM listings
        WHERE source = $1 AND price = $2 AND first_seen > $3
    """
    async with db_connection(db_path) as conn:
        rows = await conn.fetch(sql, source, price or 0, cutoff)
        for r in rows:
            exist_desc = re.sub(r'\W+', '', strip_accents((r["description"] or "").lower()))
            if len(exist_desc) < 30:
                continue
            exist_sample = exist_desc[:120]
            if desc_sample in exist_desc or exist_sample in clean_desc:
                return True

    return False


async def get_unpublished_listings(
    db_path: str, delay_minutes: int
) -> list[dict]:
    """Return listings that haven't been posted to the channel yet and whose
    first_seen is older than *delay_minutes* ago (delayed publishing)."""
    cutoff = (
        datetime.now(timezone.utc) - timedelta(minutes=delay_minutes)
    ).isoformat()
    sql = """
        SELECT * FROM listings
        WHERE published_channel = 0 AND first_seen < $1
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
        WHERE l.id NOT IN (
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
