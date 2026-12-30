"""Backend Flask για τον ανασχεδιασμένο κατάλογο OPAC της Βιβλιοθήκης ΓΓΕΕ.

Περιλαμβάνει:
- HTML σελίδες για τις 3 βασικές εργασίες (απλή αναζήτηση, αναζήτηση συγγραφέα,
  σύνθετη αναζήτηση), λεπτομέρειες βιβλίου και προσωπική λίστα ανάγνωσης.
- REST JSON API με παραμετρικά ερωτήματα SQL, server-side validation και
  πλήρη υποστήριξη GET, POST, PUT, DELETE.
"""

import os
from typing import Any

from flask import Flask, jsonify, render_template, request

from db import get_connection, init_schema, normalize_text

app = Flask(__name__)

VALID_PRIORITIES = {"high", "medium", "low"}
VALID_SORTS = {
    "title_asc": "b.title ASC",
    "title_desc": "b.title DESC",
    "year_desc": "b.publish_year DESC, b.title ASC",
    "year_asc": "b.publish_year ASC, b.title ASC",
    "author_asc": "a.full_name ASC, b.title ASC",
}
MIN_YEAR = 1800
MAX_YEAR = 2100


def ensure_database_ready() -> None:
    """Εξασφαλίζει ότι υπάρχουν οι πίνακες όταν ξεκινά η εφαρμογή."""
    conn = get_connection()
    try:
        init_schema(conn)
    finally:
        conn.close()


ensure_database_ready()


def normalize_book_row(row: Any) -> dict[str, Any]:
    """Μετατρέπει μια εγγραφή βιβλίου SQLite σε dict κατάλληλο για JSON."""
    data = dict(row)
    data["available"] = data["available_copies"] > 0
    data["in_reading_list"] = data.get("reading_list_id") is not None
    return data


def query_facets() -> dict[str, list[str]]:
    """Επιστρέφει τις διαθέσιμες τιμές φίλτρων (θέματα, γλώσσες, τύποι υλικού)."""
    conn = get_connection()
    try:
        subjects = [
            r["subject"]
            for r in conn.execute("SELECT DISTINCT subject FROM books ORDER BY subject ASC").fetchall()
        ]
        languages = [
            r["language"]
            for r in conn.execute("SELECT DISTINCT language FROM books ORDER BY language ASC").fetchall()
        ]
        material_types = [
            r["material_type"]
            for r in conn.execute(
                "SELECT DISTINCT material_type FROM books ORDER BY material_type ASC"
            ).fetchall()
        ]
        return {
            "subjects": subjects,
            "languages": languages,
            "material_types": material_types,
        }
    finally:
        conn.close()


def get_reading_list_count() -> int:
    """Επιστρέφει το πλήθος αποθηκευμένων βιβλίων στη λίστα."""
    conn = get_connection()
    try:
        return conn.execute("SELECT COUNT(*) FROM reading_list").fetchone()[0]
    finally:
        conn.close()


@app.context_processor
def inject_global_template_vars() -> dict[str, Any]:
    """Διαθέτει το πλήθος της λίστας ανάγνωσης σε όλα τα πρότυπα HTML."""
    return {"reading_list_count": get_reading_list_count()}


def parse_year_param(raw_value: str | None, param_name: str) -> tuple[int | None, str | None]:
    """Ελέγχει και μετατρέπει ένα φίλτρο έτους από string σε ακέραιο."""
    if raw_value is None or raw_value.strip() == "":
        return None, None
    try:
        year = int(raw_value.strip())
    except ValueError:
        return None, f"Το πεδίο «{param_name}» πρέπει να είναι έγκυρος αριθμός έτους."
    if year < MIN_YEAR or year > MAX_YEAR:
        return None, f"Το πεδίο «{param_name}» πρέπει να είναι μεταξύ {MIN_YEAR} και {MAX_YEAR}."
    return year, None


