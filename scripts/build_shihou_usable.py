#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
石猴软件源「可用直链版」构建脚本（AltStore-v2 / SideStore / LiveContainer）

背景
----
https://repo.lxq519.xyz/appstore 是轻松签 appstore 格式，300 个应用的 downloadURL 全部被锁成空串
（lock=1，一机一码）。本脚本不改源站任何数据，而是把这些应用逐个对应到公开上游的 IPA 直链：
  - 6 个公开 AltStore 目录（laincat/AltStore、braless/soft_collections、bebound/AltGallery、
    haly0ung/AltGallery-Added、jinleishi92-ctrl/ios-source、Bakaflamemaster/ios-source 聚合源）
  - 对目录里找不到的，用 GitHub 仓库搜索 + Releases 资产补链（结果固化在 GITHUB_PICKS）

产物（SHIHOU_USABLE_OUT，默认 shihou/）
  usable-apps.json    严格 AltStore-v2 源：只收真实可下载的 .ipa / .tipa 直链，可直接添加
  usable-report.json  对应关系（每个应用用哪个上游）、未收录清单与原因

用法
  python3 scripts/build_shihou_usable.py            # 联网拉源站 + 公开目录并构建
  SHIHOU_OFFLINE=1 python3 scripts/build_shihou_usable.py   # 只做纯离线映射（不联网校验）
