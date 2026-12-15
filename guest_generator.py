# -*- coding: utf-8 -*-
"""
RIHAN BR RANK GLORY — Guest Account Generator (OB55)
MajorRegister -> https://loginbp.ggblueshark.com
"""

import hmac
import hashlib
import json
import os
import random
import string
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple, Any

import requests
import urllib3
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

try:
    import urllib3.util.connection as _u3_conn
    import socket as _socket
    _u3_conn.allowed_gai_family = lambda: _socket.AF_INET
except Exception:
    pass

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ACCOUNTS_FILE = os.path.join(CURRENT_DIR, "accounts.json")
DEVICES_FILE = os.path.join(CURRENT_DIR, "devices.json")

# Optional: set GEN_PROXY=http://user:pass@host:port in env to dodge IP blocks
GEN_PROXY = os.environ.get("GEN_PROXY", "").strip()


class Config:
    ACCOUNTS_FILE = ACCOUNTS_FILE
    API_HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"
    API_SECRET_KEY = API_HEX_KEY
    CLIENT_SECRET = API_HEX_KEY
    AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
    AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])
    APP_ID = 100067
    RELEASE_VER = "OB55"
    GAME_VERSION = "1.132.21"
    GAME_VERSION_CODE = "2019121229"
    UNITY_VERSION = "2018.4.11f1"
    REGISTER_HOST = "https://loginbp.ggblueshark.com"
    REGION_LANG = {
        "BD": "bn", "IND": "hi", "PK": "ur", "SG": "en", "ID": "id",
        "ME": "ar", "CIS": "ru", "TH": "th", "EU": "en", "US": "en",
        "SAC": "es", "LK": "en", "VN": "vi", "BR": "pt", "NA": "en",
    }
    BRAND = "RIHAN"
    PASSWORD_PREFIX = "RIHAN"
    NICK_PREFIX = "RIHAN"


URL_GUEST_REGISTER = "https://100067.connect.garena.com/api/v2/oauth/guest:register"
URL_GUEST_REGISTER_FORM = "https://ffmconnect.live.gop.garenanow.com/oauth/guest/register"
URL_TOKEN_GRANT_HOSTS = [
    "https://ffmconnect.live.gop.garenanow.com/oauth/guest/token/grant",
    "https://auth.garena.com/oauth/guest/token/grant",
]
URL_MAJOR_REGISTER = Config.REGISTER_HOST + "/MajorRegister"
URL_MAJOR_LOGIN = Config.REGISTER_HOST + "/MajorLogin"
URL_VERSION = "https://version.common.redflamenco.com/live/ver.php"

UNITY_UA = "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)"
MSDK_UA = "GarenaMSDK/4.0.19P9(A063 ;Android 13;en;IN;)"

KEYSTREAM = bytes([0x30, 0x30, 0x30, 0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30,
                   0x32, 0x30, 0x31, 0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30, 0x31,
                   0x37, 0x30, 0x30, 0x30, 0x30, 0x30, 0x32, 0x30])

