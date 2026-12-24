"""Opt-in recipe publishing, material exchange and private workshop reviews."""

import re

from server.errors import ApiError
from server.recipes import validate_recipe


SCHEMA = """
CREATE TABLE IF NOT EXISTS community_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    code TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(owner, code)
);
CREATE TABLE IF NOT EXISTS community_comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post INTEGER NOT NULL REFERENCES community_posts(id) ON DELETE CASCADE,
    owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    client_id TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(owner, post, client_id)
);
CREATE INDEX IF NOT EXISTS comments_on_post ON community_comments(post,id);
CREATE TABLE IF NOT EXISTS material_offers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    claimant INTEGER REFERENCES users(id),
    status TEXT NOT NULL DEFAULT 'open',
    client_id TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(owner,client_id)
);
CREATE TABLE IF NOT EXISTS workshop_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    owner INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    code TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'submitted',
    version INTEGER NOT NULL DEFAULT 1,
    client_id TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(owner,client_id)
);
CREATE INDEX IF NOT EXISTS requests_by_owner ON workshop_requests(owner,id);
CREATE TABLE IF NOT EXISTS workshop_events (
    request INTEGER NOT NULL REFERENCES workshop_requests(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    actor INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL,
    note TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (request,version)
);
"""

# Each transition and its event are committed together by the API transaction.
STAFF_ACTIONS = {
    "submitted": {"reviewing", "needs_info", "replied"},
    "reviewing": {"needs_info", "replied"},
}
OWNER_ACTIONS = {
    "submitted": {"cancelled"},
    "reviewing": {"cancelled"},
    "needs_info": {"submitted", "cancelled"},
    "replied": {"closed"},
}


def field(body, name, limit, optional=False):
    value = body.get(name, "")
    if not isinstance(value, str) or len(value) > limit or "\x00" in value:
        raise ApiError(400, "invalid_field")
    if not optional and not value.strip():
        raise ApiError(400, "invalid_field")
    return value.strip()


def token(body):
    client_id = field(body, "clientId", 64)
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", client_id):
        raise ApiError(400, "invalid_client_id")
    return client_id


def page(db, sql, args, query, field_name):
    cursor = query.get("before", ["0"])[0]
    if not re.fullmatch(r"[0-9]{1,18}", cursor):
        raise ApiError(400, "invalid_cursor")
    before = int(cursor) or (2**63 - 1)
    rows = db.execute(sql + " AND t.id < ? ORDER BY t.id DESC LIMIT 21", (*args, before)).fetchall()
    return {field_name: [dict(r) for r in rows[:20]],
            "next": rows[19]["id"] if len(rows) > 20 else None}


def require_row(row):
    if row is None:
        raise ApiError(404, "not_found")
    return row


def load_posts(db, user, query):
    return page(db, """
        SELECT t.id,t.kind,t.code,t.created,u.username AS author,t.owner = ? AS mine,
            (SELECT COUNT(*) FROM community_comments c WHERE c.post=t.id) AS comments
        FROM community_posts t JOIN users u ON t.owner=u.id WHERE 1
    """, (user["id"] if user else -1,), query, "posts")


def create_post(db, user, body):
    kind, code = body.get("kind"), body.get("code")
    validate_recipe(kind, code)
    db.execute("""
        INSERT INTO community_posts(owner,kind,code) VALUES(?,?,?)
        ON CONFLICT(owner,code) DO NOTHING
    """, (user["id"], kind, code))
    row = db.execute("SELECT id FROM community_posts WHERE owner=? AND code=?",
                     (user["id"], code)).fetchone()
    return {"id": row["id"]}


