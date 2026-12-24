"""Package prebuilt pages and their Python functions for EdgeOne direct upload."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import secrets
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FUNCTIONS = "cloud-functions/api/"
LIB = FUNCTIONS + "popo_backend/"
HOSTS = ("https://popona-sjt4yzvw.edgeone.dev", "https://popona.lingozm.cn:9443", "https://popona.lingozm.cn")


def render_module(name):
    file = ROOT / "server" / (name + ".py")
    source = file.read_text("utf-8")
    if name == "storage":
        source = source.replace("from werkzeug.security import", "from .passwords import")
    if name == "community":
        source = source.replace("from server.", "from .")
    if name == "agents":
        items = json.loads((ROOT / "public/box/items.json").read_text("utf-8"))
        catalog = {x["id"]: x["name"] for x in items}
        notes = json.loads((ROOT / "server/inspiration.json").read_text("utf-8"))
        start, end = source.index("CATALOG = "), source.index("NOTE_INTEREST = ")
        source = (source[:start] + f"MATERIALS = {catalog!r}\n"
                  + "BY_NAME = {name: key for key, name in MATERIALS.items()}\n"
                  + f"NOTES = {notes!r}\n" + source[end:])
    return source.encode()


def package(dest, static, invite):
    assets = {}
    for file in sorted(static.rglob("*")):
        if file.is_dir():
            continue
        if file.is_symlink() or not file.resolve().is_relative_to(static.resolve()):
            raise ValueError("unexpected static file")
        name = file.relative_to(static).as_posix()
        if name.startswith(".") or file.suffix.lower() not in {
            ".html", ".js", ".json", ".jpg", ".webp", ".svg", ".txt", ".woff2", ".css"
        }:
            raise ValueError("unexpected type: " + name)
        assets[name] = file.read_bytes()
    if "index.html" not in assets or b"team-code" not in assets["make/index.html"]:
        raise ValueError("Run ops/build.py to refresh the frontend first")
    assets["edgeone.json"] = json.dumps({"headers": [
        {"source": "/api/*", "headers": [{"key":"Cache-Control","value":"private, no-store, max-age=0"}]},
        {"source": "/*", "headers": [{"key":"X-Content-Type-Options","value":"nosniff"},
                                     {"key":"Referrer-Policy","value":"same-origin"}]},
    ]}, indent=2).encode()
    assets[FUNCTIONS+"[[default]].py"] = (HERE / "entry.py").read_bytes()
    assets[LIB+"__init__.py"] = b'"""PopoNa runtime."""\n'
    assets[LIB+"config.py"] = (f"ORIGINS = {HOSTS!r}\n"
                               f"INVITE_HASH = {hashlib.sha256(invite.encode()).hexdigest()!r}\n").encode()
    for module in ("agents", "errors", "community", "storage", "recipes", "deepseek"):
        assets[LIB+module+".py"] = render_module(module)
    for module in ("passwords", "persistence"):
        assets[LIB+module+".py"] = (HERE/(module+".py")).read_bytes()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED, compresslevel=7) as z:
        for name, raw in assets.items():
            if len(raw) >= 25 * 1024 * 1024 or invite.encode() in raw:
                raise ValueError(name)
            if name.endswith(".py"):
                ast.parse(raw, filename=name, feature_version=(3, 10))
            if name.endswith((".txt",".py",".js",".html",".json",".css",".svg")):
                if re.search(rb"sk-[a-z0-9_-]{20,}|BEGIN (?:RSA )?PRIVATE KEY|^\s*DEEPSEEK_API_KEY\s*=",raw,re.I | re.M):
                    raise ValueError("unexpected credential in " + name)
                if not name.startswith(FUNCTIONS) and re.search(rb"DEEPSEEK_API_KEY|api\.deepseek\.com|MY_PG_SECRET_KEY|INVITE_HASH", raw):
                    raise ValueError("server-only material: " + name)
            z.writestr(name, raw)
    with zipfile.ZipFile(dest) as z:
        assert not z.testzip()
    print(len(assets), "files", dest.stat().st_size, "bytes", hashlib.sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("destination",type=Path)
    parser.add_argument("--static",type=Path,default=ROOT/"build")
    options=parser.parse_args()
    target=options.destination.resolve()
    if any(target.is_relative_to(p.resolve()) for p in (ROOT,options.static)):
        raise SystemExit("Keep the private access code outside the repository and uploaded assets.")
    target.mkdir(exist_ok=True,parents=True)
    private=target/"PopoNa-Team.txt"
    if private.exists():
        invite=private.read_text("utf-8-sig").splitlines()[1].strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,48}",invite):
            raise ValueError("Check the existing team code file")
    else:
        invite=secrets.token_urlsafe(18)
        private.write_text("PopoNa · 团队体验码（仅团队保管，切勿作为网站资产上传）\n"+invite+
            "\n\n上传 PopoNa-EdgeOne.zip 至 popona 的生产环境。部署完成后，打开\n"
            +HOSTS[0]+"/make/?item=denim&designer=weave\n"
            "点击输入框下方「设计师规则」，粘贴上面的体验码，再点「开启 DeepSeek 对话」。"
            "授权在当前站点保留 24 小时。可先问「我想保留原来的后袋，可以拆开，怎么设计？」\n"
            "体验码可以消耗项目的付费模型额度，请仅交给可信队员。不要填入 DeepSeek API Key。\n"
            "若已绑定 Makers PostgreSQL 并初始化数据，改用账号登录。请勿上传本文件。\n",encoding="utf-8-sig")
    package(target/"PopoNa-EdgeOne.zip", options.static, invite)
