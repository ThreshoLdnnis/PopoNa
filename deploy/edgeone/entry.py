"""EdgeOne Python Handler. One catch-all route under /api/, no static file service."""
import hashlib
import json
import os
import re
import secrets
import sys
import time
from collections import OrderedDict
from contextlib import closing
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from threading import BoundedSemaphore, Lock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from popo_backend import agents, community, storage
from popo_backend.deepseek import DEFAULT_MODEL, DeepSeek
from popo_backend.errors import ApiError
from popo_backend.config import INVITE_HASH, ORIGINS
from popo_backend.persistence import Database

SCOPES = set(ORIGINS)
if os.environ.get("POPONA_ORIGIN"):
    SCOPES.add(os.environ["POPONA_ORIGIN"].rstrip("/"))
SESS = "popona_session"
CSRF = "popona_csrf"
ACCESS = "popona_access"
LOCK = Lock()
WINDOWS = OrderedDict()
SLOTS = BoundedSemaphore(3)
DAY_LIMIT = max(0, int(os.getenv("POPONA_MODEL_CALLS_PER_DAY", "100")))
ACCOUNT_LIMIT = max(0, int(os.getenv("POPONA_USER_MODEL_CALLS_PER_DAY", "20")))
COOKIES = "; HttpOnly; SameSite=Strict; Secure; Path=/api/"


def throttle(bucket, client, limit, period=60):
    # Only warm-instance limits here. Bound the number of keys in the absence
    # of shared storage. The authenticated branch also reserves persisted slots.
    now = int(time.time()) // period
    key = (bucket, client)
    with LOCK:
        window, count = WINDOWS.get(key, (now, 0))
        if window != now:
            count = 0
        if count >= limit:
            raise ApiError(429, "too_many_requests")
        WINDOWS[key] = (now, count + 1)
        WINDOWS.move_to_end(key)
        if len(WINDOWS) > 4096:
            WINDOWS.popitem(last=False)


def parse_body(raw):
    try:
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError()
        json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        return data
    except (ValueError, RecursionError):
        raise ApiError(400, "bad_request") from None


def cookies_of(headers):
    try:
        jar = SimpleCookie()
        jar.load(headers.get("Cookie", ""))
        return {k: v.value for k, v in jar.items()
                if k in (SESS, CSRF, ACCESS) and re.fullmatch(r"[A-Za-z0-9_-]{16,100}", v.value)}
    except CookieError:
        return {}


def valid_access(value):
    return bool(value and INVITE_HASH and secrets.compare_digest(
        hashlib.sha256(value.encode("utf-8")).hexdigest(), INVITE_HASH))


def backend():
    token = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not token or not DAY_LIMIT:
        return None
    try:
        return DeepSeek(token, os.getenv("DEEPSEEK_MODEL") or DEFAULT_MODEL, timeout=16)
    except ValueError:
        return None


def consult(body, cookies, client, store):
    local = body.pop("localOnly", True)
    if type(local) is not bool:
        raise ApiError(400, "bad_request")
    throttle("design", client, 60)
    agents.normalize(body)
    engine = backend()
    if local or engine is None:
        return agents.design(body)
    if not SLOTS.acquire(blocking=False):
        return dict(agents.design(body), fallback="model_busy")
    try:
        if store:
            with closing(store.open()) as db:
                user = storage.current_user(db, cookies.get(SESS))
                if not user:
                    return dict(agents.design(body), fallback="model_login_required")
                storage.consume(db, "model_user", str(user["id"]), ACCOUNT_LIMIT, 86400)
                storage.consume(db, "model", "site", DAY_LIMIT, 86400)
                store.commit(db)
        elif not valid_access(cookies.get(ACCESS)):
            return dict(agents.design(body), fallback="invite_required")
        else:
            throttle("model_minute", client, 6)
            throttle("model_day", "site", DAY_LIMIT, 86400)
        return agents.design(body, engine)
    except ApiError as exc:
        if exc.status < 500 and exc.status not in (409, 429):
            raise
        return dict(agents.design(body), fallback=exc.code)
    finally:
        SLOTS.release()