OB55_DEVICE_BLOB = (
    "1a13323032352d31312d32362030313a35313a3238220966726565206669726528013a07312e3133322e314232416e64726f6964"
    "204f532039202f204150492d3238202850492f72656c2e636a772e32303232303531382e313134313333294a0848616e6468656c"
    "64520c4d544e2f537061636574656c5a045749464960800a68d00572033234307a2d7838362d3634205353453320535345342e"
    "3120535345342e32204156582041565832207c2032343030207c20348001e61e8a010f416472656e6f2028544d292036343092"
    "010d4f70656e474c20455320332e329a012b476f6f676c657c36323566373136662d393161372d343935622d396631362d3038"
    "66653964336336353333a2010e3137362e32382e3133392e313835aa01026172b2012034333036323435373933646538366461"
    "34323561353263616164663231656564ba010134c2010848616e6468656c64ca010d4f6e65506c7573204135303130ea014063"
    "363961653230386661643732373338623637346232383437623530613361316466613235643161313966616537343566633736"
    "616334613065343134633934f00101ca020c4d544e2f537061636574656cd2020457494649ca03203161633462383065636630"
    "343738613434323033626638666163363132306635e003b5ee02e8039a8002f003af13f80384078004a78f028804b5ee029004"
    "a78f029804b5ee02b00404c80401d2043d2f646174612f6170702f636f6d2e6474732e667265656669726574682d6670584353"
    "7068495636644b43376a4c2d574f7952413d3d2f6c69622f61726de00401ea045f653632616239333534643866623566623038"
    "31646233333861636233333439317c2f646174612f6170702f636f6d2e6474732e667265656669726574682d66705843537068"
    "495636644b43376a4c2d574f7952413d3d2f626173652e61706bf00406f804018a050233329a050a32303139313139303236a8"
    "0503b205094f70656e474c455332b805ff01c00504e005be7eea05093372645f7061727479f205704b71734854385739334764"
    "6347335a6f7a454e6646775648746d377171316552554e6149444e67526f626f7a4942744c4f695943633459367a76767063"
    "4943787a514632734f453463627974774c7334785a62526e70524d706d5752514b6d654f35766373386e51594268777148374b"
    "f805e7e4068806019006019a060134a2060134b2062213521146500e590349510e460900115843395f005b510f685b560a6107"
    "576d0f0366"
)

REGIONAL_IPS = {
    "BD": ["103.145.210.140", "103.191.178.178", "103.191.179.228", "103.205.180.12", "103.108.144.50"],
    "IND": ["103.212.144.10", "49.36.128.45", "106.51.72.18", "117.211.89.20"],
    "ME": ["178.130.120.15", "82.167.12.33", "212.100.220.14"],
    "SG": ["103.252.112.5", "118.189.15.22", "165.225.112.44"],
    "ID": ["103.10.66.12", "180.252.88.19", "114.124.200.55"],
    "PK": ["110.37.224.15", "182.185.120.25"],
}

