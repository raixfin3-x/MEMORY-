# -*- coding: utf-8 -*-
"""RIHAN MADE v2 — OB56 rebuild. Web layer only; protocol lives in engine.py."""
import asyncio
import hashlib
import json
import os
import secrets
import sys
import time
from datetime import datetime

if sys.platform != "win32":
    try:
        import uvloop
        uvloop.install()
    except Exception:
        pass

import aiohttp
import aiohttp.web

import config
import engine
import guest_generator

UNLIMITED_CREDITS = True
BASE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("PORT", 8000))
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "RIHAN")

USERS = os.path.join(BASE, "users.json")
COUPONS = os.path.join(BASE, "coupons.json")
NOTICES = os.path.join(BASE, "notices.json")
TEAMS = os.path.join(BASE, "teams")
TPL = os.path.join(BASE, "templates")
GLORY = os.path.join(BASE, "glory.json")

for d in (TEAMS, TPL):
    os.makedirs(d, exist_ok=True)

engine.set_cache_path(os.path.join(BASE, "token_cache.json"))
_sessions = {}
_squad_memo = (0.0, [])


class BotState:
    def __init__(self):
        self.accounts = {}
        self.workers = {}
        self.logs = []
        self.paused = set()
        self.started = time.time()
        self.matches = 0
        self.exp = 0

    def log(self, msg, level="info"):
        t = datetime.now().strftime("%H:%M:%S")
        self.logs.append({"t": t, "msg": str(msg), "level": level})
        self.logs = self.logs[-400:]
        print(f"[{t}] [{level.upper()}] {msg}", flush=True)

    def register_account(self, acc, group_id="default"):
        uid = str(acc["uid"])
        old = self.accounts.get(uid, {})
        self.accounts[uid] = {
            "uid": uid, "account_id": str(acc.get("account_id") or uid),
            "nickname": acc.get("nickname") or f"RIHAN_{uid[-4:]}",
            "region": str(acc.get("region") or "BD").upper(),
            "level": int(acc.get("level") or 1), "exp": int(acc.get("exp") or 0),
            "status": "ONLINE", "group_id": group_id,
            "matches": old.get("matches", 0), "active": old.get("active", 0),
            "updated": time.time(),
        }

    def update_status(self, uid, status, active=None):
        a = self.accounts.get(str(uid))
        if not a:
            return
        a["status"] = status
        if active is not None:
            a["active"] = int(active)
        a["updated"] = time.time()

    def next_match(self, uid) -> int:
        a = self.accounts.get(str(uid))
        if not a:
            return 1
        a["matches"] = a.get("matches", 0) + 1
        a["active"] = a.get("active", 0) + 1
        self.matches += 1
        return a["matches"]

    def is_paused(self, uid) -> bool:
        return str(uid) in self.paused

    def toggle_pause(self, uid, value=None) -> bool:
        uid = str(uid)
        v = (uid not in self.paused) if value is None else bool(value)
        if v:
            self.paused.add(uid)
        else:
            self.paused.discard(uid)
        self.update_status(uid, "PAUSED" if v else "ONLINE")
        engine.sync_pause({uid}, v)
        return v

    def pick_token(self, region="BD"):
        reg = str(region).upper()
        for a in self.accounts.values():
            if a.get("region") == reg:
                tok = engine.cache_get(a["uid"])
                if tok and tok.get("token"):
                    return tok["token"], config.normalize_url(tok.get("server_url"), reg)
        for e in engine._load_cache().values():
            if e.get("token") and str(e.get("region") or "").upper() == reg:
                return e["token"], config.normalize_url(e.get("server_url"), reg)
        return "", config.client_url(reg)


state = BotState()
engine.set_state(state)


def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.replace(tmp, path)


def users():
    data = _read(USERS, {})
    hp = hashlib.sha256(ADMIN_PASSWORD.encode()).hexdigest()
    if not data or data.get("admin", {}).get("password") != hp:
        data["admin"] = {"password": hp, "is_admin": True, "credits": 999999,
                         "guilds": [], "created": time.time()}
        _write(USERS, data)
    return data


