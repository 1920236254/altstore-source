#!/usr/bin/env python3
"""
把 APP_HORDE (https://app-horde.pages.dev) 的聚合索引
转换成 LiveContainer / AltStore-v2 兼容的软件源 JSON。

数据来源: data/meta.json + data/cats/*.json (站点公开数据接口)
"""
import json, glob, re, os, hashlib, unicodedata

SITE = "https://app-horde.pages.dev"
SRC = os.environ.get("HORDE_DATA", "/tmp/horde")  # 缓存目录: meta.json + cats/*.json
OUT_DIR = os.environ.get("HORDE_OUT", ".")

TINTS = ["#FF3B30", "#FF9500", "#FFCC00", "#34C759", "#00C7BE", "#30B0C7",
         "#007AFF", "#5856D6", "#AF52DE", "#FF2D55", "#A2845E", "#8E8E93"]

CATEGORY = {
    "Social": "social",
    "Photo & video": "photo",
    "Music & video": "entertainment",
    "AI": "productivity",
    "Health": "health",
    "Learning": "education",
    "Productivity": "productivity",
    "Travel": "travel",
    "Finance": "finance",
    "Utilities": "utilities",
    "Games": "games",
    "Other": "other",
}


def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    t = re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").lower()
    return t[:40] or "app"


def iso(date_str: str) -> str:
    """'2026-11-16' -> '2026-11-16T00:00:00Z'（已是 ISO 的原样返回）"""
    if not date_str:
        return "1970-01-01T00:00:00Z"
    d = date_str.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}$", d):
        return d + "T00:00:00Z"
    return d.replace(" ", "T")


def clean(text: str, limit: int = 6000) -> str:
    if not text:
        return ""
    t = str(text).replace("\r\n", "\n").strip()
    t = re.sub(r"[ \t]+", " ", t)
    return t[:limit]


def is_ipa(url: str) -> bool:
    """接受 .ipa 直链，也接受 starfiles / sharepoint / gdrive 这类无扩展名下载端点"""
    if not url or not url.lower().startswith("http"):
        return False
    path = url.split("?")[0].lower()
    tail = path.rsplit("/", 1)[-1]
    if "." in tail:
        return tail.endswith(".ipa") or tail.endswith(".tipa")
    return True


def collect_versions(app):
    """把各仓库的版本历史合并成 AltStore versions 数组（去重、优先非失效、按日期倒序）"""
    dead = {u for u in (app.get("dead") or []) if u}
    rows, fallback = [], []
    vh = app.get("vh") or {}
    for repo, builds in vh.items():
        for b in builds or []:
            if not isinstance(b, list) or len(b) < 3:
                continue
            ver, date, url = b[0], b[1], b[2]
            notes = b[3] if len(b) > 3 else ""
            if not is_ipa(url):
                continue
            row = (str(ver or app.get("lv") or "0"), iso(date), url, clean(notes, 4000))
            (fallback if url in dead else rows).append(row)

    if not rows:  # 没有可用历史时退回最新直链
        for repo, url in (app.get("dl") or {}).items():
            if is_ipa(url):
                row = (str(app.get("lv") or "0"), iso(app.get("updDate")), url,
                       clean(app.get("desc"), 1500))
                (fallback if url in dead else rows).append(row)

    if not rows and fallback:  # 全部被标记失效：仍然收录，并标注
        rows = [(v, d, u, (n + "\n\n⚠️ 该构建在索引里被标记为疑似失效，可能无法下载。").strip())
                for v, d, u, n in fallback]

    seen, uniq = set(), []
    for r in rows:
        key = (r[0], r[2])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(r)
    uniq.sort(key=lambda r: r[1], reverse=True)

    size = app.get("sz") if isinstance(app.get("sz"), int) else 0
    versions = []
    for ver, date, url, notes in uniq[:8]:
        versions.append({
            "version": ver,
            "date": date,
            "localizedDescription": notes or clean(app.get("desc"), 1500),
            "downloadURL": url,
            "size": size,
        })
    return versions


def fetch_data():
    """从站点公开数据接口拉取 meta.json 与 cats/*.json（已存在则用缓存）"""
    import urllib.request, urllib.error, time
    os.makedirs(os.path.join(SRC, "cats"), exist_ok=True)

    def get(rel, path, optional=False):
        if os.path.exists(path) and os.path.getsize(path) > 0:
            return True
        last = None
        for attempt in range(3):
            try:
                req = urllib.request.Request(
                    f"{SITE}/data/{rel}",
                    headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                                           "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36",
                             "Accept": "application/json,*/*"},
                )
                with urllib.request.urlopen(req, timeout=60) as r:
                    open(path, "wb").write(r.read())
                print("fetched", rel)
                return True
            except Exception as e:
                last = e
                time.sleep(3 * (attempt + 1))
        print(f"WARN: fetch {rel} failed: {last}")
        return optional

    if not get("meta.json", os.path.join(SRC, "meta.json")):
        raise SystemExit("meta.json 拉取失败，中止生成")
    meta = json.load(open(os.path.join(SRC, "meta.json")))
    for sector, file in meta["catfiles"].items():
        get(file, os.path.join(SRC, file), optional=True)
    return meta


