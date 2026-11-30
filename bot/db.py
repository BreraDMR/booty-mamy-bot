"""SQLite storage. Plain SQL on purpose: easy to read, easy to move to Postgres later."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import aiosqlite

from .domain import UTC, Access

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id                     INTEGER PRIMARY KEY,          -- Telegram user id
    first_name             TEXT,
    username               TEXT,
    referrer_id            INTEGER,                      -- who invited her, set once on first /start
    referral_bonus_granted INTEGER NOT NULL DEFAULT 0,   -- inviter already got +7 days for her
    access_start           TEXT,
    access_end             TEXT,
    reminded_before_for    TEXT,                         -- access_end the "3 days left" reminder was sent for
    reminded_today_for     TEXT,                         -- access_end the "last day" reminder was sent for
    expired_for            TEXT,                         -- access_end we already kicked her for
    created_at             TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS users_username ON users (lower(username));
CREATE INDEX IF NOT EXISTS users_access_end ON users (access_end);

CREATE TABLE IF NOT EXISTS orders (
    id          TEXT PRIMARY KEY,
    user_id     INTEGER NOT NULL,
    provider    TEXT NOT NULL,          -- stars | stripe | test
    amount      INTEGER NOT NULL,       -- whole crowns or Stars
    currency    TEXT NOT NULL,          -- CZK | XTR
    discounted  INTEGER NOT NULL DEFAULT 0,
    days        INTEGER,                -- access days this order buys (37 first time, 30 renewal); NULL = old order
    status      TEXT NOT NULL,          -- created | paid
    created_at  TEXT NOT NULL,
    paid_at     TEXT
);

CREATE TABLE IF NOT EXISTS payments (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    provider            TEXT NOT NULL,
    provider_payment_id TEXT NOT NULL UNIQUE,  -- telegram_payment_charge_id, Stripe session id or test-<uuid>
    order_id            TEXT,
    user_id             INTEGER NOT NULL,
    amount              INTEGER NOT NULL,
    currency            TEXT NOT NULL,
    discounted          INTEGER NOT NULL DEFAULT 0,
    applied             INTEGER NOT NULL DEFAULT 0,  -- access was granted for it
    created_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def to_db(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).replace(microsecond=0).isoformat()


def from_db(value: str | None) -> datetime | None:
    if value is None:
        return None
    return datetime.fromisoformat(value)


@dataclass
class User:
    id: int
    first_name: str | None
    username: str | None
    referrer_id: int | None
    referral_bonus_granted: bool
    access_start: datetime | None
    access_end: datetime | None
    reminded_before_for: str | None
    reminded_today_for: str | None
    expired_for: str | None

    @property
    def access(self) -> Access:
        return Access(self.access_start, self.access_end)

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "User":
        return cls(
            id=row["id"],
            first_name=row["first_name"],
            username=row["username"],
            referrer_id=row["referrer_id"],
            referral_bonus_granted=bool(row["referral_bonus_granted"]),
            access_start=from_db(row["access_start"]),
            access_end=from_db(row["access_end"]),
            reminded_before_for=row["reminded_before_for"],
            reminded_today_for=row["reminded_today_for"],
            expired_for=row["expired_for"],
        )


@dataclass
class Order:
    id: str
    user_id: int
    provider: str
    amount: int
    currency: str
    discounted: bool
    status: str
    days: int | None = None  # None only for orders made before renewals existed


class Database:
    def __init__(self, path: str):
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = sqlite3.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA foreign_keys=ON")
        await self._conn.executescript(SCHEMA)
        await self._migrate()
        await self._conn.commit()

    async def _migrate(self) -> None:
        # Columns added after the first deploy. CREATE TABLE IF NOT EXISTS doesn't touch old tables.
        async with self._conn.execute("PRAGMA table_info(orders)") as cur:
            columns = {row[1] for row in await cur.fetchall()}
        if "days" not in columns:
            await self._conn.execute("ALTER TABLE orders ADD COLUMN days INTEGER")

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        assert self._conn is not None, "Database.connect() was not called"
        return self._conn

    # --- users -------------------------------------------------------------------------------

    async def get_user(self, user_id: int) -> User | None:
        async with self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)) as cur:
            row = await cur.fetchone()
        return User.from_row(row) if row else None

    async def find_user_by_username(self, username: str) -> User | None:
        async with self.conn.execute(
            "SELECT * FROM users WHERE lower(username) = lower(?)", (username.lstrip("@"),)
        ) as cur:
            row = await cur.fetchone()
        return User.from_row(row) if row else None

    async def upsert_user(
        self, user_id: int, first_name: str | None, username: str | None, now: datetime,
        referrer_id: int | None = None,
    ) -> tuple[User, bool]:
        """Create the user or refresh her name. Returns (user, created).

        The referrer is written only when the row is new, so an existing user can't be
        re-assigned to somebody else by opening a different invite link (TZ p.29).
        """
        cur = await self.conn.execute(
            "INSERT OR IGNORE INTO users (id, first_name, username, referrer_id, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, first_name, username, referrer_id, to_db(now)),
        )
        created = cur.rowcount == 1
        if not created:
            await self.conn.execute(
                "UPDATE users SET first_name = ?, username = ? WHERE id = ?", (first_name, username, user_id)
            )
        await self.conn.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user, created

    async def ensure_user(self, user_id: int, now: datetime) -> User:
        """Admin tools may touch someone who never opened the bot (old channel members, TZ p.20)."""
        await self.conn.execute(
            "INSERT OR IGNORE INTO users (id, created_at) VALUES (?, ?)", (user_id, to_db(now))
        )
        await self.conn.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user

    async def set_access(self, user_id: int, access: Access) -> None:
        await self.conn.execute(
            "UPDATE users SET access_start = ?, access_end = ? WHERE id = ?",
            (to_db(access.start), to_db(access.end), user_id),
        )
        await self.conn.commit()

    async def mark_referral_bonus(self, user_id: int) -> bool:
        """Flip the flag once. Returns False if it was already set (protects against a double bonus)."""
        cur = await self.conn.execute(
            "UPDATE users SET referral_bonus_granted = 1 WHERE id = ? AND referral_bonus_granted = 0", (user_id,)
        )
        await self.conn.commit()
        return cur.rowcount == 1

    async def mark_reminder(self, user_id: int, kind: str, end_key: str) -> None:
        column = {"before": "reminded_before_for", "today": "reminded_today_for"}[kind]
        await self.conn.execute(f"UPDATE users SET {column} = ? WHERE id = ?", (end_key, user_id))
        await self.conn.commit()

    async def mark_expired(self, user_id: int, end_key: str) -> None:
        await self.conn.execute("UPDATE users SET expired_for = ? WHERE id = ?", (end_key, user_id))
        await self.conn.commit()

    async def users_with_access_until(self, until: datetime) -> list[User]:
        """Everyone whose access ends before `until` (both still active and already over)."""
        async with self.conn.execute(
            "SELECT * FROM users WHERE access_end IS NOT NULL AND access_end <= ? ORDER BY access_end",
            (to_db(until),),
        ) as cur:
            rows = await cur.fetchall()
        return [User.from_row(r) for r in rows]

    async def active_users(self, now: datetime) -> list[User]:
        async with self.conn.execute(
            "SELECT * FROM users WHERE access_end > ? ORDER BY access_end", (to_db(now),)
        ) as cur:
            rows = await cur.fetchall()
        return [User.from_row(r) for r in rows]

    async def audience(self, kind: str, now: datetime) -> list[int]:
        queries = {
            "all": ("SELECT id FROM users ORDER BY id", ()),
            "active": ("SELECT id FROM users WHERE access_end > ? ORDER BY id", (to_db(now),)),
            "expired": ("SELECT id FROM users WHERE access_end <= ? ORDER BY id", (to_db(now),)),
        }
        sql, params = queries[kind]
        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [r["id"] for r in rows]

    # --- orders and payments ------------------------------------------------------------------

    async def create_order(
        self, order_id: str, user_id: int, provider: str, amount: int, currency: str, discounted: bool,
        now: datetime, days: int | None = None,
    ) -> Order:
        await self.conn.execute(
            "INSERT INTO orders (id, user_id, provider, amount, currency, discounted, days, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'created', ?)",
            (order_id, user_id, provider, amount, currency, int(discounted), days, to_db(now)),
        )
        await self.conn.commit()
        return Order(order_id, user_id, provider, amount, currency, discounted, "created", days)

    async def get_order(self, order_id: str) -> Order | None:
        async with self.conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            return None
        return Order(
            row["id"], row["user_id"], row["provider"], row["amount"], row["currency"],
            bool(row["discounted"]), row["status"], row["days"],
        )

    async def mark_order_paid(self, order_id: str, now: datetime) -> None:
        await self.conn.execute(
            "UPDATE orders SET status = 'paid', paid_at = ? WHERE id = ?", (to_db(now), order_id)
        )
        await self.conn.commit()

    async def record_payment(
        self, provider: str, provider_payment_id: str, order_id: str | None, user_id: int, amount: int,
        currency: str, discounted: bool, now: datetime,
    ) -> bool:
        """Insert the payment. False means we have seen this payment id already -> do nothing."""
        cur = await self.conn.execute(
            "INSERT OR IGNORE INTO payments"
            " (provider, provider_payment_id, order_id, user_id, amount, currency, discounted, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (provider, provider_payment_id, order_id, user_id, amount, currency, int(discounted), to_db(now)),
        )
        await self.conn.commit()
        return cur.rowcount == 1

    async def mark_payment_applied(self, provider_payment_id: str) -> None:
        await self.conn.execute(
            "UPDATE payments SET applied = 1 WHERE provider_payment_id = ?", (provider_payment_id,)
        )
        await self.conn.commit()

    async def count_paid_payments(self, user_id: int) -> int:
        async with self.conn.execute(
            "SELECT count(*) FROM payments WHERE user_id = ? AND applied = 1", (user_id,)
        ) as cur:
            row = await cur.fetchone()
        return row[0]

    async def payment_stats(self, since: datetime | None) -> tuple[int, dict[str, int]]:
        sql = "SELECT currency, count(*) AS n, sum(amount) AS total FROM payments WHERE applied = 1"
        params: tuple = ()
        if since is not None:
            sql += " AND created_at >= ?"
            params = (to_db(since),)
        sql += " GROUP BY currency"
        async with self.conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        count = sum(r["n"] for r in rows)
        return count, {r["currency"]: r["total"] for r in rows}

    # --- settings -----------------------------------------------------------------------------

    async def get_setting(self, key: str) -> str | None:
        async with self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cur:
            row = await cur.fetchone()
        return row["value"] if row else None

    async def set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        await self.conn.commit()

    # --- backup -------------------------------------------------------------------------------

    async def backup_to(self, target: str) -> None:
        """Consistent copy of the live database (sqlite online backup)."""
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(target) as dst:
            await self.conn.backup(dst)