DEVICES = [
    ("OnePlus A5010", "Android OS 9 / API-28 (PI/rel.cjw.20220518.114133)", "Adreno (TM) 640", "OpenGL ES 3.2"),
    ("Redmi Note 12 Pro", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 618", "OpenGL ES 3.2"),
    ("Samsung SM-M135F", "Android OS 13 / API-33 (TP1A.220624.014)", "Mali-G68", "OpenGL ES 3.2"),
    ("Realme RMX3630", "Android OS 12 / API-31 (SP1A.210812.016)", "Adreno (TM) 610", "OpenGL ES 3.2"),
    ("Vivo V2149", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 642L", "OpenGL ES 3.2"),
    ("OnePlus CPH2411", "Android OS 13 / API-33 (TP1A.220624.014)", "Adreno (TM) 730", "OpenGL ES 3.2"),
    ("Poco M4 Pro 5G", "Android OS 12 / API-31 (SP1A.210812.016)", "Mali-G57 MC2", "OpenGL ES 3.2"),
]

_REG_LOCK = threading.Lock()
_FILE_LOCK = threading.Lock()
_LAST_REG_AT = 0.0
_REG_MIN_GAP = 2.2
_REG_COOLDOWN_UNTIL = 0.0
_VERSION_CACHE: Dict[str, Tuple[str, str, str, str]] = {}
_BLOB_FIELDS: Optional[Dict[int, List[Any]]] = None


# ---------------------------------------------------------------- protobuf
def _varint(n: int) -> bytes:
    if n < 0:
        n &= 0xFFFFFFFFFFFFFFFF
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            break
    return bytes(out)


def _read_varint(buf: bytes, off: int) -> Tuple[Optional[int], int]:
    val = 0
    shift = 0
    while off < len(buf):
        b = buf[off]
        off += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, off
        shift += 7
        if shift > 63:
            return None, off
    return None, off


def _enc(fields: Dict[int, Any]) -> bytes:
    out = bytearray()
    for fn in sorted(int(k) for k in fields.keys()):
        vals = fields.get(fn, fields.get(str(fn)))
        if vals is None:
            continue
        if not isinstance(vals, (list, tuple)):
            vals = [vals]
        for v in vals:
            if v is None:
                continue
            if isinstance(v, bool):
                v = int(v)
            if isinstance(v, int):
                out += _varint((fn << 3) | 0)
                out += _varint(v)
            else:
                b = v.encode("utf-8") if isinstance(v, str) else bytes(v)
                out += _varint((fn << 3) | 2)
                out += _varint(len(b))
                out += b
    return bytes(out)


def _decode_at(buf: bytes, off: int = 0) -> Optional[Dict[int, List[Any]]]:
    res: Dict[int, List[Any]] = {}
    pos = off
    while pos < len(buf):
        key, pos = _read_varint(buf, pos)
        if key is None or key == 0:
            return res or None
        fn, wt = key >> 3, key & 7
        if fn == 0:
            return res or None
        if wt == 0:
            v, pos = _read_varint(buf, pos)
            if v is None:
                return res or None
            res.setdefault(fn, []).append(v)
        elif wt == 2:
            ln, pos = _read_varint(buf, pos)
            if ln is None or pos + ln > len(buf):
                return res or None
            res.setdefault(fn, []).append(buf[pos:pos + ln])
            pos += ln
        elif wt == 5:
            if pos + 4 > len(buf):
                return res or None
            res.setdefault(fn, []).append(buf[pos:pos + 4])
            pos += 4
        elif wt == 1:
            if pos + 8 > len(buf):
                return res or None
            res.setdefault(fn, []).append(buf[pos:pos + 8])
            pos += 8
        else:
            return res or None
    return res or None


def _decode(buf: bytes) -> Dict[int, List[Any]]:
    direct = _decode_at(buf, 0)
    if direct:
        return direct
    for off in range(1, min(128, len(buf))):
        cand = _decode_at(buf, off)
        if cand:
            return cand
    return {}


def _first_num(fields: Dict[int, List[Any]], f: int) -> Optional[int]:
    v = fields.get(f)
    if not v:
        return None
    return v[0] if isinstance(v[0], int) else None


def _first_buf(fields: Dict[int, List[Any]], f: int) -> Optional[bytes]:
    v = fields.get(f)
    if not v:
        return None
    return v[0] if isinstance(v[0], (bytes, bytearray)) else None


def _first_text(fields: Dict[int, List[Any]], f: int) -> Optional[str]:
    b = _first_buf(fields, f)
    return b.decode("utf-8", "ignore") if b else None


def _blob_fields() -> Dict[int, List[Any]]:
    global _BLOB_FIELDS
    if _BLOB_FIELDS is None:
        _BLOB_FIELDS = _decode(bytes.fromhex(OB55_DEVICE_BLOB))
    return {k: list(v) for k, v in _BLOB_FIELDS.items()}


def _aes_enc(buf: bytes) -> bytes:
    return AES.new(Config.AES_KEY, AES.MODE_CBC, Config.AES_IV).encrypt(pad(buf, AES.block_size))


def _xor_open_id(open_id: str) -> bytes:
    src = open_id.encode("utf-8")
    return bytes(src[i] ^ KEYSTREAM[i % len(KEYSTREAM)] for i in range(len(src)))


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


# ---------------------------------------------------------------- helpers
def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _new_session() -> requests.Session:
    s = requests.Session()
    if GEN_PROXY:
        s.proxies = {"http": GEN_PROXY, "https": GEN_PROXY}
    return s


def generate_password() -> str:
    return hashlib.sha256((str(uuid.uuid4()) + str(time.time())).encode()).hexdigest().upper()


def generate_random_name(prefix: str = "RIHAN") -> str:
    tag = (prefix or "RIHAN").strip().rstrip("_") or "RIHAN"
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=5))
    name = f"{tag}_{suffix}"
    return name[:12]


def fetch_version_config(region: str = "BD", session: Optional[requests.Session] = None) -> Tuple[str, str, str, str]:
    reg = (region or "BD").upper()
    if reg in _VERSION_CACHE:
        return _VERSION_CACHE[reg]

    lang = Config.REGION_LANG.get(reg, "en")
    url = (f"{URL_VERSION}?version=1.132.1&lang={lang}&device=android&region={reg}"
           f"&channel=android&appstore=googleplay")
    res = ("OB55", "1.132.21", "https://loginbp.ggblueshark.com", "1.132.1")
    try:
        s = session or requests
        r = s.get(url, headers={"User-Agent": MSDK_UA, "Accept-Encoding": "gzip"},
                  timeout=10, verify=False)
        if r.status_code == 200:
            j = r.json()
            res = (
                str(j.get("latest_release_version") or "OB55"),
                str(j.get("remote_version") or "1.132.21"),
                str(j.get("server_url") or "https://loginbp.ggblueshark.com").rstrip("/"),
                "1.132.1",
            )
    except Exception:
        pass

    _VERSION_CACHE[reg] = res
    return res


