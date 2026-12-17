# -*- coding: utf-8 -*-
"""Guest account generator. Version-safe: reads config, never hardcodes OB."""
import hashlib
import hmac
import json
import os
import random
import string
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional, Tuple

import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

import config

urllib3.disable_warnings()
BASE = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS = os.path.join(BASE, "accounts.json")
DEVICES = os.path.join(BASE, "devices.json")

AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])
HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
KEYSTREAM = bytes([0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30,
                   0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31,
                   0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30])

IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.205.180.12"],
    "IND": ["103.212.144.10", "49.36.128.45", "117.211.89.20"],
    "PK": ["110.37.224.15", "182.185.120.25"],
    "ID": ["103.10.66.12", "180.252.88.19"],
    "ME": ["178.130.120.15", "82.167.12.33"],
    "SG": ["103.252.112.5", "118.189.15.22"],
}
AREAS = {
    "BD": [("Dhaka", "A"), ("Chittagong", "B"), ("Sylhet", "E")],
    "IND": [("Mumbai", "A"), ("Delhi", "B")],
    "PK": [("Karachi", "A"), ("Lahore", "B")],
}
DEVICE_POOL = [
    ("Redmi Note 12 Pro", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 618"),
    ("Samsung SM-M135F", "Android OS 13 / API-33 (TP1A.220624.014)", "Mali-G68"),
    ("Vivo V2149", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 642L"),
    ("OnePlus CPH2411", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 730"),
]

FIELD_22 = bytes.fromhex(
    "47475245010101006d020000b260ee08e1f86b4c57f9c70f86bba26ed5d1436bcf52e142db3249d905eded"
    "757764991ca31a8373cdd26eab91b80f3f1f6f262f4f10b895d7b6937ddba30a27197453890e9da49373"
    "f736c679b8254e2f8e1623e91084a5fdd5374fe478ff99e010834553fddeb0bec4018d142e49df9bb236675"
    "b67e852f92a43586f7a7d4d0d7a197a1d4da32714dab4d069ad53214e2c33b3877420a12459738c4c619"
    "cbd815fa878bbd104776bb3e1ac7818d5397b04a666ac57f682763ff2df31bc2f846ddc7904f3dce1bda"
    "0c4b01f9698e9166f98c84f92640abe3f6317834a42e5c12573b46842c1a6ea8fe6ca9c006dca48a2087"
    "e1f983dfb5692771e4a0b15b337ad669b1d08b40862b176bace5331b49a767375b1a8469012aa70a67b5"
    "5fe71b72478201d0b3ac7269c064c960361e92ee7ba8a42cc6b582bf9b965fb388fa9172ad44c4b073ac2"
    "3c02080a6bcd106b691ffdf4c7cf71e42f2063fcf196e9bddc5e85be1fe5048eb1b31b460efbb46d7619"
    "5eef9904c4cba326f2e17ff51fec17dd965aa06dadd4ab07d6966e4a7c38e8afd66dfde56c872bb87516a8"
    "f7313c797e4d80e5ad4a5f7afad95c1e0449254adae052e71a3fb98399f93ab30848e0d23252dd45e6fd"
    "41bc5fa7303dfb846a8fd713a0032a0b0ae96dfba1bbe41d20abd8099e2cb7fccc329d25bd153029139ef0"
    "5d090a5093ea557693c0a8d491395b8a23ca844b3887dd5dfc29ac06f4b9be87883a793211b973465e264"
    "4c4f5de02b8ab01571401203fc2740423826858cc6da0194c195d27aac4ec4b9d23d506c1501d06440aca"
    "3fc180926d75d4a004d3dff21eb4ea1e8c86e6c9627248eff953e1d192d5c8efc006a7e512388ef2ebdb7"
    "2ee3ad42d719f28e8f994e12ebf4c79f2ffe3abd7408ccd2236a7b89b2606247a732c10c4")

FIELD_102 = None
_lock = threading.Lock()
_last_reg = 0.0

_PROFILE = {
    8: "Android OS 13 / API-33 (TP1A.220624.014)", 9: "Handheld", 12: 1666, 13: 750,
    14: "400", 15: "ARM64 FP ASIMD AES | 2304 | 8", 16: 5602,
    17: "Adreno (TM) 618",
    18: "OpenGL ES 3.2 V@415.0 (GIT@29668c6, I386ada412e, 1599643163) (Date:09/09/20)",
    24: "Handheld", 25: "Xiaomi POCO X3", 57: "7428b253defc164018c604a1ebbfebdf",
    60: 107339, 61: 98183, 62: 2477, 63: 673, 64: 98311, 65: 107339, 66: 98311, 67: 107339,
    74: "/data/app/com.dts.freefireth-cXks8_q21Wm61sLpm1Mwkw==/lib/arm64",
    77: "b8e0cd5e295eee42f5860d3c86e483dd|/data/app/com.dts.freefireth-cXks8_q21Wm61sLpm1Mwkw==/base.apk",
    90: "Dhaka", 91: "A",
    94: "KqsHTwUcsotzm7T5wpHoa7zprR/0nb96MPMDflVhet3xaqMVtM9nR8cyff0bn0DL/AqN+M57YFwW+60+kUocBgoAwICMqslgRX9NHghmHqoVcF9O",
    96: '{"cur_rate":[50,30,60,90,120],"support_etc2":false}',
    104: 25589, 105: 1,
    106: "https://dl-bs.ggpolarbear.com/live/ABHotUpdates/|https://core-bs.ggpolarbear.com/live/ABHotUpdates/|a4332cb1c1a84e51dd77441e4856ed5a",
}


def _vint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)


def _proto(fields: Dict) -> bytes:
    buf = bytearray()
    for k in sorted(int(x) for x in fields):
        v = fields.get(k, fields.get(str(k)))
        if v is None:
            continue
        fn = int(k)
        if isinstance(v, int):
            buf += _vint((fn << 3) | 0) + _vint(v)
        elif isinstance(v, str):
            e = v.encode()
            buf += _vint((fn << 3) | 2) + _vint(len(e)) + e
        elif isinstance(v, (bytes, bytearray)):
            buf += _vint((fn << 3) | 2) + _vint(len(v)) + v
    return bytes(buf)


def _dec(data: bytes) -> dict:
    out, off = {}, 0
    while off < len(data):
        tag = shift = 0
        while off < len(data):
            b = data[off]
            off += 1
            tag |= (b & 0x7F) << shift
            if not b & 0x80:
                break
            shift += 7
        fn, wt = tag >> 3, tag & 7
        if wt == 0:
            v = s2 = 0
            while off < len(data):
                b = data[off]
                off += 1
                v |= (b & 0x7F) << s2
                if not b & 0x80:
                    break
                s2 += 7
            out[str(fn)] = {"data": v}
        elif wt == 2:
            ln = s2 = 0
            while off < len(data):
                b = data[off]
                off += 1
                ln |= (b & 0x7F) << s2
                if not b & 0x80:
                    break
                s2 += 7
            if off + ln > len(data):
                break
            raw = data[off:off + ln]
            off += ln
            try:
                out[str(fn)] = {"data": raw.decode()}
            except Exception:
                out[str(fn)] = {"data": raw}
        elif wt == 1:
            off += 8
        elif wt == 5:
            off += 4
        else:
            break
    return out


def device_for(uid) -> dict:
    with _lock:
        try:
            with open(DEVICES, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:
            d = {}
        k = str(uid)
        if k in d and d[k].get("unique_device_id"):
            return d[k]
        model, syssw, gpu = random.choice(DEVICE_POOL)
        d[k] = {
            "unique_device_id": f"Google|{uuid.uuid4()}",
            "client_ip": random.choice(IPS["BD"]),
            "model": model, "system_software": syssw, "gpu_renderer": gpu,
            "brand": model.split()[0],
        }
        try:
            tmp = DEVICES + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
            os.replace(tmp, DEVICES)
        except Exception:
            pass
        return d[k]


def login_payloads(token, open_id, platform, game_ver, lang="en", region="BD",
                   client_ip=None, device_id=None, sign=None) -> Tuple[bytes, bytes]:
    global FIELD_102
    if FIELD_102 is None:
        FIELD_102 = _proto({8: 3602980918476556118})
    device_id = device_id or f"Google|{uuid.uuid4()}"
    reg = str(region).upper()
    ip = client_ip or random.choice(IPS.get(reg, IPS["BD"]))
    city, state = random.choice(AREAS.get(reg, AREAS["BD"]))
    now = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())

    ml = dict(_PROFILE)
    ml.update({
        3: now, 4: "free fire", 5: 1, 7: str(game_ver), 11: "WIFI", 19: device_id,
        20: ip, 21: lang, 22: str(open_id), 23: str(platform), 26: reg, 29: str(token),
        30: 1, 42: "WIFI", 73: 2, 76: 1, 78: 3, 79: 2, 81: "64", 83: "2019121229",
        85: 3, 86: "OpenGLES2", 87: 4095, 88: 4, 92: random.randint(5000, 9000),
        93: "android", 95: 111207, 97: 1, 98: 0, 99: str(platform), 100: str(platform),
        102: FIELD_102, 107: sign or config.VERCFG_SIGN, 90: city, 91: state,
    })
    gld = dict(ml)
    gld[99] = "0"
    gld[103] = 1

    def enc(p):
        return AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(p, 16))

    return enc(_proto(ml)), enc(_proto(gld))


class Client:
    def __init__(self):
        self.s = requests.Session()
        self.err = ""

    def _h(self, app_ver, extra=None):
        h = {
            "Host": "100067.connect.garena.com", "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8", "Connection": "Keep-Alive",
            "User-Agent": f"GarenaMSDK/4.0.44(Android 13;bn;BD;app {app_ver} 2019121229;)",
        }
        h.update(extra or {})
        return h

    def register(self, password, app_ver) -> Optional[int]:
        global _last_reg
        body = json.dumps({"app_id": 100067, "client_type": 2,
                           "password": password, "source": 2}, separators=(",", ":"))
        sig = hmac.new(HEX_KEY.encode(), body.encode(), hashlib.sha256).hexdigest()
        for att in range(3):
            with _lock:
                wait = max(0.0, _last_reg + 1.8 - time.time())
            if wait:
                time.sleep(wait)
            with _lock:
                _last_reg = time.time()
            try:
                r = self.s.post(
                    "https://100067.connect.garena.com/api/v2/oauth/guest:register",
                    headers=self._h(app_ver, {"Authorization": f"Signature {sig}"}),
                    data=body, timeout=10, verify=False)
                if r.status_code == 200:
                    j = r.json()
                    uid = (j.get("data") or {}).get("uid") or j.get("uid")
                    if uid:
                        return int(uid)
                if r.status_code == 429:
                    time.sleep(8 * (att + 1))
                    continue
            except Exception as e:
                self.err = str(e)
            time.sleep(0.5 * (att + 1))
        return None

    def grant(self, uid, password) -> Optional[dict]:
        for att in range(3):
            try:
                r = self.s.post(
                    "https://100067.connect.garena.com/api/v2/oauth/guest/token:grant",
                    headers=self._h(config.CLIENT_VERSION), timeout=10, verify=False,
                    json={"uid": uid, "password": password, "client_id": 100067,
                          "client_secret": HEX_KEY, "client_type": 2,
                          "response_type": "token"})
                if r.status_code == 200:
                    d = r.json().get("data") or {}
                    if d.get("open_id"):
                        return d
                if r.status_code == 429:
                    time.sleep(3 * (att + 1))
                    continue
            except Exception:
                pass
        return None

    def major_register(self, release, token, open_id, name, game_ver, login_url, lang, prefix):
        base = login_url.rstrip("/")
        host = base.replace("https://", "").split("/")[0]
        f14 = bytes(ord(c) ^ KEYSTREAM[i % 32] for i, c in enumerate(open_id))
        cands = [name, f"{prefix}{''.join(random.choices(string.ascii_uppercase + string.digits, k=5))}"]
        for cand in cands:
            payload = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(_proto({
                1: cand, 2: token, 3: open_id, 5: 102000007, 6: 4, 7: 1, 13: 1,
                14: f14, 15: lang, 16: 2, 20: game_ver, 21: 1, 22: FIELD_22}), 16))
            hdrs = {
                "Host": host, "Accept": "*/*", "Authorization": "Bearer ",
                "Content-Type": "application/x-www-form-urlencoded",
                "ReleaseVersion": release, "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())), "X-Unity-Version": "2018.4.12f1",
                "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            }
            try:
                r = self.s.post(f"{base}/MajorRegister", headers=hdrs, data=payload,
                                timeout=10, verify=False)
                if r.status_code == 200:
                    return cand
                if any(w in r.text.lower() for w in ("dirty", "exist", "invalid")):
                    continue
            except Exception:
                pass
        return None

    def major_login(self, payload, login_url, release):
        base = login_url.rstrip("/")
        host = base.replace("https://", "").split("/")[0]
        hdrs = {
            "Host": host, "Accept": "*/*", "Authorization": "Bearer ",
            "Content-Type": "application/x-www-form-urlencoded", "ReleaseVersion": release,
            "X-GA": "v1 1", "X-GA-SV": str(int(time.time())),
            "X-Unity-Version": "2018.4.12f1",
            "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        }
        for _ in range(3):
            try:
                r = self.s.post(f"{base}/MajorLogin", headers=hdrs, data=payload,
                                timeout=9, verify=False)
                if r.status_code != 200 or len(r.content) < 40:
                    continue
                best, score, off_best = None, -1, 0
                for off in (0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20, 12, 4):
                    if off >= len(r.content):
                        continue
                    cand = _dec(r.content[off:])
                    if not cand:
                        continue
                    sc = len(cand) + (100 if "8" in cand else 0) + (50 if "10" in cand else 0)
                    if sc > score:
                        best, score, off_best = cand, sc, off
                    if "8" in cand and "10" in cand:
                        break
                if best and "8" in best:
                    best["__raw"] = r.content
                    best["__off"] = off_best
                    return best
            except Exception:
                pass
        return None

    def login_data(self, payload, token, server_url, release):
        base = server_url.rstrip("/")
        try:
            r = self.s.post(f"{base}/GetLoginData", headers={
                "Host": base.replace("https://", "").split("/")[0],
                "Accept": "*/*", "Authorization": f"Bearer {token}",
                "Content-Type": "application/x-www-form-urlencoded",
                "ReleaseVersion": release, "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())), "X-Unity-Version": "2018.4.12f1",
                "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
            }, data=payload, timeout=10, verify=False)
            if r.status_code == 200 and len(r.content) > 20:
                for off in (0, 64, 48, 32, 16, 8, 4):
                    d = _dec(r.content[off:])
                    if d and any(k in d for k in ("6", "7", "14", "4", "1")):
                        return d
        except Exception:
            pass
        return None


def _save(rec):
    with _lock:
        data = []
        if os.path.exists(ACCOUNTS):
            try:
                with open(ACCOUNTS, encoding="utf-8") as f:
                    d = json.load(f)
                    if isinstance(d, list):
                        data = d
            except Exception:
                pass
        if any(str(a.get("uid")) == str(rec.get("uid")) for a in data):
            return
        data.append(rec)
        tmp = ACCOUNTS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, ACCOUNTS)


def create_one(region="BD", prefix="RIHAN", cb=None) -> Optional[dict]:
    reg = str(region).upper()
    cfg = config._fetch_sync(reg)
    release, cver, login_url = cfg["release"], cfg["client"], cfg["server_url"]
    lang = config.REGION_LANG.get(reg, "en")
    cli = Client()
    for _ in range(2):
        try:
            pwd = hashlib.sha256(
                (uuid.uuid4().hex + str(time.time())).encode()).hexdigest().upper()
            uid = cli.register(pwd, cfg["app_version"])
            if not uid:
                continue
            tok = cli.grant(uid, pwd)
            if not tok:
                continue
            open_id, access = tok["open_id"], tok["access_token"]
            dev = device_for(uid)
            device_for(open_id)
            major, logind = login_payloads(
                access, open_id, tok.get("platform", 4), cver, lang, reg,
                dev["client_ip"], dev["unique_device_id"], cfg["sign"])
            nick = f"{prefix}_{''.join(random.choices(string.ascii_uppercase + string.digits, k=5))}"
            nick = cli.major_register(release, access, open_id, nick, cver,
                                      login_url, lang, prefix)
            if not nick:
                continue
            res = cli.major_login(major, login_url, release)
            if not res or "8" not in res:
                continue
            jwt = res["8"].get("data")
            server = res.get("10", {}).get("data")
            if not jwt or not server:
                continue
            ld = cli.login_data(logind, jwt, server, release) or {}

            def g(k, d=None):
                return (ld.get(str(k)) or {}).get("data", d)

            rec = {
                "uid": str(uid), "password": pwd, "account_id": str(g(1) or uid),
                "name": g(4) or nick, "region": reg,
                "jwt_token": jwt, "server_url": server,
                "functional_addrs": g(14) or "202.81.106.94:39699",
                "informational_addrs": g(32) or "202.81.106.13:39801",
                "access_token": access, "aes_ak": "", "iv_i": "",
                "server_time": int(g(21) or time.time()),
                "level": int(g(6) or 2), "exp": int(g(7) or 48),
                "status": "ACTIVE",
            }
            raw, off = res.get("__raw"), res.get("__off", 0)
            if raw:
                probe = _dec(raw[off:])
                for kf, dst in ((22, "aes_ak"), (24, "iv_i")):
                    v = probe.get(str(kf), {}).get("data")
                    if isinstance(v, bytes) and len(v) == 16:
                        rec[dst] = v.hex()
            _save(rec)
            return rec
        except Exception as e:
            if cb:
                cb(f"[WARN] {e}")
            time.sleep(0.2)
    return None


def generate_batch(count=4, region="BD", prefix="RIHAN", callback=None) -> List[dict]:
    out, lk = [], threading.Lock()

    def emit(m):
        if callback:
            with lk:
                callback(m)

    def work(i):
        emit(f"[{i}/{count}] generating guest account...")
        a = create_one(region, prefix, emit)
        if a:
            emit(f"[OK] {i}/{count} {a['name']} | UID {a['uid']}")
        else:
            emit(f"[FAIL] {i}/{count}")
        return a

    with ThreadPoolExecutor(max_workers=min(4, max(1, count))) as pool:
        for f in [pool.submit(work, i) for i in range(1, count + 1)]:
            try:
                r = f.result()
                if r:
                    out.append(r)
            except Exception:
                pass
    emit(f"done: {len(out)}/{count}")
    return out