def comments(db, user, method, post_id, body, query):
    require_row(db.execute("SELECT id FROM community_posts WHERE id=?", (post_id,)).fetchone())
    if method == "GET":
        result = page(db, """
            SELECT t.id,t.text,t.created,u.username AS author,t.owner = ? AS mine
            FROM community_comments t JOIN users u ON t.owner=u.id WHERE t.post=?
        """, (user["id"] if user else -1, post_id), query, "comments")
        result["total"] = db.execute("SELECT COUNT(*) FROM community_comments WHERE post=?",
                                     (post_id,)).fetchone()[0]
        return result
    text, client_id = field(body, "text", 240), token(body)
    args = (user["id"], post_id, client_id)
    db.execute("""
        INSERT INTO community_comments(owner,post,client_id,text) VALUES(?,?,?,?)
        ON CONFLICT(owner,post,client_id) DO NOTHING
    """, (*args, text))
    row = db.execute("""
        SELECT id,text FROM community_comments WHERE owner=? AND post=? AND client_id=?
    """, args).fetchone()
    if row["text"] != text:
        raise ApiError(409, "duplicate_request")
    return {"id": row["id"]}


def load_offers(db, user, query):
    # A reservation is only visible to its two participants.
    uid = user["id"] if user else -1
    return page(db, """
        SELECT t.id,t.title,t.description,t.created,t.status,u.username AS author,
               t.owner = ? AS mine, claimant.username AS claimant
        FROM material_offers t JOIN users u ON u.id=t.owner
        LEFT JOIN users claimant ON claimant.id=t.claimant
        WHERE (t.status='open' OR (t.status!='withdrawn' AND ? IN (t.owner,t.claimant)))
    """, (uid, uid), query, "offers")


def create_offer(db, user, body):
    args = (user["id"], token(body))
    title = field(body, "title", 60)
    description = field(body, "description", 400)
    db.execute("""
        INSERT INTO material_offers(owner,client_id,title,description) VALUES(?,?,?,?)
        ON CONFLICT(owner,client_id) DO NOTHING
    """, (*args, title, description))
    row = db.execute("""
        SELECT id,title,description FROM material_offers WHERE owner=? AND client_id=?
    """, args).fetchone()
    if (row["title"], row["description"]) != (title, description):
        raise ApiError(409, "duplicate_request")
    return {"id": row["id"]}


def update_offer(db, user, offer_id, action):
    uid = user["id"]
    if action == "claim":
        result = db.execute("""
            UPDATE material_offers SET status='reserved',claimant=?
            WHERE id=? AND status='open' AND owner!=?
        """, (uid, offer_id, uid))
    elif action == "release":
        result = db.execute("""
            UPDATE material_offers SET status='open',claimant=NULL
            WHERE id=? AND status='reserved' AND ? IN (owner,claimant)
        """, (offer_id, uid))
    elif action == "complete":
        result = db.execute("""
            UPDATE material_offers SET status='complete'
            WHERE id=? AND status='reserved' AND owner=?
        """, (offer_id, uid))
    else:
        result = db.execute("""
            UPDATE material_offers SET status='withdrawn',claimant=NULL
            WHERE id=? AND status IN ('open','reserved') AND owner=?
        """, (offer_id, uid))
    if result.rowcount != 1:
        raise ApiError(409, "offer_unavailable")
    return {"id": offer_id}


def requests(db, user, query):
    result = page(db, """
        SELECT t.id,t.kind,t.code,t.created,t.version,t.status,u.username AS author,
               t.owner=? AS mine
        FROM workshop_requests t JOIN users u ON u.id=t.owner
        WHERE (t.owner=? OR ?='workshop')
    """, (user["id"], user["id"], user["role"]), query, "requests")
    for request in result["requests"]:
        request["events"] = [dict(event) for event in db.execute("""
            SELECT e.status,e.note,e.version,e.created,u.username AS author
            FROM workshop_events e JOIN users u ON e.actor=u.id
            WHERE e.request=? ORDER BY e.version
        """, (request["id"],))]
    return result