def _save_device_entry(uid_key: str, device_id: str, client_ip: str, dev_tuple=None) -> None:
    model, sys_sw, gpu_r, gpu_v = dev_tuple or random.choice(DEVICES)
    brand = model.split()[0] if model else "Xiaomi"
    with _FILE_LOCK:
        try:
            devs = {}
            if os.path.exists(DEVICES_FILE):
                with open(DEVICES_FILE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                    if isinstance(d, dict):
                        devs = d
            devs[str(uid_key)] = {
                "unique_device_id": device_id, "client_ip": client_ip, "brand": brand,
                "model": model, "gpu_renderer": gpu_r, "gpu_version": gpu_v,
                "system_software": sys_sw,
            }
            tmp = DEVICES_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(devs, f, indent=2)
            os.replace(tmp, DEVICES_FILE)
        except Exception:
            pass


def _save_account_record(data: Dict[str, Any], output_filename: Optional[str] = None) -> None:
    filename = output_filename or Config.ACCOUNTS_FILE
    with _FILE_LOCK:
        existing = []
        if os.path.exists(filename):
            try:
                with open(filename, "r", encoding="utf-8") as f:
                    content = json.load(f)
                    if isinstance(content, list):
                        existing = content
            except Exception:
                existing = []
        for acc in existing:
            if str(acc.get("uid")) == str(data.get("uid")):
                return
        existing.append(data)
        try:
            tmp = filename + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(existing, f, indent=2)
            os.replace(tmp, filename)
        except Exception:
            pass


# ---------------------------------------------------------------- payloads
def _build_fields(access_token: str, open_id: str, region: str, lang: str,
                  client_ip: str, device_id: str, device_profile: Optional[Dict[str, Any]],
                  nickname: Optional[str] = None, game_version: Optional[str] = None,
                  for_getlogin: bool = False) -> Dict[int, List[Any]]:
    f = _blob_fields()
    reg = (region or "BD").upper()
    prof = device_profile or {}
    if prof.get("system_software"):
        f[8] = [str(prof["system_software"])]
    if prof.get("gpu_renderer"):
        f[17] = [str(prof["gpu_renderer"])]
    if prof.get("gpu_version"):
        f[18] = [str(prof["gpu_version"])]
    if prof.get("model"):
        f[25] = [str(prof["model"])]
    f[2] = [access_token]
    f[3] = [_now_utc()]
    f[4] = ["free fire"]
    f[5] = [102000007]
    f[6] = [4]
    f[7] = [str(game_version or Config.GAME_VERSION)]
    f[13] = [1]
    f[14] = [_xor_open_id(open_id)]
    f[15] = [reg]
    f[16] = [1]
    f[19] = [device_id]
    f[20] = [client_ip]
    f[21] = [lang]
    f[22] = [open_id]
    f[23] = ["4"]
    f[29] = [access_token]
    f[77] = ["4"]
    f[99] = ["4"]
    if nickname is not None:
        f[1] = [nickname]
    else:
        f.pop(1, None)
    if for_getlogin:
        f[99] = ["0"]
        f[103] = [1]
    return f


def build_login_and_data_payloads(access_token: str, open_id: str, platform: Any, game_version: str,
                                  lang_code: str = "en", region: str = "BD",
                                  client_ip: Optional[str] = None, device_id: Optional[str] = None,
                                  device_profile: Optional[Dict[str, Any]] = None) -> Tuple[bytes, bytes]:
    device_id = device_id or f"Google|{uuid.uuid4()}"
    reg = (region or "BD").upper()
    if not client_ip or client_ip == "direct":
        client_ip = random.choice(REGIONAL_IPS.get(reg, REGIONAL_IPS["BD"]))
    ml = _build_fields(access_token, open_id, reg, lang_code, client_ip, device_id,
                       device_profile, game_version=game_version)
    gl = _build_fields(access_token, open_id, reg, lang_code, client_ip, device_id,
                       device_profile, game_version=game_version, for_getlogin=True)
    return _aes_enc(_enc(ml)), _aes_enc(_enc(gl))


def _minimal_login_payload(access_token: str, open_id: str) -> bytes:
    return _aes_enc(_enc({22: [open_id], 23: ["4"], 29: [access_token], 77: ["4"], 99: ["4"]}))


# ---------------------------------------------------------------- client
class GarenaClient:
    def __init__(self, session: Optional[requests.Session] = None):
        self.session = session or _new_session()
        self.last_error = ""

    # ---- step 1: guest register
    def register_account(self, password: str, retries: int = 4, status_cb=None) -> Optional[int]:
        global _LAST_REG_AT, _REG_COOLDOWN_UNTIL

        body = json.dumps({"app_id": Config.APP_ID, "client_type": 2, "password": password, "source": 2},
                          separators=(",", ":"))
        sig = hmac.new(Config.API_SECRET_KEY.encode(), body.encode(), hashlib.sha256).hexdigest()
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": MSDK_UA,
            "Authorization": f"Signature {sig}",
        }

        for att in range(retries):
            with _REG_LOCK:
                wait_until = max(_LAST_REG_AT + _REG_MIN_GAP + random.uniform(0.2, 0.9), _REG_COOLDOWN_UNTIL)
                gap = wait_until - time.time()
                if gap > 0:
                    if gap > 1.5 and status_cb:
                        status_cb(f"[RATE LIMIT] Waiting {gap:.1f}s before next guest registration...")
                    time.sleep(gap)
                _LAST_REG_AT = time.time()

            try:
                r = self.session.post(URL_GUEST_REGISTER, headers=headers, data=body,
                                      timeout=25, verify=False)
                if r.status_code == 200:
                    try:
                        j = r.json()
                    except Exception:
                        j = {}
                    uid = (j.get("data") or {}).get("uid") or j.get("uid")
                    if uid:
                        self.last_error = ""
                        return int(uid)
                    self.last_error = f"guest:register no uid: {r.text[:100]}"
                    break
                low = (r.text or "").lower()
                if r.status_code == 429 or "too_many" in low:
                    ra = r.headers.get("Retry-After")
                    try:
                        wait_s = max(8.0, min(60.0, float(ra))) if ra else min(30.0, 8.0 * (att + 1))
                    except Exception:
                        wait_s = 8.0 * (att + 1)
                    with _REG_LOCK:
                        _REG_COOLDOWN_UNTIL = max(_REG_COOLDOWN_UNTIL, time.time() + wait_s)
                    self.last_error = f"429 rate limited (cooldown {wait_s:.0f}s)"
                    if status_cb:
                        status_cb(f"[429 RATE LIMIT] Garena temporary limit, backing off {wait_s:.0f}s...")
                    continue
                self.last_error = f"guest:register HTTP {r.status_code}: {r.text[:110]}"
            except Exception as e:
                self.last_error = f"guest:register err: {e}"
            time.sleep(0.6 * (att + 1))

        try:
            form = f"password={password}&client_type=2&source=2&app_id={Config.APP_ID}"
            fsig = hmac.new(Config.API_SECRET_KEY.encode(), form.encode(), hashlib.sha256).hexdigest()
            r = self.session.post(URL_GUEST_REGISTER_FORM, data=form, timeout=25, verify=False, headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Accept": "application/json",
                "User-Agent": MSDK_UA,
                "Authorization": f"Signature {fsig}",
            })
            j = r.json()
            uid = j.get("uid") or (j.get("data") or {}).get("uid")
            if r.status_code == 200 and uid:
                self.last_error = ""
                return int(uid)
        except Exception:
            pass
        return None

    # ---- step 2: token grant
    def grant_token(self, uid: int, password: str, retries: int = 3) -> Optional[Dict[str, Any]]:
        body = {
            "uid": str(uid), "password": password, "response_type": "token", "client_type": "2",
            "client_secret": Config.CLIENT_SECRET, "client_id": str(Config.APP_ID),
        }
        for att in range(retries):
            for url in URL_TOKEN_GRANT_HOSTS:
                try:
                    r = self.session.post(url, data=body, timeout=20, verify=False, headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "User-Agent": MSDK_UA,
                        "Accept-Encoding": "gzip",
                    })
                    if r.status_code != 200:
                        self.last_error = f"token:grant HTTP {r.status_code}: {r.text[:110]}"
                        continue
                    j = r.json()
                    if j.get("access_token") and j.get("open_id"):
                        return j
                    self.last_error = f"token:grant bad body: {str(j)[:110]}"
                except Exception as e:
                    self.last_error = f"token:grant err: {e}"
            time.sleep(0.6 * (att + 1))
        return None

    # ---- step 3: MajorRegister
    def major_register(self, release_v: str, access_token: str, open_id: str, nickname: str,
                       region: str, lang: str, client_ip: str, device_id: str,
                       device_profile: Optional[Dict[str, Any]], game_version: str,
                       prefix: str = "RIHAN") -> Optional[str]:
        tag = (prefix or "RIHAN").strip().rstrip("_") or "RIHAN"
        candidates = [nickname]
        for _ in range(3):
            sfx = "".join(random.choices(string.ascii_uppercase + string.digits, k=5))
            candidates.append(f"{tag}_{sfx}"[:12])

        for cand in candidates:
            if not 4 <= len(cand) <= 12:
                continue
            payload = _aes_enc(_enc(_build_fields(
                access_token, open_id, region, lang, client_ip, device_id, device_profile,
                nickname=cand, game_version=game_version)))
            headers = {
                "User-Agent": UNITY_UA,
                "Accept": "*/*",
                "Accept-Encoding": "gzip",
                "Authorization": f"Bearer {access_token}",
                "Connection": "Keep-Alive",
                "Content-Type": "application/x-www-form-urlencoded",
                "X-GA": "v1 1",
                "X-GA-SV": str(int(time.time())),
                "X-Unity-Version": Config.UNITY_VERSION,
                "ReleaseVersion": str(release_v),
            }
            try:
                r = self.session.post(URL_MAJOR_REGISTER, headers=headers, data=payload,
                                      timeout=25, verify=False)
                if r.status_code == 200:
                    self.last_error = ""
                    return cand
                txt = r.text or ""
                low = txt.lower()
                self.last_error = f"MajorRegister HTTP {r.status_code}: {txt[:110]}"
                if "dirty" in low or "invalid_name" in low or "exist" in low:
                    continue
                break
            except Exception as e:
                self.last_error = f"MajorRegister err: {e}"
                time.sleep(0.4)
        return None

    # ---- step 4: MajorLogin
    def major_login(self, access_token: str, open_id: str, release_v: str,
                    retries: int = 3) -> Optional[Dict[str, Any]]:
        payload = _minimal_login_payload(access_token, open_id)
        headers = {
            "User-Agent": UNITY_UA,
            "X-GA": "v1 1",
            "X-GA-SV": "1",
            "Content-Type": "application/x-www-form-urlencoded",
            "Accept-Encoding": "gzip",
            "Authorization": "Bearer",
            "X-Unity-Version": Config.UNITY_VERSION,
            "ReleaseVersion": str(release_v),
        }
        for _ in range(retries):
            try:
                r = self.session.post(URL_MAJOR_LOGIN, headers=headers, data=payload,
                                      timeout=20, verify=False)
                body = r.content or b""
                if r.status_code != 200:
                    self.last_error = f"MajorLogin HTTP {r.status_code}: {body[:110]!r}"
                    time.sleep(0.8 if r.status_code in (400, 404) else 0.3)
                    continue
                for off in range(0, min(len(body), 1024)):
                    cand = _decode_at(body, off)
                    if not cand:
                        continue
                    acc = _first_num(cand, 1)
                    jwt = _first_buf(cand, 8)
                    if acc and jwt and jwt[:3] == b"eyJ":
                        return cand
                self.last_error = f"MajorLogin unparsable: {body[:110]!r}"
            except Exception as e:
                self.last_error = f"MajorLogin err: {e}"
            time.sleep(0.4)
        return None

    # ---- step 5: GetLoginData
    def get_login_data(self, access_token: str, open_id: str, jwt: str, server_url: str,
                       release_v: str, region: str, lang: str, client_ip: str, device_id: str,
                       device_profile: Optional[Dict[str, Any]], game_version: str) -> Optional[Dict[str, Any]]:
        base = (server_url or "").rstrip("/")
        if not base:
            return None
        payload = _aes_enc(_enc(_build_fields(
            access_token, open_id, region, lang, client_ip, device_id, device_profile,
            game_version=game_version, for_getlogin=True)))
        headers = {
            "User-Agent": UNITY_UA,
            "Accept": "*/*",
            "Accept-Encoding": "gzip",
            "Authorization": f"Bearer {jwt}",
            "Content-Type": "application/x-www-form-urlencoded",
            "X-GA": "v1 1",
            "X-GA-SV": "1",
            "X-Unity-Version": Config.UNITY_VERSION,
            "ReleaseVersion": str(release_v),
        }
        try:
            r = self.session.post(base + "/GetLoginData", headers=headers, data=payload,
                                  timeout=15, verify=False)
            if r.status_code != 200 or len(r.content) < 20:
                return None
            for off in (0, 64, 48, 32, 16, 8, 4):
                if off >= len(r.content):
                    continue
                cand = _decode_at(r.content, off)
                if cand and any(k in cand for k in (1, 4, 6, 7, 14)):
                    return cand
        except Exception:
            pass
        return None


