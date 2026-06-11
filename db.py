# db.py
import sqlite3
from pathlib import Path

# Path to DB file (stored in project root as sentridrive.db)
DB_PATH = Path(__file__).resolve().parent / "sentridrive.db"

def get_conn():
    """Open DB connection"""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    """Initialize database with users + incidents tables"""
    conn = get_conn()
    cur = conn.cursor()

    # Users table (drivers + admin)
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            phone TEXT,
            vehicle_no TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('admin','driver')) DEFAULT 'driver',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """
    )

    # Incidents table
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS incidents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            type TEXT NOT NULL CHECK(type IN ('Drowsiness','Phone Usage')),
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );
        """
    )

    conn.commit()
    conn.close()
