# -*- coding: utf-8 -*-
"""Version + region config. Live-resolved, cached, OB56-safe fallback."""
import asyncio
import re
import time

import requests
import urllib3

urllib3.disable_warnings()

# ---- OB56 baseline (fallback when the live endpoint is unreachable) ----
RELEASE_VERSION = "OB56"
CLIENT_VERSION = "1.134.21"
VERCFG_SIGN = "1.ca0297f5195a4bdf"
APP_VERSION_FLOOR = (1, 134, 1)

VER_URL = "https://version.ggwhitehawk.com/live/ver.php"
DEFAULT_LOGIN_URL = "https://loginbp.ppmainecoonghj.com/"
DEFAULT_GOP_URL = "https://ffmconnect.ppmainecoonghj.com"

REGION_LANG = {
    "ME": "ar", "IND": "hi", "ID": "id", "VN": "vi", "TH": "th", "BD": "bn",
    "PK": "ur", "TW": "zh", "RU": "ru", "SAC": "es", "BR": "pt", "NA": "en",
    "SG": "en", "US": "en",
}

REGION_CLIENT_URLS = {
    "IND": "https://clientbp.freefireind.in",
    "BR": "https://client.us.freefiremobile.com",
    "US": "https://client.us.freefiremobile.com",
    "NA": "https://client.us.freefiremobile.com",
    "SAC": "https://client.us.freefiremobile.com",
}

_CACHE = {}
_TTL = 600.0


def client_url(region: str = "BD") -> str:
    return REGION_CLIENT_URLS.get(str(region or "BD").upper(),
                                  "https://clientbp.ppmainecoonghj.com")


def normalize_url(url, region: str = "BD") -> str:
    reg = str(region or "BD").upper()
    u = str(url or "").strip().rstrip("/")
    if reg == "IND" and (not u or "client.ind.freefiremobile.com" in u
                         or "ppmainecoonghj.com" in u):
        return "https://clientbp.freefireind.in"
    return u or client_url(reg)


def _store_version(pkg: str):
    try:
        r = requests.get(
            f"https://play.google.com/store/apps/details?id={pkg}&hl=en&gl=US",
            headers={"User-Agent": "Mozilla/5.0"}, timeout=4, verify=False)
        if r.status_code == 200:
            hits = re.findall(r'\[\[\["(\d+\.\d+\.\d+)"\]\]\]', r.text)
            if hits:
                best = max(hits, key=lambda v: tuple(int(x) for x in v.split(".")))
                if tuple(int(x) for x in best.split(".")) >= APP_VERSION_FLOOR:
                    return best
    except Exception:
        pass
    return None


def _fetch_sync(region: str) -> dict:
    reg = str(region or "BD").upper()
    pkg = "com.dts.freefiremax" if reg == "IND" else "com.dts.freefireth"
    app_ver = _store_version(pkg) or CLIENT_VERSION

    data = {
        "release": RELEASE_VERSION, "client": CLIENT_VERSION,
        "server_url": DEFAULT_LOGIN_URL, "sign": VERCFG_SIGN,
        "gop": DEFAULT_GOP_URL, "app_version": app_ver,
    }
    try:
        r = requests.get(VER_URL, params={
            "version": app_ver, "lang": REGION_LANG.get(reg, "en"),
            "device": "android", "channel": "android", "appstore": "googleplay",
            "region": reg, "whitelist_version": "1.3.0",
            "whitelist_sp_version": "1.0.0",
        }, timeout=6, verify=False)
        if r.status_code == 200:
            j = r.json()
            gops = [u.strip() for u in str(j.get("gop_url") or "").split(";") if u.strip()]
            data.update({
                "release": j.get("latest_release_version") or RELEASE_VERSION,
                "client": j.get("remote_version") or CLIENT_VERSION,
                "server_url": j.get("server_url") or DEFAULT_LOGIN_URL,
                "sign": j.get("vercfg_sign") or VERCFG_SIGN,
                "gop": gops[0] if gops else DEFAULT_GOP_URL,
            })
    except Exception:
        pass

    try:
        if tuple(int(x) for x in str(data["client"]).split(".")) < APP_VERSION_FLOOR:
            data["client"] = CLIENT_VERSION
    except Exception:
        data["client"] = CLIENT_VERSION
    return data


async def version_config(region: str = "BD") -> dict:
    reg = str(region or "BD").upper()
    hit = _CACHE.get(reg)
    if hit and (time.time() - hit[1]) < _TTL:
        return hit[0]
    data = await asyncio.to_thread(_fetch_sync, reg)
    _CACHE[reg] = (data, time.time())
    return data