def me(request):
    return _sessions.get(request.cookies.get("session") or "")


def guard(admin=False):
    def deco(fn):
        async def wrap(request):
            s = me(request)
            if not s or (admin and not s.get("is_admin")):
                return aiohttp.web.json_response({"ok": False, "error": "unauthorized"},
                                                 status=401)
            request["user"] = s
            return await fn(request)
        return wrap
    return deco


def squads(force=False) -> list:
    global _squad_memo
    if not force and time.time() - _squad_memo[0] < 2:
        return _squad_memo[1]
    out = []
    for f in sorted(os.listdir(TEAMS)):
        if not (f.startswith("group_") and f.endswith(".json")):
            continue
        d = _read(os.path.join(TEAMS, f), None)
        if not d:
            continue
        bots = []
        for a in d.get("accounts", []):
            live = state.accounts.get(str(a.get("uid")), {})
            bots.append({
                "uid": str(a.get("uid")), "nickname": live.get("nickname") or a.get("name"),
                "status": live.get("status", "OFFLINE"),
                "matches": live.get("matches", 0), "level": live.get("level", 1),
                "paused": state.is_paused(a.get("uid")),
            })
        out.append({"group_id": d.get("group_id") or d.get("clan_id"),
                    "clan_id": d.get("clan_id"), "region": d.get("region"),
                    "bots": bots})
    _squad_memo = (time.time(), out)
    return out


def page(name):
    async def h(request):
        p = os.path.join(TPL, name)
        if not os.path.exists(p):
            return aiohttp.web.Response(text=f"{name} missing", status=500)
        with open(p, encoding="utf-8") as f:
            return aiohttp.web.Response(text=f.read(), content_type="text/html")
    return h


async def launch(region, clan_id, count, owner):
    state.log(f"[GEN] {count} bots / {region} / guild {clan_id}", "info")
    accs = await asyncio.get_running_loop().run_in_executor(
        None, lambda: guest_generator.generate_batch(count, region, "RIHAN", state.log))
    if not accs:
        state.log("[GEN] failed — no accounts", "error")
        return 0
    gid, n = str(clan_id), 2
    while os.path.exists(os.path.join(TEAMS, f"group_{gid}.json")):
        gid, n = f"{clan_id}_{n}", n + 1
    _write(os.path.join(TEAMS, f"group_{gid}.json"), {
        "group_id": gid, "clan_id": str(clan_id), "region": region,
        "created": time.time(), "owner": owner, "accounts": accs})
    engine.reset_team(gid)
    for a in accs:
        uid = str(a["uid"])
        engine.cache_set(uid, {
            "uid": uid, "password": a["password"], "account_id": a.get("account_id"),
            "nickname": a.get("name"), "region": region, "level": a.get("level", 2),
            "exp": a.get("exp", 48), "token": a.get("jwt_token"),
            "server_url": a.get("server_url"),
            "functional_addrs": a.get("functional_addrs"),
            "informational_addrs": a.get("informational_addrs"),
            "access_token": a.get("access_token"),
            "aes_ak": a.get("aes_ak") or "", "iv_i": a.get("iv_i") or "",
            "server_time": a.get("server_time") or int(time.time()),
        })
        state.register_account({"uid": uid, "account_id": a.get("account_id"),
                                "nickname": a.get("name"), "region": region,
                                "level": a.get("level", 2), "exp": a.get("exp", 48)}, gid)
        state.workers[uid] = asyncio.create_task(
            engine.account_loop(uid, a["password"], region, gid))
        await asyncio.sleep(0.05)
    state.log(f"[SQUAD] group {gid} live with {len(accs)} bots", "success")
    return len(accs)


