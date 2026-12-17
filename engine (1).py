# -*- coding: utf-8 -*-
"""Free Fire BR Rank engine: login, gateway, squad, UDP match, guild sync."""
import asyncio
import json
import os
import random
import socket
import ssl
import struct
import time
from typing import Dict, List, Optional, Tuple

import aiohttp
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad

import config
import guest_generator
import infoClan_pb2
import JXEFF_pb2

AES_KEY = bytes([89, 103, 38, 116, 99, 37, 68, 69, 117, 104, 54, 37, 90, 99, 94, 56])
AES_IV = bytes([54, 111, 121, 90, 68, 114, 50, 50, 69, 51, 121, 99, 104, 106, 77, 37])
HEX_KEY = "2ee44819e9b4598845141067b281621874d0d5d7af9d8f7e00c1e54715b7d1e3"

BR_MODE_ID, BR_MAP_ID = 1, 1
MAX_CONCURRENT_MATCHES = 0
MATCH_IDLE_TIMEOUT = 60.0
MATCH_SEARCH_TIMEOUT = 45.0
TOKEN_CACHE_TTL = 21600

state = None
_team_states: Dict[str, dict] = {"default": {"lock": asyncio.Lock(), "peers": {}, "leader": None}}
_match_tasks: Dict[str, List[asyncio.Task]] = {}
_guild_cache: Dict[str, Tuple[float, dict]] = {}
_guild_ttl = 8.0
_cache_path = "token_cache.json"
_cache_memo: dict = {}
_cache_memo_ts = 0.0
_http: Optional[aiohttp.ClientSession] = None


def set_state(s):
    global state
    state = s


def set_cache_path(p: str):
    global _cache_path
    _cache_path = p


# ---------------------------------------------------------------- primitives
def encode_varint(n: int) -> bytes:
    if n < 0:
        return b""
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)


def decode_varint(data: bytes, off: int) -> Tuple[Optional[int], int]:
    val, shift = 0, 0
    while off < len(data):
        b = data[off]
        off += 1
        val |= (b & 0x7F) << shift
        if not b & 0x80:
            return val, off
        shift += 7
        if shift > 64:
            return None, off
    return None, off


def decode_proto(data: bytes) -> dict:
    out, off = {}, 0
    while off < len(data):
        tag, off = decode_varint(data, off)
        if tag is None:
            break
        fn, wt = str(tag >> 3), tag & 7
        if wt == 0:
            v, off = decode_varint(data, off)
            out[fn] = {"type": "int", "data": v}
        elif wt == 2:
            ln, off = decode_varint(data, off)
            if ln is None or off + ln > len(data):
                break
            raw = data[off:off + ln]
            off += ln
            try:
                out[fn] = {"type": "str", "data": raw.decode("utf-8")}
            except Exception:
                out[fn] = {"type": "bytes", "data": raw}
        elif wt == 1:
            off += 8
        elif wt == 5:
            off += 4
        else:
            break
    return out


def create_proto(fields: Dict) -> bytes:
    buf = bytearray()
    for fn_raw, value in fields.items():
        fn = int(fn_raw)
        if isinstance(value, int):
            buf += encode_varint((fn << 3) | 0) + encode_varint(value)
        elif isinstance(value, str):
            enc = value.encode()
            buf += encode_varint((fn << 3) | 2) + encode_varint(len(enc)) + enc
        elif isinstance(value, (bytes, bytearray)):
            buf += encode_varint((fn << 3) | 2) + encode_varint(len(value)) + value
        elif isinstance(value, dict):
            sub = create_proto(value)
            buf += encode_varint((fn << 3) | 2) + encode_varint(len(sub)) + sub
        elif isinstance(value, list):
            for item in value:
                sub = create_proto(item)
                buf += encode_varint((fn << 3) | 2) + encode_varint(len(sub)) + sub
    return bytes(buf)


