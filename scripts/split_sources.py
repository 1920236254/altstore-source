#!/usr/bin/env python3
"""
把大体积的 AltStore-v2 软件源按「分类 + 每 50 个一页」拆成多个小源 JSON。

背景: LiveContainer 客户端在单源超过 50 个 App 时出于性能原因隐藏浏览列表,
只能搜索 (见官方文档 Sources 备注)。拆成 ≤50 个/源的小源后, 每张卡片都能
直接展开浏览, 同时等效于按分类做了分组。

输入: 完整源 JSON (含 apps 数组)
输出:
  <OUT_DIR>/<key>/chunks/<category>-<page>.json  每个小源一份独立 JSON
  <OUT_DIR>/index.json                            所有小源的索引
  <OUT_DIR>/index.html                            手机端可读的索引页 (含 deep link)
"""
import json, os, re, math, datetime, urllib.parse, html, collections

CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", "50"))
OUT_DIR = os.environ.get("OUT_DIR", "chunks")
REPO_RAW = os.environ.get(
    "REPO_RAW",
    "https://raw.githubusercontent.com/1920236254/altstore-source/HEAD/",
)

RJY_SOURCE = os.environ.get("RJY_SOURCE", "rjy-source.json")
HORDE_SOURCE = os.environ.get("HORDE_SOURCE", "app-horde-livecontainer-source-compact.json")
XBS_SOURCE = os.environ.get("XBS_SOURCE", "xbs/source.json")
HJ_SOURCE = os.environ.get("HJ_SOURCE", "hj/source.json")

CATEGORY_LABELS = {
    "games": "游戏", "entertainment": "娱乐", "utilities": "工具",
    "productivity": "效率", "finance": "财务", "health": "健康",
    "education": "教育", "other": "其他", "photo": "摄影", "social": "社交",
    "travel": "出行", "music": "音乐", "news": "新闻", "navigation": "导航",
    "shopping": "购物", "sports": "体育",
}

SOURCES = [
    {
        "key": "rjy",
        "input": RJY_SOURCE,
        "prefix": "秒签",
        "base_identifier": "com.rjy.zsp12.miaoqian.chunk",
    },
    {
        "key": "horde",
        "input": HORDE_SOURCE,
        "prefix": "HORDE",
        "base_identifier": "com.crtghoul.app-horde.compact.chunk",
    },
    {
        "key": "xbs",
        "input": XBS_SOURCE,
        "prefix": "寻宝兽",
        "base_identifier": "com.xunbaoshou.appstore.chunk",
    },
    {
        "key": "hj",
        "input": HJ_SOURCE,
        "prefix": "胡椒",
        "base_identifier": "com.hujiao.appstore.merged.chunk",
    },
]


def cat_label(cat: str) -> str:
    return CATEGORY_LABELS.get(cat, cat or "其他")


def safe_slug(text: str) -> str:
    t = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return t or "other"


