"""
Database query helpers.

Every function opens its own short-lived aiosqlite connection so callers
don't have to manage connection lifecycle.  This is fine for an SQLite bot
with low concurrency; for PostgreSQL migration we'd switch to a pool.
"""

import logging
from datetime import datetime, timedelta, timezone

import aiosqlite

logger = logging.getLogger(__name__)


# ── Listings ────────────────────────────────────────────────────────

async def add_listing(db_path: str, listing: dict) -> bool:
    """Insert a new listing.  Returns True if the row was actually inserted
    (i.e. URL was not already in the DB)."""
    sql = """
        INSERT OR IGNORE INTO listings
            (url, source, title, description, price, location,
             image_url, housing_type, girls_only, first_seen)
        VALUES
            (:url, :source, :title, :description, :price, :location,
             :image_url, :housing_type, :girls_only, :first_seen)
    """
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(sql, listing)
        await db.commit()
        inserted = cursor.rowcount > 0
    if inserted:
        logger.debug("Nový inzerát uložený: %s", listing.get("url"))
    return inserted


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
        WHERE published_channel = 0 AND first_seen < ?
        ORDER BY first_seen ASC
    """
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(sql, (cutoff,))
        rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def mark_published(db_path: str, listing_id: int) -> None:
    """Mark a listing as published to the free channel."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        UPDATE listings
        SET published_channel = 1, published_at = ?
        WHERE id = ?
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute(sql, (now, listing_id))
        await db.commit()


# ── Users ───────────────────────────────────────────────────────────

async def get_or_create_user(
    db_path: str, user_id: int, username: str, first_name: str
) -> dict:
    """Return existing user row or create a new one."""
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        if row:
            return dict(row)

        now = datetime.now(timezone.utc).isoformat()
        await db.execute(
            "INSERT OR IGNORE INTO users (user_id, username, first_name, joined_at) "
            "VALUES (?, ?, ?, ?)",
            (user_id, username or "", first_name or "", now),
        )
        await db.commit()
        cursor = await db.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
    return dict(row)


# ── Subscriptions ───────────────────────────────────────────────────

async def has_active_subscription(db_path: str, user_id: int) -> bool:
    """Check whether the user has at least one non-expired subscription."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        SELECT 1 FROM subscriptions
        WHERE user_id = ? AND is_active = 1 AND expires_at > ?
        LIMIT 1
    """
    async with aiosqlite.connect(db_path) as db:
        cursor = await db.execute(sql, (user_id, now))
        row = await cursor.fetchone()
    return row is not None


async def add_subscription(
    db_path: str,
    user_id: int,
    stars_paid: int,
    payload: str,
    duration_days: int = 30,
) -> None:
    """Record a new Stars subscription for the user."""
    now = datetime.now(timezone.utc)
    expires = now + timedelta(days=duration_days)
    sql = """
        INSERT INTO subscriptions
            (user_id, started_at, expires_at, stars_paid, payload, is_active)
        VALUES (?, ?, ?, ?, ?, 1)
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            sql,
            (user_id, now.isoformat(), expires.isoformat(), stars_paid, payload),
        )
        await db.commit()
    logger.info(
        "Predplatné vytvorené: user=%s, stars=%s, do=%s",
        user_id, stars_paid, expires.isoformat(),
    )


# ── User filters ───────────────────────────────────────────────────

async def get_user_filters(db_path: str, user_id: int) -> dict:
    """Return the user's filter row, or a dict of None values."""
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT * FROM user_filters WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
    if row:
        return dict(row)
    return {
        "user_id": user_id,
        "price_min": None,
        "price_max": None,
        "housing_type": None,
        "minus_words": None,
        "gender_filter": None,
    }


_ALLOWED_FILTER_FIELDS = {
    "price_min", "price_max", "housing_type", "minus_words", "gender_filter"
}


async def update_user_filter(
    db_path: str, user_id: int, field: str, value
) -> None:
    """Upsert a single filter field for the user.

    Args:
        field: One of price_min, price_max, housing_type, minus_words,
               gender_filter.
        value: The new value (int, str, or None).
    """
    if field not in _ALLOWED_FILTER_FIELDS:
        raise ValueError(f"Nepovolené pole filtra: {field}")

    async with aiosqlite.connect(db_path) as db:
        # Ensure row exists first
        await db.execute(
            "INSERT OR IGNORE INTO user_filters (user_id) VALUES (?)",
            (user_id,),
        )
        await db.execute(
            f"UPDATE user_filters SET {field} = ? WHERE user_id = ?",  # noqa: S608
            (value, user_id),
        )
        await db.commit()


# ── Sending tracking ───────────────────────────────────────────────

async def get_unsent_for_user(db_path: str, user_id: int) -> list[dict]:
    """Return listings that have NOT yet been sent to this specific user."""
    sql = """
        SELECT l.* FROM listings l
        WHERE l.id NOT IN (
            SELECT listing_id FROM sent_to_user WHERE user_id = ?
        )
        ORDER BY l.first_seen DESC
    """
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(sql, (user_id,))
        rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def mark_sent_to_user(
    db_path: str, user_id: int, listing_id: int
) -> None:
    """Record that a listing has been forwarded to a user."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        INSERT OR IGNORE INTO sent_to_user (user_id, listing_id, sent_at)
        VALUES (?, ?, ?)
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute(sql, (user_id, listing_id, now))
        await db.commit()


async def get_active_subscribers(db_path: str) -> list[dict]:
    """Return all users with a currently active (non-expired) subscription."""
    now = datetime.now(timezone.utc).isoformat()
    sql = """
        SELECT DISTINCT u.* FROM users u
        JOIN subscriptions s ON u.user_id = s.user_id
        WHERE s.is_active = 1 AND s.expires_at > ?
    """
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(sql, (now,))
        rows = await cursor.fetchall()
    return [dict(row) for row in rows]


async def get_user_language(db_path: str, user_id: int) -> str:
    """Return user's preferred language code ('ru', 'uk', or 'sk'). Defaults to 'ru'."""
    async with aiosqlite.connect(db_path) as db:
        async with db.execute("SELECT language FROM users WHERE user_id = ?", (user_id,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if (row and row[0]) else "ru"


async def update_user_language(db_path: str, user_id: int, language: str) -> None:
    """Update user's preferred language."""
    if language not in ["ru", "uk", "sk"]:
        raise ValueError(f"Unsupported language code: {language}")
    async with aiosqlite.connect(db_path) as db:
        await db.execute("UPDATE users SET language = ? WHERE user_id = ?", (language, user_id))
        await db.commit()
