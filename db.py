"""Local SQLite database layer for the Agentic Commerce Protection Plan Sandbox."""

from datetime import datetime, timezone
from pathlib import Path
import sqlite3

DB_PATH = Path(__file__).resolve().parent / "commerce.db"


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def get_connection() -> sqlite3.Connection:
    """Open a SQLite connection to commerce.db with Row factory enabled."""
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Auto-create all required sandbox tables if they do not exist."""
    with get_connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS otp_sessions (
                sign_in_id TEXT PRIMARY KEY,
                email TEXT,
                otp_code TEXT,
                token TEXT,
                verified INTEGER,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                email TEXT,
                device_name TEXT,
                device_price REAL,
                sku TEXT,
                plan_name TEXT,
                amount_cents INTEGER,
                wallet_id TEXT,
                revision TEXT,
                status TEXT,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS wallet_tokens (
                token TEXT PRIMARY KEY,
                order_id TEXT,
                wallet_id TEXT,
                max_amount_cents INTEGER,
                used INTEGER,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS warranties (
                warranty_id TEXT PRIMARY KEY,
                order_id TEXT,
                email TEXT,
                device_name TEXT,
                sku TEXT,
                plan_name TEXT,
                term_months INTEGER,
                deductible REAL,
                wallet_token TEXT,
                status TEXT,
                created_at TEXT
            );
            """
        )
        conn.commit()


def reset_db() -> dict:
    """Clear all sandbox tables and return a clean confirmation."""
    init_db()
    with get_connection() as conn:
        conn.execute("DELETE FROM warranties")
        conn.execute("DELETE FROM wallet_tokens")
        conn.execute("DELETE FROM orders")
        conn.execute("DELETE FROM otp_sessions")
        conn.commit()
    return {"reset": True, "timestamp": utc_now_iso()}


def get_dashboard_snapshot() -> dict:
    """Return all live OTP sessions, orders, wallet tokens, and warranties for /sandbox."""
    init_db()
    with get_connection() as conn:
        otp_sessions = [
            dict(row)
            for row in conn.execute(
                "SELECT sign_in_id, email, otp_code, token, verified, created_at "
                "FROM otp_sessions ORDER BY created_at DESC"
            ).fetchall()
        ]
        orders = [
            dict(row)
            for row in conn.execute(
                "SELECT order_id, email, device_name, device_price, sku, plan_name, "
                "amount_cents, wallet_id, revision, status, created_at "
                "FROM orders ORDER BY created_at DESC"
            ).fetchall()
        ]
        wallet_tokens = [
            dict(row)
            for row in conn.execute(
                "SELECT token, order_id, wallet_id, max_amount_cents, used, created_at "
                "FROM wallet_tokens ORDER BY created_at DESC"
            ).fetchall()
        ]
        warranties = [
            dict(row)
            for row in conn.execute(
                "SELECT warranty_id, order_id, email, device_name, sku, plan_name, "
                "term_months, deductible, wallet_token, status, created_at "
                "FROM warranties ORDER BY created_at DESC"
            ).fetchall()
        ]
    return {
        "otp_sessions": otp_sessions,
        "orders": orders,
        "wallet_tokens": wallet_tokens,
        "warranties": warranties,
        "updated_at": utc_now_iso(),
    }


init_db()