def create_request(db, user, body):
    kind, code = body.get("kind"), body.get("code")
    validate_recipe(kind, code)
    args = (user["id"], token(body))
    note = field(body, "note", 1000, optional=True)
    inserted = db.execute("""
        INSERT INTO workshop_requests(owner,client_id,kind,code) VALUES(?,?,?,?)
        ON CONFLICT(owner,client_id) DO NOTHING
    """, (*args, kind, code))
    if inserted.rowcount:
        db.execute("""
            INSERT INTO workshop_events(request,version,actor,status,note)
            VALUES(?,1,?,'submitted',?)
        """, (inserted.lastrowid, user["id"], note))
        return {"id": inserted.lastrowid}
    old = db.execute("""
        SELECT r.id,r.code,e.note FROM workshop_requests r
        JOIN workshop_events e ON e.request=r.id AND e.version=1
        WHERE r.owner=? AND r.client_id=?
    """, args).fetchone()
    if old["code"] != code or old["note"] != note:
        raise ApiError(409, "duplicate_request")
    return {"id": old["id"]}


def update_request(db, user, request_id, body):
    row = require_row(db.execute("""
        SELECT owner,status,version FROM workshop_requests
        WHERE id=? AND (owner=? OR ?='workshop')
    """, (request_id, user["id"], user["role"])).fetchone())
    owner = row["owner"] == user["id"]
    actions = OWNER_ACTIONS if owner else STAFF_ACTIONS
    status = field(body, "status", 20)
    if status not in actions.get(row["status"], ()):
        raise ApiError(409, "invalid_transition")
    note = field(body, "note", 1000, optional=status not in ("replied", "needs_info", "submitted"))
    version = body.get("version")
    if type(version) is not int or version != row["version"]:
        raise ApiError(409, "stale_request")
    changed = db.execute("""
        UPDATE workshop_requests SET status=?, version=version+1
        WHERE id=? AND version=?
    """, (status, request_id, version))
    if not changed.rowcount:
        raise ApiError(409, "stale_request")
    db.execute("""
        INSERT INTO workshop_events(request,version,actor,status,note) VALUES(?,?,?,?,?)
    """, (request_id, version + 1, user["id"], status, note))
    return {"id": request_id, "version": version + 1, "status": status}


def handle(db, user, method, path, body, query):
    if not path.startswith(("/api/community/", "/api/workshop/")):
        return None
    if method not in ("GET", "POST"):
        return None
    if not user and (method == "POST" or path.startswith("/api/workshop/")):
        raise ApiError(401, "login_required")
    if path == "/api/community/posts":
        return load_posts(db, user, query) if method == "GET" else create_post(db, user, body)
    if path == "/api/community/offers":
        return load_offers(db, user, query) if method == "GET" else create_offer(db, user, body)
    if path == "/api/workshop/requests":
        return requests(db, user, query) if method == "GET" else create_request(db, user, body)
    match = re.fullmatch(r"/api/community/posts/([0-9]{1,18})/comments", path)
    if match:
        return comments(db, user, method, int(match[1]), body, query)
    if method != "POST":
        return None
    match = re.fullmatch(r"/api/community/offers/([0-9]{1,18})/(claim|release|complete|withdraw)", path)
    if match:
        return update_offer(db, user, int(match[1]), match[2])
    match = re.fullmatch(r"/api/workshop/requests/([0-9]{1,18})/status", path)
    if match:
        return update_request(db, user, int(match[1]), body)
    match = re.fullmatch(r"/api/community/(posts|comments)/([0-9]{1,18})/(withdraw|delete)", path)
    if match:
        if match[1] == "posts" and match[3] == "withdraw":
            sql = "DELETE FROM community_posts WHERE id=? AND owner=?"
        elif match[1] == "comments" and match[3] == "delete":
            sql = "DELETE FROM community_comments WHERE id=? AND owner=?"
        else:
            return None
        if db.execute(sql, (int(match[2]), user["id"])).rowcount != 1:
            raise ApiError(404, "not_found")
        return {"removed": True}
    return None