def search_books_in_db(params: dict[str, Any]) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Εκτελεί παραμετρική απλή ή σύνθετη αναζήτηση βιβλίων."""
    clauses: list[str] = []
    values: list[Any] = []

    q = (params.get("q") or "").strip()
    if q:
        like_q = f"%{normalize_text(q)}%"
        clauses.append(
            "(norm(b.title) LIKE ? OR norm(a.full_name) LIKE ? OR norm(b.isbn) LIKE ? OR norm(b.subject) LIKE ? OR norm(b.summary) LIKE ? OR norm(b.dewey_code) LIKE ?)"
        )
        values.extend([like_q, like_q, like_q, like_q, like_q, like_q])

    title = (params.get("title") or "").strip()
    if title:
        clauses.append("norm(b.title) LIKE ?")
        values.append(f"%{normalize_text(title)}%")

    author = (params.get("author") or "").strip()
    if author:
        clauses.append("norm(a.full_name) LIKE ?")
        values.append(f"%{normalize_text(author)}%")

    subject = (params.get("subject") or "").strip()
    if subject:
        clauses.append("b.subject = ?")
        values.append(subject)

    language = (params.get("language") or "").strip()
    if language:
        clauses.append("b.language = ?")
        values.append(language)

    material_type = (params.get("material_type") or "").strip()
    if material_type:
        clauses.append("b.material_type = ?")
        values.append(material_type)

    year_from, err_from = parse_year_param(params.get("year_from"), "Έτος από")
    if err_from:
        return None, err_from
    year_to, err_to = parse_year_param(params.get("year_to"), "Έτος έως")
    if err_to:
        return None, err_to

    if year_from is not None and year_to is not None and year_from > year_to:
        return None, "Το πεδίο «Έτος από» δεν μπορεί να είναι μεγαλύτερο από το «Έτος έως»."

    if year_from is not None:
        clauses.append("b.publish_year >= ?")
        values.append(year_from)
    if year_to is not None:
        clauses.append("b.publish_year <= ?")
        values.append(year_to)

    available_only = (params.get("available_only") or "").strip().lower() in {"1", "true", "on", "yes"}
    if available_only:
        clauses.append("b.available_copies > 0")

    sort_key = (params.get("sort") or "title_asc").strip()
    if sort_key not in VALID_SORTS:
        sort_key = "title_asc"
    order_by_sql = VALID_SORTS[sort_key]

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"""
        SELECT
            b.id,
            b.title,
            b.author_id,
            a.full_name AS author_name,
            b.isbn,
            b.publisher,
            b.publish_year,
            b.language,
            b.material_type,
            b.subject,
            b.dewey_code,
            b.call_number,
            b.summary,
            b.available_copies,
            b.total_copies,
            rl.id AS reading_list_id
        FROM books b
        INNER JOIN authors a ON a.id = b.author_id
        LEFT JOIN reading_list rl ON rl.book_id = b.id
        {where_sql}
        ORDER BY {order_by_sql}
    """

    conn = get_connection()
    try:
        rows = conn.execute(sql, values).fetchall()
        return [normalize_book_row(row) for row in rows], None
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Σελίδες HTML
# ---------------------------------------------------------------------------


@app.route("/")
def index():
    """Αρχική σελίδα — Εργασία 1: Απλή αναζήτηση βιβλίου."""
    q = (request.args.get("q") or "").strip()
    books, error = search_books_in_db({"q": q, "sort": request.args.get("sort", "title_asc")})
    if error:
        books = []
    return render_template(
        "index.html",
        active_page="home",
        query=q,
        sort=request.args.get("sort", "title_asc"),
        books=books or [],
        error=error,
    )


@app.route("/authors")
def authors_page():
    """Σελίδα ευρετηρίου και αναζήτησης συγγραφέων — Εργασία 2."""
    q = (request.args.get("q") or "").strip()
    selected_id_raw = (request.args.get("id") or "").strip()
    selected_author = None
    author_books: list[dict[str, Any]] = []

    conn = get_connection()
    try:
        if q:
            like_q = f"%{normalize_text(q)}%"
            authors = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT a.id, a.full_name, a.birth_year, a.country, a.bio,
                           COUNT(b.id) AS book_count
                    FROM authors a
                    LEFT JOIN books b ON b.author_id = a.id
                    WHERE norm(a.full_name) LIKE ? OR norm(a.country) LIKE ? OR norm(a.bio) LIKE ?
                    GROUP BY a.id
                    ORDER BY a.full_name ASC
                    """,
                    (like_q, like_q, like_q),
                ).fetchall()
            ]
        else:
            authors = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT a.id, a.full_name, a.birth_year, a.country, a.bio,
                           COUNT(b.id) AS book_count
                    FROM authors a
                    LEFT JOIN books b ON b.author_id = a.id
                    GROUP BY a.id
                    ORDER BY a.full_name ASC
                    """
                ).fetchall()
            ]

        if selected_id_raw.isdigit():
            row = conn.execute(
                "SELECT id, full_name, birth_year, country, bio FROM authors WHERE id = ?",
                (int(selected_id_raw),),
            ).fetchone()
            if row:
                selected_author = dict(row)
                book_rows = conn.execute(
                    """
                    SELECT b.*, a.full_name AS author_name, rl.id AS reading_list_id
                    FROM books b
                    INNER JOIN authors a ON a.id = b.author_id
                    LEFT JOIN reading_list rl ON rl.book_id = b.id
                    WHERE b.author_id = ?
                    ORDER BY b.publish_year DESC, b.title ASC
                    """,
                    (selected_author["id"],),
                ).fetchall()
                author_books = [normalize_book_row(r) for r in book_rows]
    finally:
        conn.close()

    return render_template(
        "authors.html",
        active_page="authors",
        query=q,
        authors=authors,
        selected_author=selected_author,
        author_books=author_books,
    )


@app.route("/advanced")
def advanced_page():
    """Σελίδα σύνθετης αναζήτησης — Εργασία 3."""
    facets = query_facets()
    filters = {
        "title": (request.args.get("title") or "").strip(),
        "author": (request.args.get("author") or "").strip(),
        "subject": (request.args.get("subject") or "").strip(),
        "language": (request.args.get("language") or "").strip(),
        "material_type": (request.args.get("material_type") or "").strip(),
        "year_from": (request.args.get("year_from") or "").strip(),
        "year_to": (request.args.get("year_to") or "").strip(),
        "available_only": (request.args.get("available_only") or "").strip().lower() in {"1", "true", "on", "yes"},
        "sort": (request.args.get("sort") or "title_asc").strip(),
    }
    has_filters = any(
        [
            filters["title"],
            filters["author"],
            filters["subject"],
            filters["language"],
            filters["material_type"],
            filters["year_from"],
            filters["year_to"],
            filters["available_only"],
        ]
    )

    books: list[dict[str, Any]] = []
    error = None
    if has_filters or request.args.get("submitted") == "1":
        result, error = search_books_in_db(request.args)
        books = result or []

    return render_template(
        "advanced.html",
        active_page="advanced",
        facets=facets,
        filters=filters,
        has_filters=has_filters or request.args.get("submitted") == "1",
        books=books,
        error=error,
    )


@app.route("/books/<int:book_id>")
def book_detail_page(book_id: int):
    """Σελίδα πλήρων στοιχείων βιβλίου."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT
                b.*,
                a.full_name AS author_name,
                a.country AS author_country,
                a.birth_year AS author_birth_year,
                rl.id AS reading_list_id,
                rl.note AS reading_list_note,
                rl.priority AS reading_list_priority,
                rl.added_at AS reading_list_added_at
            FROM books b
            INNER JOIN authors a ON a.id = b.author_id
            LEFT JOIN reading_list rl ON rl.book_id = b.id
            WHERE b.id = ?
            """,
            (book_id,),
        ).fetchone()
        if not row:
            return render_template("not_found.html", active_page="", message="Το βιβλίο δεν βρέθηκε."), 404

        book = normalize_book_row(row)
        related_rows = conn.execute(
            """
            SELECT b.id, b.title, b.publish_year, a.full_name AS author_name, b.available_copies
            FROM books b
            INNER JOIN authors a ON a.id = b.author_id
            WHERE (b.subject = ? OR b.author_id = ?) AND b.id != ?
            ORDER BY b.publish_year DESC
            LIMIT 3
            """,
            (book["subject"], book["author_id"], book_id),
        ).fetchall()
        related_books = [dict(r) for r in related_rows]
    finally:
        conn.close()

    return render_template(
        "book.html",
        active_page="",
        book=book,
        related_books=related_books,
    )


@app.route("/reading-list")
def reading_list_page():
    """Σελίδα προσωπικής λίστας ανάγνωσης (CRUD: προσθήκη/επεξεργασία/διαγραφή)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                rl.id AS item_id,
                rl.book_id,
                rl.note,
                rl.priority,
                rl.added_at,
                b.title,
                b.publish_year,
                b.material_type,
                b.subject,
                b.call_number,
                b.available_copies,
                b.total_copies,
                a.id AS author_id,
                a.full_name AS author_name
            FROM reading_list rl
            INNER JOIN books b ON b.id = rl.book_id
            INNER JOIN authors a ON a.id = b.author_id
            ORDER BY
                CASE rl.priority WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                rl.added_at DESC
            """
        ).fetchall()
        items = [dict(r) for r in rows]
    finally:
        conn.close()

    return render_template(
        "reading_list.html",
        active_page="reading_list",
        items=items,
    )


# ---------------------------------------------------------------------------
# REST JSON API
# ---------------------------------------------------------------------------


@app.route("/api/facets", methods=["GET"])
def api_facets():
    """Επιστρέφει τα διαθέσιμα φίλτρα για τη σύνθετη αναζήτηση."""
    return jsonify(query_facets()), 200


@app.route("/api/books", methods=["GET"])
def api_list_books():
    """Απλή & σύνθετη αναζήτηση βιβλίων με JSON απάντηση."""
    books, error = search_books_in_db(request.args)
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"count": len(books or []), "items": books or []}), 200


@app.route("/api/books/<int:book_id>", methods=["GET"])
def api_get_book(book_id: int):
    """Επιστρέφει λεπτομέρειες για ένα βιβλίο."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            SELECT
                b.*,
                a.full_name AS author_name,
                a.country AS author_country,
                rl.id AS reading_list_id,
                rl.note AS reading_list_note,
                rl.priority AS reading_list_priority
            FROM books b
            INNER JOIN authors a ON a.id = b.author_id
            LEFT JOIN reading_list rl ON rl.book_id = b.id
            WHERE b.id = ?
            """,
            (book_id,),
        ).fetchone()
    finally:
        conn.close()

    if not row:
        return jsonify({"error": "Το βιβλίο δεν βρέθηκε."}), 404
    return jsonify(normalize_book_row(row)), 200


@app.route("/api/authors", methods=["GET"])
def api_list_authors():
    """Αναζήτηση και λίστα συγγραφέων με πλήθος βιβλίων."""
    q = (request.args.get("q") or "").strip()
    conn = get_connection()
    try:
        if q:
            like_q = f"%{normalize_text(q)}%"
            rows = conn.execute(
                """
                SELECT a.id, a.full_name, a.birth_year, a.country, a.bio,
                       COUNT(b.id) AS book_count
                FROM authors a
                LEFT JOIN books b ON b.author_id = a.id
                WHERE norm(a.full_name) LIKE ? OR norm(a.country) LIKE ? OR norm(a.bio) LIKE ?
                GROUP BY a.id
                ORDER BY a.full_name ASC
                """,
                (like_q, like_q, like_q),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT a.id, a.full_name, a.birth_year, a.country, a.bio,
                       COUNT(b.id) AS book_count
                FROM authors a
                LEFT JOIN books b ON b.author_id = a.id
                GROUP BY a.id
                ORDER BY a.full_name ASC
                """
            ).fetchall()
    finally:
        conn.close()

    items = [dict(r) for r in rows]
    return jsonify({"count": len(items), "items": items}), 200