def _key(k) -> bytes:
    return k if isinstance(k, (bytes, bytearray)) and len(k) == 16 else AES_KEY


def _iv(v) -> bytes:
    return v if isinstance(v, (bytes, bytearray)) and len(v) == 16 else AES_IV


async def aes_encrypt(payload: bytes, key, iv) -> bytes:
    return AES.new(_key(key), AES.MODE_CBC, _iv(iv)).encrypt(pad(payload, AES.block_size))


def create_packet(hex_plain: str, prefix: str, key, iv) -> bytes:
    enc = AES.new(_key(key), AES.MODE_CBC, _iv(iv)).encrypt(
        pad(bytes.fromhex(hex_plain), AES.block_size)).hex()
    ln = hex(len(enc) // 2)[2:]
    ln = ln if len(ln) > 1 else "0" + ln
    return bytes.fromhex(prefix + "0" * (8 - len(ln)) + ln + enc)


async def tcp_startup(account_id, token, server_time, key, iv, region="BD") -> str:
    uid_hex = f"{int(account_id):016x}"
    ts_hex = f"{int(server_time):08x}"
    enc = (await aes_encrypt(token.encode(), key, iv)).hex()
    reg = str(region or "BD").upper()
    pfx = "7219" if reg in ("BD", "ID") else ("7214" if reg == "IND" else "7215")
    return f"{pfx}{uid_hex}{ts_hex}00000000{len(enc) // 2:08x}{enc}"


def keepalive(region="BD") -> bytes:
    reg = str(region or "BD").upper()
    return bytes.fromhex("0219" if reg in ("BD", "ID") else ("0214" if reg == "IND" else "0215"))


def sq_prefix(region="BD") -> str:
    reg = str(region or "BD").upper()
    return "0514" if reg == "IND" else ("0519" if reg == "BD" else "0515")


_BRR_14_1 = ("08FBA33B0522052002041B0222220007000C00010004000547E265AE1080779546762514110104076f"
             "a2e8770e748c3f6a68ed75000000ff08080500cacfa16d")
_BRR_14_3 = "0107090a0b120f19202729"
_BRR_14_7 = "1002"
_BRR_14_11 = "0362625351"


def _ver() -> str:
    return config.CLIENT_VERSION


def pkt_create_team(key, iv, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 1, 2: {
        2: b"\x01", 3: 1, 4: 3, 5: "en",
        8: [{1: "IDC2", 3: reg}, {1: "IDC3", 3: reg}, {1: "IDC1", 3: reg}],
        9: 2, 10: bytes.fromhex("01090a0b1219202729"), 11: 1, 13: 1,
        14: {1: _BRR_14_1, 2: 181, 3: bytes.fromhex(_BRR_14_3), 4: "vYY]",
             6: 12, 7: bytes.fromhex(_BRR_14_7), 8: _ver(), 9: 6, 10: 1,
             11: b"\x03" + _BRR_14_11.encode()},
        19: 329, 21: bytes.fromhex("374f521955"),
        24: [{1: 3, 2: 394}, {1: 4, 2: 391}, {1: 5, 2: 192}, {1: 29, 2: 204},
             {1: 22, 2: 120}, {1: 14, 2: 175}, {1: 21}],
    }}
    return create_packet(create_proto(fields).hex(), sq_prefix(reg), key, iv)


def pkt_join_match(account_id, group_id, key, iv, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    fields = {1: 4, 2: {
        1: int(account_id), 3: int(account_id),
        4: bytes.fromhex("0107090a0b120f19202729"), 8: 1,
        9: {1: _BRR_14_1, 2: 235, 3: {14: 80, 11: 86}, 4: "{Y\\R", 6: 13, 7: {2: 4},
            8: _ver(), 9: 2, 10: 1, 11: "0362625351"},
        10: str(group_id), 11: {1: "IDC3", 2: 107, 3: reg}, 13: "en",
        16: "374f5219", 20: {1: 21}, 23: "a_6534489873065906362",
        24: "https://dl-sg-production.freefiremobile.com/", 27: {1: 2, 2: 4},
    }}
    return create_packet(create_proto(fields).hex(), sq_prefix(reg), key, iv)


def pkt_start_match(account_id, key, iv, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    return create_packet(create_proto(
        {1: 9, 2: {1: int(account_id), 7: {1: "IDC3", 2: 410, 3: reg}}}).hex(),
        sq_prefix(reg), key, iv)


def pkt_invite(uid, key, iv, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    return create_packet(create_proto(
        {1: 2, 2: {1: int(uid), 3: {1: "IDC1", 2: 500, 3: reg}}}).hex(),
        sq_prefix(reg), key, iv)


def pkt_accept(uid, group_id, key, iv, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    return create_packet(create_proto(
        {1: 3, 2: {1: int(uid), 2: str(group_id), 3: {1: "IDC1", 2: 500, 3: reg}}}).hex(),
        sq_prefix(reg), key, iv)


def pkt_ready(uid, key, iv, region="BD") -> bytes:
    reg = str(region or "BD").upper()
    return create_packet(create_proto(
        {1: 5, 2: {1: int(uid), 2: 1, 3: {1: "IDC1", 2: 500, 3: reg}}}).hex(),
        sq_prefix(reg), key, iv)


BR_HEX = (
    "080112ac0d0a0101100f3a0a0a04494443311a0242443a0a0a04494443321a0242443a0a0a04494443331a024244"
    "40064a0901090a0b1219202729580162bd0c0a800130384642413333423433323244433232303230333230303132"
    "32323130303031303038453030303330303841303032344235383634394234313330324437423434363736323531"
    "34303030313034303765306130643834383065373438633366366161303439643430303030303066663038306130"
    "353031636163666131366410c6011ab9037e585c541303054d51000b5c545102560057050309525a085207085303"
    "0057550101545600000b051204014f7d5c4045491a051d04191009034c01567c77025a6842627e7a63494477675b"
    "79770e7708647b007c7c081302447b5d635174567c4f7f677f76565074744c5a7b515c5a5b515063450812535f5d"
    "4c1e63791d754541044c646a6640014346504b594564134b7849470b6c7e7d5b466a1e46090d1104024908595078"
    "5761007e7e45067e410f5e0066567e427f520502734b000c130a494502601c5362621e6a0b71426f5a405343795a"
    "49197b1a5a4840790c13034c197349517642174051597f5c6f4342435e5a030008644a05435c790e1b084c606973"
    "791e40646217505d687b484c7f707a185269057943400005081302004d0700640a007370405d714943584261057a"
    "6655016c70797c6a7f7c0c16034f701a015563610475431b015e0558670553401a5a037413771b66000f16054956"
    "4a7f50477b697304606c0541696876046346561e464a047f74750c1300054d447705135059437e5579435e65674a"
    "434500074a7b0240597c4f700d12054e5a4746597b5e5f5b704250405c1e64745041537b61451a08616a44052204"
    "7b5f5d5d300c3a1a1101404b4202020201041511647b7163746e7c5b57725d5550534207312e3133322e39480650"
    "015ab1050362625351"
)


async def send_br_search(region, writer, key, iv):
    packet = bytes.fromhex(BR_HEX)
    try:
        pb = JXEFF_pb2.StartMatch()
        pb.ParseFromString(packet)
        for r in pb.main.region_list:
            r.region = region
        pb.main.client_version.remote_version = _ver()
        packet = pb.SerializeToString()
    except Exception:
        pass
    enc = (await aes_encrypt(packet, key, iv)).hex()
    ln = hex(len(enc) // 2)[2:]
    ln = ln if len(ln) > 1 else "0" + ln
    reg = str(region or "BD").upper()
    pfx = "0319" if reg == "BD" else ("0314" if reg == "IND" else "0315")
    writer.write(bytes.fromhex(pfx + "0" * (8 - len(ln)) + ln + enc))
    await writer.drain()
    state.log(f"[SEARCH] BR search dispatched ({reg})", "info")


# ------------------------------------------------------------------ UDP / TEA
async def uleb(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | 0x80 if n else b)
        if not n:
            return bytes(out)


async def tea_enc(v0, v1, k0, k1, k2, k3):
    d, s, M = 0x9E3779B9, 0, 0xFFFFFFFF
    for _ in range(32):
        s = (s + d) & M
        v0 = (v0 + ((((v1 << 4) & M) + k0) ^ ((v1 + s) & M) ^ (((v1 >> 5) & M) + k1))) & M
        v1 = (v1 + ((((v0 << 4) & M) + k2) ^ ((v0 + s) & M) ^ (((v0 >> 5) & M) + k3))) & M
    return v0, v1


async def tea_cbc(padded: bytes, key: bytes) -> bytes:
    kb = key if len(key) >= 16 else AES_KEY
    k = struct.unpack(">4I", kb[:16])
    out, iv0, iv1 = bytearray(), 0, 0
    for i in range(0, len(padded), 8):
        v0, v1 = struct.unpack(">2I", padded[i:i + 8])
        v0 ^= iv0
        v1 ^= iv1
        e0, e1 = await tea_enc(v0, v1, *k)
        out += struct.pack(">2I", e0, e1)
        iv0, iv1 = e0, e1
    return bytes(out)


async def crc7(crc: int, buf: bytes) -> int:
    for b in buf:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0x8C if crc & 1 else crc >> 1
    return crc & 0x7F


async def sv_frame(msg_key, so, cmd, oid, flags, content, key) -> bytes:
    hdr = bytearray([msg_key, 0, cmd & 0xFF, (cmd >> 8) & 0xFF, oid & 0xFF, flags & 0xFF])
    hdr += bytes([len(content) & 0xFF, (len(content) >> 8) & 0xFF])
    raw = bytes(hdr) + content
    p = (8 - len(raw) % 8) % 8
    if p:
        raw += bytes([p] * p)
    body = await tea_cbc(raw, key)
    pkt = bytearray([0x5A, 0, len(body) & 0xFF, (len(body) >> 8) & 0xFF]) + body
    pkt[1] = await crc7(0, pkt[2:])
    return bytes(pkt)


async def build_startup(token, udp_key, match_code, account_id, block_val,
                        server_ip, region, access_token=""):
    key_b = bytes.fromhex(udp_key)
    code = [int(c) for c in str(match_code) if c.isdigit()] or [3, 0, 1, 4, 2]
    t_jwt, s_jwt = token[:660], token[660:]
    eth, esh = t_jwt.encode(), s_jwt.encode()
    reg = str(region or "BD").upper()

    csoversea = bytes.fromhex(
        "ca0163736f7665727365612e7374726f6e67686f6c642e66726565666972656d6f62696c652e636f6d"
        "3b302e302e302e303b33342e3132362e37362e34353b33342e38372e3137372e31343b33342e38372e"
        "3137302e3233303b33352e3138352e3138332e35370000000000000100000000000000000000000001"
        "0000ae0600000100000000030200e4fbd3e4b0bea5df110200")
    mid = bytes.fromhex("0000000001000102030101") + await uleb(len(reg)) + reg.encode()
    mid += bytes.fromhex("0001030001000004")
    mid += await uleb(len(_ver())) + _ver().encode()
    mid += await uleb(10) + b"2019121229"
    mid += csoversea
    ip = (server_ip or "0.0.0.0").split(":")[0]
    mid += await uleb(len(ip)) + ip.encode()
    if access_token:
        mid += await uleb(len(access_token)) + access_token.encode()
    mid += await uleb(len(esh)) + esh

    acc = int(account_id) if str(account_id).isdigit() else 0
    blk = int(block_val) if str(block_val).isdigit() else 0
    tg = (await uleb(acc) + await uleb(blk) + await uleb(1) + await uleb(BR_MODE_ID)
          + await uleb(blk) + await uleb(BR_MAP_ID) + mid)

    hello = await sv_frame(0x5B, 0, 1, 0, 0, f"{account_id}_2585".encode(), key_b)
    process = await sv_frame(0x5E, 2, 447, 0, 1, await uleb(len(eth)) + eth, key_b)
    loading = await sv_frame(0x5A, 2, 448, 1, 1, tg, key_b)
    return process.hex(), loading.hex(), hello.hex()


async def play_game(server, thunder, sharma, hello, udp_key, account_id,
                    region, key, iv, idx):
    uid = str(account_id)
    key_b = bytes.fromhex(udp_key)
    stop = asyncio.Event()
    sock = None
    done = False
    t0 = time.time()
    try:
        host, port = server.rsplit(":", 1)
        rip = await resolve(host)
        loop = asyncio.get_running_loop()
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("0.0.0.0", 0))
        except Exception:
            pass
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 262144)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 262144)
        sock.setblocking(False)
        addr = (rip, int(port))

        await loop.sock_sendto(sock, bytes.fromhex(hello), addr)
        await asyncio.sleep(0.3)
        await loop.sock_sendto(sock, bytes.fromhex(thunder), addr)
        await asyncio.sleep(0.2)
        await loop.sock_sendto(sock, bytes.fromhex(sharma), addr)
        state.log(f"[MATCH #{idx}] handshake + startup -> {server}", "success")

        async def ping():
            while not stop.is_set():
                try:
                    await loop.sock_sendto(
                        sock, await sv_frame(0x6D, 0, 1, 0, 0, b"\x01", key_b), addr)
                except Exception:
                    pass
                await asyncio.sleep(3.0)

        async def fire():
            while not stop.is_set():
                await asyncio.sleep(random.uniform(2.0, 4.0))
                try:
                    await loop.sock_sendto(
                        sock, await sv_frame(0x68, 0, 104, 0, 0, b"\x01\x00", key_b), addr)
                except Exception:
                    pass

        pt, ft = asyncio.create_task(ping()), asyncio.create_task(fire())
        last = time.time()
        while time.time() - t0 < 1500:
            if state.is_paused(uid):
                break
            try:
                resp, _ = await asyncio.wait_for(loop.sock_recvfrom(sock, 65535), 2.0)
                if resp:
                    last = time.time()
                    if len(resp) >= 4:
                        cmd = resp[2] | (resp[3] << 8)
                        if cmd in (103, 107):
                            state.log(f"[MATCH #{idx}] server finished (cmd {cmd})", "success")
                            done = True
                            break
            except asyncio.TimeoutError:
                if time.time() - last > MATCH_IDLE_TIMEOUT:
                    state.log(f"[MATCH #{idx}] idle-complete", "success")
                    done = True
                    break
            except Exception:
                await asyncio.sleep(0.5)
        stop.set()
        pt.cancel()
        ft.cancel()
    except Exception as e:
        state.log(f"[MATCH #{idx}] error: {e}", "error")
    finally:
        stop.set()
        if sock:
            sock.close()
        if done:
            state.increment_match(uid)
        state.update_status(uid, "ONLINE")


async def resolve(host: str) -> str:
    try:
        socket.inet_aton(host)
        return host
    except Exception:
        pass
    try:
        info = await asyncio.wait_for(
            asyncio.get_running_loop().getaddrinfo(host, None, family=socket.AF_INET), 2.0)
        if info:
            return info[0][4][0]
    except Exception:
        pass
    return host


def http() -> aiohttp.ClientSession:
    global _http
    if _http is None or _http.closed:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        _http = aiohttp.ClientSession(
            connector=aiohttp.TCPConnector(family=socket.AF_INET, ssl=ctx),
            timeout=aiohttp.ClientTimeout(total=12))
    return _http


# ---------------------------------------------------------------- token cache
def _load_cache() -> dict:
    global _cache_memo, _cache_memo_ts
    if _cache_memo and time.time() - _cache_memo_ts < 60:
        return _cache_memo
    try:
        with open(_cache_path, encoding="utf-8") as f:
            _cache_memo = json.load(f)
            _cache_memo_ts = time.time()
    except Exception:
        _cache_memo = {}
    return _cache_memo


def _save_cache(c: dict):
    global _cache_memo, _cache_memo_ts
    _cache_memo, _cache_memo_ts = c, time.time()
    try:
        tmp = _cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(c, f, separators=(",", ":"))
        os.replace(tmp, _cache_path)
    except Exception:
        pass


def cache_get(uid) -> Optional[dict]:
    e = _load_cache().get(str(uid))
    if not e:
        return None
    if time.time() - float(e.get("cached_at") or 0) > TOKEN_CACHE_TTL:
        cache_invalidate(uid)
        return None
    for f in ("aes_ak", "iv_i"):
        if isinstance(e.get(f), str) and e[f]:
            try:
                e[f] = bytes.fromhex(e[f])
            except Exception:
                e[f] = AES_KEY if f == "aes_ak" else AES_IV
    return e


def cache_set(uid, data: dict):
    c = _load_cache()
    e = dict(data)
    e["cached_at"] = time.time()
    for f in ("aes_ak", "iv_i"):
        if isinstance(e.get(f), (bytes, bytearray)):
            e[f] = bytes(e[f]).hex()
    c[str(uid)] = e
    _save_cache(c)


def cache_invalidate(uid):
    c = _load_cache()
    if str(uid) in c:
        del c[str(uid)]
        _save_cache(c)


# ---------------------------------------------------------------------- login
_ban_codes = {1013, 1014, 1015, 10013, 10014, 10015, 4026531857}
_ban_words = ("ban", "suspend", "frozen", "freeze", "terminated", "block",
              "disabled", "restricted")


def _extract_key_iv(raw: bytes, off: int) -> Tuple[bytes, bytes]:
    try:
        buf, pos, fields = raw[off:], 0, {}
        while pos < len(buf):
            tag, pos = decode_varint(buf, pos)
            if tag is None:
                break
            fn, wt = tag >> 3, tag & 7
            if wt == 0:
                _, pos = decode_varint(buf, pos)
            elif wt == 2:
                ln, pos = decode_varint(buf, pos)
                if ln is None or pos + ln > len(buf):
                    break
                fields[fn] = buf[pos:pos + ln]
                pos += ln
            elif wt == 1:
                pos += 8
            elif wt == 5:
                pos += 4
            else:
                break
        for kf, vf in ((22, 23), (24, 25), (6, 7)):
            k, v = fields.get(kf), fields.get(vf)
            if isinstance(k, bytes) and len(k) == 16 and isinstance(v, bytes) and len(v) == 16:
                return k, v
    except Exception:
        pass
    return AES_KEY, AES_IV


async def process_account(uid: str, password: str, region: str):
    cached = cache_get(uid)
    if cached:
        return cached

    cfg = await config.version_config(region)
    release, cver, login_url = cfg["release"], cfg["client"], cfg["server_url"]
    dev = guest_generator.device_for(uid)

    grant = {
        "uid": str(uid), "password": password, "response_type": "token",
        "client_type": "2", "client_secret": HEX_KEY, "client_id": "100067",
    }
    hdrs = {
        "Host": "100067.connect.garena.com",
        "User-Agent": f"GarenaMSDK/4.0.44(Android 13;bn;BD;app {cver} 2019121229;)",
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept-Encoding": "gzip, deflate, br", "Connection": "close",
    }
    open_id = access_token = None
    platform = 4
    for attempt in range(4):
        try:
            async with http().post(
                "https://100067.connect.garena.com/oauth/guest/token/grant",
                headers=hdrs, data=grant) as r:
                if r.status == 403:
                    return "BANNED"
                if r.status == 200:
                    j = await r.json(content_type=None)
                    open_id, access_token = j.get("open_id"), j.get("access_token")
                    platform = j.get("platform", 4)
                    if open_id and access_token:
                        break
                    ec = j.get("error_code") or j.get("code")
                    em = str(j.get("error_message") or j.get("msg") or "").lower()
                    if ec in _ban_codes or any(w in em for w in _ban_words):
                        return "BANNED"
                if r.status == 429:
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
        except Exception:
            pass
        await asyncio.sleep(0.4)
    if not (open_id and access_token):
        return None

    major, logind = guest_generator.login_payloads(
        access_token, open_id, platform, cver, region=region,
        client_ip=dev["client_ip"], device_id=dev["unique_device_id"],
        sign=cfg["sign"])

    hh = {
        "Host": "loginbp.ppmainecoonghj.com", "Accept": "*/*",
        "Accept-Encoding": "deflate, gzip", "Authorization": "Bearer ",
        "Content-Type": "application/x-www-form-urlencoded",
        "ReleaseVersion": release,
        "User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
        "X-GA": "v1 1", "X-GA-SV": str(int(time.time())),
        "X-Unity-Version": "2018.4.12f1",
    }
    raw = b""
    best, best_score, best_off = None, -1, 0
    try:
        async with http().post(f"{login_url.rstrip('/')}/MajorLogin",
                               headers=hh, data=major) as r:
            if r.status != 200:
                return None
            raw = await r.read()
            low = raw.decode("latin1", "ignore").lower()
            if "protection bypass" in low or "account banned" in low:
                return "BANNED"
    except Exception:
        return None

    for off in (0, 64, 48, 32, 80, 16, 128, 8, 96, 60, 56, 40, 24, 20):
        if off >= len(raw):
            continue
        cand = decode_proto(raw[off:])
        if not cand:
            continue
        keys = set(cand)
        score = len(cand) + (100 if "8" in keys else 0) + (50 if "10" in keys else 0)
        if score > best_score:
            best, best_score, best_off = cand, score, off
        if "8" in keys and "10" in keys:
            break
    if not best or "8" not in best:
        return None

    def g(d, k):
        v = d.get(str(k))
        return v.get("data") if isinstance(v, dict) else None

    token = g(best, 8)
    if not token:
        return None
    ak, iv = _extract_key_iv(raw, best_off)
    server_url = config.normalize_url(g(best, 10), region)
    account_id = g(best, 1) or uid
    srv_time = g(best, 21)

    nick, level, exp = f"RIHAN_{str(uid)[-4:]}", 2, 48
    func, info = (("", "") if str(region).upper() == "IND"
                  else ("202.81.106.94:39699", "202.81.106.13:39801"))
    try:
        lh = dict(hh)
        lh["Host"] = server_url.replace("https://", "").replace("http://", "").split("/")[0]
        lh["Authorization"] = f"Bearer {token}"
        async with http().post(f"{server_url}/GetLoginData", headers=lh, data=logind) as r:
            if r.status == 200:
                ld = decode_proto(await r.read())
                nick = g(ld, 4) or nick
                level = int(g(ld, 6) or level)
                exp = int(g(ld, 7) or exp)
                func = g(ld, 14) or func
                info = g(ld, 32) or info
                account_id = g(ld, 1) or account_id
    except Exception:
        pass

    data = {
        "uid": str(uid), "password": password, "account_id": str(account_id),
        "nickname": nick, "region": str(region).upper(), "level": level, "exp": exp,
        "token": token, "server_url": server_url, "functional_addrs": func,
        "informational_addrs": info, "access_token": access_token,
        "aes_ak": ak, "iv_i": iv,
        "server_time": int(srv_time) if str(srv_time or "").isdigit() else int(time.time()),
    }
    cache_set(uid, data)
    return data