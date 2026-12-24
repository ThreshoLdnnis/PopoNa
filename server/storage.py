"""One SQLite connection per request. Keep writes short, including when the model is slow."""
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time

from werkzeug.security import check_password_hash, generate_password_hash

from .errors import ApiError
from .recipes import validate_recipe

SESSION_TTL = 14 * 86400
WORKSPACE_LIMIT = 5 * 1024 * 1024
USERNAME = re.compile(r"[a-zA-Z0-9_\-\u3400-\u9fff]{2,32}")
KEY = re.compile(r"speedwell\.(?:bag\.(?:v1|ref)|album\.v1|passport\.[a-z0-9_-]+|desk\.[\w.-]+|archive\.[\w.-]+|pick\.v1)", re.ASCII)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user','workshop')),
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expires ON sessions(expires);
CREATE TABLE IF NOT EXISTS workspaces (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    version INTEGER NOT NULL, data TEXT NOT NULL, updated_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS rate_limits (
    bucket TEXT NOT NULL, key TEXT NOT NULL, reset INTEGER NOT NULL, hits INTEGER NOT NULL,
    PRIMARY KEY(bucket, key)
);
"""


def connect(path):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def initialize(path, extra_schema):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = connect(path)
    try:
        db.execute("PRAGMA journal_mode = WAL")
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + "\n" + extra_schema + "\nCOMMIT;")
    finally:
        db.close()


def consume(db, bucket, key, limit, seconds):
    if limit <= 0:
        raise ApiError(429, "too_many_requests")
    now = int(time.time())
    reset = (now // seconds + 1) * seconds
    # The conditional upsert reserves one call even across different worker threads.
    result = db.execute("""
        INSERT INTO rate_limits VALUES (?, ?, ?, 1)
        ON CONFLICT(bucket,key) DO UPDATE SET
          hits=CASE WHEN reset<=? THEN 1 ELSE hits+1 END, reset=excluded.reset
        WHERE reset<=? OR hits<?
    """, (bucket, key, reset, now, now, limit))
    if result.rowcount != 1:
        raise ApiError(429, "too_many_requests")


def digest(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def current_user(db, token):
    if not token:
        return None
    row = db.execute("""
        SELECT u.id, u.username, u.role FROM users u JOIN sessions s ON u.id=s.user_id
        WHERE s.token_hash=? AND s.expires>?
    """, (digest(token), int(time.time()))).fetchone()
    return dict(row) if row else None


def logout(db, token):
    if token:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (digest(token),))


def authenticate(db, action, body, previous):
    username = body.get("username")
    password = body.get("password")
    if not isinstance(username, str) or not USERNAME.fullmatch(username.strip()):
        raise ApiError(400, "invalid_username")
    username = username.strip()
    if not isinstance(password, str) or not 8 <= len(password) <= 128 or not password.strip():
        raise ApiError(400, "invalid_password")
    now = int(time.time())
    creating = action == "register"
    if creating:
        encoded = generate_password_hash(password)
    else:
        row = db.execute("SELECT password_hash FROM users WHERE username=?", (username,)).fetchone()
        if row is None or not check_password_hash(row["password_hash"], password):
            raise ApiError(401, "invalid_credentials")

    token = secrets.token_urlsafe(32)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if creating:
            try:
                db.execute("INSERT INTO users(username,password_hash,created_at) VALUES (?,?,?)",
                           (username, encoded, now))
            except sqlite3.IntegrityError:
                raise ApiError(409, "username_taken") from None
        logout(db, previous)
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        db.execute("DELETE FROM rate_limits WHERE reset<=?", (now,))
        db.execute("""
            INSERT INTO sessions(token_hash,user_id,expires)
            SELECT ?,id,? FROM users WHERE username=?
        """, (digest(token), now + SESSION_TTL, username))
    return token, current_user(db, token)


def validate_state(data):
    if not isinstance(data, dict) or len(data) > 2000:
        raise ApiError(400, "invalid_workspace")
    used = 0
    for key, value in data.items():
        if len(key) > 1024 or not KEY.fullmatch(key) or not isinstance(value, str):
            raise ApiError(400, "invalid_workspace")
        used += len((key + value).encode())
        if used > WORKSPACE_LIMIT:
            raise ApiError(413, "workspace_too_large")
        if key == "speedwell.bag.ref":
            if not re.fullmatch("[a-zA-Z0-9_-]{0,32}", value):
                raise ApiError(400, "invalid_workspace")
            continue
        try:
            entry = json.loads(value)
        except (ValueError, RecursionError):
            raise ApiError(400, "invalid_workspace") from None
        if key in ("speedwell.bag.v1", "speedwell.album.v1"):
            valid = isinstance(entry, list)
        elif key in ("speedwell.desk.now", "speedwell.desk.style"):
            valid = isinstance(entry, str)
        else:
            valid = isinstance(entry, dict)
        if not valid:
            raise ApiError(400, "invalid_workspace")
        if key.startswith("speedwell.archive."):
            kind, code = entry.get("kind"), entry.get("code")
            validate_recipe(kind, code)
            if key != f"speedwell.archive.{kind}.{code}":
                raise ApiError(400, "invalid_workspace")


def workspace(db, user, method, body):
    if not user:
        raise ApiError(401, "unauthorized")
    owner = user["id"]
    if method == "PUT":
        if type(body.get("ownerId")) is not int or body["ownerId"] != owner:
            raise ApiError(409, "owner_changed")
        version, data = body.get("version"), body.get("data")
        if type(version) is not int or not 0 <= version < 2**63 - 1:
            raise ApiError(400, "invalid_workspace")
        validate_state(data)
        packed = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        stamp = int(time.time())
        if version == 0:
            change = db.execute("INSERT OR IGNORE INTO workspaces VALUES (?,1,?,?)", (owner, packed, stamp))
        else:
            change = db.execute("""
                UPDATE workspaces SET version=version+1,data=?,updated_at=?
                WHERE user_id=? AND version=?
            """, (packed, stamp, owner, version))
        if change.rowcount != 1:
            raise ApiError(409, "conflict")
        return dict(ownerId=owner, data=data, version=version + 1, updatedAt=stamp)
    row = db.execute("SELECT * FROM workspaces WHERE user_id=?", (owner,)).fetchone()
    if not row:
        return dict(ownerId=owner, version=0, data={}, updatedAt=None)
    return dict(ownerId=owner, version=row["version"], data=json.loads(row["data"]), updatedAt=row["updated_at"])
