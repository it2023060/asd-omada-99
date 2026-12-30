"""Βοηθητικές συναρτήσεις σύνδεσης με τη βάση δεδομένων SQLite."""

import os
import sqlite3
import unicodedata

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "library.db")


def normalize_text(value: str | None) -> str:
    """Μετατρέπει κείμενο σε πεζά χωρίς τόνους (για ελληνική & αγγλική αναζήτηση)."""
    if not value:
        return ""
    decomposed = unicodedata.normalize("NFD", str(value))
    without_accents = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return without_accents.casefold().strip()


def get_db_path() -> str:
    """Επιστρέφει τη διαδρομή του αρχείου βάσης δεδομένων."""
    return os.environ.get("LIBRARY_DB_PATH", DEFAULT_DB_PATH)


def get_connection() -> sqlite3.Connection:
    """Δημιουργεί σύνδεση SQLite με foreign keys, Row factory και ελληνική normalize."""
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.create_function("norm", 1, normalize_text)
    return conn


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS authors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL UNIQUE,
    birth_year INTEGER,
    country TEXT NOT NULL,
    bio TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    author_id INTEGER NOT NULL,
    isbn TEXT UNIQUE,
    publisher TEXT NOT NULL,
    publish_year INTEGER NOT NULL,
    language TEXT NOT NULL,
    material_type TEXT NOT NULL,
    subject TEXT NOT NULL,
    dewey_code TEXT NOT NULL,
    call_number TEXT NOT NULL,
    summary TEXT NOT NULL,
    available_copies INTEGER NOT NULL DEFAULT 0 CHECK (available_copies >= 0),
    total_copies INTEGER NOT NULL DEFAULT 1 CHECK (total_copies >= 1 AND available_copies <= total_copies),
    FOREIGN KEY (author_id) REFERENCES authors(id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS reading_list (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    book_id INTEGER NOT NULL UNIQUE,
    note TEXT NOT NULL DEFAULT '',
    priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('high', 'medium', 'low')),
    added_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_books_author_id ON books(author_id);
CREATE INDEX IF NOT EXISTS idx_books_subject ON books(subject);
CREATE INDEX IF NOT EXISTS idx_books_year ON books(publish_year);
CREATE INDEX IF NOT EXISTS idx_authors_name ON authors(full_name);
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """Δημιουργεί τους πίνακες και τα ευρετήρια αν δεν υπάρχουν."""
    conn.executescript(SCHEMA_SQL)
    conn.commit()
