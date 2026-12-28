#!/usr/bin/env python3
"""
把胡椒 iOS 的两个加密软件源
  * 实用工具源  https://app.hujiao.xyz/appstore
  * 休闲游戏源  https://game.hujiao.xyz/appstore
解密、合并，并转换成 AltStore-v2 / LiveContainer 的 apps.json 源格式。
输出 hj/apps.json（同内容别名 hj/source.json）与 hj/locked-apps.json。

解密原理（2026-12 实测）
----------------------
1. 两个源站都返回 {"appstore": "<base64 密文>"}。base64 解码后的密文与明文
   等长，是 nuosike 软件源系统的「固定密钥流 XOR 流加密」——同一位置上的
   密钥流永远相同（两段密文开头重合处的字节完全一致，可以印证）。
2. 该系统配套的加密服务 https://api.nuosike.com/api.php 是一个开放接口：
   POST content=base64(明文) 返回 base64(密文)，且 密文 = 明文 XOR keystream。
   给它全 0 的明文，返回值就是 keystream 本身；一次请求可拿 1.4MB 以上
   （长度与请求等长）。
3. 所以脚本每次构建都先向 api.nuosike.com 取当前 keystream，再与源站密文
   逐字节 XOR 得到明文 JSON。对方若更换密钥流，下一次构建自动跟上。
4. 明文源数据里的 downloadURL 对未解锁设备是空串（胡椒把直链锁在付费解锁码
   后面，/appstore?udid=... 校验通过才会下发）。所以本脚本会保留全部条目的
   完整元数据（名称 / 版本 / 更新日期 / 图标 / 简介），有直链的条目直接可装，
   没直链的条目 downloadURL 留空（LiveContainer 浏览正常，点安装会提示缺少
   下载链接）；等源站开始下发直链，重建时无需改脚本即自动补全。
   另有两个特例会被自动接上直链：
   * lock=0 的免费条目，源站本身就带 downloadURL；
   * 站长把直链误填进 size 字段的条目（如「屠杀者1 2.28」），脚本会识别出来。

输入/输出可用环境变量覆盖:
  HJ_APP_SITE   实用工具源（默认 https://app.hujiao.xyz/appstore）
  HJ_GAME_SITE  休闲游戏源（默认 https://game.hujiao.xyz/appstore）
  HJ_ORACLE     密钥流服务（默认 https://api.nuosike.com/api.php）
  HJ_OUT        输出目录（默认 hj）
  HJ_URL_CACHE  直链缓存文件（默认 <HJ_OUT>/url-cache.json）
  HJ_OFFLINE_DIR  调试用：从本地目录读 app.json / game.json / keystream.bin，
                  不发起网络请求
"""
import base64
import datetime
import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

APP_SITE = os.environ.get("HJ_APP_SITE", "https://app.hujiao.xyz/appstore")
GAME_SITE = os.environ.get("HJ_GAME_SITE", "https://game.hujiao.xyz/appstore")
ORACLE = os.environ.get("HJ_ORACLE", "https://api.nuosike.com/api.php")
OUT_DIR = os.environ.get("HJ_OUT", "hj")
URL_CACHE = os.environ.get("HJ_URL_CACHE", "").strip()
OFFLINE_DIR = os.environ.get("HJ_OFFLINE_DIR", "").strip()
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

CATEGORY = {"2": "games", "3": "entertainment"}
SKIP_TYPE = {"0"}        # 公告
PLUGIN_TYPE = {"5"}      # 插件（dylib / deb / zip / tipa 等，非标准 IPA）


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def http_bytes(url, data=None, headers=None, timeout=90, retries=3):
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
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"请求失败 {url}: {last}")


# --------------------------------------------------------------------------- #
# 解密：固定密钥流 XOR
# --------------------------------------------------------------------------- #
def fetch_keystream(length):
    """向 nuosike 加密服务提交全 0 明文，拿回同样长度的 keystream。"""
    zeros = b"\x00" * length
    payload = urllib.parse.urlencode(
        {"content": base64.b64encode(zeros).decode("ascii")}).encode("utf-8")
    raw = http_bytes(ORACLE, data=payload, headers={
        "Content-Type": "application/x-www-form-urlencoded"},
        timeout=180)
    try:
        ks = base64.b64decode(raw.decode("ascii").strip())
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"加密服务返回异常: {raw[:200]!r} ({e})")
    if len(ks) != length:
        raise RuntimeError(
            f"keystream 长度不符: 期望 {length}, 实际 {len(ks)}")
    return ks


def xor_bytes(a, b):
    n = min(len(a), len(b))
    x = int.from_bytes(a[:n], "big") ^ int.from_bytes(b[:n], "big")
    return x.to_bytes(n, "big")


def load_site(url, offline_name):
    """拉取一个源站，返回 (密文字节, 明文 JSON 或 None)。"""
    if OFFLINE_DIR:
        raw = open(os.path.join(OFFLINE_DIR, offline_name), "rb").read()
    else:
        raw = http_bytes(url)
    raw = raw.strip()
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001 —— 万一作者关掉加密直接返回明文 JSON
        data = json.loads(raw.decode("utf-8", "replace"))
    if isinstance(data, dict) and "appstore" in data:
        return base64.b64decode(data["appstore"]), None
    if isinstance(data, dict) and "apps" in data:
        return b"", data
    raise RuntimeError(f"{url} 返回了无法识别的格式: {str(data)[:200]}")


def decrypt_site(cipher, plain, keystream):
    if plain is not None:
        return plain
    pt = xor_bytes(cipher, keystream)
    text = pt.decode("utf-8")
    obj = json.loads(text)
    if not isinstance(obj, dict) or "apps" not in obj:
        raise RuntimeError("解密结果不是合法的软件源 JSON")
    return obj


# --------------------------------------------------------------------------- #
# 转换工具
# --------------------------------------------------------------------------- #
def slug(text):
    t = unicodedata.normalize("NFKD", text or "")
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    if not t:  # 纯中文/无 ASCII 时用名称哈希兜底，保证唯一且稳定
        return "app-" + hashlib.md5((text or "").encode()).hexdigest()[:8]
    return t[:40]


def first_line(text, limit=90):
    for line in (text or "").splitlines():
        line = line.strip("•·-–—* ❶❷❸❹❺❻❽❾ ")
        if line:
            return line[:limit]
    return ""


def is_url(value):
    return isinstance(value, str) and value.startswith(("http://", "https://"))


def is_ipa(url):
    path = urllib.parse.urlparse(url).path.lower()
    return path.endswith(".ipa") or path.endswith(".tipa")


def fixed_icon(url):
    """站点同时支持 https，统一升级，避免客户端 ATS 拦截 http 图标。"""
    url = (url or "").strip()
    for host in ("http://app.hujiao.xyz", "http://game.hujiao.xyz"):
        if url.startswith(host):
            return "https://" + url[len("http://"):]
    return url


def to_utc_z(value):
    """把源站日期 (2026-07-15T01:42:23+08:00) 规范成 AltStore 源通用的 UTC Z 格式。"""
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
    """size 字段清洗：数值字符串转 int（>4GiB 的占位值归 0），非数值返回 0。"""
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


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #
def main():
    cipher_app, plain_app = load_site(APP_SITE, "app.json")
    cipher_game, plain_game = load_site(GAME_SITE, "game.json")

    keystream = b""
    need = max(len(cipher_app), len(cipher_game))
    if need:
        if OFFLINE_DIR:
            ks_path = os.path.join(OFFLINE_DIR, "keystream.bin")
            if os.path.exists(ks_path):
                keystream = open(ks_path, "rb").read()[:need]
        if len(keystream) < need:
            print(f"keystream: 向 {ORACLE} 请求 {need} 字节…")
            keystream = fetch_keystream(need)
        print(f"keystream: {len(keystream)} 字节")

    repo_app = decrypt_site(cipher_app, plain_app, keystream)
    repo_game = decrypt_site(cipher_game, plain_game, keystream)
    print(f"解密成功: 工具源 {len(repo_app.get('apps', []))} 条, "
          f"游戏源 {len(repo_game.get('apps', []))} 条")

    used_ids = set()
    apps = []
    excluded = []
    seen = set()
    stats = {"notice": 0, "plugin": 0, "non-ipa": 0, "duplicate": 0,
             "with-url": 0, "no-url": 0, "cached-url": 0}

    # 直链缓存：源站对未解锁设备会把 downloadURL 置空，这里用上次抓到并缓存的直链兜底
    cache_path = URL_CACHE or os.path.join(OUT_DIR, "url-cache.json")
    url_cache = {}
    if os.path.exists(cache_path):
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                url_cache = json.load(f) or {}
        except Exception:  # noqa: BLE001
            url_cache = {}
    cache_updates = {}

    for source_key, repo in (("app", repo_app), ("game", repo_game)):
        for a in repo.get("apps", []):
            name = str(a.get("name") or "").strip() or "未命名"
            version = str(a.get("version") or "1.0").strip() or "1.0"
            atype = str(a.get("type") if a.get("type") is not None else "").strip()
            desc = (a.get("versionDescription") or "").strip()

            if atype in SKIP_TYPE:
                stats["notice"] += 1
                continue
            if atype in PLUGIN_TYPE:
                stats["plugin"] += 1
                excluded.append({"name": name, "version": version,
                                 "type": atype, "reason": "plugin"})
                continue

            # 直链：优先 downloadURL；size 字段被误填成 URL 时兜底认领
            url = (a.get("downloadURL") or "").strip() if isinstance(
                a.get("downloadURL"), str) else ""
            raw_size = a.get("size")
            if not url and is_url(str(raw_size)):
                url = str(raw_size).strip()
                raw_size = 0
            if url and not is_ipa(url):
                stats["non-ipa"] += 1
                excluded.append({"name": name, "version": version,
                                 "type": atype, "reason": "non-ipa"})
                continue
            if not url:
                cached_url = url_cache.get(f"{name}|{version}") or ""
                if cached_url and is_ipa(cached_url):
                    url = cached_url
                    stats["cached-url"] += 1
            size = clean_size(raw_size)
            if url and is_ipa(url):
                cache_updates[f"{name}|{version}"] = url

            # 完全重复的条目（两个源都出现且字段一致）只留第一条
            dup_key = (name, version, desc, a.get("iconURL") or "", atype, url, size)
            if dup_key in seen:
                stats["duplicate"] += 1
                continue
            seen.add(dup_key)

            bundle_id = "com.hujiao." + slug(name)
            base, n = bundle_id, 1
            while bundle_id.lower() in used_ids:
                n += 1
                bundle_id = f"{base}.alt{n}"
            used_ids.add(bundle_id.lower())

            tint = a.get("tintColor") or ""
            tint = ("#" + tint) if re.fullmatch(r"[0-9a-fA-F]{6}", tint) else "#018084"
            date = to_utc_z(a.get("versionDate"))

            if url:
                stats["with-url"] += 1
            else:
                stats["no-url"] += 1
                excluded.append({"name": name, "version": version,
                                 "type": atype, "reason": "no-url"})

            apps.append({
                "name": name,
                "bundleIdentifier": bundle_id,
                "developerName": "胡椒iOS",
                "subtitle": first_line(desc) or ("应用 / 游戏" if atype == "2" else "工具 / 应用"),
                "localizedDescription": desc or name,
                "iconURL": fixed_icon(a.get("iconURL") or ""),
                "tintColor": tint,
                "category": CATEGORY.get(atype, "utilities"),
                "screenshotURLs": [],
                "versions": [{
                    "version": version,
                    "date": date,
                    "localizedDescription": desc,
                    "downloadURL": url,
                    "size": size,
                }],
                # 以下为旧版客户端(AltStore 1.x / 轻签 / LC 旧版 Store)兼容的平铺字段
                "version": version,
                "versionDate": date,
                "versionDescription": desc,
                "downloadURL": url,
                "size": size,
            })

    if cache_updates:
        merged = dict(url_cache or {})
        merged.update(cache_updates)
        try:
            os.makedirs(OUT_DIR, exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(merged, f, ensure_ascii=False, indent=0, sort_keys=True)
            print(f"直链缓存: {len(merged)} 条 -> {cache_path}")
        except Exception as e:  # noqa: BLE001
            print(f"直链缓存写入失败: {e}")

    icon = fixed_icon(repo_app.get("sourceicon") or repo_game.get("sourceicon") or "")
    source = {
        "name": "胡椒 iOS 软件源（工具 + 游戏整合）",
        "identifier": "com.hujiao.appstore.merged.livecontainer",
        "subtitle": f"{len(apps)} 个应用 / 游戏 · 实用工具 + 休闲游戏",
        "description": (
            "胡椒iOS 实用工具源 (app.hujiao.xyz/appstore) 与休闲游戏源 "
            "(game.hujiao.xyz/appstore) 的合并版，AltStore-v2 / LiveContainer 格式。\n"
            "源站返回的加密 appstore 数据在构建时已解密（nuosike 固定密钥流 XOR，"
            "由加密服务实时取密钥流，对方换密钥也能自动跟上）。\n"
            "胡椒把下载直链锁在付费解锁码后面：构建端已绑定解锁 UDID 拉取全量直链，"
            "并写入 hj/url-cache.json 缓存，即便源站改回锁定，重建时也会从缓存自动补全 downloadURL。"
        ),
        "iconURL": icon,
        "website": "https://hujiao.xyz/",
        "tintColor": "#018084",
        "featuredApps": [],
        "apps": apps,
        "news": [],
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "apps.json")
    blob = json.dumps(source, ensure_ascii=False, separators=(",", ":"))
    with open(out, "w", encoding="utf-8") as f:
        f.write(blob)
    with open(os.path.join(OUT_DIR, "source.json"), "w", encoding="utf-8") as f:
        f.write(blob)
    with open(os.path.join(OUT_DIR, "locked-apps.json"), "w", encoding="utf-8") as f:
        json.dump(excluded, f, ensure_ascii=False, indent=2)

    print("apps:", len(apps), "| stats:", stats, "| excluded:", len(excluded))
    print("size:", round(os.path.getsize(out) / 1024 / 1024, 2), "MB")


if __name__ == "__main__":
    main()
