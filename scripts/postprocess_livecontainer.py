#!/usr/bin/env python3
"""
把 build_hujiao_source.py 刚写出的全量 hj/apps.json（含暂无直链的空 downloadURL 条目）
后处理成 LiveContainer「选项 → 源 → 添加源」可直接加载的严格 AltStore-v2 源：

  hj/apps.json / hj/source.json   严格版：只保留有合法 IPA 直链的条目，
                                  所有 URL 字段都是合法 http(s) 地址。
                                  Swift 的 JSONDecoder 遇到空串 URL 会抛错 → 整份源加载失败，
                                  所以空 downloadURL 条目必须从主源里剔除。
  hj/all-apps.json                全量目录（含暂无直链条目），供 build_hujiao_native.py
                                  重建胡椒原生 appstore.json 与人工备查。

环境变量：HJ_OUT 输出目录（默认 hj）
"""
import json
import os
import urllib.parse

OUT_DIR = os.environ.get("HJ_OUT", "hj")
MARKER = "\n本文件只收录带有效直链的"


def is_url(v):
    return isinstance(v, str) and v.startswith(("http://", "https://"))


def is_ipa(u):
    p = urllib.parse.urlparse(u).path.lower()
    return p.endswith(".ipa") or p.endswith(".tipa")


def main():
    src = os.path.join(OUT_DIR, "apps.json")
    all_path = os.path.join(OUT_DIR, "all-apps.json")
    with open(src, "r", encoding="utf-8") as f:
        d = json.load(f)
    apps = d.get("apps") or []

    # 幂等兜底：若本轮读到的 apps.json 已经是严格版（全部带直链），改读 all-apps.json 取全量
    if apps and all(is_url(a.get("downloadURL", "")) for a in apps) and os.path.exists(all_path):
        with open(all_path, "r", encoding="utf-8") as f:
            d = json.load(f)
            apps = d.get("apps") or []

    icon = d.get("iconURL") or ""
    strict = []
    for a in apps:
        vs = [v for v in (a.get("versions") or [])
              if isinstance(v, dict) and is_url(v.get("downloadURL", "")) and is_ipa(v["downloadURL"])]
        if not vs:
            continue
        a2 = dict(a)
        a2["versions"] = vs
        v = vs[0]
        a2["version"] = v.get("version") or a.get("version") or "1.0"
        a2["versionDate"] = v.get("date") or a.get("versionDate") or "1970-01-01T00:00:00Z"
        a2["versionDescription"] = v.get("localizedDescription") or a.get("localizedDescription") or ""
        a2["downloadURL"] = v["downloadURL"]
        a2["size"] = v.get("size") or 0
        if not is_url(a2.get("iconURL", "")) and is_url(icon):
            a2["iconURL"] = icon
        strict.append(a2)

    full = dict(d)
    full["subtitle"] = f"{len(apps)} 个应用 / 游戏 · 实用工具 + 休闲游戏（全量目录）"
    full["apps"] = apps
    full["sourceURL"] = "https://raw.githubusercontent.com/1920236254/altstore-source/main/hj/all-apps.json"
    with open(all_path, "w", encoding="utf-8") as f:
        json.dump(full, f, ensure_ascii=False, separators=(",", ":"))

    lc = dict(d)
    lc["apps"] = strict
    lc["subtitle"] = f"{len(strict)} 个可直装应用 / 游戏 · 实用工具 + 休闲游戏"
    lc["sourceURL"] = "https://raw.githubusercontent.com/1920236254/altstore-source/main/hj/apps.json"
    desc = d.get("description") or ""
    if MARKER in desc:
        desc = desc.split(MARKER)[0]
    lc["description"] = desc + (
        MARKER + f" {len(strict)} 条（LiveContainer 严格解码要求）；"
        f"全部 {len(apps)} 条目录（含暂无直链的）见 hj/all-apps.json 与 hj/locked-apps.json。")
    blob = json.dumps(lc, ensure_ascii=False, separators=(",", ":"))
    with open(src, "w", encoding="utf-8") as f:
        f.write(blob)
    with open(os.path.join(OUT_DIR, "source.json"), "w", encoding="utf-8") as f:
        f.write(blob)
    print(f"LiveContainer strict apps.json: {len(strict)} apps "
          f"({round(len(blob.encode('utf-8')) / 1024 / 1024, 2)} MB); "
          f"all-apps.json: {len(apps)} apps")


if __name__ == "__main__":
    main()