"""
import concurrent.futures
import datetime
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request

SITE = os.environ.get("SHIHOU_SITE", "https://repo.lxq519.xyz/appstore").strip()
OUT_DIR = os.environ.get("SHIHOU_USABLE_OUT", "shihou").strip() or "shihou"
RAW_BASE = "https://raw.githubusercontent.com/1920236254/altstore-source/main/shihou"
SOURCE_URL = RAW_BASE + "/usable-apps.json"
CHECK = os.environ.get("SHIHOU_CHECK", "1") != "0"

CATALOGS = {
    "jls": "https://raw.githubusercontent.com/jinleishi92-ctrl/ios-source/main/apps.json",
    "laincat": "https://raw.githubusercontent.com/laincat/AltStore/main/apps.json",
    "braless": "https://raw.githubusercontent.com/braless/soft_collections/main/all-apps.json",
    "altgallery": "https://raw.githubusercontent.com/bebound/AltGallery/master/all-apps.json",
    "agadded": "https://raw.githubusercontent.com/haly0ung/AltGallery-Added/master/added-apps.json",
    "baka": "https://raw.githubusercontent.com/Bakaflamemaster/ios-source/main/apps.json",
}

# 石猴名称 → 目录中的候选条目名（"来源::条目 name"），人工核对过同名/同版本/同字节大小
ALIASES = {
    "Blazify": ["baka::[影音] blazify-ios (2026-12-13)"],
    "Coop": ["baka::[系统工具] Coop-release (2026-12-26)"],
    "Dramora 果幕": ["baka::[网络工具] Dramora (2026-12-14)"],
    "Harbor": ["baka::[影音] Harbor-iOS (2026-12-27)"],
    "HuaSideload": ["baka::[系统工具] huawei-watch-sideload-ios (2026-12-21)"],
    "Klover": ["baka::[阅读] Klover-Kavita-IOS (2026-12-27)"],
    "Lily": ["baka::[影音] Lily-ios (2026-12-22)"],
    "Radar": ["baka::[网络工具] Radar-ios (2026-11-21)"],
    "抖多": ["baka::[其他] DouDuo (2026-12-25)"],
    "玻璃大王": ["baka::[其他] GlassKing (2026-12-28)"],
    "Shu": ["baka::[系统工具] Shu文件管理器_1.2.4全权限 (2023-12-14)"],
    "Lyrenne": ["baka::[影音] Lyrenne-iPad (2026-12-28)"],
    "Novelia": ["baka::[阅读] novelia-swift (2026-12-11)"],
    "Prisim": ["baka::[其他] PrisimBrowser (2026-12-17)"],
    "ApexDrama": ["baka::[影音] open-apex-drama (2026-12-26)"],
    "iPadn 新版": ["jls::iPadn"],
    "WQ Files巨魔版": ["jls::WQFiles"],
    "红果": ["jls::红果果 第三方红果"],
    "IPCCWatch": ["jls::IPCC守卫"],
    "3uFPSync": ["jls::3uFPSync-iOS"],
    "iBox": ["baka::[其他] iBox_2.1.8 (2024-10-30)"],
}

# GitHub 搜索补链（name → [owner/repo, tag, ipa url]）
GITHUB_PICKS = json.loads(r'''{"AetherPS4": ["Leviidev/AetherPS4", "v1.2", "https://github.com/Leviidev/AetherPS4/releases/download/v1.2/AetherPS4-iOS.ipa"], "Chirp": ["YouZiFeiLe/Chirp", "2026.12.6.B1-alpha", "https://github.com/YouZiFeiLe/Chirp/releases/download/2026.12.6.B1-alpha/Chirp-iOS-2026.12.6.B1-alpha.ipa"], "Chogumi": ["TouhouGO/Chogumi-iOS", "v0.3.0", "https://github.com/TouhouGO/Chogumi-iOS/releases/download/v0.3.0/Chogumi-0.3.0-Release-unsigned.ipa"], "CrossDesk Mobile": ["DDSRem-Dev/crossdesk-mobile", "v1.7.13.9", "https://github.com/DDSRem-Dev/crossdesk-mobile/releases/download/v1.7.13.9/crossdesk-mobile-ios-arm64-unsigned-v1.7.13-9-20261224.ipa"], "CyIME": ["Varusteki/cyime-ios", "v0.1.0", "https://github.com/Varusteki/cyime-ios/releases/download/v0.1.0/CyIME-unsigned.ipa"], "Dragonfly 蜻蜓": ["EventHorizonXT/Dragonfly", "v26.12.28", "https://github.com/EventHorizonXT/Dragonfly/releases/download/v26.12.28/Dragonfly-v26.12.28-ios-universal.ipa"], "EasyTier": ["EasyTier/EasyTier-iOS", "nightly", "https://github.com/EasyTier/EasyTier-iOS/releases/download/nightly/EasyTier-nightly-trollstore.ipa"], "EchoKeep": ["tony-wang1992/EchoKeep", "v1.1.1", "https://github.com/tony-wang1992/EchoKeep/releases/download/v1.1.1/EchoKeep-v1.1.1.ipa"], "HGhub": ["Kepler16f/HGhub", "v1.3.1", "https://github.com/Kepler16f/HGhub/releases/download/v1.3.1/HGhub_1.3.1_ios.ipa"], "Hoardy": ["a126800/hoardy-ios", "v1.0.1", "https://github.com/a126800/hoardy-ios/releases/download/v1.0.1/hoardy-1.0.1-unsigned.ipa"], "keneI Nest": ["pjfbdjpb5r-alt/keneI-Nest", "ios-v1.4", "https://github.com/pjfbdjpb5r-alt/keneI-Nest/releases/download/ios-v1.4/keneINest-ios-v1.4-unsigned.ipa"], "Kite Maps": ["MatteoFX1/kite-maps", "v0.9.2", "https://github.com/MatteoFX1/kite-maps/releases/download/v0.9.2/Kite.ipa"], "Koma": ["yizhimao213/koma", "v0.1.0", "https://github.com/yizhimao213/koma/releases/download/v0.1.0/Koma.ipa"], "Ksign": ["Nyasami/Ksign", "v1.6", "https://github.com/Nyasami/Ksign/releases/download/v1.6/Ksign.ipa"], "LiquidMusic": ["bain46299-creator/LiquidMusic-iOS", "v1.1.6", "https://github.com/bain46299-creator/LiquidMusic-iOS/releases/download/v1.1.6/LiquidMusic-1.1.6-unsigned.ipa"], "Local Typeless": ["hyc1743/local-typeless", "v0.1.1", "https://github.com/hyc1743/local-typeless/releases/download/v0.1.1/LocalTypeless-0.1.1-unsigned.ipa"], "LoopSign 回环签": ["kar-liang/LoopSign", "v0.3.0", "https://github.com/kar-liang/LoopSign/releases/download/v0.3.0/LoopSign-0.3.0-unsigned.ipa"], "Loxis": ["geclon/Loxis", "v1.0.0-beta.3", "https://github.com/geclon/Loxis/releases/download/v1.0.0-beta.3/Loxis.ipa"], "LumenTV": ["ItsA13c/LumenTV", "v1.0.0", "https://github.com/ItsA13c/LumenTV/releases/download/v1.0.0/LumenTV-1.0.0-unsigned.ipa"], "MIOS Flasher": ["xmgzxmgz/mios-flasher-ios", "v1.7.1", "https://github.com/xmgzxmgz/mios-flasher-ios/releases/download/v1.7.1/MiOSFlasher-1.7.1-adhoc-hotspot.ipa"], "MOTO-HUB": ["vincenzobpt/MOTO-HUB-IOS-releases", "v1.38.4", "https://github.com/vincenzobpt/MOTO-HUB-IOS-releases/releases/download/v1.38.4/MOTO-HUB-iOS.ipa"], "MTune": ["WeiDongTang/MTune-iOS", "v2.1.1-build20", "https://github.com/WeiDongTang/MTune-iOS/releases/download/v2.1.1-build20/MTune-unsigned-v2.1.1-build20.ipa"], "NinebotMirror": ["caihm98/ninebot-mirror", "v1.1.1", "https://github.com/caihm98/ninebot-mirror/releases/download/v1.1.1/NinebotMirror-1.1.1-build4-unsigned.ipa"], "OmniDive": ["dragonemprorx90/omnidive", "v1.5.1", "https://github.com/dragonemprorx90/omnidive/releases/download/v1.5.1/OmniDive.ipa"], "CarLyrics": ["ItsDavit/carlyrics", "v1.0", "https://github.com/ItsDavit/carlyrics/releases/download/v1.0/CarLyrics.ipa"], "Pexiov": ["Akina114/Pexiov-iOS", "v2.3.0", "https://github.com/Akina114/Pexiov-iOS/releases/download/v2.3.0/Pexiov-2.3.0-unsigned.ipa"], "Phonebox for iOS": ["boyjeffrey95698-lgtm/Phonebox-for-iOS", "v0.1.7", "https://github.com/boyjeffrey95698-lgtm/Phonebox-for-iOS/releases/download/v0.1.7/Phonebox-for-iOS-0.1.7-unsigned.ipa"], "Pilah": ["LeebSite/PilahApp", "v0.5.0", "https://github.com/LeebSite/PilahApp/releases/download/v0.5.0/Pilah-unsigned.ipa"], "RaccoonBuddy": ["xpeb/RaccoonBuddy", "v1.0", "https://github.com/xpeb/RaccoonBuddy/releases/download/v1.0/RaccoonBuddy.ipa"], "Aperature": ["txslicknick/aperature-ios", "v1.0.128", "https://github.com/txslicknick/aperature-ios/releases/download/v1.0.128/Aperature-iOS.ipa"], "Appwright": ["blackpaw-studio/appwright", "v1.0+59", "https://github.com/blackpaw-studio/appwright/releases/download/v1.0%2B59/Appwright-v1.0-59.ipa"], "Audion": ["dupitydumb/Audion", "v1.6.5-6", "https://github.com/dupitydumb/Audion/releases/download/v1.6.5-6/Audion-1.6.5-6-ios-unsigned.ipa"], "AutoSign Store": ["tignioj/auto-sign-store", "v1.6.0", "https://github.com/tignioj/auto-sign-store/releases/download/v1.6.0/AutoSignStore.ipa"], "DefaultNotes": ["Defaultuesr/DefaultNotes", "v2.0.0-kmp", "https://github.com/Defaultuesr/DefaultNotes/releases/download/v2.0.0-kmp/DefaultNotes-v2.0.0-unsigned.ipa"], "Elixor": ["ElixorApp/Elixor", "v1.1", "https://github.com/ElixorApp/Elixor/releases/download/v1.1/Elixor-v1.1-build812-unsigned.ipa"], "FlyEQ": ["janhurn9400/FlyEQ", "v0.9.23", "https://github.com/janhurn9400/FlyEQ/releases/download/v0.9.23/FlyEQ-0.9.23.ipa"], "FrankenMix 缝合怪": ["ianewkay-byte/frankenmix", "ios-v1.0.7", "https://github.com/ianewkay-byte/frankenmix/releases/download/ios-v1.0.7/FrankenMix.ipa"], "GitHub 商店": ["dlyuanfen/github-store-ios", "v1.2.0", "https://github.com/dlyuanfen/github-store-ios/releases/download/v1.2.0/GitHubStore.ipa"], "GitStore": ["batmanut801-sketch/GitStore", "1.0.15", "https://github.com/batmanut801-sketch/GitStore/releases/download/1.0.15/GitStore.ipa"], "GlassData": ["Tyty97299/glassdata", "v2.0.1", "https://github.com/Tyty97299/glassdata/releases/download/v2.0.1/GlassData_v2.0.1.ipa"], "Hassle Kam CN": ["Daijincy/Hassle-Kam-CN-iOS", "v1.1.7", "https://github.com/Daijincy/Hassle-Kam-CN-iOS/releases/download/v1.1.7/Hassle-Kam-CN-iOS-unsigned.ipa"], "LaunchShield": ["soci-art/LaunchShield", "v0.4.5", "https://github.com/soci-art/LaunchShield/releases/download/v0.4.5/LaunchShield-0.4.5-unsigned.ipa"], "LumiTV": ["m17y/LumiTV", "v1.2.21", "https://github.com/m17y/LumiTV/releases/download/v1.2.21/LumiTV-iOS-1.2.21-unsigned.ipa"], "Netcatty": ["wxte/Netcatty-iOS", "v0.1.0-alpha.4", "https://github.com/wxte/Netcatty-iOS/releases/download/v0.1.0-alpha.4/Netcatty-iOS-unsigned.ipa"], "Pinna": ["ZASAonSK/Pinna", "v1.12.2.1", "https://github.com/ZASAonSK/Pinna/releases/download/v1.12.2.1/Pinna.ipa"], "Proxly": ["CanMoqiu/Proxly", "v26.14.0", "https://github.com/CanMoqiu/Proxly/releases/download/v26.14.0/Proxly-iOS-26.14.ipa"], "RoleChat": ["xVanDat/RoleChat", "v1.1", "https://github.com/xVanDat/RoleChat/releases/download/v1.1/RoleChat.ipa"], "Roost": ["yescomputer/Roost", "v1.8.0", "https://github.com/yescomputer/Roost/releases/download/v1.8.0/Roost-v1.8.0-unsigned.ipa"], "RoyM音乐": ["roysion/RoyM-Music", "v2.7.0", "https://github.com/roysion/RoyM-Music/releases/download/v2.7.0/RoyM-Music-2.7.0-unsigned.ipa"], "Shazarr": ["cstaelen/shazarr", "v0.3.10", "https://github.com/cstaelen/shazarr/releases/download/v0.3.10/shazarr-unsigned.ipa"], "SideKick": ["huzaifah1530-bot/SideKick", "v0.11.0", "https://github.com/huzaifah1530-bot/SideKick/releases/download/v0.11.0/SideKick.ipa"]}''')

# 已被确认失效/不收录的条目（原因写进报告）
DEAD_NOTES = {
    "Harbor": "上游仓库 dynnx/pier-ios 已 404，目录里的 Harbor-iOS v1.7.0 链接失效",
}


# ------------------------------- 基础工具 ------------------------------- #
def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def http_get(url, timeout=30, retries=3, headers=None):
    h = {"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"}
    if headers:
        h.update(headers)
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read(), r.headers
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 + i * 1.5)
    raise RuntimeError(f"请求失败 {url}: {last}")


def slug(text):
    t = unicodedata.normalize("NFKD", str(text or ""))
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    if not t:
        return "app-" + hashlib.md5(str(text).encode("utf-8")).hexdigest()[:8]
    return t[:40]


def norm(s):
    s = str(s or "").lower()
    s = re.sub(r"^\[[^\]]*\]\s*", "", s)
    s = re.sub(r"\s*\(\d{4}[-/.]\d{1,2}([-/.]\d{1,2})?\)\s*$", "", s)
    return re.sub(r"[\s_\-·•]+", "", s)


def core(s):
    s = str(s or "")
    s = re.sub(r"^\[[^\]]*\]\s*", "", s)
    s = re.sub(r"\s*\(\d{4}[-/.]\d{1,2}([-/.]\d{1,2})?\)\s*$", "", s)
    return s.strip()


def norm_date(d):
    """把 2026-12-28 / 2026-12-28 10:00:00 / ISO 统一为 ISO-8601 Z；失败返回当前时间。"""
    s = str(d or "").strip()
    if not s:
        return now_iso()
    s = s.replace("/", "-")
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?", s)
    if not m:
        return now_iso()
    y, mo, dd = int(m.group(1)), int(m.group(2)), int(m.group(3))
    hh, mm, ss = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
    return f"{y:04d}-{mo:02d}-{dd:02d}T{hh:02d}:{mm:02d}:{ss:02d}Z"


# ------------------------------- 数据加载 ------------------------------- #
def load_catalogs(offline_dir=None):
    """返回 candidates: [{src,key,name,rec}], rec 统一为 AltStore 字段。"""
    cands = []
    base = offline_dir or os.path.dirname(os.path.abspath(__file__)) + "/../shihou-usable/cache"

    def add_list(src, apps):
        for a in apps:
            if not isinstance(a, dict):
                continue
            lt = pick_latest(a)
            if not lt.get("downloadURL"):
                continue
            rec = dict(
                name=a.get("name"), bundleIdentifier=a.get("bundleIdentifier"),
                developerName=a.get("developerName"), subtitle=a.get("subtitle"),
                localizedDescription=a.get("localizedDescription"), iconURL=a.get("iconURL"),
                tintColor=a.get("tintColor"), category=a.get("category"),
                screenshots=a.get("screenshots") or a.get("screenshotURLs") or [],
                minOSVersion=a.get("minOSVersion") or a.get("minimumOSVersion"), **lt,
            )
            cands.append({"src": src, "key": f"{src}::{a.get('name')}", "name": a.get("name"), "rec": rec})

    if offline_dir:
        for src, fn in [("jls", "jls.json"), ("laincat", "laincat.json"), ("braless", "braless.json"),
                        ("altgallery", "altgallery.json"), ("agadded", "agadded.json"), ("baka", "baka.json")]:
            p = os.path.join(offline_dir, fn)
            d = json.load(open(p, encoding="utf-8"))
            add_list(src, d["apps"] if isinstance(d, dict) else d)
        return cands

    for src, url in CATALOGS.items():
        try:
            body, _ = http_get(url, timeout=60, retries=3)
            d = json.loads(body.decode("utf-8"))
            apps = d["apps"] if isinstance(d, dict) else d
            add_list(src, apps)
            print(f"[catalog] {src}: {len(apps)} apps")
        except Exception as e:  # noqa: BLE001
            print(f"[catalog] {src} 失败: {e}", file=sys.stderr)
    return cands


def pick_latest(a):
    """把 6 种目录格式统一成 {version,date,downloadURL,size,desc}"""
    if a.get("downloadURL"):
        return dict(version=a.get("version"), date=a.get("versionDate"),
                    downloadURL=a.get("downloadURL"), size=a.get("size"),
                    desc=a.get("versionDescription") or a.get("localizedDescription"))
    vs = a.get("versions") or []
    if vs:
        v = vs[0]
        return dict(version=v.get("version"), date=v.get("date") or v.get("versionDate"),
                    downloadURL=v.get("downloadURL"), size=v.get("size"),
                    desc=v.get("localizedDescription") or v.get("description"))
    for rc in a.get("releaseChannels") or []:
        for r in rc.get("releases") or []:
            for asset in r.get("assets") or []:
                u = str(asset.get("url", ""))
                if u.lower().endswith((".ipa", ".tipa")):
                    return dict(version=r.get("version"), date=r.get("date"), downloadURL=u,
                                size=r.get("size"), desc=r.get("localizedDescription"))
    return dict(version=None, date=None, downloadURL=None, size=None, desc=None)


def fetch_shihou(offline_path=None):
    if offline_path and os.path.exists(offline_path):
        return json.load(open(offline_path, encoding="utf-8"))
    body, _ = http_get(SITE, timeout=40, retries=10)
    return json.loads(body.decode("utf-8"))


# ------------------------------- 匹配 ------------------------------- #
def choose_candidate(name, sh, bykey, idx, idx_src=None):
    cands = []
    for ak in ALIASES.get(name, []):
        src_name, _, cand_name = ak.partition("::")
        if ak in bykey:
            cands.append(bykey[ak])
        elif idx_src:
            # 同一来源里按归一化名匹配（目录条目的日期后缀会随更新变化）
            for c in idx_src.get(src_name, {}).get(norm(cand_name), []):
                cands.append(c)
    if not cands:
        for k in (norm(name), norm(core(name))):
            cands += idx.get(k, [])
    seen, uniq = set(), []
    for c in cands:
        u = c["rec"]["downloadURL"]
        if u in seen:
            continue
        seen.add(u)
        uniq.append(c)
    if not uniq:
        return None
    shv = str(sh.get("version") or "").lower().replace(" ", "")
    shsize = sh.get("size")

    def score(c):
        r = c["rec"]
        s = 0
        v = str(r.get("version") or "").lower().replace(" ", "")
        if v == shv:
            s += 4
        elif shv and (shv in v or v in shv):
            s += 2
        if r.get("size") and shsize and int(r["size"]) == int(shsize):
            s += 3
        if c["src"] in ("laincat", "braless", "altgallery", "agadded"):
            s += 2
        u = r["downloadURL"]
        host = urllib.parse.urlsplit(u).netloc
        if host == "github.com" and "/releases/download/" in u and c["src"] != "jls":
            s += 1
        if "iosqh.top" in u or "tianshio.cn" in u:
            s -= 1
        return -s

    uniq.sort(key=score)
    return uniq[0]


def check_url(url):
    """返回 (alive, content_length)。优先 HEAD。"""
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "*/*"}
    try:
        req = urllib.request.Request(url, method="HEAD", headers=headers)
        with urllib.request.urlopen(req, timeout=25) as r:
            cl = r.headers.get("Content-Length")
            return (r.status in (200, 206)), (int(cl) if cl and cl.isdigit() else None)
    except Exception:  # noqa: BLE001
        try:
            req = urllib.request.Request(url, headers={**headers, "Range": "bytes=0-0"})
            with urllib.request.urlopen(req, timeout=25) as r:
                cr = r.headers.get("Content-Range") or ""
                m = re.search(r"/(\d+)$", cr)
                return (r.status in (200, 206)), (int(m.group(1)) if m else None)
        except Exception:  # noqa: BLE001
            return False, None


# ------------------------------- 组装 ------------------------------- #
def make_versions(rec, fallback_desc):
    v = {
        "version": str(rec.get("version") or "1.0"),
        "date": norm_date(rec.get("date")),
        "localizedDescription": (rec.get("desc") or fallback_desc or "").strip() or fallback_desc,
        "downloadURL": rec["downloadURL"],
    }
    if rec.get("size"):
        try:
            v["size"] = int(rec["size"])
        except Exception:  # noqa: BLE001
            pass
    if rec.get("minOSVersion"):
        v["minOSVersion"] = str(rec["minOSVersion"])
    return v


def main():
    offline_dir = os.environ.get("SHIHOU_CATALOG_DIR") or None
    shihou_path = os.environ.get("SHIHOU_SNAPSHOT") or None
    src = fetch_shihou(shihou_path)
    apps = src.get("apps") or []
    sh_uniq = {}
    for a in apps:
        sh_uniq.setdefault(a["name"], a)
    print("石猴应用数:", len(sh_uniq))

    cands = load_catalogs(offline_dir)
    bykey = {c["key"]: c for c in cands}
    idx = {}
    idx_src = {}
    for c in cands:
        for k in {norm(c["name"]), norm(core(c["name"]))}:
            if k:
                idx.setdefault(k, []).append(c)
                idx_src.setdefault(c["src"], {}).setdefault(k, []).append(c)

    chosen = {}   # name -> entry dict
    report = {"generatedAt": now_iso(), "source": SITE, "total": len(sh_uniq),
              "resolved": [], "missing": [], "notes": DEAD_NOTES}

    for name, sh in sh_uniq.items():
        entry = None
        # 1) GitHub 补链优先（官方 Release）
        gp = GITHUB_PICKS.get(name)
        if gp:
            repo, tag, url = gp
            owner = repo.split("/")[0]
            desc = (sh.get("versionDescription") or "").strip()
            entry = {
                "name": name,
                "bundleIdentifier": f"com.shihou.{slug(name)}",
                "developerName": owner,
                "subtitle": (desc.splitlines()[0] if desc else name)[:80],
                "localizedDescription": (desc or name) + f"\n\n上游仓库：https://github.com/{repo}",
                "iconURL": f"https://github.com/{owner}.png?size=512",
                "tintColor": "#FF2A3C",
                "category": "utilities",
                "screenshots": [],
                "version": re.sub(r"^(ios-|v)", "", str(tag or "1.0")),
                "versionDate": now_iso(),
                "versionDescription": desc or name,
                "downloadURL": url,
                "size": None,
                "_src": f"github:{repo}@{tag}",
            }
        else:
            c = choose_candidate(name, sh, bykey, idx, idx_src)
            if c:
                r = c["rec"]
                desc = (r.get("localizedDescription") or r.get("desc") or sh.get("versionDescription") or name).strip()
                entry = {
                    "name": name,
                    "bundleIdentifier": r.get("bundleIdentifier") or f"com.shihou.{slug(name)}",
                    "developerName": r.get("developerName") or "石猴软件源",
                    "subtitle": (r.get("subtitle") or desc.splitlines()[0] or name)[:90],
                    "localizedDescription": desc,
                    "iconURL": r.get("iconURL") or f"https://repo.lxq519.xyz/icon/{urllib.parse.quote(name)}.png?v=0",
                    "tintColor": (r.get("tintColor") if str(r.get("tintColor") or "").startswith("#") else "#" + str(r.get("tintColor") or "FF2A3C")),
                    "category": r.get("category") or "utilities",
                    "screenshots": r.get("screenshots") or [],
                    "version": str(r.get("version") or sh.get("version") or "1.0"),
                    "versionDate": norm_date(r.get("date")),
                    "versionDescription": (r.get("desc") or desc)[:2000],
                    "downloadURL": r["downloadURL"],
                    "size": int(r["size"]) if r.get("size") else None,
                    "_src": f'{c["src"]}::{c["name"]}',
                }
        if not entry:
            report["missing"].append(name)
            continue
        chosen[name] = entry

    # 2) 直链校验（并发）
    if CHECK:
        print("校验直链:", len(chosen))
        with concurrent.futures.ThreadPoolExecutor(max_workers=12) as ex:
            futs = {ex.submit(check_url, e["downloadURL"]): n for n, e in chosen.items()}
            for f in concurrent.futures.as_completed(futs):
                n = futs[f]
                ok, cl = f.result()
                if ok:
                    if cl and not chosen[n].get("size"):
                        chosen[n]["size"] = cl
                else:
                    report["missing"].append(n)
                    report["notes"].setdefault(n, "直链无法访问（HEAD/Range 失败）")
                    chosen.pop(n, None)

    # 3) 生成 AltStore-v2 源
    out_apps = []
    used_bid = set()
    for name in sh_uniq:  # 保持石猴原顺序
        e = chosen.get(name)
        if not e:
            continue
        src_tag = e.pop("_src")
        bid = e["bundleIdentifier"]
        base, n = bid, 2
        while bid in used_bid:
            bid = f"{base}.alt{n}"; n += 1
        used_bid.add(bid)
        e["bundleIdentifier"] = bid
        v = {k: e[k] for k in ("version", "versionDate", "versionDescription", "downloadURL")}
        v["version"] = e["version"]; v["date"] = e["versionDate"]
        v["localizedDescription"] = e["versionDescription"]
        if e.get("size"):
            v["size"] = e["size"]
        # 去掉重复描述字段后写回
        e.pop("versionDescription", None); e.pop("versionDate", None)
        e["screenshots"] = e.get("screenshots") or []
        e["versions"] = [{
            "version": v["version"], "date": v["date"],
            "localizedDescription": v["localizedDescription"],
            "downloadURL": e["downloadURL"],
            **({"size": e["size"]} if e.get("size") else {}),
        }]
        out_apps.append(e)
        report["resolved"].append({"name": name, "src": src_tag, "version": v["version"], "downloadURL": e["downloadURL"]})

    source = {
        "name": "石猴软件源 · 可用直链版",
        "identifier": "com.shihou.usable.altstore",
        "subtitle": f"{len(out_apps)} / {len(sh_uniq)} 个应用可直接安装 · 公开上游直链",
        "description": (
            "把石猴软件源（https://repo.lxq519.xyz/appstore，300 个应用全部一机一码锁定）里的应用逐个"
            "对应到公开上游（GitHub Releases 等）的真实 IPA 直链后生成的 AltStore-v2 源，只收录已验证可下载的条目。\n"
            "原源站本身仍然需要解锁码；本源用公开替代上游做到「添加即可装」，收录清单与上游见 usable-report.json。"
        ),
        "iconURL": "https://repo.lxq519.xyz/logo.png",
        "website": "https://repo.lxq519.xyz/appstore",
        "tintColor": "#FF2A3C",
        "featuredApps": [],
        "news": [],
        "sourceURL": SOURCE_URL,
        "apps": out_apps,
    }
    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, "usable-apps.json"), "w", encoding="utf-8") as f:
        json.dump(source, f, ensure_ascii=False, separators=(",", ":"))
    report["included"] = len(out_apps)
    report["missingCount"] = len(report["missing"])
    with open(os.path.join(OUT_DIR, "usable-report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print(f"输出 {os.path.join(OUT_DIR, 'usable-apps.json')}: {len(out_apps)} 个应用；未收录 {len(report['missing'])}")


if __name__ == "__main__":
    main()
