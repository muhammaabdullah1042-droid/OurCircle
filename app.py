import os
import re
import sqlite3
import secrets
from datetime import datetime, timezone
from functools import wraps
from pathlib import Path

from flask import Flask, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", BASE_DIR / "data"))
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = DATA_DIR / "ourcircle.db"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp", "mp4", "webm", "mov"}
MAX_UPLOAD_BYTES = 40 * 1024 * 1024
MAX_MEMBERS = 4

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-change-this-before-deploying")
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("COOKIE_SECURE", "true").lower() == "true"
DATA_DIR.mkdir(parents=True, exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


def init_db():
    connection = sqlite3.connect(DB_PATH)
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        display_name TEXT NOT NULL,
        password_hash TEXT NOT NULL,
        bio TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS invite_codes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code_hash TEXT NOT NULL UNIQUE,
        used_by INTEGER UNIQUE,
        created_at TEXT NOT NULL,
        FOREIGN KEY (used_by) REFERENCES users(id) ON DELETE SET NULL
    );
    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        caption TEXT NOT NULL DEFAULT '',
        media_filename TEXT,
        media_kind TEXT,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS comments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        body TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS likes (
        post_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (post_id, user_id),
        FOREIGN KEY (post_id) REFERENCES posts(id) ON DELETE CASCADE,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER NOT NULL,
        body TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """)
    connection.commit()

    creator_password = os.environ.get("CREATOR_PASSWORD", "")
    creator_username = os.environ.get("CREATOR_USERNAME", "abdullah").strip().lower()
    creator_name = os.environ.get("CREATOR_NAME", "Muhammad Abdullah").strip() or "Creator"
    if creator_password and len(creator_password) >= 10:
        exists = connection.execute("SELECT id FROM users WHERE username = ?", (creator_username,)).fetchone()
        if not exists:
            count = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            if count < MAX_MEMBERS:
                connection.execute(
                    "INSERT INTO users (username, display_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
                    (creator_username, creator_name, generate_password_hash(creator_password), now())
                )
                connection.commit()

    # Invite codes are supplied as comma-separated secrets in the environment.
    # They are stored only as hashes, never in the database as plain text.
    raw_codes = [x.strip() for x in os.environ.get("INVITE_CODES", "").split(",") if x.strip()]
    for code in raw_codes:
        code_hash = generate_password_hash(code)
        # Avoid duplicate inserts on each app start by checking existing hashes
        # with check_password_hash rather than storing a reversible code.
        existing = connection.execute("SELECT code_hash FROM invite_codes").fetchall()
        if not any(check_password_hash(row[0], code) for row in existing):
            connection.execute(
                "INSERT INTO invite_codes (code_hash, created_at) VALUES (?, ?)",
                (code_hash, now())
            )
    connection.commit()
    connection.close()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not g.get("user"):
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@app.before_request
def load_user():
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        g.user = db().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


@app.context_processor
def inject_globals():
    count = db().execute("SELECT COUNT(*) FROM users").fetchone()[0]
    return {"current_user": g.get("user"), "member_count": count, "max_members": MAX_MEMBERS}


@app.route("/")
def home():
    if g.user:
        return redirect(url_for("feed"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("feed"))
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        display_name = request.form.get("display_name", "").strip()
        password = request.form.get("password", "")
        invite = request.form.get("invite_code", "").strip()

        if not re.fullmatch(r"[a-z0-9_]{3,20}", username):
            flash("Username must be 3–20 characters: letters, numbers or underscores.", "error")
            return render_template("register.html")
        if not display_name or len(display_name) > 40:
            flash("Please enter a display name (maximum 40 characters).", "error")
            return render_template("register.html")
        if len(password) < 10:
            flash("Use a password with at least 10 characters.", "error")
            return render_template("register.html")
        if not invite:
            flash("An invite code is required. Ask the OurCircle creator.", "error")
            return render_template("register.html")

        connection = db()
        if connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= MAX_MEMBERS:
            flash("OurCircle is full. It is limited to four accounts.", "error")
            return render_template("register.html")

        if connection.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone():
            flash("That username is already taken.", "error")
            return render_template("register.html")

        invite_rows = connection.execute(
            "SELECT id, code_hash FROM invite_codes WHERE used_by IS NULL"
        ).fetchall()
        matched = next((row for row in invite_rows if check_password_hash(row["code_hash"], invite)), None)
        if not matched:
            flash("That invite code is invalid or has already been used.", "error")
            return render_template("register.html")

        cursor = connection.execute(
            "INSERT INTO users (username, display_name, password_hash, created_at) VALUES (?, ?, ?, ?)",
            (username, display_name, generate_password_hash(password), now())
        )
        user_id = cursor.lastrowid
        connection.execute("UPDATE invite_codes SET used_by = ? WHERE id = ?", (user_id, matched["id"]))
        connection.commit()
        session.clear()
        session["user_id"] = user_id
        flash("Welcome to OurCircle!", "success")
        return redirect(url_for("feed"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("feed"))
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        user = db().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            return redirect(request.args.get("next") or url_for("feed"))
        flash("Incorrect username or password.", "error")
    return render_template("login.html")


@app.post("/logout")
@login_required
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/feed")
@login_required
def feed():
    rows = db().execute("""
        SELECT p.*, u.username, u.display_name,
               (SELECT COUNT(*) FROM likes l WHERE l.post_id = p.id) AS like_count,
               (SELECT COUNT(*) FROM comments c WHERE c.post_id = p.id) AS comment_count,
               EXISTS(SELECT 1 FROM likes l WHERE l.post_id = p.id AND l.user_id = ?) AS liked
        FROM posts p JOIN users u ON u.id = p.user_id
        ORDER BY p.id DESC
    """, (g.user["id"],)).fetchall()
    posts = []
    for row in rows:
        post = dict(row)
        post["comments"] = db().execute("""
            SELECT c.body, c.created_at, u.display_name, u.username
            FROM comments c JOIN users u ON u.id = c.user_id
            WHERE c.post_id = ? ORDER BY c.id ASC
        """, (row["id"],)).fetchall()
        posts.append(post)
    return render_template("feed.html", posts=posts)


@app.post("/posts")
@login_required
def create_post():
    caption = request.form.get("caption", "").strip()
    if len(caption) > 1500:
        flash("Caption is too long (maximum 1,500 characters).", "error")
        return redirect(url_for("feed"))

    uploaded = request.files.get("media")
    filename = None
    kind = None
    if uploaded and uploaded.filename:
        safe_name = secure_filename(uploaded.filename)
        if "." not in safe_name:
            flash("Please upload an image or video file.", "error")
            return redirect(url_for("feed"))
        extension = safe_name.rsplit(".", 1)[1].lower()
        if extension not in ALLOWED_EXTENSIONS:
            flash("That file type is not supported.", "error")
            return redirect(url_for("feed"))
        filename = secrets.token_hex(16) + "." + extension
        uploaded.save(UPLOAD_DIR / filename)
        kind = "video" if extension in {"mp4", "webm", "mov"} else "image"

    if not caption and not filename:
        flash("Write something or attach a photo/video first.", "error")
        return redirect(url_for("feed"))

    db().execute(
        "INSERT INTO posts (user_id, caption, media_filename, media_kind, created_at) VALUES (?, ?, ?, ?, ?)",
        (g.user["id"], caption, filename, kind, now())
    )
    db().commit()
    flash("Your post is live.", "success")
    return redirect(url_for("feed"))


@app.get("/uploads/<path:filename>")
@login_required
def uploaded_file(filename):
    # Filenames are generated by the server; reject path traversal.
    if Path(filename).name != filename:
        abort(404)
    from flask import send_from_directory
    return send_from_directory(UPLOAD_DIR, filename)


@app.post("/posts/<int:post_id>/like")
@login_required
def toggle_like(post_id):
    connection = db()
    if not connection.execute("SELECT id FROM posts WHERE id = ?", (post_id,)).fetchone():
        abort(404)
    existing = connection.execute(
        "SELECT 1 FROM likes WHERE post_id = ? AND user_id = ?", (post_id, g.user["id"])
    ).fetchone()
    if existing:
        connection.execute("DELETE FROM likes WHERE post_id = ? AND user_id = ?", (post_id, g.user["id"]))
    else:
        connection.execute(
            "INSERT INTO likes (post_id, user_id, created_at) VALUES (?, ?, ?)",
            (post_id, g.user["id"], now())
        )
    connection.commit()
    return redirect(url_for("feed"))


@app.post("/posts/<int:post_id>/comments")
@login_required
def add_comment(post_id):
    body = request.form.get("body", "").strip()
    if not db().execute("SELECT id FROM posts WHERE id = ?", (post_id,)).fetchone():
        abort(404)
    if body and len(body) <= 500:
        db().execute(
            "INSERT INTO comments (post_id, user_id, body, created_at) VALUES (?, ?, ?, ?)",
            (post_id, g.user["id"], body, now())
        )
        db().commit()
    return redirect(url_for("feed"))


@app.get("/chat")
@login_required
def chat():
    messages = db().execute("""
        SELECT m.*, u.display_name, u.username
        FROM messages m JOIN users u ON u.id = m.user_id
        ORDER BY m.id DESC LIMIT 100
    """).fetchall()
    return render_template("chat.html", messages=list(reversed(messages)))


@app.get("/api/messages")
@login_required
def messages_api():
    after = request.args.get("after", "0")
    try:
        after_id = max(0, int(after))
    except ValueError:
        after_id = 0
    messages = db().execute("""
        SELECT m.id, m.body, m.created_at, u.display_name, u.username
        FROM messages m JOIN users u ON u.id = m.user_id
        WHERE m.id > ? ORDER BY m.id ASC LIMIT 100
    """, (after_id,)).fetchall()
    return jsonify([dict(row) for row in messages])


@app.post("/api/messages")
@login_required
def send_message():
    body = request.get_json(silent=True) or {}
    message = str(body.get("body", "")).strip()
    if not message or len(message) > 2000:
        return jsonify({"error": "Message must be 1–2,000 characters."}), 400
    cursor = db().execute(
        "INSERT INTO messages (user_id, body, created_at) VALUES (?, ?, ?)",
        (g.user["id"], message, now())
    )
    db().commit()
    return jsonify({"id": cursor.lastrowid, "ok": True}), 201


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        display_name = request.form.get("display_name", "").strip()
        bio = request.form.get("bio", "").strip()
        if not display_name or len(display_name) > 40 or len(bio) > 180:
            flash("Display name is required (max 40); bio can be up to 180 characters.", "error")
        else:
            db().execute("UPDATE users SET display_name = ?, bio = ? WHERE id = ?",
                         (display_name, bio, g.user["id"]))
            db().commit()
            flash("Profile updated.", "success")
            return redirect(url_for("profile"))
    return render_template("profile.html", user=db().execute(
        "SELECT * FROM users WHERE id = ?", (g.user["id"],)
    ).fetchone())


@app.get("/members")
@login_required
def members():
    people = db().execute("""
        SELECT u.id, u.username, u.display_name, u.bio, u.created_at,
               (SELECT COUNT(*) FROM posts p WHERE p.user_id = u.id) AS post_count
        FROM users u ORDER BY u.id ASC
    """).fetchall()
    return render_template("members.html", people=people)


@app.errorhandler(413)
def too_large(_error):
    flash("That upload is too large. The maximum file size is 40 MB.", "error")
    return redirect(url_for("feed"))


@app.errorhandler(404)
def not_found(_error):
    return render_template("404.html"), 404


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
