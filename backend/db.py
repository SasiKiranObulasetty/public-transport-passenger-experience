"""SQLite persistence and idempotent seed initialization."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "transit.db"
DEFAULT_SEED_PATH = PROJECT_ROOT / "data" / "transit_seed.json"


def get_db_path() -> Path:
    """Resolve the active SQLite database path from environment or default."""
    env_path = os.getenv("DB_PATH")
    if env_path:
        return Path(env_path)
    return DEFAULT_DB_PATH


@contextmanager
def get_connection(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with row mapping and foreign keys enabled."""
    target = Path(db_path) if db_path is not None else get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_schema(conn: sqlite3.Connection) -> None:
    """Create all database tables if they do not already exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS stops (
            stop_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            zone TEXT NOT NULL,
            hub_flag INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS routes (
            route_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            mode TEXT NOT NULL CHECK (mode IN ('bus', 'metro')),
            color TEXT NOT NULL,
            scheduled_headway_min REAL NOT NULL,
            vehicle_capacity INTEGER NOT NULL CHECK (vehicle_capacity > 0)
        );

        CREATE TABLE IF NOT EXISTS route_stops (
            route_id TEXT NOT NULL,
            stop_id TEXT NOT NULL,
            stop_order INTEGER NOT NULL,
            segment_minutes_from_prev REAL NOT NULL DEFAULT 0.0,
            PRIMARY KEY (route_id, stop_id),
            FOREIGN KEY (route_id) REFERENCES routes (route_id) ON DELETE CASCADE,
            FOREIGN KEY (stop_id) REFERENCES stops (stop_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS telemetry (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id TEXT NOT NULL,
            stop_id TEXT NOT NULL,
            vehicle_id TEXT NOT NULL,
            scheduled_time TEXT NOT NULL,
            delay_min REAL NOT NULL,
            actual_headway_min REAL NOT NULL,
            scheduled_headway_min REAL NOT NULL,
            passenger_load INTEGER NOT NULL CHECK (passenger_load >= 0),
            vehicle_capacity INTEGER NOT NULL CHECK (vehicle_capacity > 0),
            recorded_at TEXT NOT NULL,
            FOREIGN KEY (route_id) REFERENCES routes (route_id) ON DELETE CASCADE,
            FOREIGN KEY (stop_id) REFERENCES stops (stop_id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS feedback (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id TEXT NOT NULL,
            rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
            tags_json TEXT NOT NULL,
            comment TEXT NOT NULL,
            created_at TEXT NOT NULL,
            FOREIGN KEY (route_id) REFERENCES routes (route_id) ON DELETE CASCADE
        );
        """
    )


def seed_database(conn: sqlite3.Connection, seed_path: Path | None = None) -> bool:
    """Populate initial stops, routes, telemetry, and feedback if stops are empty."""
    existing = conn.execute("SELECT COUNT(*) AS cnt FROM stops").fetchone()["cnt"]
    if existing > 0:
        return False

    source = seed_path or DEFAULT_SEED_PATH
    if not source.exists():
        return False

    payload = json.loads(source.read_text(encoding="utf-8"))

    conn.executemany(
        "INSERT INTO stops (stop_id, name, zone, hub_flag) VALUES (?, ?, ?, ?)",
        [
            (s["stop_id"], s["name"], s["zone"], 1 if s.get("hub_flag") else 0)
            for s in payload.get("stops", [])
        ],
    )

    for route in payload.get("routes", []):
        conn.execute(
            """
            INSERT INTO routes (route_id, name, mode, color, scheduled_headway_min, vehicle_capacity)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                route["route_id"],
                route["name"],
                route["mode"],
                route["color"],
                route["scheduled_headway_min"],
                route["vehicle_capacity"],
            ),
        )
        conn.executemany(
            """
            INSERT INTO route_stops (route_id, stop_id, stop_order, segment_minutes_from_prev)
            VALUES (?, ?, ?, ?)
            """,
            [
                (
                    route["route_id"],
                    rs["stop_id"],
                    rs["stop_order"],
                    rs["segment_minutes_from_prev"],
                )
                for rs in route.get("stops", [])
            ],
        )

    conn.executemany(
        """
        INSERT INTO telemetry (
            route_id, stop_id, vehicle_id, scheduled_time, delay_min,
            actual_headway_min, scheduled_headway_min, passenger_load,
            vehicle_capacity, recorded_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                t["route_id"],
                t["stop_id"],
                t["vehicle_id"],
                t["scheduled_time"],
                t["delay_min"],
                t["actual_headway_min"],
                t["scheduled_headway_min"],
                t["passenger_load"],
                t["vehicle_capacity"],
                t["recorded_at"],
            )
            for t in payload.get("telemetry", [])
        ],
    )

    conn.executemany(
        """
        INSERT INTO feedback (route_id, rating, tags_json, comment, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        [
            (
                fb["route_id"],
                fb["rating"],
                json.dumps(fb["tags"]),
                fb["comment"],
                fb["created_at"],
            )
            for fb in payload.get("feedback", [])
        ],
    )
    return True


def init_db(db_path: Path | str | None = None, seed_path: Path | None = None, seed: bool = True) -> None:
    """Initialize database schema and optionally load the default seed dataset."""
    with get_connection(db_path) as conn:
        create_schema(conn)
        if seed:
            seed_database(conn, seed_path=seed_path)
