#!/usr/bin/env python3
"""
把秒签软件源 (http://rjy.zsp12.com/appstore) 的 ESign/轻松签 repo JSON
转换成 LiveContainer / AltStore-v2 兼容的完整源 JSON, 输出到 rjy/source.json,
供 split_sources.py 进一步拆分。

注意: 源数据不含 bundleIdentifier, 按名称补全 com.miaoqian.<slug>（重名加 .alt2）。
站点对浏览器 UA 返回 HTML 外壳, 必须用普通/curl UA 才能拿到 repo JSON。
"""
import json, os, re, hashlib, unicodedata, urllib.request, urllib.parse, time

SITE = "http://rjy.zsp12.com/appstore"
OUT_DIR = os.environ.get("RJY_OUT", "rjy")

# type -> AltStore 分类: 2 游戏, 3 影音, 其余按工具处理
CATEGORY = {"2": "games", "3": "entertainment"}
SKIP_EXT = {"deb", "dylib", "zip"}  # LiveContainer 只能装 IPA


def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    if not t:  # 纯中文/无 ASCII 时用名称哈希兜底，保证唯一且稳定
        return "app-" + hashlib.md5((text or "").encode()).hexdigest()[:8]
    return t[:40]


def first_line(text: str, limit: int = 90) -> str:
    for line in (text or "").splitlines():
        line = line.strip("•❶❷❸❹❺❻❽❾ ")
        if line:
            return line[:limit]
    return ""


def ext_of(url: str) -> str:
    tail = urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]
    return tail.rsplit(".", 1)[-1].lower() if "." in tail else ""


def fetch_repo():
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                SITE,
                headers={"User-Agent": "curl/8.0", "Accept": "application/json,*/*"},
            )
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (attempt + 1))
    raise SystemExit(f"源地址拉取失败: {last}")


def main():
    repo = fetch_repo()
    used_ids, apps, skipped = set(), [], {"web": 0, "non-ipa": 0, "no-url": 0}

    for a in repo["apps"]:
        url = (a.get("downloadURL") or "").strip()
        if a.get("actionType") == "web" or not url:
            skipped["web" if a.get("actionType") == "web" else "no-url"] += 1
            continue
        if ext_of(url) in SKIP_EXT:
            skipped["non-ipa"] += 1
            continue

        bundle_id = "com.miaoqian." + slug(a["name"])
        base, n = bundle_id, 1
        while bundle_id.lower() in used_ids:
            n += 1
            bundle_id = f"{base}.alt{n}"
        used_ids.add(bundle_id.lower())

        desc = (a.get("versionDescription") or "").strip()
        tint = a.get("tintColor") or ""
        tint = ("#" + tint) if re.fullmatch(r"[0-9a-fA-F]{6}", tint) else "#007AFF"
        try:
            size = int(a.get("size") or 0)
        except ValueError:
            size = 0

        version = str(a.get("version") or "1.0")
        date = a.get("versionDate") or "1970-01-01T00:00:00Z"

        apps.append({
            "name": a["name"],
            "bundleIdentifier": bundle_id,
            "developerName": "秒签软件源",
            "subtitle": first_line(desc) or "改版 / 侧载应用",
            "localizedDescription": desc or a["name"],
            "iconURL": a.get("iconURL") or "",
            "tintColor": tint,
            "category": CATEGORY.get(str(a.get("type")), "utilities"),
            "screenshots": [],
            "versions": [{
                "version": version,
                "date": date,
                "localizedDescription": desc,
                "downloadURL": url,
                "size": size,
            }],
            # 兼容只读 v1 字段的老解析器
            "version": version,
            "versionDate": date,
            "versionDescription": desc,
            "downloadURL": url,
            "size": size,
        })

    source = {
        "name": repo.get("name", "秒签软件源"),
        "identifier": "com.rjy.zsp12.miaoqian",
        "subtitle": f"{len(apps)} 个改版 / 侧载应用，聚合自第三方网盘仓库",
        "description": (repo.get("message") or "").strip() + "\n\n"
            "⚠️ 本源仅为索引与下载链接聚合，不托管、不重打包、不扫描 IPA。"
            "这些是第三方改版应用，可能被吊销证书、封停账号或植入恶意代码；"
            "安装前请自行核对 Bundle ID 与来源，不要侧载银行、支付、二次验证类应用，风险自负。",
        "iconURL": repo.get("sourceicon") or "",
        "website": SITE,
        "tintColor": "#E02B2B",
        "featuredApps": [],
        "apps": apps,
        "news": [],
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "source.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(source, f, ensure_ascii=False, separators=(",", ":"))

    print("apps:", len(apps), "| skipped:", skipped)
    print("size:", round(os.path.getsize(out) / 1024 / 1024, 2), "MB")


if __name__ == "__main__":
    import traceback
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        raise
