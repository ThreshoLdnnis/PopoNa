"""Same-origin PopoNa API and the original web application."""
import json
import os
from pathlib import Path
import secrets
import sqlite3
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

from . import agents, community, storage
from .deepseek import DEFAULT_MODEL, DeepSeek
from .errors import ApiError

ROOT = Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
SESSION = "popona_session"
CSRF = "popona_csrf"
MAX_BYTES = 7 * 1024 * 1024


def get_db():
    if "db" not in g:
        from flask import current_app
        g.db = storage.connect(current_app.config["DATABASE"])
    return g.db


def read_body():
    if request.method in ("GET", "HEAD"):
        return {}
    if request.path != "/api/workspace":
        request.max_content_length = 64 * 1024
    if request.mimetype != "application/json":
        raise ApiError(415, "json_required")
    try:
        raw = request.get_data().decode("utf-8")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError()
        # Reject non-finite numbers and unpaired surrogate escapes before storage or logging.
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        return data
    except (ValueError, RecursionError):
        raise ApiError(400, "bad_request") from None


def create_app(config=None, *, provider=None):
    app = Flask(__name__, static_folder=None)
    app.config.from_mapping(
        DATABASE=ROOT / "instance" / "popona.sqlite3",
        ORIGIN="http://127.0.0.1:4374",
        MODEL_CALLS_PER_DAY=100,
        MODEL_CONCURRENCY=3,
        MAX_CONTENT_LENGTH=MAX_BYTES,
    )
    app.config.update(config or {})
    app.json.ensure_ascii = False
    origin = app.config["ORIGIN"].rstrip("/")
    url = urlsplit(origin)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username
            or url.path or url.query or url.fragment):
        raise ValueError("POPONA_ORIGIN must be a single origin without a path")
    if url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1"):
        raise ValueError("Use an HTTPS origin outside loopback")
    if app.config["MODEL_CONCURRENCY"] < 1 or app.config["MODEL_CALLS_PER_DAY"] < 0:
        raise ValueError("Check the configured limit and worker count")
    model_slots = BoundedSemaphore(app.config["MODEL_CONCURRENCY"])
    storage.initialize(app.config["DATABASE"], community.SCHEMA)

    @app.teardown_appcontext
    def close_db(_error):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    @app.before_request
    def check_origin():
        if request.host.lower() != url.netloc.lower():
            raise ApiError(400, "invalid_host")
        if not request.path.startswith("/api/"):
            return
        if request.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
            raise ApiError(403, "origin_rejected")
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return
        if request.headers.get("Origin", origin) != origin:
            raise ApiError(403, "origin_rejected")
        csrf = request.cookies.get(CSRF, "")
        if not csrf or not secrets.compare_digest(csrf.encode(), request.headers.get("X-CSRF-Token", "").encode()):
            raise ApiError(403, "csrf_required")

    def cookie(response, name, value):
        response.set_cookie(name, value, max_age=storage.SESSION_TTL, httponly=True,
                            secure=url.scheme == "https", samesite="Strict", path="/api/")

    @app.after_request
    def headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = "frame-ancestors 'self'; base-uri 'self'; object-src 'none'"
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
        elif request.path.endswith((".js", ".json", ".html", "/")):
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.errorhandler(ApiError)
    def public_error(error):
        return jsonify(error=error.code), error.status

    @app.errorhandler(HTTPException)
    def http_error(error):
        if error.code == 413 and request.path == "/api/workspace":
            return jsonify(error="workspace_too_large"), 413
        return jsonify(error=error.name.lower().replace(" ", "_")), error.code

    @app.errorhandler(sqlite3.OperationalError)
    def database_error(error):
        app.logger.error("SQLite operation failed (%s)", getattr(error, "sqlite_errorname", "unknown"))
        return jsonify(error="database_unavailable"), 503

    @app.get("/api/status")
    def status():
        user = storage.current_user(get_db(), request.cookies.get(SESSION))
        csrf = request.cookies.get(CSRF) or secrets.token_urlsafe(32)
        response = jsonify(ready=provider is not None, user=user, csrf=csrf,
                           modelLoginRequired=url.scheme == "https" and not user,
                           model=provider.model if provider else None)
        cookie(response, CSRF, csrf)
        return response

    @app.post("/api/auth/<action>")
    def auth(action):
        db = get_db()
        previous = request.cookies.get(SESSION)
        if action == "logout":
            storage.logout(db, previous)
            response = jsonify(user=None)
            response.delete_cookie(SESSION, path="/api/")
            return response
        if action not in ("register", "login"):
            raise ApiError(404, "not_found")
        storage.consume(db, "auth", request.remote_addr, 20, 60)
        token, user = storage.authenticate(db, action, read_body(), previous)
        response = jsonify(user=user)
        cookie(response, SESSION, token)
        return response

    @app.get("/api/designers")
    def designers():
        return jsonify(designers=agents.DESIGNERS)

    @app.post("/api/design/compare")
    def compare():
        body = read_body()
        if not body.keys() <= {"basket", "limit"}:
            raise ApiError(400, "bad_design_request")
        storage.consume(get_db(), "design", request.remote_addr, 60, 60)
        # This picker never sends an unsubmitted prompt or makes six paid calls.
        return {"proposals": [agents.design({**body, "phase": "brief", "designerId": key})
                              for key in agents.DESIGNERS]}

    @app.post("/api/design")
    def consult():
        data = read_body()
        local = data.pop("localOnly", False)
        if not isinstance(local, bool):
            raise ApiError(400, "bad_request")
        db = get_db()
        storage.consume(db, "design", request.remote_addr, 60, 60)
        if provider is None or local:
            return agents.design(data)
        if url.scheme == "https" and not storage.current_user(db, request.cookies.get(SESSION)):
            return dict(agents.design(data), fallback="model_login_required")
        # Validate before reserving a paid call. Never wait for a model inside a transaction.
        agents.normalize(data)
        if not model_slots.acquire(blocking=False):
            return dict(agents.design(data), fallback="model_busy")
        try:
            storage.consume(db, "model", "site", app.config["MODEL_CALLS_PER_DAY"], 86400)
            return agents.design(data, provider)
        except ApiError as error:
            if error.status < 500 and error.status != 429:
                raise
            return dict(agents.design(data), fallback=error.code)
        finally:
            model_slots.release()

    @app.route("/api/workspace", methods=["GET", "PUT"])
    def workspace():
        db = get_db()
        user = storage.current_user(db, request.cookies.get(SESSION))
        if not user:
            raise ApiError(401, "unauthorized")
        return storage.workspace(db, user, request.method, read_body())

    @app.route("/api/<path:endpoint>", methods=["GET", "POST"])
    def business(endpoint):
        db = get_db()
        body = read_body()
        if request.method == "POST":
            storage.consume(db, "social", request.remote_addr, 120, 60)
        with db:
            db.execute("BEGIN IMMEDIATE" if request.method == "POST" else "BEGIN")
            user = storage.current_user(db, request.cookies.get(SESSION))
            result = community.handle(db, user, "GET" if request.method == "HEAD" else request.method,
                                      request.path, body, request.args.to_dict(flat=False))
            if result is None:
                raise ApiError(404, "not_found")
            return jsonify(result)

    @app.get("/", defaults={"path": ""})
    @app.get("/<path:path>")
    def site(path):
        if path.startswith("api/") or any(p.startswith(".") for p in path.split("/")):
            raise ApiError(404, "not_found")
        if not path or path.endswith("/"):
            path += "index.html"
        elif (PUBLIC / path).is_dir():
            from flask import redirect
            return redirect(request.path + "/" + ("?" + request.query_string.decode("latin1") if request.query_string else ""))
        return send_from_directory(PUBLIC, path)

    return app


def configured_app():
    load_dotenv(ROOT / ".env", interpolate=False, encoding="utf-8-sig")
    key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    model = os.getenv("DEEPSEEK_MODEL") or DEFAULT_MODEL
    return create_app({
        "ORIGIN": os.getenv("POPONA_ORIGIN") or "http://127.0.0.1:4374",
        "MODEL_CONCURRENCY": int(os.getenv("POPONA_MODEL_CONCURRENCY", "3")),
        "MODEL_CALLS_PER_DAY": int(os.getenv("POPONA_MODEL_CALLS_PER_DAY", "100")),
    }, provider=DeepSeek(key, model) if key else None)
