#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
石猴软件源「解锁版」构建脚本（AltStore-v2 / BariStore / LiveContainer / SideStore）

背景
----
https://repo.lxq519.xyz/appstore 是轻松签 appstore JSON，全部条目 lock=1、downloadURL=""，
源站网关门只放行 /appstore、/promo.js、/logo.png、/icon/*；其余路径统一
403「授权码无效或已过期」，官方解锁码仅在公众号「iOS折腾笔记」一机一码发放。

做法（和 xbs/apps.json 的「寻宝兽软件源（解锁版）」同一思路：把每个应用的直链补齐）
--------------------------------------------------------------------------------
按「同名应用 = 同一个 IPA」在多个可匿名下载的直链池里找链接，找到即填进 downloadURL：
  1. 源站自身 downloadURL（当前全空，留作以后放开时自动生效）
  2. 寻宝兽 AList 游客接口（top.xbsrjfx.com 的 /ipa/rj、/ipa/yx，list 返回 sign，拼签名直链）
  3. 胡椒源已解锁直链（仓库里的 hj/apps.json，alist.hujiao.xyz 的 /d/ 直链）
  4. 6 个公开 AltStore 目录（复用 build_shihou_usable.py 的 ALIASES / 打分 / GITHUB_PICKS）
所有候选按「版本号是否相等 + 文件字节大小是否吻合 + 来源」打分，再逐条 HEAD/Range 实测，
取第一条真实可下载的直链；找不到可下载直链的条目写进 shihou/locked-apps.json 供排查。

产物（SHIHOU_OUT，默认 shihou/）
  apps.json          石猴软件源（解锁版）· AltStore-v2 源（与 xbs/apps.json 同款文件名）
  source.json        同内容别名，兼容旧链接
  locked-apps.json   仍缺直链的条目（name / version / type / reason）

环境变量
  SHIHOU_SITE           源地址
  SHIHOU_OUT            输出目录（默认 shihou）
  SHIHOU_CATALOG_DIR    本地公开目录缓存目录（不设则联网拉 6 个目录）
  HJ_JSON               胡椒已解锁源路径（默认 hj/apps.json；缺失则跳过）
  XBS_APPS              寻宝兽成品源路径（默认 xbs/apps.json，AList 拉取失败时兜底）
  SHIHOU_XBS_ALIST      寻宝兽 AList 地址（默认 https://top.xbsrjfx.com）
  SHIHOU_CHECK          1/0 是否实测直链（默认 1）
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

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import build_shihou_usable as U  # noqa: E402  复用 norm / check_url / 公开目录匹配 / GITHUB_PICKS

SITE = os.environ.get("SHIHOU_SITE", "https://repo.lxq519.xyz/appstore").strip()
OUT_DIR = os.environ.get("SHIHOU_OUT", "shihou").strip() or "shihou"
CATALOG_DIR = os.environ.get("SHIHOU_CATALOG_DIR") or None
HJ_JSON = os.environ.get("HJ_JSON", "hj/apps.json").strip()
XBS_APPS = os.environ.get("XBS_APPS", "xbs/apps.json").strip()
XBS_ALIST = os.environ.get("SHIHOU_XBS_ALIST", "https://top.xbsrjfx.com").rstrip("/")
CHECK = os.environ.get("SHIHOU_CHECK", "1") != "0"

BROWSER_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
VER_SUFFIX = re.compile(r"[\s_\-]+v?\d[\d.]*(?:[-_]\d+)?$")

# 人工核对过的别名：石猴名称 → [(直链池, 池里的应用名)]
#   Minis → 胡椒 'Open Minis'（版本 1.16 一致）
#   Songloft → 公开目录 '[影音] songloft-player'（版本 2.13.17、字节 30.9MB 一致）
#   Loon巨魔版 / Loon TF → 胡椒 'Loon'（同款 Loon，池里为 3.5.2）
EXTRA_ALIASES = {
    "Minis": [("hj", "Open Minis")],
    "Songloft": [("catalog", "songloft-player")],
    "Loon巨魔版": [("hj", "Loon")],
    "Loon TF": [("hj", "Loon")],
}


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm_text(s):
    return U.norm(s)


def vnorm(v):
    return re.sub(r"[^0-9a-z.]", "", str(v or "").lower()).lstrip("v")


def is_ipa(url):
    return urllib.parse.urlparse(str(url or "")).path.lower().endswith((".ipa", ".tipa"))


def first_line(text, limit=90):
    for line in str(text or "").splitlines():
        line = line.strip("•·-–—* ❶❷❸❹❺❻❽❾ ")
        if line:
            return line[:limit]
    return ""


# ----------------------------- 寻宝兽 AList（游客可读） ----------------------------- #
def alist_post(path, payload, timeout=40):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                XBS_ALIST + path, data=data,
                headers={"User-Agent": BROWSER_UA, "Content-Type": "application/json", "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"AList {path} 请求失败: {last}")


def alist_list_all(path):
    items, page = [], 1
    while True:
        r = alist_post("/api/fs/list", {"path": path, "password": "", "page": page,
                                        "per_page": 500, "refresh": False})
        d = r.get("data") or {}
        content = d.get("content") or []
        items.extend(content)
        if len(items) >= (d.get("total") or 0) or not content:
            break
        page += 1
    return items


def alist_get_sign(path):
    try:
        r = alist_post("/api/fs/get", {"path": path, "password": ""})
        d = r.get("data") or {}
        return d.get("sign") or ""
    except Exception:  # noqa: BLE001
        return ""


def xbs_candidates_from_alist():
    out = []
    for sub, kind in (("/ipa/rj", "rj"), ("/ipa/yx", "yx")):
        items = alist_list_all(sub)
        for it in items:
            if it.get("is_dir"):
                continue
            fname = it.get("name") or ""
            if not fname.lower().endswith((".ipa", ".0ipa")):
                continue
            sign = it.get("sign") or ""
            if not sign:
                sign = alist_get_sign(f"{sub}/{fname}")
            if not sign:
                continue
            url = f"{XBS_ALIST}/d/ipa/{kind}/{urllib.parse.quote(fname)}?sign={sign}"
            base = os.path.splitext(fname)[0]
            m = VER_SUFFIX.search(base)
            ver = m.group(0).strip(" _-") if m else ""
            core = VER_SUFFIX.sub("", base) or base
            out.append({"kind": "xbs", "src": f"xbs:{kind}/{fname}", "name": core,
                        "version": ver.lstrip("vV"), "size": int(it.get("size") or 0), "url": url})
    return out


def xbs_candidates_from_repo():
    if not os.path.exists(XBS_APPS):
        return []
    try:
        d = json.load(open(XBS_APPS, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    out = []
    for a in d.get("apps") or []:
        u = str(a.get("downloadURL") or "")
        if is_ipa(u):
            out.append({"kind": "xbs", "src": "xbs:repo", "name": a.get("name") or "",
                        "version": str(a.get("version") or ""), "size": int(a.get("size") or 0), "url": u})
    return out


# ----------------------------- 胡椒（已解锁 alist 直链） ----------------------------- #
def hj_candidates():
    if not os.path.exists(HJ_JSON):
        return []
    try:
        d = json.load(open(HJ_JSON, encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return []
    out = []
    for a in d.get("apps") or []:
        u = str(a.get("downloadURL") or "").strip()
        if is_ipa(u):
            out.append({"kind": "hj", "src": "hj:" + str(a.get("name") or ""), "name": a.get("name") or "",
                        "version": str(a.get("version") or ""), "size": int(a.get("size") or 0), "url": u})
    return out


# ----------------------------- 候选打分与挑选 ----------------------------- #
def add_index(idx, cands):
    for c in cands:
        for k in {norm_text(c["name"]), norm_text(U.core(c["name"]))}:
            if k:
                idx.setdefault(k, []).append(c)


def cand_score(c, sh):
    s = 0.0
    v, sv = vnorm(c.get("version")), vnorm(sh.get("version"))
    if v and sv and v == sv:
        s += 6
    elif v and sv and (v in sv or sv in v):
        s += 3
    try:
        sz, ssz = int(c.get("size") or 0), int(sh.get("size") or 0)
        if sz and ssz:
            ratio = min(sz, ssz) / max(sz, ssz)
            if ratio >= 0.97:
                s += 4
            elif ratio >= 0.8:
                s += 1
    except Exception:  # noqa: BLE001
        pass
    s += {"xbs": 2.0, "hj": 2.0, "picks": 1.0, "catalog": 1.0}.get(c["kind"], 0.0)
    return s


def candidates_for(name, sh, xbs_idx, hj_idx, bykey, idx, idx_src):
    cands = []
    own = str(sh.get("downloadURL") or "").strip()
    if is_ipa(own):
        cands.append({"kind": "own", "src": "own", "name": name, "version": str(sh.get("version") or ""),
                      "size": int(float(sh.get("size") or 0)), "url": own})
    k = norm_text(name)
    cands += xbs_idx.get(k, [])
    cands += hj_idx.get(k, [])
    for pool_kind, alias in EXTRA_ALIASES.get(name, []):
        ak = norm_text(alias)
        if pool_kind == "hj":
            cands += hj_idx.get(ak, [])
        elif pool_kind == "xbs":
            cands += xbs_idx.get(ak, [])
        elif pool_kind == "catalog":
            for cc in idx.get(ak, []):
                r = cc["rec"]
                cands.append({"kind": "catalog", "src": f'{cc["src"]}::{cc["name"]}', "name": cc["name"],
                              "version": str(r.get("version") or ""), "size": int(r.get("size") or 0),
                              "url": r["downloadURL"], "rec": r})
    gp = U.GITHUB_PICKS.get(name)
    if gp:
        repo, tag, url = gp
        cands.append({"kind": "picks", "src": f"github:{repo}@{tag}", "name": name,
                      "version": re.sub(r"^(ios-|v)", "", str(tag or "1.0")), "size": 0, "url": url})
    c = U.choose_candidate(name, sh, bykey, idx, idx_src)
    if c:
        r = c["rec"]
        cands.append({"kind": "catalog", "src": f'{c["src"]}::{c["name"]}', "name": c["name"],
                      "version": str(r.get("version") or ""), "size": int(r.get("size") or 0),
                      "url": r["downloadURL"], "rec": r})
    # 去重（同一 URL 只留分数最高的一次出现）+ 按分数降序
    best = {}
    for c in cands:
        u = c["url"]
        c["_score"] = cand_score(c, sh)
        if u not in best or c["_score"] > best[u]["_score"]:
            best[u] = c
    ordered = sorted(best.values(), key=lambda c: c["_score"], reverse=True)
    return ordered


def main():
    src = U.fetch_shihou(None)
    all_entries = src.get("apps") or []
    uniq = {}
    order = []
    for a in all_entries:
        n = str(a.get("name") or "").strip()
        if not n:
            continue
        if n not in uniq:
            uniq[n] = a
            order.append(n)
        else:
            # 同名多版本：保留 versionDate 最新的一条
            if str(a.get("versionDate") or "") >= str(uniq[n].get("versionDate") or ""):
                uniq[n] = a
    print("石猴应用数:", len(order), "/ 条目:", len(all_entries))

    xbs_c = []
    try:
        xbs_c = xbs_candidates_from_alist()
        print("寻宝兽 AList 文件:", len(xbs_c))
    except Exception as e:  # noqa: BLE001
        print("寻宝兽 AList 拉取失败，改用仓库成品 xbs/apps.json:", e)
        xbs_c = xbs_candidates_from_repo()
    if not xbs_c:
        xbs_c = xbs_candidates_from_repo()
    hj_c = hj_candidates()
    print("胡椒已解锁直链候选:", len(hj_c))

    cat_cands = U.load_catalogs(CATALOG_DIR)
    bykey = {c["key"]: c for c in cat_cands}
    idx, idx_src = {}, {}
    for c in cat_cands:
        for k in {U.norm(c["name"]), U.norm(U.core(c["name"]))}:
            if k:
                idx.setdefault(k, []).append(c)
                idx_src.setdefault(c["src"], {}).setdefault(k, []).append(c)
    print("公开目录候选:", len(cat_cands))

    xbs_idx, hj_idx = {}, {}
    add_index(xbs_idx, xbs_c)
    add_index(hj_idx, hj_c)

    cand_lists = {}
    for n in order:
        cand_lists[n] = candidates_for(n, uniq[n], xbs_idx, hj_idx, bykey, idx, idx_src)

    chosen = {}
    if CHECK:
        # 多轮并发实测：第 1 轮验每个应用得分最高的候选，失败的进入下一轮验次优候选
        pending = {n: cl for n, cl in cand_lists.items() if cl}
        for rnd in range(4):
            if not pending:
                break
            jobs = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=16) as ex:
                for n, cl in pending.items():
                    c = cl[rnd]
                    jobs[ex.submit(U.check_url, c["url"])] = (n, c)
                for f in concurrent.futures.as_completed(jobs):
                    n, c = jobs[f]
                    try:
                        ok, clen = f.result()
                    except Exception:  # noqa: BLE001
                        ok, clen = False, None
                    if ok:
                        chosen[n] = c
                        if clen and not c.get("size"):
                            c["size"] = clen
            pending = {n: cl for n, cl in pending.items() if n not in chosen and len(cl) > rnd + 1}
    else:
        for n, cl in cand_lists.items():
            if cl:
                chosen[n] = cl[0]

    # ----------------------------- 生成 AltStore-v2 源 ----------------------------- #
    out_apps, excluded = [], []
    used_bid = set()
    src_counter = {}

    for n in order:
        sh = uniq[n]
        c = chosen.get(n)
        if not c:
            reason = "no-candidate" if not cand_lists.get(n) else "all-links-failed"
            excluded.append({"name": n, "version": str(sh.get("version") or ""),
                             "type": sh.get("type"), "reason": reason})
            continue
        desc = str(sh.get("versionDescription") or "").strip()
        atype = str(sh.get("type") if sh.get("type") is not None else "0")
        rec = c.get("rec") or {}
        bid = str(rec.get("bundleIdentifier") or "") or ("com.shihou." + U.slug(n))
        base, k = bid, 1
        while bid.lower() in used_bid:
            k += 1
            bid = f"{base}.alt{k}"
        used_bid.add(bid.lower())

        tint = str(rec.get("tintColor") or sh.get("tintColor") or "FF2A3C").strip().lstrip("#")
        tint = ("#" + tint) if re.fullmatch(r"[0-9a-fA-F]{6}", tint) else "#FF2A3C"
        version = str(c.get("version") or sh.get("version") or "1.0")
        date = U.norm_date(rec.get("date") or sh.get("versionDate"))
        size = int(c.get("size") or 0) or None
        icon = str(rec.get("iconURL") or sh.get("iconURL") or "").strip()
        icon = icon.replace("http://", "https://", 1) if icon.startswith("http://") else icon
        if not icon:
            icon = f"https://repo.lxq519.xyz/icon/{urllib.parse.quote(n)}.png?v=0"
        desc_full = str(rec.get("localizedDescription") or desc or n).strip()

        out_apps.append({
            "name": n,
            "bundleIdentifier": bid,
            "developerName": str(rec.get("developerName") or "石猴软件源"),
            "subtitle": first_line(rec.get("subtitle") or desc) or n,
            "localizedDescription": desc_full,
            "iconURL": icon,
            "tintColor": tint,
            "category": rec.get("category") or ("developer tools" if atype == "1" else "utilities"),
            "screenshotURLs": rec.get("screenshots") or [],
            "versions": [{
                "version": version,
                "date": date,
                "localizedDescription": desc or desc_full,
                "downloadURL": c["url"],
                **({"size": size} if size else {}),
            }],
            # 旧版客户端（AltStore 1.x / 轻签 / LiveContainer 旧 Store）兼容的平铺字段
            "version": version,
            "versionDate": date,
            "versionDescription": desc or desc_full,
            "downloadURL": c["url"],
            **({"size": size} if size else {}),
        })
        src_counter[c["kind"]] = src_counter.get(c["kind"], 0) + 1

    source = {
        "name": "石猴软件源（解锁版）",
        "identifier": "com.shihou.appstore.livecontainer",
        "subtitle": f"{len(out_apps)} 个可直接安装的 IPA · 已补全直链",
        "description": (
            "石猴软件源（https://repo.lxq519.xyz/appstore）的解锁版 AltStore-v2 / LiveContainer 源。\n"
            "原源全部条目 lock=1、downloadURL 为空（一机一码）；本构建把每个应用对应到可匿名下载的同款 IPA 直链："
            "寻宝兽 AList 游客签名直链、胡椒源已解锁 AList 直链、6 个公开 AltStore 目录、GitHub Releases，"
            "并逐条 HEAD/Range 实测可下载后写入 downloadURL。\n"
            "仍缺直链的条目记录在 shihou/locked-apps.json。"
        ),
        "iconURL": "https://repo.lxq519.xyz/logo.png",
        "website": SITE,
        "tintColor": "#FF2A3C",
        "featuredApps": [],
        "apps": out_apps,
        "news": [],
    }

    os.makedirs(OUT_DIR, exist_ok=True)
    blob = json.dumps(source, ensure_ascii=False, separators=(",", ":"))
    for fn in ("apps.json", "source.json"):
        with open(os.path.join(OUT_DIR, fn), "w", encoding="utf-8") as f:
            f.write(blob)
    with open(os.path.join(OUT_DIR, "locked-apps.json"), "w", encoding="utf-8") as f:
        json.dump(excluded, f, ensure_ascii=False, indent=1)

    print("apps:", len(out_apps), "/", len(order), "| 来源:", src_counter,
          "| 缺直链:", len(excluded))
    print("size:", round(os.path.getsize(os.path.join(OUT_DIR, "apps.json")) / 1024 / 1024, 2), "MB")


if __name__ == "__main__":
    main()
