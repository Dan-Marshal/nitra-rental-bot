import asyncpg
import logging

logger = logging.getLogger(__name__)

async def init_db(db_path: str):
    """Initializes the PostgreSQL database, creating all required tables."""
    logger.info(f"Initializing database connection to PostgreSQL...")

    conn = await asyncpg.connect(db_path)
    try:
        # 1. Table: listings
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS listings (
                id SERIAL PRIMARY KEY,
                url TEXT UNIQUE NOT NULL,
                source TEXT NOT NULL,
                title TEXT NOT NULL,
                description TEXT DEFAULT '',
                price INTEGER DEFAULT 0,
                location TEXT DEFAULT 'Nitra',
                image_url TEXT DEFAULT '',
                housing_type TEXT DEFAULT 'unknown',
                girls_only INTEGER DEFAULT 0,
                first_seen TEXT NOT NULL,
                published_channel INTEGER DEFAULT 0,
                published_at TEXT DEFAULT NULL
            )
        """)

        # 2. Table: users
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id BIGINT PRIMARY KEY,
                username TEXT DEFAULT '',
                first_name TEXT DEFAULT '',
                joined_at TEXT NOT NULL,
                is_active INTEGER DEFAULT 1,
                language TEXT DEFAULT 'ru'
            )
        """)

        # 3. Table: subscriptions
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS subscriptions (
                id SERIAL PRIMARY KEY,
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                started_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                stars_paid INTEGER NOT NULL,
                payload TEXT DEFAULT '',
                is_active INTEGER DEFAULT 1
            )
        """)

        # 4. Table: user_filters
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS user_filters (
                user_id BIGINT PRIMARY KEY REFERENCES users(user_id),
                price_min INTEGER DEFAULT 0,
                price_max INTEGER DEFAULT 600,
                housing_type TEXT DEFAULT NULL,
                minus_words TEXT DEFAULT '',
                gender_filter TEXT DEFAULT 'any'
            )
        """)

        # 5. Table: sent_to_user
        await conn.execute("""
            CREATE TABLE IF NOT EXISTS sent_to_user (
                user_id BIGINT NOT NULL REFERENCES users(user_id),
                listing_id INTEGER NOT NULL REFERENCES listings(id),
                sent_at TEXT NOT NULL,
                PRIMARY KEY (user_id, listing_id)
            )
        """)

        logger.info("PostgreSQL database tables initialized successfully.")
    finally:
        await conn.close()
