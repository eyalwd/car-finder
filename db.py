import sqlite3
import json
from datetime import datetime
from config import DB_PATH


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    conn = get_connection()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS searches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            filters TEXT NOT NULL,
            active BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS listings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            yad2_id TEXT NOT NULL,
            search_id INTEGER NOT NULL,
            data TEXT NOT NULL,
            price INTEGER,
            favorited BOOLEAN NOT NULL DEFAULT 0,
            first_seen_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_checked_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (search_id) REFERENCES searches(id) ON DELETE CASCADE,
            UNIQUE(yad2_id, search_id)
        );

        CREATE TABLE IF NOT EXISTS alerts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            listing_id INTEGER NOT NULL,
            alert_type TEXT NOT NULL CHECK(alert_type IN ('new', 'price_change')),
            price_before INTEGER,
            price_after INTEGER,
            gemini_analysis TEXT,
            sent_at DATETIME,
            email_sent BOOLEAN NOT NULL DEFAULT 0,
            FOREIGN KEY (listing_id) REFERENCES listings(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_listings_yad2_id ON listings(yad2_id);
        CREATE INDEX IF NOT EXISTS idx_listings_search_id ON listings(search_id);
        CREATE INDEX IF NOT EXISTS idx_alerts_listing_id ON alerts(listing_id);
    """)
    # Migrate: add favorited column to existing databases
    cols = [row[1] for row in conn.execute("PRAGMA table_info(listings)").fetchall()]
    if "favorited" not in cols:
        conn.execute("ALTER TABLE listings ADD COLUMN favorited BOOLEAN NOT NULL DEFAULT 0")

    conn.commit()
    conn.close()


def toggle_favorite(listing_id):
    conn = get_connection()
    conn.execute(
        "UPDATE listings SET favorited = NOT favorited WHERE id = ?",
        (listing_id,),
    )
    conn.commit()
    new_val = conn.execute(
        "SELECT favorited FROM listings WHERE id = ?", (listing_id,)
    ).fetchone()
    conn.close()
    return bool(new_val["favorited"]) if new_val else False


def get_active_searches():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM searches WHERE active = 1").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_listing_by_yad2_id(yad2_id, search_id):
    conn = get_connection()
    row = conn.execute(
        "SELECT * FROM listings WHERE yad2_id = ? AND search_id = ?",
        (yad2_id, search_id)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def upsert_listing(yad2_id, search_id, data, price):
    conn = get_connection()
    now = datetime.utcnow().isoformat()
    conn.execute("""
        INSERT INTO listings (yad2_id, search_id, data, price, first_seen_at, last_checked_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(yad2_id, search_id) DO UPDATE SET
            data = excluded.data,
            price = excluded.price,
            last_checked_at = excluded.last_checked_at
    """, (yad2_id, search_id, json.dumps(data, ensure_ascii=False), price, now, now))
    listing_id = conn.execute(
        "SELECT id FROM listings WHERE yad2_id = ? AND search_id = ?",
        (yad2_id, search_id)
    ).fetchone()["id"]
    conn.commit()
    conn.close()
    return listing_id


def create_alert(listing_id, alert_type, price_before, price_after):
    conn = get_connection()
    cursor = conn.execute("""
        INSERT INTO alerts (listing_id, alert_type, price_before, price_after)
        VALUES (?, ?, ?, ?)
    """, (listing_id, alert_type, price_before, price_after))
    alert_id = cursor.lastrowid
    conn.commit()
    conn.close()
    return alert_id


def update_alert_analysis(alert_id, analysis):
    conn = get_connection()
    conn.execute(
        "UPDATE alerts SET gemini_analysis = ? WHERE id = ?",
        (analysis, alert_id),
    )
    conn.commit()
    conn.close()


def get_all_searches():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM searches ORDER BY created_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_search_by_id(search_id):
    conn = get_connection()
    row = conn.execute("SELECT * FROM searches WHERE id = ?", (search_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def add_search(name, filters):
    conn = get_connection()
    conn.execute(
        "INSERT INTO searches (name, filters) VALUES (?, ?)",
        (name, json.dumps(filters, ensure_ascii=False))
    )
    conn.commit()
    conn.close()


def update_search(search_id, name, filters):
    conn = get_connection()
    conn.execute(
        "UPDATE searches SET name = ?, filters = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (name, json.dumps(filters, ensure_ascii=False), search_id),
    )
    conn.commit()
    conn.close()


def toggle_search(search_id):
    conn = get_connection()
    conn.execute(
        "UPDATE searches SET active = NOT active, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (search_id,),
    )
    conn.commit()
    conn.close()


def delete_search(search_id):
    conn = get_connection()
    conn.execute("DELETE FROM searches WHERE id = ?", (search_id,))
    conn.commit()
    conn.close()


SORT_OPTIONS = {
    "favorites": None,  # sorted in Python
    "date_desc": ("תאריך (חדש לישן)", "a.id DESC"),
    "date_asc": ("תאריך (ישן לחדש)", "a.id ASC"),
    "compatibility": None,  # sorted in Python
    "price_asc": ("מחיר (נמוך לגבוה)", "a.price_after ASC"),
    "price_desc": ("מחיר (גבוה לנמוך)", "a.price_after DESC"),
    "km_asc": ("ק\"מ (נמוך לגבוה)", "CAST(json_extract(l.data, '$.km') AS INTEGER) ASC"),
    "km_desc": ("ק\"מ (גבוה לנמוך)", "CAST(json_extract(l.data, '$.km') AS INTEGER) DESC"),
    "hand_asc": ("יד (נמוך לגבוה)", "CAST(json_extract(l.data, '$.hand.id') AS INTEGER) ASC"),
    "year_desc": ("שנה (חדש לישן)", "CAST(json_extract(l.data, '$.year') AS INTEGER) DESC"),
    "year_asc": ("שנה (ישן לחדש)", "CAST(json_extract(l.data, '$.year') AS INTEGER) ASC"),
    "manufacturer": ("יצרן ודגם", "json_extract(l.data, '$.manufacturer.text') ASC, json_extract(l.data, '$.model.text') ASC"),
    "engine_type": ("סוג מנוע", "json_extract(l.data, '$.engineType.text') ASC"),
}


def get_alerts_with_details(limit=50, offset=0, sort="date_desc"):
    conn = get_connection()
    sort_info = SORT_OPTIONS.get(sort)
    # For compatibility sort or unknown sort, fetch all then sort in Python
    if sort_info is None or sort not in SORT_OPTIONS:
        order_clause = "a.id DESC"
    else:
        _, order_clause = sort_info

    rows = conn.execute(f"""
        SELECT a.*, l.yad2_id, l.data, l.search_id, l.favorited, s.name as search_name
        FROM alerts a
        JOIN listings l ON a.listing_id = l.id
        JOIN searches s ON l.search_id = s.id
        ORDER BY {order_clause}
        LIMIT ? OFFSET ?
    """, (limit, offset)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_alert_count():
    conn = get_connection()
    count = conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0]
    conn.close()
    return count


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DB_PATH}")