def load_source(path: str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_chunk(base: dict, cfg: dict, category: str, label: str,
                page: int, total_pages: int, apps: list) -> dict:
    ident = f"{cfg['base_identifier']}.{safe_slug(category)}.{page}"
    name = f"{cfg['prefix']} · {label} {page}/{total_pages}"
    return {
        "name": name,
        "identifier": ident,
        "subtitle": f"{len(apps)} 个应用 · {label} 第 {page}/{total_pages} 页",
        "description": base.get("description", ""),
        "iconURL": base.get("iconURL", ""),
        "website": base.get("website", ""),
        "tintColor": base.get("tintColor", ""),
        "featuredApps": [],
        "apps": apps,
        "news": [],
    }


def split_source(cfg: dict, index_sources: list):
    base = load_source(cfg["input"])
    apps = base.get("apps", [])
    groups = collections.defaultdict(list)
    for a in apps:
        groups[a.get("category") or "other"].append(a)

    out_root = os.path.join(OUT_DIR, cfg["key"])
    os.makedirs(out_root, exist_ok=True)

    index_categories = []
    total_chunks = 0
    for category in sorted(groups.keys()):
        group = sorted(groups[category], key=lambda a: (a.get("name") or "").lower())
        label = cat_label(category)
        pages = math.ceil(len(group) / CHUNK_SIZE)
        chunks = []
        for i in range(pages):
            page_no = i + 1
            slice_apps = group[i * CHUNK_SIZE:(i + 1) * CHUNK_SIZE]
            chunk = build_chunk(base, cfg, category, label,
                                page_no, pages, slice_apps)
            fname = f"{safe_slug(category)}-{page_no:02d}.json"
            rel = f"{cfg['key']}/{fname}"
            fpath = os.path.join(out_root, fname)
            with open(fpath, "w", encoding="utf-8") as f:
                json.dump(chunk, f, ensure_ascii=False, separators=(",", ":"))
            url = REPO_RAW + "chunks/" + rel
            chunks.append({
                "name": chunk["name"],
                "identifier": chunk["identifier"],
                "url": url,
                "deepLink": "livecontainer://source?url=" + urllib.parse.quote(url, safe=""),
                "count": len(slice_apps),
                "file": rel,
            })
        total_chunks += len(chunks)
        index_categories.append({
            "category": category,
            "label": label,
            "count": len(group),
            "chunks": chunks,
        })

    index_sources.append({
        "key": cfg["key"],
        "label": base.get("name", cfg["key"]),
        "iconURL": base.get("iconURL", ""),
        "totalApps": len(apps),
        "totalChunks": total_chunks,
        "categories": index_categories,
    })
    print(f"[{cfg['key']}] apps={len(apps)} chunks={total_chunks} "
          f"categories={len(index_categories)}")


def render_html(index: dict) -> str:
    parts = [
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        f"<title>软件源索引 · {index['totalChunks']} 个小源</title>",
        "<style>",
        "body{font-family:-apple-system,BlinkMacSystemFont,'PingFang SC',sans-serif;",
        "margin:0;background:#f2f3f7;color:#1a1a1a;padding:16px;}",
        "h1{font-size:20px;margin:8px 0 4px;} .sub{color:#666;font-size:13px;margin-bottom:16px;}",
        ".src{background:#fff;border-radius:14px;padding:14px;margin-bottom:16px;",
        "box-shadow:0 1px 3px rgba(0,0,0,.08);}",
        ".src h2{font-size:16px;margin:0 0 2px;} .src .meta{color:#666;font-size:12px;}",
        ".cat{margin-top:12px;} .cat h3{font-size:14px;margin:0 0 8px;color:#444;}",
        ".grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px;}",
        ".card{border:1px solid #e5e7eb;border-radius:10px;padding:10px;font-size:13px;}",
        ".card .n{font-weight:600;} .card .c{color:#666;font-size:12px;margin-top:2px;}",
        "a.card{display:block;text-decoration:none;color:inherit;}",
        "</style></head><body>",
        f"<h1>软件源索引</h1><div class='sub'>共 {index['totalApps']} 个应用 · "
        f"{index['totalChunks']} 个小源 · 每源 ≤ {index['chunkSize']} 个 · "
        f"生成于 {html.escape(index['generatedAt'])}</div>",
    ]
    for src in index["sources"]:
        parts.append(f"<div class='src'><h2>{html.escape(src['label'])}</h2>"
                     f"<div class='meta'>{src['totalApps']} 个应用 · "
                     f"{src['totalChunks']} 个小源</div>")
        for cat in src["categories"]:
            parts.append(f"<div class='cat'><h3>{html.escape(cat['label'])} "
                         f"({cat['count']})</h3><div class='grid'>")
            for ch in cat["chunks"]:
                parts.append(
                    f"<a class='card' href='{html.escape(ch['deepLink'])}'>"
                    f"<div class='n'>{html.escape(ch['name'])}</div>"
                    f"<div class='c'>{ch['count']} 个应用</div></a>"
                )
            parts.append("</div></div>")
        parts.append("</div>")
    parts.append("</body></html>")
    return "".join(parts)


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    index_sources = []
    for cfg in SOURCES:
        if not os.path.exists(cfg["input"]):
            print(f"[skip] {cfg['key']}: 输入不存在 {cfg['input']}")
            continue
        split_source(cfg, index_sources)

    index = {
        "generatedAt": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "chunkSize": CHUNK_SIZE,
        "totalApps": sum(s["totalApps"] for s in index_sources),
        "totalChunks": sum(s["totalChunks"] for s in index_sources),
        "sources": index_sources,
    }
    with open(os.path.join(OUT_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    with open(os.path.join(OUT_DIR, "index.html"), "w", encoding="utf-8") as f:
        f.write(render_html(index))
    print(f"index: apps={index['totalApps']} chunks={index['totalChunks']}")


if __name__ == "__main__":
    main()