def dispatch(method, path, query, headers, body, client, set_cookie):
    cookies = cookies_of(headers)
    origin = headers.get("Origin", "")
    if (origin and origin not in SCOPES) or headers.get("Sec-Fetch-Site", "none") not in ("none", "same-origin"):
        raise ApiError(403, "origin_rejected")
    if method not in ("GET", "HEAD"):
        if not origin:
            raise ApiError(403, "origin_required")
        csrf = cookies.get(CSRF)
        if not csrf or not secrets.compare_digest(csrf.encode(), headers.get("X-CSRF-Token", "").encode()):
            raise ApiError(403, "csrf_required")
    if method == "HEAD":
        method = "GET"
    if path == "/api/designers" and method == "GET":
        return {"designers": agents.DESIGNERS}
    if path == "/api/design/compare" and method == "POST":
        throttle("design", client, 60)
        if not body.keys() <= {"basket", "limit"}:
            raise ApiError(400, "bad_design_request")
        return {"proposals": [agents.design({**body, "phase": "brief", "designerId": name})
                              for name in agents.DESIGNERS]}
    store = Database.from_env()
    if path == "/api/status" and method == "GET":
        engine = backend()
        user = None
        if store and cookies.get(SESS):
            with closing(store.open()) as db:
                user = storage.current_user(db, cookies[SESS])
        csrf = cookies.get(CSRF) or secrets.token_urlsafe(32)
        set_cookie(CSRF, csrf, storage.SESSION_TTL)
        return dict(release="popona-hackbridge-1", user=user, csrf=csrf, ready=bool(engine), model=engine.model if engine else None,
                    storage="postgres" if store else "browser", modelLoginRequired=bool(store and not user),
                    inviteRequired=bool(engine and not store and not valid_access(cookies.get(ACCESS))))
    if path == "/api/design/access" and method == "POST" and not store:
        throttle("invite", client, 8, 300)
        access = body.get("code")
        if not isinstance(access, str) or not valid_access(access.strip()):
            raise ApiError(403, "invite_invalid")
        set_cookie(ACCESS, access.strip(), 86400)
        return {"granted": True}
    if path == "/api/design" and method == "POST":
        return consult(body, cookies, client, store)
    if not store:
        raise ApiError(503, "storage_not_bound")
    if not path.startswith(("/api/auth/", "/api/community/", "/api/workshop/")) and path != "/api/workspace":
        raise ApiError(404, "not_found")
    if path.startswith("/api/auth/"):
        throttle("auth", client, 12)
    elif method != "GET":
        throttle("writes", client, 80)
    previous = cookies.get(SESS)
    with closing(store.open()) as db:
        if path == "/api/auth/logout" and method == "POST":
            storage.logout(db, previous)
            store.commit(db)
            set_cookie(SESS, "", 0)
            return {"user":None}
        if path in ("/api/auth/login", "/api/auth/register") and method == "POST":
            token, user = storage.authenticate(db, path.rsplit("/", 1)[1], body, previous)
            store.commit(db)
            set_cookie(SESS, token, storage.SESSION_TTL)
            return {"user":user}
        user = storage.current_user(db, previous)
        if path == "/api/workspace" and method in {"GET", "PUT"}:
            result = storage.workspace(db, user, method, body)
        else:
            with db:
                db.execute("BEGIN IMMEDIATE" if method == "POST" else "BEGIN")
                result = community.handle(db, user, method, path, body, query)
                if result is None:
                    raise ApiError(404, "not_found")
        if method != "GET":
            store.commit(db)
        return result


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def run_request(self):
        outgoing = []

        def add_cookie(name, value, seconds):
            outgoing.append(f"{name}={value}; Max-Age={seconds}" + COOKIES)

        try:
            # Some serverless adapters normalize HTTP header names to lowercase.
            headers = {k.title(): v for k,v in self.headers.items()}
            headers["X-CSRF-Token"] = headers.get("X-Csrf-Token", "")
            parsed = urlsplit(self.path)
            path = parsed.path if parsed.path.startswith("/api/") else "/api/" + parsed.path.lstrip("/")
            try:
                query = parse_qs(parsed.query, max_num_fields=16)
                size = int(headers.get("Content-Length", "0"))
            except ValueError:
                raise ApiError(400, "bad_request") from None
            address = getattr(self, "client_address", None) or ("unknown", 0)
            client = headers.get("Eo-Connecting-Ip") or headers.get("X-Real-Ip") or address[0]
            body = {}
            if self.command not in ("GET", "HEAD"):
                if headers.get("Content-Type","").split(";")[0].strip().lower() != "application/json":
                    raise ApiError(415, "json_required")
                maximum = 7*1024*1024 if path == "/api/workspace" else 65536
                if size < 0 or size > maximum:
                    raise ApiError(413, "workspace_too_large" if path == "/api/workspace" else "payload_too_large")
                if not size:
                    raise ApiError(400, "bad_request")
                body = parse_body(self.rfile.read(size))
            result = dispatch(self.command, path, query, headers, body, str(client)[:64], add_cookie)
            status = 200
        except ApiError as exc:
            status, result = exc.status, {"error":exc.code}
        except Exception:
            status, result = 503, {"error":"service_unavailable"}
        data = json.dumps(result, ensure_ascii=False, separators=(",",":")).encode()
        self.send_response(status)
        self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","private, no-store, max-age=0")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Length", str(len(data)))
        if status == 200:
            for entry in outgoing:
                self.send_header("Set-Cookie", entry)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    # Declare the verb handlers individually so the serverless builder can
    # discover them from source before importing or invoking this class.
    def do_GET(self):
        self.run_request()

    def do_HEAD(self):
        self.run_request()

    def do_POST(self):
        self.run_request()

    def do_PUT(self):
        self.run_request()