async def restore():
    for s in squads(True):
        engine.reset_team(s["group_id"])
        d = _read(os.path.join(TEAMS, f"group_{s['group_id']}.json"), {})
        for rec in d.get("accounts", []):
            if not rec.get("password"):
                continue
            uid = str(rec["uid"])
            engine.cache_set(uid, {
                "uid": uid, "password": rec["password"],
                "account_id": rec.get("account_id"), "nickname": rec.get("name"),
                "region": s["region"], "level": rec.get("level", 2),
                "exp": rec.get("exp", 48), "token": rec.get("jwt_token"),
                "server_url": rec.get("server_url"),
                "functional_addrs": rec.get("functional_addrs"),
                "informational_addrs": rec.get("informational_addrs"),
                "access_token": rec.get("access_token"),
                "aes_ak": rec.get("aes_ak") or "", "iv_i": rec.get("iv_i") or "",
                "server_time": rec.get("server_time") or int(time.time())})
            state.register_account({"uid": uid, "account_id": rec.get("account_id"),
                                    "nickname": rec.get("name"), "region": s["region"],
                                    "level": rec.get("level", 2)}, s["group_id"])
            state.workers[uid] = asyncio.create_task(
                engine.account_loop(uid, rec["password"], s["region"], s["group_id"]))
    if state.accounts:
        state.log(f"[BOOT] restored {len(state.accounts)} bots", "info")


async def api_ping(request):
    return aiohttp.web.json_response({"ok": True, "build": config.RELEASE_VERSION})


async def api_live(request):
    accs = list(state.accounts.values())
    online = sum(1 for a in accs if not state.is_paused(a["uid"])
                 and a["status"] in ("ONLINE", "IN_MATCH", "CONNECTING"))
    up = max(1, int(time.time() - state.started))
    return aiohttp.web.json_response({
        "stats": {"total": len(accs), "online": online,
                  "matches": state.matches, "uptime": up,
                  "per_hour": round(state.matches / (up / 3600), 1),
                  "glory": _read(GLORY, {}).get("glory", 0)},
        "accounts": accs, "logs": state.logs[-120:], "squads": squads(),
    })


@guard()
async def api_launch(request):
    b = await request.json()
    clan = str(b.get("clan_id") or "").strip()
    region = str(b.get("region") or "BD").upper()
    count = max(1, min(4, int(b.get("count") or 4)))
    if not clan.isdigit():
        return aiohttp.web.json_response({"ok": False, "error": "guild id numeric"})
    user = request["user"]
    if any(s["clan_id"] == clan for s in squads()):
        return aiohttp.web.json_response({"ok": False, "error": "guild already running"})
    u = users().get(user["name"], {})
    if not UNLIMITED_CREDITS and u.get("credits", 0) < count:
        return aiohttp.web.json_response({"ok": False, "error": "not enough credits"})
    data = users()
    if not UNLIMITED_CREDITS:
        data[user["name"]]["credits"] = data[user["name"]].get("credits", 0) - count
    data.setdefault(user["name"], {}).setdefault("guilds", []).append(
        {"clan_id": clan, "count": count, "region": region, "at": time.time()})
    _write(USERS, data)
    asyncio.create_task(launch(region, clan, count, user["name"]))
    return aiohttp.web.json_response({"ok": True})


@guard()
async def api_squad(request):
    global _squad_memo
    b = await request.json()
    gid, act = str(b.get("group_id") or ""), str(b.get("action") or "")
    path = os.path.join(TEAMS, f"group_{gid}.json")
    d = _read(path, None)
    if not d:
        return aiohttp.web.json_response({"ok": False, "error": "squad not found"})
    uids = [str(a["uid"]) for a in d.get("accounts", [])]
    if act in ("pause", "resume"):
        for u in uids:
            state.toggle_pause(u, act == "pause")
    elif act == "restart":
        for u in uids:
            if u in state.workers:
                state.workers[u].cancel()
            state.workers.pop(u, None)
        engine.reset_team(gid)
        for a in d.get("accounts", []):
            if a.get("password"):
                state.workers[str(a["uid"])] = asyncio.create_task(
                    engine.account_loop(str(a["uid"]), a["password"], d["region"], gid))
    elif act == "delete":
        for u in uids:
            if u in state.workers:
                state.workers[u].cancel()
            state.workers.pop(u, None)
            engine.cancel_matches(u)
            state.accounts.pop(u, None)
        engine.reset_team(gid)
        os.remove(path)
        _squad_memo = (0.0, [])
    return aiohttp.web.json_response({"ok": True})


