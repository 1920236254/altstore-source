#!/usr/bin/env python3
"""
根据 manifest.json 监听 GitHub Releases，生成 / 更新 AltStore / SideStore 源 JSON。

输入：
  - manifest.json（路径由环境变量 MANIFEST 指定，默认 ./manifest.json）
  - 已存在的 apps.json（保留历史版本与旧公告）

输出：
  - apps.json（路径由环境变量 OUTPUT 指定，默认 ./apps.json）

鉴权：
  - 环境变量 GH_TOKEN（工作流里自动注入 secrets.GITHUB_TOKEN）。
    不带 token 也能访问公开仓库，但 API 速率限制更严。

说明：
  - 只做“索引生成”，不签名、不重打包 IPA；IPA 直链必须是公开可匿名下载的。
  - 单个 App 拉取失败时会回退到上一次的 apps.json 条目，避免临时故障清空源。
"""

import fnmatch
import json
import os
import plistlib
import re
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile

API = "https://api.github.com"
USER_AGENT = "altstore-source-generator"

MANIFEST_PATH = os.environ.get("MANIFEST", "manifest.json")
OUTPUT_PATH = os.environ.get("OUTPUT", "apps.json")
GH_TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")

# 本源只保留两类：工具（utilities）、游戏（games）
VALID_CATEGORIES = {"utilities", "games"}


def http_get(url):
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", USER_AGENT)
    if GH_TOKEN:
        req.add_header("Authorization", f"Bearer {GH_TOKEN}")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_releases(repo, per_page=100):
    url = f"{API}/repos/{repo}/releases?per_page={per_page}"
    try:
        return http_get(url)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"GitHub API 返回 {e.code}（仓库不存在、私有或被限流）")


def pick_asset(release, pattern):
    """在 Release 附件里挑出 IPA，pattern 为 fnmatch 风格，默认 *.ipa。"""
    assets = [a for a in release.get("assets", [])
              if a.get("name", "").lower().endswith(".ipa")]
    if pattern:
        matched = [a for a in assets if fnmatch.fnmatch(a["name"].lower(), pattern.lower())]
        if matched:
            assets = matched
    return assets[0] if assets else None


def normalize_version(tag):
    tag = (tag or "").strip()
    return tag[1:] if tag.startswith("v") else tag


def read_info_plist(asset_url):
    """下载 IPA 并读取 Payload/*.app/Info.plist，返回 dict；失败返回 {}。"""
    if not asset_url:
        return {}
    path = None
    try:
        req = urllib.request.Request(asset_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
        with tempfile.NamedTemporaryFile(suffix=".ipa", delete=False) as f:
            f.write(data)
            path = f.name
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist()
                     if re.match(r"Payload/[^/]+/Info\.plist$", n)]
            if not names:
                return {}
            with zf.open(names[0]) as p:
                return plistlib.load(p)
    except Exception:
        return {}
    finally:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass


def build_version_entry(app_cfg, release, asset, info):
    tag = release.get("tag_name") or release.get("name") or ""
    version = normalize_version(tag)
    build = None
    min_os = app_cfg.get("minOSVersion")

    if info:
        version = info.get("CFBundleShortVersionString", version)
        build = info.get("CFBundleVersion")
        min_os = info.get("MinimumOSVersion", min_os)

    entry = {
        "version": version,
        "date": release.get("published_at") or release.get("created_at"),
        "localizedDescription": release.get("body") or app_cfg.get("localizedDescription", ""),
        "downloadURL": asset["browser_download_url"],
        "size": asset["size"],
    }
    if build:
        entry["buildVersion"] = str(build)
    if min_os:
        entry["minOSVersion"] = str(min_os)
    return entry


def collect_versions(app_cfg, releases, existing_versions):
    skip_pre = app_cfg.get("stripPrerelease", True)
    max_versions = int(app_cfg.get("maxVersions", 1))
    max_history = int(app_cfg.get("maxHistory", 0))

    versions = []
    seen = set()
    info = {}
    for rel in releases:
        if skip_pre and (rel.get("prerelease") or rel.get("draft")):
            continue
        asset = pick_asset(rel, app_cfg.get("assetPattern"))
        if not asset:
            continue

        info = {}
        if app_cfg.get("readInfoPlist", True):
            info = read_info_plist(asset["browser_download_url"])

        entry = build_version_entry(app_cfg, rel, asset, info)
        key = f"{entry['version']}@{entry['downloadURL']}"
        if key in seen:
            continue
        seen.add(key)
        versions.append(entry)
        if len(versions) >= max_versions:
            break

    # 保留上一次源里已有、但本次未拉到的旧版本（可回滚）
    if max_history > 0:
        existing_keys = {f"{v['version']}@{v['downloadURL']}" for v in versions}
        for v in existing_versions:
            key = f"{v['version']}@{v['downloadURL']}"
            if key not in existing_keys:
                versions.append(v)
        versions = versions[:max_versions + max_history]

    return versions, info