@app.route("/api/authors/<int:author_id>", methods=["GET"])
def api_get_author(author_id: int):
    """Επιστρέφει έναν συγγραφέα και όλα τα έργα του."""
    conn = get_connection()
    try:
        author_row = conn.execute(
            "SELECT id, full_name, birth_year, country, bio FROM authors WHERE id = ?",
            (author_id,),
        ).fetchone()
        if not author_row:
            return jsonify({"error": "Ο συγγραφέας δεν βρέθηκε."}), 404

        book_rows = conn.execute(
            """
            SELECT b.*, a.full_name AS author_name, rl.id AS reading_list_id
            FROM books b
            INNER JOIN authors a ON a.id = b.author_id
            LEFT JOIN reading_list rl ON rl.book_id = b.id
            WHERE b.author_id = ?
            ORDER BY b.publish_year DESC, b.title ASC
            """,
            (author_id,),
        ).fetchall()
    finally:
        conn.close()

    result = dict(author_row)
    result["books"] = [normalize_book_row(r) for r in book_rows]
    return jsonify(result), 200


@app.route("/api/reading-list", methods=["GET"])
def api_get_reading_list():
    """Επιστρέφει τα αποθηκευμένα βιβλία της λίστας ανάγνωσης."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                rl.id AS item_id,
                rl.book_id,
                rl.note,
                rl.priority,
                rl.added_at,
                b.title,
                b.publish_year,
                b.call_number,
                b.available_copies,
                b.total_copies,
                a.full_name AS author_name
            FROM reading_list rl
            INNER JOIN books b ON b.id = rl.book_id
            INNER JOIN authors a ON a.id = b.author_id
            ORDER BY rl.added_at DESC
            """
        ).fetchall()
    finally:
        conn.close()

    items = [dict(r) for r in rows]
    return jsonify({"count": len(items), "items": items}), 200