@guard()
async def api_account(request):
    b = await request.json()
    uid, act = str(b.get("uid") or ""), str(b.get("action") or "")
    if act == "pause":
        state.toggle_pause(uid)
    elif act == "restart":
        acc = engine.cache_get(uid)
        if acc and acc.get("password"):
            if uid in state.workers:
                state.workers[uid].cancel()
            state.workers[uid] = asyncio.create_task(
                engine.account_loop(uid, acc["password"], acc.get("region")))
    elif act == "delete":
        if uid in state.workers:
            state.workers[uid].cancel()
        state.workers.pop(uid, None)
        engine.cancel_matches(uid)
        state.accounts.pop(uid, None)
        engine.cache_invalidate(uid)
    return aiohttp.web.json_response({"ok": True})


@guard()
async def api_add_account(request):
    b = await request.json()
    uid, pwd = str(b.get("uid") or "").strip(), str(b.get("password") or "").strip()
    if not uid or not pwd:
        return aiohttp.web.json_response({"ok": False, "error": "uid + password required"})
    state.workers[uid] = asyncio.create_task(engine.account_loop(uid, pwd))
    return aiohttp.web.json_response({"ok": True})


async def api_clan(request):
    return aiohttp.web.json_response(await engine.fetch_clan(
        request.query.get("clan_id", ""), request.query.get("region", "BD"),
        request.query.get("f") == "1"))


async def api_register(request):
    b = await request.json()
    u = str(b.get("username") or "").strip().lower()
    p = str(b.get("password") or "").strip()
    if len(u) < 3 or len(p) < 4:
        return aiohttp.web.json_response({"ok": False, "error": "min 3 user / 4 pass"})
    data = users()
    if u in data:
        return aiohttp.web.json_response({"ok": False, "error": "username taken"})
    data[u] = {"password": hashlib.sha256(p.encode()).hexdigest(), "is_admin": False,
               "credits": 20, "guilds": [], "created": time.time()}
    _write(USERS, data)
    return aiohttp.web.json_response({"ok": True})


async def api_login(request):
    b = await request.json()
    u = str(b.get("username") or "").strip().lower()
    p = str(b.get("password") or "").strip()
    rec = users().get(u)
    if not rec or rec["password"] != hashlib.sha256(p.encode()).hexdigest():
        return aiohttp.web.json_response({"ok": False, "error": "bad credentials"})
    tok = secrets.token_urlsafe(32)
    _sessions[tok] = {"name": u, "is_admin": rec.get("is_admin", False)}
    r = aiohttp.web.json_response({"ok": True, "is_admin": rec.get("is_admin", False)})
    r.set_cookie("session", tok, max_age=604800, httponly=True, samesite="Lax")
    return r


async def api_logout(request):
    _sessions.pop(request.cookies.get("session") or "", None)
    r = aiohttp.web.json_response({"ok": True})
    r.del_cookie("session")
    return r


async def api_me(request):
    s = me(request)
    if not s:
        return aiohttp.web.json_response({"ok": False}, status=401)
    u = users().get(s["name"], {})
    return aiohttp.web.json_response({
        "ok": True, "name": s["name"], "is_admin": s.get("is_admin", False),
        "credits": "∞" if UNLIMITED_CREDITS else u.get("credits", 0),
        "guilds": u.get("guilds", [])})


