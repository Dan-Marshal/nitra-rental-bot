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

        # Run Postgres migrations to add AI translation and filter columns if they don't exist
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS title_ru TEXT DEFAULT ''")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS description_ru TEXT DEFAULT ''")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS title_uk TEXT DEFAULT ''")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS description_uk TEXT DEFAULT ''")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS is_pets_allowed INTEGER DEFAULT 0")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS is_balcony INTEGER DEFAULT 0")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS is_demanded INTEGER DEFAULT 0")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS gender_requirement TEXT DEFAULT 'any'")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS is_duplicate INTEGER DEFAULT 0")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS duplicate_of INTEGER DEFAULT NULL REFERENCES listings(id)")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS repost_count INTEGER DEFAULT 0")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS last_seen TIMESTAMPTZ DEFAULT NULL")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS neighborhood TEXT DEFAULT NULL")
        await conn.execute("ALTER TABLE listings ADD COLUMN IF NOT EXISTS image_hash TEXT DEFAULT NULL")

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

        # Performance indexes
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_listings_published_channel ON listings(published_channel, first_seen)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_listings_duplicate ON listings(is_duplicate, first_seen)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_subscriptions_active ON subscriptions(user_id, is_active, expires_at)")
        await conn.execute("CREATE INDEX IF NOT EXISTS idx_sent_to_user_user ON sent_to_user(user_id)")

        await flatten_duplicate_chains(conn)

        logger.info("PostgreSQL database tables and indexes initialized successfully.")
    finally:
        await conn.close()


async def flatten_duplicate_chains(conn) -> None:
    """Keeps the invariant: every duplicate's `duplicate_of` points to the root original of its cluster.
    Repairs chains (repost → older repost → … → original), then recomputes the root's repost_count and
    last_seen from its members so an actively reposted original never ages out of the dedup window.
    Idempotent: does nothing when the data is already consistent."""
    async with conn.transaction():
        flattened = await conn.execute("""
            WITH RECURSIVE up AS (
                SELECT id AS leaf, duplicate_of AS cur, 1 AS depth
                FROM listings WHERE is_duplicate = 1 AND duplicate_of IS NOT NULL
                UNION ALL
                SELECT up.leaf, p.duplicate_of, up.depth + 1
                FROM up JOIN listings p ON p.id = up.cur
                WHERE p.is_duplicate = 1 AND p.duplicate_of IS NOT NULL AND up.depth < 50
            ),
            roots AS (
                SELECT DISTINCT ON (leaf) leaf, cur AS root FROM up ORDER BY leaf, depth DESC
            )
            UPDATE listings l SET duplicate_of = r.root
            FROM roots r
            WHERE l.id = r.leaf AND r.root <> l.id AND l.duplicate_of IS DISTINCT FROM r.root
        """)
        roots = await conn.execute("""
            UPDATE listings r
            SET repost_count = s.cnt,
                last_seen = GREATEST(r.last_seen, s.latest)
            FROM (
                SELECT duplicate_of AS root_id, COUNT(*) AS cnt, MAX(first_seen::timestamptz) AS latest
                FROM listings WHERE is_duplicate = 1 AND duplicate_of IS NOT NULL
                GROUP BY duplicate_of
            ) s
            WHERE r.id = s.root_id AND r.is_duplicate = 0
              AND (r.repost_count IS DISTINCT FROM s.cnt OR r.last_seen IS NULL OR r.last_seen < s.latest)
        """)
        stale = await conn.execute(
            "UPDATE listings SET repost_count = 0 WHERE is_duplicate = 1 AND repost_count <> 0"
        )
    logger.info("Duplicate chains: %s flattened, %s roots refreshed, %s stale counters reset",
                flattened.split()[-1], roots.split()[-1], stale.split()[-1])