@app.route("/api/reading-list", methods=["POST"])
def api_add_to_reading_list():
    """Προσθέτει ένα βιβλίο στη λίστα ανάγνωσης (POST)."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Απαιτείται έγκυρο σώμα JSON."}), 400

    raw_book_id = payload.get("book_id")
    if isinstance(raw_book_id, bool) or not isinstance(raw_book_id, int):
        return jsonify({"error": "Το πεδίο «book_id» πρέπει να είναι ακέραιος αριθμός."}), 400

    note = str(payload.get("note") or "").strip()
    if len(note) > 300:
        return jsonify({"error": "Η σημείωση δεν μπορεί να ξεπερνά τους 300 χαρακτήρες."}), 400

    priority = str(payload.get("priority") or "medium").strip().lower()
    if priority not in VALID_PRIORITIES:
        return jsonify({"error": "Η προτεραιότητα πρέπει να είναι high, medium ή low."}), 400

    conn = get_connection()
    try:
        book_exists = conn.execute("SELECT id, title FROM books WHERE id = ?", (raw_book_id,)).fetchone()
        if not book_exists:
            return jsonify({"error": "Το βιβλίο δεν βρέθηκε."}), 404

        existing = conn.execute("SELECT id FROM reading_list WHERE book_id = ?", (raw_book_id,)).fetchone()
        if existing:
            return jsonify({"error": "Το βιβλίο υπάρχει ήδη στη λίστα ανάγνωσης."}), 409

        cursor = conn.execute(
            """
            INSERT INTO reading_list (book_id, note, priority)
            VALUES (?, ?, ?)
            """,
            (raw_book_id, note, priority),
        )
        conn.commit()
        new_id = cursor.lastrowid
        created = conn.execute(
            "SELECT id AS item_id, book_id, note, priority, added_at FROM reading_list WHERE id = ?",
            (new_id,),
        ).fetchone()
    finally:
        conn.close()

    return jsonify(dict(created)), 201


@app.route("/api/reading-list/<int:item_id>", methods=["PUT"])
def api_update_reading_list_item(item_id: int):
    """Ενημερώνει σημείωση και/ή προτεραιότητα εγγραφής στη λίστα (PUT)."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"error": "Απαιτείται έγκυρο σώμα JSON."}), 400

    conn = get_connection()
    try:
        existing = conn.execute(
            "SELECT id, book_id, note, priority FROM reading_list WHERE id = ?",
            (item_id,),
        ).fetchone()
        if not existing:
            return jsonify({"error": "Η εγγραφή στη λίστα δεν βρέθηκε."}), 404

        note = existing["note"]
        if "note" in payload:
            if payload["note"] is None:
                note = ""
            elif not isinstance(payload["note"], str):
                return jsonify({"error": "Η σημείωση πρέπει να είναι κείμενο."}), 400
            else:
                note = payload["note"].strip()
            if len(note) > 300:
                return jsonify({"error": "Η σημείωση δεν μπορεί να ξεπερνά τους 300 χαρακτήρες."}), 400

        priority = existing["priority"]
        if "priority" in payload:
            if not isinstance(payload["priority"], str):
                return jsonify({"error": "Η προτεραιότητα πρέπει να είναι κείμενο."}), 400
            priority = payload["priority"].strip().lower()
            if priority not in VALID_PRIORITIES:
                return jsonify({"error": "Η προτεραιότητα πρέπει να είναι high, medium ή low."}), 400

        conn.execute(
            "UPDATE reading_list SET note = ?, priority = ? WHERE id = ?",
            (note, priority, item_id),
        )
        conn.commit()
        updated = conn.execute(
            "SELECT id AS item_id, book_id, note, priority, added_at FROM reading_list WHERE id = ?",
            (item_id,),
        ).fetchone()
    finally:
        conn.close()

    return jsonify(dict(updated)), 200