@guard()
async def api_redeem(request):
    b = await request.json()
    code = str(b.get("code") or "").strip().upper()
    cs = _read(COUPONS, {})
    if code not in cs or cs[code].get("used_by"):
        return aiohttp.web.json_response({"ok": False, "error": "invalid coupon"})
    cs[code]["used_by"] = request["user"]["name"]
    _write(COUPONS, cs)
    data = users()
    name = request["user"]["name"]
    data[name]["credits"] = data[name].get("credits", 0) + cs[code]["credits"]
    _write(USERS, data)
    return aiohttp.web.json_response({"ok": True, "credits": cs[code]["credits"]})


async def api_admin_login(request):
    b = await request.json()
    if str(b.get("password") or "") != ADMIN_PASSWORD:
        return aiohttp.web.json_response({"ok": False, "error": "wrong password"})
    tok = secrets.token_urlsafe(32)
    _sessions[tok] = {"name": "admin", "is_admin": True}
    r = aiohttp.web.json_response({"ok": True})
    r.set_cookie("session", tok, max_age=86400, httponly=True, samesite="Lax")
    return r


@guard(admin=True)
async def api_admin_overview(request):
    data = users()
    return aiohttp.web.json_response({
        "ok": True, "users": len(data),
        "credits": sum(int(u.get("credits", 0)) for u in data.values()),
        "coupons": len(_read(COUPONS, {})),
        "bots": len(state.accounts), "matches": state.matches,
        "glory": _read(GLORY, {}).get("glory", 0),
        "logs": state.logs[-60:]})


@guard(admin=True)
async def api_admin_users(request):
    if request.method == "GET":
        return aiohttp.web.json_response({"ok": True, "users": [
            {"name": k, "credits": v.get("credits", 0), "admin": v.get("is_admin", False),
             "guilds": len(v.get("guilds", []))} for k, v in users().items()]})
    b = await request.json()
    name, act = str(b.get("name") or "").lower(), str(b.get("action") or "")
    data = users()
    if act == "create":
        data[name] = {"password": hashlib.sha256(
            str(b.get("password") or "1234").encode()).hexdigest(),
            "is_admin": False, "credits": int(b.get("credits") or 0),
            "guilds": [], "created": time.time()}
    elif name in data:
        if act == "credits":
            data[name]["credits"] = max(0, int(b.get("credits") or 0))
        elif act == "password":
            data[name]["password"] = hashlib.sha256(
                str(b.get("password") or "1234").encode()).hexdigest()
        elif act == "delete" and not data[name].get("is_admin"):
            del data[name]
    _write(USERS, data)
    return aiohttp.web.json_response({"ok": True})


@guard(admin=True)
async def api_admin_coupons(request):
    cs = _read(COUPONS, {})
    if request.method == "GET":
        return aiohttp.web.json_response({"ok": True, "coupons": [
            {"code": k, **v} for k, v in cs.items()]})
    b = await request.json()
    if b.get("action") == "create":
        made = []
        for _ in range(min(20, int(b.get("count") or 1))):
            c = "RIHAN-" + secrets.token_hex(4).upper()
            cs[c] = {"credits": int(b.get("credits") or 1), "created": time.time(),
                     "used_by": None}
            made.append(c)
        _write(COUPONS, cs)
        return aiohttp.web.json_response({"ok": True, "codes": made})
    if b.get("action") == "purge":
        _write(COUPONS, {k: v for k, v in cs.items() if not v.get("used_by")})
    elif b.get("code"):
        cs.pop(str(b["code"]).upper(), None)
        _write(COUPONS, cs)
    return aiohttp.web.json_response({"ok": True})


@guard(admin=True)
async def api_admin_notices(request):
    ns = _read(NOTICES, [])
    if request.method == "GET":
        return aiohttp.web.json_response({"ok": True, "notices": ns})
    b = await request.json()
    if b.get("action") == "create":
        ns.append({"id": secrets.token_hex(4), "title": b.get("title"),
                   "body": b.get("body"), "created": time.time()})
    elif b.get("id"):
        ns = [n for n in ns if n["id"] != b["id"]]
    _write(NOTICES, ns)
    return aiohttp.web.json_response({"ok": True})


