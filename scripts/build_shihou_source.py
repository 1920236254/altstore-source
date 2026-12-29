#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
石猴软件源 (https://repo.lxq519.xyz/appstore) → AltStore-v2 / LiveContainer apps.json

一、源站原生格式（轻松签 / 全能签 appstore JSON，实测 2026-12-29）
    {
      name, message, identifier, sourceURL, sourceicon, payURL, unlockURL,
      apps: [
        { name, type, version, versionDate, versionDescription, lock,
          downloadURL, isLanZouCloud, iconURL, tintColor, size }
      ]
    }
    type: 0 = 应用 / 游戏 / 工具（IPA），1 = 插件 / 越狱工具 / dylib / deb 等
    lock: "1" = 一机一码锁定，公共请求下 downloadURL 恒为空串

二、解锁协议（ESign / 轻松签兼容；OpenESign 的 SourceService 同款）
    1. 已解锁设备拉源：GET <sourceURL>?udid=<设备UDID>  → downloadURL 才会下发
    2. 兑换解锁码：     POST <unlockURL>
                        Content-Type: application/x-www-form-urlencoded
                        udid=<UDID>&code=<解锁码>&identifier=<源 identifier>

三、本脚本产物（输出目录 SHIHOU_OUT，默认 shihou/）
    all-apps.json     全量 AltStore 风格目录：按应用名合并历史版本（309 条 → 300 个应用）
    apps.json         严格 AltStore-v2 源：只收带有效 IPA 直链（.ipa/.tipa）的条目。
                      当前公共源全部锁定 → apps 为空；配置 SHIHOU_UDID 解锁后自动补齐。
    source.json       apps.json 的别名
    locked-apps.json  当前没有有效 IPA 直链（一机一码锁定 / 非 IPA）的条目清单

四、环境变量
    SHIHOU_SITE   源地址（默认 https://repo.lxq519.xyz/appstore）
    SHIHOU_UDID   已解锁设备的 UDID：带上后请求 ?udid=，源站会下发直链
    SHIHOU_CODE   解锁码（可选）：先 POST unlockURL 绑定 UDID，再带 UDID 拉取
    SHIHOU_OUT    输出目录（默认 shihou）
"""
import datetime
import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

SITE = os.environ.get("SHIHOU_SITE", "https://repo.lxq519.xyz/appstore").strip()
UDID = os.environ.get("SHIHOU_UDID", "").strip()
CODE = os.environ.get("SHIHOU_CODE", "").strip()
OUT_DIR = os.environ.get("SHIHOU_OUT", "shihou").strip() or "shihou"

UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
RAW_BASE = "https://raw.githubusercontent.com/1920236254/altstore-source/main/shihou"
CATEGORY = {0: "utilities", 1: "developer tools"}


# --------------------------------------------------------------------------- #
# HTTP（源站经 Cloudflare → envoy，偶发 503，必须重试）
# --------------------------------------------------------------------------- #
def http_bytes(url, data=None, headers=None, timeout=30, retries=12):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if headers:
        h.update(headers)
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers=h)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(min(2 + attempt, 6))
    raise RuntimeError(f"请求失败 {url}: {last}")


def add_query(url, key, value):
    parts = urllib.parse.urlsplit(url)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
         if k != key]
    q.append((key, value))
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path,
                                    urllib.parse.urlencode(q), parts.fragment))


def fetch_source():
    """拉取原生 appstore JSON；配置了 SHIHOU_CODE / SHIHOU_UDID 时先兑换再带 UDID 拉取。"""
    data = json.loads(http_bytes(SITE).decode("utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("apps"), list):
        raise RuntimeError(f"{SITE} 返回的不是 appstore 源 JSON: {str(data)[:200]}")

    if CODE and UDID:
        unlock_url = data.get("unlockURL") or data.get("sourceURL") or SITE
        ident = data.get("identifier") or ""
        body = urllib.parse.urlencode(
            {"udid": UDID, "code": CODE, "identifier": ident}).encode("utf-8")
        try:
            resp = http_bytes(unlock_url, data=body, retries=8, headers={
                "Content-Type": "application/x-www-form-urlencoded"})
            print("unlock POST ->", resp[:160].decode("utf-8", "replace").replace("\n", " "))
        except Exception as e:  # noqa: BLE001 —— 兑换失败仍继续用 UDID 拉取
            print("unlock POST failed:", e)

    if UDID:
        data = json.loads(http_bytes(add_query(SITE, "udid", UDID)).decode("utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("apps"), list):
            raise RuntimeError(f"{SITE}?udid=... 返回的不是 appstore 源 JSON")
    return data


# --------------------------------------------------------------------------- #
# 转换工具
# --------------------------------------------------------------------------- #
def slug(text):
    t = unicodedata.normalize("NFKD", text or "")
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    if not t:  # 纯中文 / 无 ASCII 时用名称哈希兜底，稳定且唯一
        return "app-" + hashlib.md5((text or "").encode("utf-8")).hexdigest()[:8]
    return t[:40]


def first_line(text, limit=60):
    for line in (text or "").splitlines():
        line = line.strip("•·-–—* ❶❷❸❹❺❻❽❾ ")
        if line:
            return line[:limit]
    return ""


def is_url(value):
    return isinstance(value, str) and value.startswith(("http://", "https://"))


def is_ipa_url(url):
    if not is_url(url):
        return False
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(".ipa") or path.endswith(".tipa")


def to_utc_z(value):
    """把 2026-12-25T08:32:00+08:00 / 2026-12-28T02:48:42.834Z 规范成 UTC Z。"""
    s = str(value or "").strip().replace(" ", "T")
    if not s:
        return "1970-01-01T00:00:00Z"
    dt = None
    for cand in (s, s.replace("Z", "+00:00")):
        try:
            dt = datetime.datetime.fromisoformat(cand)
            break
        except ValueError:
            continue
    if dt is None:
        return "1970-01-01T00:00:00Z"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=8)))
    return dt.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def clean_size(value):
    """size 可能是数字或数字字符串；非数值 / >4GiB 的占位值归 0。"""
    if isinstance(value, (int, float)):
        n = int(value)
    else:
        try:
            n = int(float(str(value).strip()))
        except (TypeError, ValueError):
            return 0
    if n <= 0 or n > 4 * 1024 ** 3:
        return 0
    return n


def norm_tint(value):
    s = str(value or "").strip().lstrip("#")
    return ("#" + s.upper()) if re.fullmatch(r"[0-9a-fA-F]{6}", s) else "#FF2A3C"


def as_type(value):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return 0


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    repo = fetch_source()
    entries = repo.get("apps") or []
    if not entries:
        raise RuntimeError("源站 apps 为空，放弃写入以免清空已发布的源")

    # 1) 逐条解析 + 按应用名合并历史版本
    groups = {}
    order = []
    stats = {"entries": len(entries), "with-url": 0, "locked": 0,
             "non-ipa": 0, "dup": 0}
    for idx, a in enumerate(entries):
        name = str(a.get("name") or "").strip() or "未命名"
        atype = as_type(a.get("type"))
        version = str(a.get("version") or "1.0").strip() or "1.0"
        date = to_utc_z(a.get("versionDate"))
        desc = str(a.get("versionDescription") or "").strip()
        lock = str(a.get("lock", "")).strip() in ("1", "true", "True")
        url = a.get("downloadURL")
        url = url.strip() if isinstance(url, str) else ""
        icon = str(a.get("iconURL") or "").strip()
        tint = norm_tint(a.get("tintColor"))
        size = clean_size(a.get("size"))
        if url and is_ipa_url(url):
            stats["with-url"] += 1
        elif url:
            stats["non-ipa"] += 1
        elif lock:
            stats["locked"] += 1

        entry = {"name": name, "type": atype, "version": version, "date": date,
                 "desc": desc, "url": url, "icon": icon, "tint": tint,
                 "size": size, "lock": lock, "ord": idx}
        if name not in groups:
            groups[name] = []
            order.append(name)
        else:
            stats["dup"] += 1
        groups[name].append(entry)

    used_ids = set()
    apps = []
    for name in order:
        rows = sorted(groups[name], key=lambda e: (e["date"], -e["ord"]), reverse=True)
        latest = rows[0]
        versions = [{
            "version": e["version"],
            "date": e["date"],
            "localizedDescription": e["desc"],
            "downloadURL": e["url"],
            "size": e["size"],
        } for e in rows]

        bundle_id = "com.shihou." + slug(name)
        base, n = bundle_id, 1
        while bundle_id.lower() in used_ids:
            n += 1
            bundle_id = f"{base}.alt{n}"
        used_ids.add(bundle_id.lower())

        desc = latest["desc"] or name
        apps.append({
            "name": name,
            "bundleIdentifier": bundle_id,
            "developerName": "石猴软件源",
            "subtitle": first_line(desc) or ("插件 / 工具" if latest["type"] == 1 else "应用 / 游戏 / 工具"),
            "localizedDescription": desc,
            "iconURL": latest["icon"] or (repo.get("sourceicon") or ""),
            "tintColor": latest["tint"],
            "category": CATEGORY.get(latest["type"], "utilities"),
            "screenshotURLs": [],
            "versions": versions,
            # 旧版平铺兼容字段（取最新版）
            "version": latest["version"],
            "versionDate": latest["date"],
            "versionDescription": latest["desc"],
            "downloadURL": latest["url"],
            "size": latest["size"],
            "_type": latest["type"],          # 仅内部使用，输出前删除
            "_locked": all(e["lock"] for e in rows),
            "_any_url": any(e["url"] for e in rows),
        })

    # 2) 严格 AltStore-v2 源：只收带有效 IPA 直链（.ipa / .tipa）的版本
    strict_apps = []
    locked_list = []
    for a in apps:
        good = [v for v in a["versions"]
                if is_ipa_url(v.get("downloadURL", ""))]
        if not good:
            locked_list.append({
                "name": a["name"],
                "type": a["_type"],
                "latestVersion": a["version"],
                "versions": [v["version"] for v in a["versions"]],
                "reason": ("non-ipa" if a["_any_url"]
                           else "locked" if a["_locked"] else "no-url"),
            })
            continue
        s = {k: v for k, v in a.items() if not k.startswith("_")}
        s["versions"] = good
        g = good[0]
        s["version"] = g["version"]
        s["versionDate"] = g["date"]
        s["versionDescription"] = g["localizedDescription"]
        s["downloadURL"] = g["downloadURL"]
        s["size"] = g["size"]
        strict_apps.append(s)

    for a in apps:
        a.pop("_type", None)
        a.pop("_locked", None)
        a.pop("_any_url", None)

    icon = repo.get("sourceicon") or "https://repo.lxq519.xyz/logo.png"
    name = repo.get("name") or "石猴软件源"
    raw_desc = (repo.get("message") or "").strip()

    common = {
        "name": name,
        "subtitle": "",
        "description": "",
        "iconURL": icon,
        "website": SITE,
        "tintColor": "#FF2A3C",
        "featuredApps": [],
        "news": [],
    }

    # 3) 全量目录（AltStore 风格，含锁定条目）
    full = dict(common)
    full.update({
        "identifier": "com.shihou.appstore.altstore.catalog",
        "name": f"{name}（全量目录）",
        "subtitle": f"{len(apps)} 个应用 / 插件 · {len(entries)} 条版本记录（元数据目录）",
        "description": (
            f"{name} 全量元数据目录，由原生 appstore JSON（{SITE}）转换：按应用名合并历史版本，"
            f"{len(entries)} 条 → {len(apps)} 个应用。\n"
            "石猴源是一机一码源：所有条目的 lock 都是 1，公共请求返回的 downloadURL 为空串，"
            "本文件只作 AltStore 风格目录（图标 / 版本 / 更新日期 / 简介）使用，不能直接安装；"
            "解锁后由工作流带 ?udid= 拉取直链写入 shihou/apps.json。\n\n"
            f"源站公告：\n{raw_desc}"
        ),
        "sourceURL": RAW_BASE + "/all-apps.json",
        "apps": apps,
    })

    # 4) 严格源（apps.json / source.json）
    strict = dict(common)
    strict.update({
        "identifier": "com.shihou.appstore.altstore",
        "name": name,
        "subtitle": f"{len(strict_apps)} 个可直装条目 · 严格 AltStore-v2 源",
        "description": (
            f"{name} 的严格 AltStore-v2 源：只收录源站已下发有效 IPA 直链（.ipa/.tipa）的条目，"
            "保证 Swift JSONDecoder（AltStore / SideStore / LiveContainer）整源可解码。\n"
            "石猴源全部条目为一机一码锁定（lock=1、downloadURL 为空串）：未解锁时本源 apps 为空；"
            "在仓库 Secrets 配置 SHIHOU_UDID（已解锁设备的 UDID，可选 SHIHOU_CODE 解锁码）后，"
            "工作流每 3 天用 ?udid= 拉取直链自动补齐。\n"
            f"全部 {len(apps)} 个应用的元数据目录见 shihou/all-apps.json。"
        ),
        "sourceURL": RAW_BASE + "/apps.json",
        "apps": strict_apps,
    })

    os.makedirs(OUT_DIR, exist_ok=True)

    def dump(name, obj):
        path = os.path.join(OUT_DIR, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        print(f"  {name}: {os.path.getsize(path) / 1024:.1f} KB")

    dump("all-apps.json", full)
    dump("apps.json", strict)
    dump("source.json", strict)
    with open(os.path.join(OUT_DIR, "locked-apps.json"), "w", encoding="utf-8") as f:
        json.dump(locked_list, f, ensure_ascii=False, indent=1)

    print("stats:", stats)
    print(f"apps: {len(apps)} (versions {sum(len(a['versions']) for a in apps)}) "
          f"| strict: {len(strict_apps)} | locked: {len(locked_list)}")


if __name__ == "__main__":
    main()
