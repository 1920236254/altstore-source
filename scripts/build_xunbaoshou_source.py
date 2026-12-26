#!/usr/bin/env python3
"""
把寻宝兽软件源 (https://top.xunbaoshou.com/appstore) 的 ESign/轻松签 repo JSON
转换成 LiveContainer / AltStore-v2 兼容的源 JSON, 输出到 xbs/source.json。

要点:
  * 该源 1056 条里 919 条 lock=1 且 downloadURL 为空(需要在源内购买解锁码才会下发下载链接),
    这些条目 LiveContainer 无法安装, 因此默认只收录 lock=0 且直链为 IPA 的条目。
  * 源数据不含 bundleIdentifier, 按名称合成 com.xunbaoshou.<slug>（重名加 .alt2）。
  * type: 0 公告, 1 应用, 2 游戏, 3 影音, 4 工具, 5 插件(非 IPA)。
  * 直链 https://top.xbsrjfx.com/... 会 302 到 CDN, 每次请求动态签发, 源里存的是稳定地址。
"""
import json, os, re, hashlib, unicodedata, urllib.request, urllib.parse, time

SITE = "https://top.xunbaoshou.com/appstore"
OUT_DIR = os.environ.get("XBS_OUT", "xbs")

CATEGORY = {"2": "games", "3": "entertainment"}
SKIP_EXT = {"deb", "dylib", "zip", "xbs"}
SKIP_TYPE = {"0"}  # 公告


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
    all_apps = repo.get("apps", [])
    used_ids, apps = set(), []
    skipped = {"locked": 0, "web": 0, "non-ipa": 0, "no-url": 0, "notice": 0}

    for a in all_apps:
        url = (a.get("downloadURL") or "").strip()
        if str(a.get("type")) in SKIP_TYPE:
            skipped["notice"] += 1
            continue
        if str(a.get("lock", "0")) != "0" or not url:
            skipped["locked"] += 1
            continue
        if url.startswith("http") and ext_of(url) in SKIP_EXT:
            skipped["non-ipa"] += 1
            continue
        if not url:
            skipped["no-url"] += 1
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
        try:
            size = int(float(a.get("size") or 0))
        except (ValueError, TypeError):
            size = 0

        version = str(a.get("version") or "1.0")
        date = a.get("versionDate") or "1970-01-01T00:00:00Z"

        apps.append({
            "name": a["name"],
            "bundleIdentifier": bundle_id,
            "developerName": "寻宝兽软件源",
            "subtitle": first_line(desc) or "应用 / 游戏 / 影音",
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
            "version": version,
            "versionDate": date,
            "versionDescription": desc,
            "downloadURL": url,
            "size": size,
        })

    source = {
        "name": repo.get("name", "寻宝兽软件源"),
        "identifier": "com.xunbaoshou.appstore.livecontainer",
        "subtitle": f"{len(apps)} 个可直接安装的应用，另 {skipped['locked']} 个需源内解锁",
        "description": (repo.get("message") or "").strip() + "\n\n"
            "⚠️ 本源仅为索引与下载链接聚合，不托管、不重打包、不扫描 IPA。"
            "解锁条目（lock=1）在未购买解锁码时不提供直链，已从本源剔除；"
            "第三方改版应用可能被吊销证书、封停账号或植入恶意代码，安装前请自行核对，风险自负。",
        "iconURL": repo.get("sourceicon") or "",
        "website": SITE,
        "tintColor": "#F59E0B",
        "featuredApps": [],
        "apps": apps,
        "news": [],
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "source.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(source, f, ensure_ascii=False, separators=(",", ":"))

    # 被锁条目名单，供参考
    locked = [{"name": a["name"], "type": a.get("type"), "version": str(a.get("version") or ""),
               "versionDate": a.get("versionDate") or "", "size": a.get("size") or 0}
              for a in all_apps
              if str(a.get("lock", "0")) != "0" and str(a.get("type")) not in SKIP_TYPE]
    with open(os.path.join(OUT_DIR, "locked-apps.json"), "w", encoding="utf-8") as f:
        json.dump(locked, f, ensure_ascii=False, indent=2)

    print("apps:", len(apps), "| locked:", len(locked), "| skipped:", skipped)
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
