"""Persistent queue and point observations shared by the API and download worker."""

import json
import sqlite3
from collections.abc import Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Any
from uuid import uuid4

PointKey = tuple[float, float, str]
Payload = dict[str, Any]
DAY = 86_400
VALID_TTL = 30 * DAY
NEGATIVE_TTL = 7 * DAY
STALE_GRACE = 7 * DAY
LEASE_SECONDS = 180


@dataclass(frozen=True)
class CacheJob:
    key: PointKey
    failures: int


@dataclass(frozen=True)
class CacheResult:
    job: CacheJob
    payload: Payload | None
    reason: str


class PointCache:
    def __init__(self, path: Path, scope: str) -> None:
        self.path = path
        self.scope = scope
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS points (
                    scope TEXT NOT NULL,
                    lat REAL NOT NULL,
                    lon REAL NOT NULL,
                    field TEXT NOT NULL,
                    payload TEXT,
                    expires_at REAL NOT NULL DEFAULT 0,
                    due_at REAL NOT NULL DEFAULT 0,
                    priority INTEGER NOT NULL DEFAULT 0,
                    failures INTEGER NOT NULL DEFAULT 0,
                    reason TEXT,
                    lease_until REAL NOT NULL DEFAULT 0,
                    lease_token TEXT,
                    PRIMARY KEY (scope, lat, lon, field)
                );
                CREATE INDEX IF NOT EXISTS points_due ON points(scope, due_at);
            """)

    def connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=10)

    def seed(self, keys: Iterable[PointKey], priority: int) -> None:
        with closing(self.connect()) as db, db:
            db.executemany(
                "INSERT OR IGNORE INTO points(scope, lat, lon, field, priority) VALUES (?, ?, ?, ?, ?)",
                ((self.scope, *key, priority) for key in keys),
            )

    def read_and_queue(
        self, keys: Iterable[PointKey], *, anchors: Iterable[PointKey] = (), queue: bool = True,
    ) -> dict[PointKey, Payload]:
        anchor_set = set(anchors)
        rows = [(*key, 120 if key in anchor_set else 100) for key in dict.fromkeys(keys)]
        now = time()
        with closing(self.connect()) as db, db:
            db.execute("CREATE TEMP TABLE wanted(lat REAL, lon REAL, field TEXT, priority INTEGER)")
            db.executemany("INSERT INTO wanted VALUES (?, ?, ?, ?)", rows)
            if queue:
                db.execute("""
                    INSERT INTO points(scope, lat, lon, field, priority)
                    SELECT ?, lat, lon, field, priority FROM wanted WHERE 1
                    ON CONFLICT(scope, lat, lon, field) DO UPDATE SET priority = excluded.priority
                    WHERE points.due_at <= ? AND points.priority < excluded.priority
                """, (self.scope, now))
            values = db.execute("""
                SELECT p.lat, p.lon, p.field, p.payload, p.expires_at, p.reason
                FROM wanted w JOIN points p USING(lat, lon, field)
                WHERE p.scope = ?
            """, (self.scope,)).fetchall()
        return {
            (lat, lon, field): (
                json.loads(payload) if payload and expires_at > now
                else {"__locatan_error__": reason or "cache_pending"}
            )
            for lat, lon, field, payload, expires_at, reason in values
        }

    def recover_active_backoff(self) -> None:
        now = time()
        with closing(self.connect()) as db, db:
            db.execute("""
                UPDATE points SET due_at = ?, failures = 0
                WHERE scope = ? AND payload IS NULL AND lease_until <= ? AND due_at > ? AND priority >= 100
                AND reason IN ('fetch_error_http_429', 'fetch_error_not_sent')
            """, (now + 30, self.scope, now, now + 30))

    def retry_validation(self, reason: str, fields: Sequence[str]) -> None:
        if not fields:
            return
        placeholders = ", ".join("?" for _ in fields)
        with closing(self.connect()) as db, db:
            db.execute(f"""
                UPDATE points SET due_at = 0, failures = 0, reason = NULL
                WHERE scope = ? AND reason = ? AND payload IS NULL AND lease_until <= ?
                AND field IN ({placeholders})
            """, (self.scope, reason, time(), *fields))

    def claim(self, limit: int, *, allowed_fields: Sequence[str] | None = None) -> tuple[str, list[CacheJob]]:
        now = time()
        token = uuid4().hex
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            placeholders = ", ".join("?" for _ in (allowed_fields or ()))
            field_filter = f"AND field IN ({placeholders})" if allowed_fields is not None else ""
            rows = db.execute(f"""
                SELECT lat, lon, field, failures FROM points
                WHERE scope = ? AND due_at <= ? AND lease_until <= ? {field_filter}
                ORDER BY priority DESC, failures, due_at, rowid LIMIT ?
            """, (self.scope, now, now, *(allowed_fields or ()), limit)).fetchall()
            db.executemany("""
                UPDATE points SET lease_until = ?, lease_token = ?
                WHERE scope = ? AND lat = ? AND lon = ? AND field = ?
            """, ((now + LEASE_SECONDS, token, self.scope, lat, lon, field) for lat, lon, field, _ in rows))
        return token, [CacheJob((lat, lon, field), failures) for lat, lon, field, failures in rows]

    def finish(self, token: str, results: Sequence[CacheResult]) -> None:
        now = time()
        with closing(self.connect()) as db, db:
            for result in results:
                job, payload, reason = result.job, result.payload, result.reason
                where = (self.scope, *job.key, token)
                if payload is not None:
                    ttl = VALID_TTL if reason == "ok" else NEGATIVE_TTL
                    grace = STALE_GRACE if reason == "ok" else 0
                    db.execute("""
                        UPDATE points SET payload = ?, due_at = ?, expires_at = ?,
                            failures = 0, reason = NULL, priority = 0, lease_until = 0, lease_token = NULL
                        WHERE scope = ? AND lat = ? AND lon = ? AND field = ? AND lease_token = ?
                    """, (json.dumps(payload), now + ttl, now + ttl + grace, *where))
                else:
                    retry = min(6 * 3600, 45 * 2 ** min(job.failures, 10))
                    failure_increment = 1
                    if reason in {"fetch_error_http_429", "fetch_error_not_sent"}:
                        # API quota and local scheduling delays say nothing about this point.
                        retry = 30
                        failure_increment = 0
                    if reason in {
                        "stale", "missing_vintage", "invalid_vintage",
                        "outside_provider_coverage",
                    }:
                        retry = NEGATIVE_TTL
                    db.execute("""
                        UPDATE points SET due_at = ?, failures = failures + ?, reason = ?,
                            lease_until = 0, lease_token = NULL
                        WHERE scope = ? AND lat = ? AND lon = ? AND field = ? AND lease_token = ?
                    """, (now + retry, failure_increment, reason, *where))

    def release(self, token: str) -> None:
        with closing(self.connect()) as db, db:
            db.execute(
                "UPDATE points SET lease_until = 0, lease_token = NULL WHERE scope = ? AND lease_token = ?",
                (self.scope, token),
            )