@guard(admin=True)
async def api_admin_engine(request):
    if request.method == "POST":
        b = await request.json()
        if "concurrent" in b:
            engine.MAX_CONCURRENT_MATCHES = max(0, int(b["concurrent"]))
        if "idle" in b:
            engine.MATCH_IDLE_TIMEOUT = max(8.0, float(b["idle"]))
        if "search" in b:
            engine.MATCH_SEARCH_TIMEOUT = max(15.0, float(b["search"]))
        state.log("[ADMIN] engine tuned", "info")
    return aiohttp.web.json_response({"ok": True,
        "concurrent": engine.MAX_CONCURRENT_MATCHES,
        "idle": engine.MATCH_IDLE_TIMEOUT, "search": engine.MATCH_SEARCH_TIMEOUT})


async def api_squad_internal(gid):
    d = _read(os.path.join(TEAMS, f"group_{gid}.json"), None)
    if not d:
        return
    for a in d.get("accounts", []):
        u = str(a["uid"])
        if u in state.workers:
            state.workers[u].cancel()
        if a.get("password"):
            state.workers[u] = asyncio.create_task(
                engine.account_loop(u, a["password"], d["region"], gid))


@guard(admin=True)
async def api_admin_bulk(request):
    b = await request.json()
    act = b.get("action")
    if act == "pause_all":
        for u in list(state.accounts):
            state.toggle_pause(u, True)
    elif act == "resume_all":
        for u in list(state.accounts):
            state.toggle_pause(u, False)
    elif act == "clear_logs":
        state.logs = []
    elif act == "restart_all":
        for s in squads(True):
            await api_squad_internal(s["group_id"])
    return aiohttp.web.json_response({"ok": True})


def build():
    app = aiohttp.web.Application()
    app.router.add_get("/", page("index.html"))
    app.router.add_get("/login", page("login.html"))
    app.router.add_get("/app", page("dashboard.html"))
    app.router.add_get("/admin", page("admin.html"))
    app.router.add_get("/api/ping", api_ping)
    app.router.add_get("/api/live", api_live)
    app.router.add_get("/api/clan", api_clan)
    app.router.add_get("/api/auth/me", api_me)
    app.router.add_post("/api/auth/register", api_register)
    app.router.add_post("/api/auth/login", api_login)
    app.router.add_post("/api/auth/logout", api_logout)
    app.router.add_post("/api/guild/launch", api_launch)
    app.router.add_post("/api/squad", api_squad)
    app.router.add_post("/api/account", api_account)
    app.router.add_post("/api/account/add", api_add_account)
    app.router.add_post("/api/redeem", api_redeem)
    app.router.add_post("/api/admin/login", api_admin_login)
    app.router.add_get("/api/admin/overview", api_admin_overview)
    app.router.add_get("/api/admin/users", api_admin_users)
    app.router.add_post("/api/admin/users", api_admin_users)
    app.router.add_get("/api/admin/coupons", api_admin_coupons)
    app.router.add_post("/api/admin/coupons", api_admin_coupons)
    app.router.add_get("/api/admin/notices", api_admin_notices)
    app.router.add_post("/api/admin/notices", api_admin_notices)
    app.router.add_get("/api/admin/engine", api_admin_engine)
    app.router.add_post("/api/admin/engine", api_admin_engine)
    app.router.add_post("/api/admin/bulk", api_admin_bulk)
    return app


async def main():
    runner = aiohttp.web.AppRunner(build())
    await runner.setup()
    await aiohttp.web.TCPSite(runner, "0.0.0.0", PORT).start()
    print(f"RIHAN MADE v2 · {config.RELEASE_VERSION} · :{PORT}")
    await restore()
    while True:
        await asyncio.sleep(3600)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass