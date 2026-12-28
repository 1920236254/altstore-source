#!/usr/bin/env python3
"""
把寻宝兽软件源 (https://top.xunbaoshou.com/appstore) 的 ESign/轻松签 repo JSON
转换成标准 AltStore-v2 apps.json 源格式 (与 UTM / BariStore / SideStore Team Picks
等客户端内置源同款), 输出 xbs/apps.json, 同内容别名 xbs/source.json 兼容旧链接。

数据来源与解锁原理
------------------
* 源站 1056 条里 919 条 lock=1、downloadURL 为空(原本要求购买解锁码)。
* 真正的 IPA 放在 AList v3.58.0 实例 https://top.xbsrjfx.com 的 /ipa/rj 与 /ipa/yx,
  该实例的 guest 角色拥有 /ipa 读取权限(permission=2), 且 /api/fs/list 直接返回
  每个文件的 sign 签名。拼出
      https://top.xbsrjfx.com/d/ipa/{rj|yx}/{文件名}?sign={sign}
  即可 302 到上游 CDN 下载, 不需要解锁码。
* 本脚本把源里的应用与 AList 文件按「名称相似度 + 版本号 + 文件大小」匹配,
  给每个可安装的 IPA 填上签名直链; 匹配不到或不是 IPA 的条目(公告/zip/xbs 插件)
  不收录, 名单写入 xbs/locked-apps.json 供排查。
* 源数据不含 bundleIdentifier, 按名称合成 com.xunbaoshou.<slug>（重名加 .alt2）。
* type: 0 公告, 1 应用, 2 游戏, 3 影音, 4 工具, 5 插件(非 IPA)。

输入/输出可用环境变量覆盖:
  XBS_SOURCE_URL  源地址（默认 https://top.xunbaoshou.com/appstore）
  ALIST_BASE      AList 地址（默认 https://top.xbsrjfx.com）
  XBS_OUT         输出目录（默认 xbs）
"""
import datetime
import difflib
import hashlib
import json
import os
import re
import time
import unicodedata
import urllib.parse
import urllib.request

SITE = os.environ.get("XBS_SOURCE_URL", "https://top.xunbaoshou.com/appstore")
ALIST = os.environ.get("ALIST_BASE", "https://top.xbsrjfx.com").rstrip("/")
OUT_DIR = os.environ.get("XBS_OUT", "xbs")
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

CATEGORY = {"2": "games", "3": "entertainment"}
SKIP_TYPE = {"0"}  # 公告


# --------------------------------------------------------------------------- #
# HTTP
# --------------------------------------------------------------------------- #
def http_bytes(url, data=None, headers=None, timeout=60, retries=3):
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


def http_json(url, payload=None, timeout=60):
    data, headers = None, {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    return json.loads(http_bytes(url, data=data, headers=headers, timeout=timeout).decode("utf-8"))


def fetch_repo():
    raw = http_bytes(SITE, headers={"Accept": "application/json,*/*"})
    return json.loads(raw.decode("utf-8"))


# --------------------------------------------------------------------------- #
# AList 游客接口
# --------------------------------------------------------------------------- #
def alist_list(path):
    """分页拉取 AList 目录下所有条目（单页上限 500）。"""
    items, page = [], 1
    while True:
        r = http_json(f"{ALIST}/api/fs/list",
                      {"path": path, "password": "", "page": page,
                       "per_page": 500, "refresh": False})
        if r.get("code") != 200 or not r.get("data"):
            raise RuntimeError(f"AList list {path} 失败: {str(r)[:200]}")
        content = r["data"].get("content") or []
        items.extend(content)
        if len(items) >= (r["data"].get("total") or 0) or not content:
            break
        page += 1
    return items


def alist_sign(path):
    """列表项没带 sign 时，用 /api/fs/get 兜底取。"""
    r = http_json(f"{ALIST}/api/fs/get", {"path": path, "password": ""})
    if r.get("code") == 200 and r.get("data"):
        return r["data"].get("sign") or ""
    return ""


def build_file_index():
    """拉取 /ipa/rj 与 /ipa/yx 的全部文件，返回带签名直链的列表。"""
    files = []
    for sub, kind in (("/ipa/rj", "rj"), ("/ipa/yx", "yx")):
        for it in alist_list(sub):
            if it.get("is_dir"):
                continue
            name = it.get("name") or ""
            sign = it.get("sign") or ""
            if not sign:
                try:
                    sign = alist_sign(f"{sub}/{name}")
                except Exception:  # noqa: BLE001
                    sign = ""
            if not sign:
                continue
            url = (f"{ALIST}/d/ipa/{kind}/" + urllib.parse.quote(name)
                   + f"?sign={sign}")
            files.append({"dir": kind, "name": name,
                          "size": int(it.get("size") or 0), "url": url})
    return files


# --------------------------------------------------------------------------- #
# 应用 <-> 文件 匹配
# --------------------------------------------------------------------------- #
def norm(s):
    s = unicodedata.normalize("NFKC", str(s)).lower()
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", s)


def name_part(fname, version):
    base = os.path.splitext(fname)[0]
    if version:
        base = base.replace(version, "")
    return norm(base)


def match_score(app, f):
    """返回 (score, ver_ok, name_sim, size_ratio)。"""
    ver = str(app.get("version") or "").strip()
    fname = f["name"]
    ver_ok = bool(ver) and (ver in fname)
    na, nm = norm(app.get("name", "")), name_part(fname, ver)
    sim = difflib.SequenceMatcher(None, na, nm).ratio()
    if na and nm and (na in nm or nm in na):
        sim = max(sim, 0.85)
    try:
        asz = float(app.get("size") or 0)
    except (TypeError, ValueError):
        asz = 0.0
    ratio = (min(asz, f["size"]) / max(asz, f["size"])) if asz and f["size"] else 0.0
    score = sim * 2 + (3 if ver_ok else 0) + (1.5 if ratio >= 0.9 else 0) + ratio
    return score, ver_ok, sim, ratio


def match_app(app, files):
    """给一个没有直链的应用在全部文件里找对应文件；找不到返回 None。"""
    ranked = []
    for f in files:
        score, ver_ok, sim, ratio = match_score(app, f)
        ranked.append((score, ver_ok, sim, ratio, f))
    if not ranked:
        return None
    ranked.sort(key=lambda x: x[0], reverse=True)
    score, ver_ok, sim, ratio, best = ranked[0]
    # 1) 版本命中且(名字像 或 大小吻合)
    if ver_ok and (sim >= 0.35 or ratio >= 0.9):
        return best
    # 2) 版本没命中但名字高度相似且大小吻合
    if sim >= 0.8 and ratio >= 0.85:
        return best
    # 3) 文件名版本号有笔误(如 41.3.0 vs 4.1.3.0)，靠大小 2% 内 + 名字沾边兜底
    if ratio >= 0.98 and sim >= 0.45:
        return best
    # 4) 大小几乎完全一致(0.1% 内)，名字只要沾边
    if ratio >= 0.999 and sim >= 0.25:
        return best
    return None


# --------------------------------------------------------------------------- #
# 生成 AltStore-v2 / LiveContainer 源条目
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


def is_ipa(url):
    path = urllib.parse.urlparse(url).path.lower()
    # 站点里有把 .ipa 误写成 .0ipa 的文件（内容仍是 PK 开头的 IPA）
    return path.endswith(".ipa") or path.endswith(".0ipa")


def fixed_icon(url):
    """站点同时支持 https，统一升级，避免客户端 ATS 拦截 http 图标。"""
    url = (url or "").strip()
    if url.startswith("http://top.xunbaoshou.com"):
        return "https://" + url[len("http://"):]
    return url


def to_utc_z(value):
    """把源站日期 (2026-12-25T21:57:44+08:00) 规范成 AltStore 源通用的 UTC Z 格式。"""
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


def main():
    repo = fetch_repo()
    all_apps = repo.get("apps", [])

    try:
        files = build_file_index()
        print(f"AList 文件索引: {len(files)} 个 "
              f"(rj={sum(1 for f in files if f['dir'] == 'rj')}, "
              f"yx={sum(1 for f in files if f['dir'] == 'yx')})")
    except Exception as e:  # noqa: BLE001
        print("AList 拉取失败，退回仅收录源内已有直链的条目:", e)
        files = []

    used_ids, apps = set(), []
    skipped = {"notice": 0, "non-ipa": 0, "unmatched": 0}
    excluded = []

    for a in all_apps:
        if str(a.get("type")) in SKIP_TYPE:
            skipped["notice"] += 1
            continue

        url = (a.get("downloadURL") or "").strip()
        size_src = int(float(a.get("size") or 0))
        used_alist = False

        if str(a.get("lock", "0")) != "0" or not url:
            f = match_app(a, files) if files else None
            if f:
                url = f["url"]
                size_src = f["size"]
                used_alist = True
            else:
                skipped["unmatched"] += 1
                excluded.append({"name": a.get("name"), "type": a.get("type"),
                                 "version": str(a.get("version") or ""),
                                 "reason": "unmatched"})
                continue

        if not is_ipa(url):
            skipped["non-ipa"] += 1
            excluded.append({"name": a.get("name"), "type": a.get("type"),
                             "version": str(a.get("version") or ""),
                             "reason": "non-ipa"})
            continue

        bundle_id = "com.xunbaoshou." + slug(a["name"])
        base, n = bundle_id, 1
        while bundle_id.lower() in used_ids:
            n += 1
            bundle_id = f"{base}.alt{n}"
        used_ids.add(bundle_id.lower())

        desc = (a.get("versionDescription") or "").strip()
        tint = a.get("tintColor") or ""
        tint = ("#" + tint) if re.fullmatch(r"[0-9a-fA-F]{6}", tint) else "#007AFF"
        version = str(a.get("version") or "1.0")
        date = to_utc_z(a.get("versionDate"))

        apps.append({
            "name": a["name"],
            "bundleIdentifier": bundle_id,
            "developerName": "寻宝兽软件源",
            "subtitle": first_line(desc) or "应用 / 游戏 / 影音",
            "localizedDescription": desc or a["name"],
            "iconURL": fixed_icon(a.get("iconURL") or ""),
            "tintColor": tint,
            "category": CATEGORY.get(str(a.get("type")), "utilities"),
            "screenshotURLs": [],
            "versions": [{
                "version": version,
                "date": date,
                "localizedDescription": desc,
                "downloadURL": url,
                "size": size_src,
            }],
            # 以下为旧版客户端(AltStore 1.x / 轻签 / LC 旧版 Store)兼容的平铺字段
            "version": version,
            "versionDate": date,
            "versionDescription": desc,
            "downloadURL": url,
            "size": size_src,
        })

    alist_n = sum(1 for a in apps if "top.xbsrjfx.com" in (a.get("downloadURL") or ""))
    source = {
        "name": "寻宝兽软件源（解锁版）",
        "identifier": "com.xunbaoshou.appstore.livecontainer",
        "subtitle": f"{len(apps)} 个可直接安装的 IPA · 已补全直链",
        "description": (
            "寻宝兽软件源（top.xunbaoshou.com/appstore）的 LiveContainer 适配版。\n"
            "原源里 lock=1 的 919 个条目已通过其文件站 AList 的游客接口补全签名直链，"
            "全部可安装条目均可直接在 LiveContainer 的 Sources 页下载安装。\n"
            "单个源超过 50 个应用时 LiveContainer 只提供搜索框，"
            "可用仓库 chunks/xbs/ 下按分类拆分的 ≤50 个/页的小源浏览。"
        ),
        "iconURL": fixed_icon(repo.get("sourceicon") or ""),
        "website": SITE,
        "tintColor": "#F59E0B",
        "featuredApps": [],
        "apps": apps,
        "news": [],
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "apps.json")  # 与截图"添加源"示例 https://example.com/apps.json 同款命名
    blob = json.dumps(source, ensure_ascii=False, separators=(",", ":"))
    with open(out, "w", encoding="utf-8") as f:
        f.write(blob)
    # 同内容别名: 旧链接 xbs/source.json 继续可用
    with open(os.path.join(OUT_DIR, "source.json"), "w", encoding="utf-8") as f:
        f.write(blob)

    with open(os.path.join(OUT_DIR, "locked-apps.json"), "w", encoding="utf-8") as f:
        json.dump(excluded, f, ensure_ascii=False, indent=2)

    print("apps:", len(apps), "| alist 直链:", alist_n,
          "| skipped:", skipped, "| excluded:", len(excluded))
    print("size:", round(os.path.getsize(out) / 1024 / 1024, 2), "MB")


if __name__ == "__main__":
    main()