# ---------------------------------------------------------------- generator
class AccountGenerator:
    @classmethod
    def create_one(cls, region: str = "BD", prefix: str = "RIHAN",
                   session: Optional[requests.Session] = None,
                   custom_password: Optional[str] = None,
                   output_filename: Optional[str] = None,
                   active_mode: bool = True, callback=None) -> Optional[Dict[str, Any]]:
        api = GarenaClient(session)
        reg = (region or "BD").upper()
        release_v, game_version, server_hint, _app_ver = fetch_version_config(reg, api.session)
        lang = Config.REGION_LANG.get(reg, "en")

        for _attempt in range(2):
            password = custom_password or generate_password()

            uid = api.register_account(password, status_cb=callback)
            if not uid:
                if callback and api.last_error:
                    callback(f"[WARN] {api.last_error}")
                continue

            tok = api.grant_token(uid, password)
            if not tok:
                if callback and api.last_error:
                    callback(f"[WARN] {api.last_error}")
                continue

            open_id = tok["open_id"]
            access_token = tok["access_token"]

            client_ip = random.choice(REGIONAL_IPS.get(reg, REGIONAL_IPS["BD"]))
            device_id = f"Google|{uuid.uuid4()}"
            dev_tuple = random.choice(DEVICES)
            dev_prof = {"model": dev_tuple[0], "system_software": dev_tuple[1],
                        "gpu_renderer": dev_tuple[2], "gpu_version": dev_tuple[3]}
            _save_device_entry(uid, device_id, client_ip, dev_tuple)
            _save_device_entry(open_id, device_id, client_ip, dev_tuple)

            nick = generate_random_name(prefix)
            mreg = api.major_register(release_v, access_token, open_id, nick, reg, lang,
                                      client_ip, device_id, dev_prof, game_version, prefix=prefix)
            if not mreg:
                if callback and api.last_error:
                    callback(f"[WARN] {api.last_error}")
                continue
            nick = mreg

            res = api.major_login(access_token, open_id, release_v)
            if not res:
                if callback and api.last_error:
                    callback(f"[WARN] {api.last_error}")
                continue

            jwt_token = _first_text(res, 8)
            server_url = (_first_text(res, 10) or "").rstrip("/") or server_hint
            account_id = _first_num(res, 1)
            server_time = _first_num(res, 21) or int(time.time())
            key_b = _first_buf(res, 22)
            iv_b = _first_buf(res, 23)
            if not jwt_token:
                continue
            if reg == "IND" and ("client.ind.freefiremobile.com" in server_url
                                 or "ppmainecoonghj.com" in server_url):
                server_url = "https://clientbp.freefireind.in"

            level, exp = 1, 0
            func_addrs = "202.81.106.94:39699"
            info_addrs = "202.81.106.13:39801"
            if reg == "IND":
                func_addrs = ""
                info_addrs = ""

            if active_mode:
                ld = api.get_login_data(access_token, open_id, jwt_token, server_url, release_v,
                                        reg, lang, client_ip, device_id, dev_prof, game_version)
                if ld:
                    level = _first_num(ld, 6) or 2
                    exp = _first_num(ld, 7) or 48
                    nick = _first_text(ld, 4) or nick
                    func_addrs = _first_text(ld, 14) or func_addrs
                    info_addrs = _first_text(ld, 32) or info_addrs
                    account_id = _first_num(ld, 1) or account_id
                else:
                    level, exp = 2, 48

            record = {
                "uid": str(uid),
                "password": password,
                "account_id": str(account_id or ""),
                "name": nick,
                "nickname": nick,
                "region": reg,
                "date_created": now_str(),
                "jwt_token": jwt_token,
                "server_url": server_url,
                "functional_addrs": func_addrs,
                "informational_addrs": info_addrs,
                "access_token": access_token,
                "open_id": open_id,
                "server_time": int(server_time),
                "aes_ak": key_b.hex() if key_b else "",
                "iv_i": iv_b.hex() if iv_b else "",
                "level": level,
                "exp": exp,
                "activation": bool(active_mode),
                "activated": bool(active_mode),
                "status": "ACTIVE" if active_mode else "NON-ACTIVE",
                "password_source": "custom" if custom_password else "generated",
                "bio": None,
                "bio_status": False,
            }
            _save_account_record(record, output_filename)
            return record

        return None

    @classmethod
    def generate_batch(cls, count: int = 4, region: str = "BD", prefix: str = "RIHAN",
                       active_mode: bool = True, callback=None) -> List[Dict[str, Any]]:
        from concurrent.futures import ThreadPoolExecutor, as_completed

        results: List[Dict[str, Any]] = []
        cb_lock = threading.Lock()

        def _emit(msg: str):
            if callback:
                with cb_lock:
                    callback(msg)

        _emit(f"Initializing RIHAN {'Active' if active_mode else 'Non-Active'} Guest "
              f"Generation ({count} accounts, Region: {region})...")

        def _worker(idx: int) -> Optional[Dict[str, Any]]:
            _emit(f"[Account {idx}/{count}] Generating guest credentials ({prefix}_)...")
            acc = cls.create_one(region=region, prefix=prefix, active_mode=active_mode, callback=_emit)
            if acc:
                _emit(f"[OK] [Account {idx}/{count}] Created: {acc.get('name')} | "
                      f"UID: {acc.get('uid')} | Status: {acc.get('status')}")
                return acc
            _emit(f"[WARN] [Account {idx}/{count}] Generation failed, retrying...")
            acc2 = cls.create_one(region=region, prefix=prefix, active_mode=active_mode, callback=_emit)
            if acc2:
                _emit(f"[OK] [Account {idx}/{count}] Created: {acc2.get('name')} | UID: {acc2.get('uid')}")
                return acc2
            return None

        with ThreadPoolExecutor(max_workers=min(max(1, count), 2)) as pool:
            futures = [pool.submit(_worker, i) for i in range(1, count + 1)]
            for fut in as_completed(futures):
                try:
                    acc = fut.result()
                    if acc:
                        results.append(acc)
                except Exception:
                    pass

        _emit(f"Generated {len(results)}/{count} RIHAN accounts successfully.")
        return results


if __name__ == "__main__":
    print("=" * 60)
    print("  RIHAN BR RANK GLORY — GUEST ACCOUNT GENERATOR")
    print("=" * 60)
    out = AccountGenerator.generate_batch(count=4, region="BD", prefix="RIHAN",
                                          callback=lambda m: print(f"[*] {m}"))
    print(f"\nCompleted! Generated {len(out)} accounts.")
    for r in out:
        print(f"UID: {r['uid']} | Password: {r['password']} | Name: {r['name']}")