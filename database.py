import sqlite3
from datetime import datetime
from config import DB_PATH


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                tg_full_name TEXT,
                first_seen TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS profile_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                da_id TEXT,
                username TEXT,
                current_tg_name TEXT,
                edit_type TEXT NOT NULL,
                requested_name TEXT,
                photo_file_id TEXT,
                status TEXT NOT NULL DEFAULT 'new',
                admin_note TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        # ቀድሞ ላለ contacts.db አዲሱን da_id column በሰላም መጨመር
        cols = [
            row["name"]
            for row in conn.execute("PRAGMA table_info(profile_requests)").fetchall()
        ]
        if "da_id" not in cols:
            conn.execute("ALTER TABLE profile_requests ADD COLUMN da_id TEXT")
        conn.commit()


def upsert_user(user_id: int, username: str | None, tg_full_name: str):
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    with get_connection() as conn:
        conn.execute("""
            INSERT INTO users (user_id, username, tg_full_name, first_seen)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username = excluded.username,
                tg_full_name = excluded.tg_full_name
        """, (user_id, username, tg_full_name, now))
        conn.commit()


def create_profile_request(
    user_id: int,
    username: str | None,
    current_tg_name: str,
    edit_type: str,
    da_id: str | None = None,
    requested_name: str | None = None,
    photo_file_id: str | None = None,
) -> int:
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    with get_connection() as conn:
        cur = conn.execute("""
            INSERT INTO profile_requests (
                user_id, da_id, username, current_tg_name, edit_type,
                requested_name, photo_file_id, status, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, 'new', ?, ?)
        """, (
            user_id,
            da_id,
            username,
            current_tg_name,
            edit_type,
            requested_name,
            photo_file_id,
            now,
            now,
        ))
        conn.commit()
        return cur.lastrowid


def count_requests_by_status(status: str) -> int:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM profile_requests WHERE status = ?",
            (status,),
        ).fetchone()
        return int(row["cnt"]) if row else 0


def get_requests_page(status: str, page: int = 1, page_size: int = 5):
    offset = max(0, (page - 1) * page_size)
    with get_connection() as conn:
        return conn.execute("""
            SELECT * FROM profile_requests
            WHERE status = ?
            ORDER BY id DESC
            LIMIT ? OFFSET ?
        """, (status, page_size, offset)).fetchall()


def get_oldest_request_by_status(status: str):
    with get_connection() as conn:
        return conn.execute(
            """
            SELECT * FROM profile_requests
            WHERE status = ?
            ORDER BY id ASC
            LIMIT 1
            """,
            (status,),
        ).fetchone()


def count_user_requests_by_statuses(user_id: int, statuses: list[str]) -> int:
    placeholders = ",".join("?" for _ in statuses)
    params = [user_id, *statuses]
    with get_connection() as conn:
        row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM profile_requests WHERE user_id = ? AND status IN ({placeholders})",
            params,
        ).fetchone()
        return int(row["cnt"]) if row else 0


def get_user_requests_page(
    user_id: int,
    statuses: list[str],
    page: int = 1,
    page_size: int = 5,
):
    placeholders = ",".join("?" for _ in statuses)
    offset = max(0, (page - 1) * page_size)
    params = [user_id, *statuses, page_size, offset]
    with get_connection() as conn:
        return conn.execute(f"""
            SELECT * FROM profile_requests
            WHERE user_id = ? AND status IN ({placeholders})
            ORDER BY id DESC
            LIMIT ? OFFSET ?
        """, params).fetchall()


def get_user_requests_by_statuses(user_id: int, statuses: list[str], limit: int = 15):
    placeholders = ",".join("?" for _ in statuses)
    params = [user_id, *statuses, limit]
    with get_connection() as conn:
        return conn.execute(f"""
            SELECT * FROM profile_requests
            WHERE user_id = ? AND status IN ({placeholders})
            ORDER BY id DESC
            LIMIT ?
        """, params).fetchall()


def get_request_by_id(req_id: int):
    with get_connection() as conn:
        return conn.execute("SELECT * FROM profile_requests WHERE id = ?", (req_id,)).fetchone()


def mark_request_processing(req_id: int):
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    with get_connection() as conn:
        conn.execute("""
            UPDATE profile_requests
            SET status = 'processing', updated_at = ?
            WHERE id = ?
        """, (now, req_id))
        conn.commit()


def approve_request(req_id: int, admin_note: str | None = None):
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    with get_connection() as conn:
        conn.execute("""
            UPDATE profile_requests
            SET status = 'approved', admin_note = ?, updated_at = ?
            WHERE id = ?
        """, (admin_note, now, req_id))
        conn.commit()


def reject_request(req_id: int, admin_note: str | None = None):
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    with get_connection() as conn:
        conn.execute("""
            UPDATE profile_requests
            SET status = 'rejected', admin_note = ?, updated_at = ?
            WHERE id = ?
        """, (admin_note, now, req_id))
        conn.commit()
