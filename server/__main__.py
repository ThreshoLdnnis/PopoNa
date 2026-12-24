import argparse
import os
from urllib.parse import urlsplit

from waitress import serve

from .app import configured_app, get_db


def main():
    parser = argparse.ArgumentParser(description="PopoNa")
    roles = parser.add_subparsers(dest="command").add_parser("role", help="Set an existing account's role")
    roles.add_argument("username")
    roles.add_argument("role", choices=("workshop", "user"))
    args = parser.parse_args()
    os.umask(0o077)
    app = configured_app()
    if args.command == "role":
        with app.app_context():
            db = get_db()
            changed = db.execute("UPDATE users SET role=? WHERE username=?", (args.role, args.username))
            if not changed.rowcount:
                parser.error("Account not found")
        print("Role updated.")
        return
    origin = app.config["ORIGIN"]
    url = urlsplit(origin)
    port = url.port if url.scheme == "http" and url.port else 4374
    print(f"PopoNa  {origin}/", flush=True)
    serve(app, host="127.0.0.1", port=port, threads=max(8, app.config["MODEL_CONCURRENCY"] + 4),
          max_request_body_size=app.config["MAX_CONTENT_LENGTH"] + 1024)


if __name__ == "__main__":
    main()