def build_app(app_cfg, existing_apps):
    repo = app_cfg["repo"]
    existing = existing_apps.get(app_cfg.get("bundleIdentifier", ""), {})
    existing_versions = existing.get("versions", [])

    releases = fetch_releases(repo)
    versions, info = collect_versions(app_cfg, releases, existing_versions)

    bundle_id = app_cfg.get("bundleIdentifier") or info.get("CFBundleIdentifier")
    if not bundle_id:
        raise RuntimeError(f"缺少 bundleIdentifier：请在 manifest 里为 {repo} 手动填写")

    name = (app_cfg.get("name")
            or info.get("CFBundleDisplayName")
            or info.get("CFBundleName")
            or repo.split("/")[-1])

    category = app_cfg.get("category", "utilities")
    if category not in VALID_CATEGORIES:
        category = "utilities"

    app = {
        "name": name,
        "bundleIdentifier": bundle_id,
        "developerName": app_cfg.get("developerName", ""),
        "subtitle": app_cfg.get("subtitle", ""),
        "localizedDescription": app_cfg.get("localizedDescription", ""),
        "iconURL": app_cfg.get("iconURL", ""),
        "category": category,
        "versions": versions,
        "appPermissions": app_cfg.get(
            "permissions", {"entitlements": [], "privacy": {}}
        ),
    }
    if app_cfg.get("tintColor"):
        app["tintColor"] = app_cfg["tintColor"]
    if app_cfg.get("screenshots"):
        app["screenshots"] = app_cfg["screenshots"]
    return app


def build_news(apps, existing_news):
    news = list(existing_news)
    existing_ids = {n.get("identifier") for n in news}
    for app in apps:
        if not app["versions"]:
            continue
        latest = app["versions"][0]
        nid = f"{app['bundleIdentifier']}@{latest['version']}"
        if nid in existing_ids:
            continue
        news.insert(0, {
            "title": f"{app['name']} {latest['version']}",
            "identifier": nid,
            "caption": app.get("subtitle", ""),
            "date": latest["date"],
            "appID": app["bundleIdentifier"],
        })
    news.sort(key=lambda n: n.get("date") or "", reverse=True)
    return news


def main():
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        manifest = json.load(f)

    # 已存在的源：保留历史版本与公告，避免临时故障导致丢失
    existing = {}
    if os.path.exists(OUTPUT_PATH):
        with open(OUTPUT_PATH, encoding="utf-8") as f:
            existing = json.load(f)
    existing_apps = {a["bundleIdentifier"]: a for a in existing.get("apps", [])}
    existing_news = existing.get("news", [])

    source_meta = manifest.get("source", {})
    apps = []
    for app_cfg in manifest.get("apps", []):
        try:
            apps.append(build_app(app_cfg, existing_apps))
        except Exception as e:
            print(f"::warning:: 处理 {app_cfg.get('repo')} 失败：{e}", file=sys.stderr)
            fallback = existing_apps.get(app_cfg.get("bundleIdentifier", ""))
            if fallback:
                apps.append(fallback)

    source = {
        "name": source_meta.get("name", "My AltStore Source"),
    }
    for key in ("identifier", "subtitle", "description", "iconURL",
                "headerURL", "website", "tintColor"):
        if source_meta.get(key):
            source[key] = source_meta[key]

    featured = [a["bundleIdentifier"] for a in apps
                if a["bundleIdentifier"] in source_meta.get("featuredApps", [])]
    if featured:
        source["featuredApps"] = featured

    source["apps"] = apps
    source["news"] = build_news(apps, existing_news)

    with open(OUTPUT_PATH, "w", encoding="utf-8") as f:
        json.dump(source, f, ensure_ascii=False, indent=2)
        f.write("\n")

    print(f"已写入 {OUTPUT_PATH}：{len(apps)} 个 App，{len(source['news'])} 条公告")


if __name__ == "__main__":
    main()