@app.route("/api/reading-list/<int:item_id>", methods=["DELETE"])
def api_delete_reading_list_item(item_id: int):
    """Αφαιρεί ένα βιβλίο από τη λίστα ανάγνωσης (DELETE)."""
    conn = get_connection()
    try:
        cursor = conn.execute("DELETE FROM reading_list WHERE id = ?", (item_id,))
        conn.commit()
        if cursor.rowcount == 0:
            return jsonify({"error": "Η εγγραφή στη λίστα δεν βρέθηκε."}), 404
    finally:
        conn.close()

    return jsonify({"deleted": True, "item_id": item_id}), 200


# ---------------------------------------------------------------------------
# Χειρισμός σφαλμάτων & κεφαλίδες ασφαλείας
# ---------------------------------------------------------------------------


@app.after_request
def add_security_headers(response):
    """Προσθέτει βασικές κεφαλίδες ασφαλείας."""
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.errorhandler(404)
def handle_404(_error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Η διαδρομή API δεν βρέθηκε."}), 404
    return render_template("not_found.html", active_page="", message="Η σελίδα που ζητήσατε δεν υπάρχει."), 404


@app.errorhandler(405)
def handle_405(_error):
    if request.path.startswith("/api/"):
        return jsonify({"error": "Η μέθοδος HTTP δεν επιτρέπεται για αυτή τη διαδρομή."}), 405
    return render_template("not_found.html", active_page="", message="Μη επιτρεπτή μέθοδος αιτήματος."), 405


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    debug_mode = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(host="0.0.0.0", port=port, debug=debug_mode)