def main():
    meta = fetch_data()
    raw = []
    for f in sorted(glob.glob(os.path.join(SRC, "cats", "*.json"))):
        try:
            raw += json.load(open(f))
        except Exception as e:
            print(f"WARN: skip bad category file {f}: {e}")

    used_ids, apps, skipped = set(), [], 0

    for a in raw:
        versions = collect_versions(a)
        if not versions:
            skipped += 1
            continue

        bundles = [b for b in (a.get("bundle") or []) if b]
        bundle_id = bundles[0] if bundles else "com.apphorde." + slug(a.get("name"))
        base, n = bundle_id, 1
        while bundle_id.lower() in used_ids:
            n += 1
            bundle_id = f"{base}.alt{n}"
        used_ids.add(bundle_id.lower())

        info = a.get("it") or {}
        title = clean(info.get("name") or a.get("name"), 120)
        desc = clean(info.get("d") or a.get("desc"), 6000)
        icon = a.get("icon") or a.get("fb") or ""
        tweak = clean(a.get("tweak"), 120)
        sector = a.get("sector") or "Other"
        tint = TINTS[int(hashlib.md5(a.get("name", "").encode()).hexdigest(), 16) % len(TINTS)]

        app = {
            "name": title,
            "bundleIdentifier": bundle_id,
            "developerName": clean(a.get("dev") or "APP_HORDE", 80),
            "subtitle": tweak or f"{a.get('n', 1)} builds indexed",
            "localizedDescription": desc or tweak or title,
            "iconURL": icon,
            "tintColor": tint,
            "category": CATEGORY.get(sector, "other"),
            "screenshots": [s for s in (a.get("shots") or []) if s][:4],
            "versions": versions,
            # 兼容只读 v1 字段的老解析器
            "version": versions[0]["version"],
            "versionDate": versions[0]["date"],
            "versionDescription": versions[0]["localizedDescription"],
            "downloadURL": versions[0]["downloadURL"],
            "size": versions[0]["size"],
        }
        if info.get("v"):
            app["version"] = versions[0]["version"]
        if a.get("risk"):
            app["subtitle"] = (app["subtitle"] + " · risk flagged")[:120]
        apps.append(app)

    def bid_of(name):
        for a in raw:
            if a.get("name") == name and a.get("bundle"):
                return a["bundle"][0]
        return None

    featured = [b for b in (bid_of("Delta"), bid_of("PPSSPP"), bid_of("RetroArch"),
                            bid_of("uYou"), bid_of("YouTube")) if b]

    source = {
        "name": "APP_HORDE",
        "identifier": "com.crtghoul.app-horde.livecontainer",
        "subtitle": "15,746 apps · 20,802 builds · 16 repos (full)",
        "description": (
            "APP_HORDE 是 https://app-horde.pages.dev 的聚合索引，收录 AppTesters、CyPwn、Quantum、"
            "Quantum+、Accretion、IPAOMTK、WuXu's、SideStore、AltStore、OatmealDome、UTM、iSH、"
            "Burrito、Drifty、Provenance、PokeMMO 等 16 个侧载仓库的越狱/改版 IPA。\n\n"
            "⚠️ 免责声明：本站仅为索引，安装包全部由第三方仓库托管，未做任何安全扫描。"
            "安装前请自行核对 bundle ID、仓库来源与 tweak 名称；不要侧载银行、支付、二次验证类应用。"
            "改版应用可能被吊销证书、封停账号或植入恶意代码，使用风险自负。"
        ),
        "iconURL": "https://crtghoul.github.io/app-horde/og.jpg",
        "headerURL": "https://crtghoul.github.io/app-horde/og.jpg",
        "website": "https://app-horde.pages.dev",
        "tintColor": "#E02B2B",
        "featuredApps": list(dict.fromkeys(featured)),
        "apps": apps,
        "news": [],
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, "source.json")
    with open(out, "w", encoding="utf-8") as f:
        json.dump(source, f, ensure_ascii=False, separators=(",", ":"))
    # 紧凑版：只保留最新构建 + 精简描述，条数不变但体积减半
    compact = dict(source)
    compact["name"] = "APP_HORDE COMPACT"
    compact["identifier"] = "com.crtghoul.app-horde.livecontainer.compact"
    compact["subtitle"] = "15,746 apps · latest build only (compact)"
    compact["apps"] = [{
        "name": a["name"],
        "bundleIdentifier": a["bundleIdentifier"],
        "developerName": a["developerName"],
        "subtitle": a["subtitle"][:90],
        "localizedDescription": (a["localizedDescription"] or a["subtitle"])[:400],
        "iconURL": a["iconURL"],
        "tintColor": a["tintColor"],
        "category": a["category"],
        "versions": [{
            "version": a["versions"][0]["version"],
            "date": a["versions"][0]["date"],
            "localizedDescription": a["versions"][0]["localizedDescription"][:200],
            "downloadURL": a["versions"][0]["downloadURL"],
            "size": a["versions"][0]["size"],
        }],
    } for a in apps]
    out2 = os.path.join(OUT_DIR, "source-compact.json")
    with open(out2, "w", encoding="utf-8") as f:
        json.dump(compact, f, ensure_ascii=False, separators=(",", ":"))

    for path in (out, out2):
        print(os.path.basename(path), "->",
              round(os.path.getsize(path) / 1024 / 1024, 2), "MB")
    print("apps:", len(apps), "skipped:", skipped,
          "versions total:", sum(len(a["versions"]) for a in apps))


if __name__ == "__main__":
    import traceback
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise
