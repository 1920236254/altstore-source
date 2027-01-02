#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
月色网盘（pan.ioszz.cn · OpenList/AList 公开实例）→ 月色源缺链应用补链池

说明
----
月色源 app.ioszz.cn/appstore 的公告里写着「源内应用下载请打开云盘目录：stars-源集合 / 对应分类目录」。
该网盘是公开 OpenList 实例（匿名可列目录、匿名可下载）：
  POST /api/fs/list  {"path": "/", "password": "", "page": 1, "per_page": 500, "refresh": false}
  HEAD https://pan.ioszz.cn/d/<url-encoded path>  → 200 + Content-Length（302 到 189 个人云签名链，每次请求现签）
网盘里 5000+ 个 IPA（/list/IOS软件/<日期>、/list/IOS游戏/<日期>、/cmccalist/免费专属 …），文件名形如
「App名_版本.ipa」「App名_版本_变体.ipa」「App名 - [v版本].ipa」「App名_版本_付费游戏砸壳.ipa」。

本脚本：
  1. 递归走网盘目录树，收集全部 .ipa/.tipa 文件（path/size/modified），解析出 (应用名, 版本号)；
  2. 把文件名按「同名归一」建索引（含「名+版本」组合键、去 ✨/iOSGods 装饰、去尾部“版/破解版/汉化版”）；
  3. 目标清单 = 仓库当前 ioszz/locked-apps.json（缺链条目） ∪ 上次 PAN_OUT 里已补上链的名字（累积，防掉链），
     逐个在网盘索引里找候选，按「版本号相等 +6 / 大小相等 +4 / 修改时间新」排序，每个应用保留最多 3 个候选；
  4. 输出 scripts/ioszz_pan_links.json，交给 scripts/build_ioszz_unlocked.py 作为 kind="pan" 的直链池
     （权重最高，仍会逐条 HEAD/Range 实测后才写进源）。

环境变量
  IOSZZ_SITE      月色源地址（默认 https://app.ioszz.cn/appstore?format=json）
  IOSZZ_PAN       月色网盘地址（默认 https://pan.ioszz.cn）
  LOCKED_JSON     缺链清单（默认 <repo>/ioszz/locked-apps.json）
  PAN_OUT         输出文件（默认 <scripts>/ioszz_pan_links.json）
  PAN_TREE        可选：已有目录树缓存 json（列表，元素含 path/is_dir/size/modified），设置后跳过走盘
  PAN_WORKERS     走盘并发（默认 6）
  PAN_MAX_DEPTH   走盘深度上限（默认 12）
"""
import concurrent.futures
import datetime
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, os.pardir))

SITE = os.environ.get("IOSZZ_SITE", "https://app.ioszz.cn/appstore?format=json").strip()
PAN_BASE = os.environ.get("IOSZZ_PAN", "https://pan.ioszz.cn").rstrip("/")
LOCKED_JSON = os.environ.get("LOCKED_JSON", os.path.join(REPO_ROOT, "ioszz", "locked-apps.json"))
PAN_OUT = os.environ.get("PAN_OUT", os.path.join(HERE, "ioszz_pan_links.json"))
PAN_TREE = os.environ.get("PAN_TREE", "").strip()
PAN_WORKERS = int(os.environ.get("PAN_WORKERS", "6") or 6)
PAN_MAX_DEPTH = int(os.environ.get("PAN_MAX_DEPTH", "12") or 12)

UA_SIGN = "AltStore/2.0"
UA_BROWSER = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

# ------------------------------ 名称归一（与 build_ioszz_unlocked.py 保持一致） ------------------------------ #
DECO = re.compile(r"[\u2728\u2764\u2b50\u2600-\u27bf\U0001F000-\U0001FAFF\ufe0f]+")
GODS = re.compile(r"\s*[-–—|]\s*iOSGods(?:\.com)?\s*$", re.I)
SUFFIX_VARIANTS = ("版", "破解版", "汉化版", "中文版", "完整版")


def strip_dec(s):
    s = str(s or "").strip()
    s2 = GODS.sub("", DECO.sub("", s).strip()).strip()
    return s2 or s


def norm(s):
    s = str(s or "").lower()
    s = re.sub(r"^\[[^\]]*\]\s*", "", s)
    s = re.sub(r"\s*\(\d{4}[-/.]\d{1,2}([-/.]\d{1,2})?\)\s*$", "", s)
    return re.sub(r"[\s_\-·•]+", "", s)


def core(s):
    s = str(s or "")
    s = re.sub(r"^\[[^\]]*\]\s*", "", s)
    s = re.sub(r"\s*\(\d{4}[-/.]\d{1,2}([-/.]\d{1,2})?\)\s*$", "", s)
    return s.strip()


def name_variants(n):
    out = {str(n), strip_dec(n)}
    s = strip_dec(n)
    for suf in SUFFIX_VARIANTS:
        if s.endswith(suf) and len(s) > len(suf) + 1:
            out.add(s[: -len(suf)])
    return out


def src_keys(n):
    ks = set()
    for b in name_variants(n):
        for k in (norm(b), norm(core(b))):
            if k:
                ks.add(k)
        if "应用描述" in b:
            b2 = b.split("应用描述")[0].strip()
            for k in (norm(b2), norm(core(b2))):
                if k:
                    ks.add(k)
    return ks


def vnorm(v):
    return re.sub(r"[^0-9a-z.]", "", str(v or "").lower()).lstrip("v")


# ------------------------------ 月色源 ------------------------------ #
def fetch_source():
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(SITE, headers={"User-Agent": UA_SIGN, "Accept": "application/json,*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                d = json.loads(r.read().decode("utf-8"))
            if isinstance(d, dict) and isinstance(d.get("apps"), list):
                return d
            last = RuntimeError("返回里没有 apps 数组")
        except Exception as e:  # noqa: BLE001
            last = e
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"拉取月色源失败: {last}")


# ------------------------------ 月色网盘（OpenList） ------------------------------ #
def pan_post(path, payload, timeout=45):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(PAN_BASE + path, data=data, headers={
        "User-Agent": UA_BROWSER, "Content-Type": "application/json", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def list_dir(path):
    """翻页列目录，返回 [{path,is_dir,size,modified}]。"""
    out, page = [], 1
    while True:
        d = pan_post("/api/fs/list", {"path": path, "password": "", "page": page, "per_page": 500, "refresh": False})
        if d.get("code") != 200:
            raise RuntimeError(str(d.get("message") or d)[:120])
        data = d.get("data") or {}
        content = data.get("content") or []
        base = path.rstrip("/")
        for it in content:
            name = it.get("name") or ""
            if not name:
                continue
            out.append({
                "path": base + "/" + name,
                "is_dir": bool(it.get("is_dir")),
                "size": int(it.get("size") or 0),
                "modified": str(it.get("modified") or ""),
            })
        total = int(data.get("total") or 0)
        if not content or len(out) >= total:
            break
        page += 1
    return out


def walk_pan():
    """BFS 走全盘，返回全部条目（目录+文件）。"""
    root = [{"path": "/", "is_dir": True, "size": 0, "modified": ""}]
    all_items, frontier, bad = [], root, []
    depth = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=PAN_WORKERS) as ex:
        while frontier and depth <= PAN_MAX_DEPTH:
            jobs = {ex.submit(list_dir, d["path"]): d["path"] for d in frontier}
            nxt = []
            for f in concurrent.futures.as_completed(jobs):
                p = jobs[f]
                try:
                    kids = f.result()
                except Exception as e:  # noqa: BLE001
                    bad.append({"path": p, "error": str(e)[:100]})
                    continue
                all_items.extend(kids)
                nxt.extend(k for k in kids if k["is_dir"])
            print(f"[pan] depth {depth}: dirs={len(frontier)} -> items={len(all_items)} dirs_next={len(nxt)} bad={len(bad)}")
            frontier, depth = nxt, depth + 1
    return all_items, bad


# ------------------------------ 文件名解析 ------------------------------ #
VER_RE = re.compile(r"(?:^|[_\s\-\[\(（]+)v?(\d+(?:\.\d+){1,3})(?:[_\s\-\]\)）]|$)")


def parse_file(fn):
    """『App名_1.2.3_变体.ipa』『App名 - [v1.2.3].ipa』→ (name, version, stem)。"""
    stem = re.sub(r"\.(ipa|tipa)$", "", fn, flags=re.I)
    m = VER_RE.search(stem)
    if m:
        return stem[: m.start()].strip(" _-"), m.group(1), stem
    return stem, "", stem


def iso_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def main():
    # 1. 目标清单 = 当前缺链条目（ioszz/locked-apps.json） ∪ 上次已经补上链的网盘条目（累积，防止下一轮掉链）
    locked = []
    if os.path.exists(LOCKED_JSON):
        try:
            raw = json.load(open(LOCKED_JSON, encoding="utf-8"))
            items = raw if isinstance(raw, list) else (raw.get("apps") or raw.get("items") or [])
            locked = [str(x.get("name") if isinstance(x, dict) else x or "").strip() for x in items]
            locked = [x for x in locked if x]
        except Exception as e:  # noqa: BLE001
            print(f"[pan] 读取 locked-apps 失败: {e}")
    prev = []
    if PAN_OUT and os.path.exists(PAN_OUT):
        try:
            old = json.load(open(PAN_OUT, encoding="utf-8"))
            old_items = old.get("apps") if isinstance(old, dict) else old
            prev = [str(x.get("name") or "").strip() for x in old_items or [] if isinstance(x, dict)]
        except Exception as e:  # noqa: BLE001
            print(f"[pan] 读取旧 PAN_OUT 失败: {e}")
    targets_set = dict.fromkeys([x for x in locked + prev if x])
    print(f"[pan] 缺链目标: {len(locked)}，旧网盘条目: {len(set(prev))}，合并后: {len(targets_set)}")

    # 2. 源数据（拿 version / size 做打分）
    src = fetch_source()
    uniq = {}
    for a in src.get("apps") or []:
        n = str(a.get("name") or "").strip()
        if not n:
            continue
        if n not in uniq or str(a.get("versionDate") or "") >= str(uniq[n].get("versionDate") or ""):
            uniq[n] = a
    targets = [n for n in targets_set if n in uniq]
    print(f"[pan] 目标中能对上源条目: {len(targets)}")

    # 3. 目录树
    if PAN_TREE and os.path.exists(PAN_TREE):
        items = json.load(open(PAN_TREE, encoding="utf-8"))
        print(f"[pan] 使用缓存目录树: {len(items)} 条 ← {PAN_TREE}")
    else:
        items, bad = walk_pan()
        print(f"[pan] 走盘完成: {len(items)} 条，失败目录 {len(bad)}")
        for b in bad[:20]:
            print("   [bad]", b["path"], b["error"])
    files = [x for x in items if (not x.get("is_dir")) and str(x.get("path") or "").lower().endswith((".ipa", ".tipa"))]
    print(f"[pan] 网盘 IPA 文件: {len(files)}")

    # 4. 建索引
    idx = {}
    for x in files:
        fn = x["path"].rsplit("/", 1)[-1]
        nm, ver, stem = parse_file(fn)
        strs = {nm, strip_dec(nm), stem, strip_dec(stem)}
        if ver:
            strs |= {f"{nm}_{ver}", f"{strip_dec(nm)}_{ver}", nm + ver, strip_dec(nm) + ver}
        keys = set()
        for s in strs:
            for k in (norm(s), norm(core(s))):
                if k:
                    keys.add(k)
        rec = {"path": x["path"], "fn": fn, "name": nm, "ver": ver, "size": int(x.get("size") or 0),
               "modified": str(x.get("modified") or "")}
        for k in keys:
            idx.setdefault(k, []).append(rec)

    # 5. 匹配 + 打分
    out = []
    hit_names = 0
    for n in targets:
        a = uniq[n]
        sv = vnorm(a.get("version"))
        try:
            ssz = int(float(a.get("size") or 0))
        except Exception:  # noqa: BLE001
            ssz = 0
        got = {}
        for k in src_keys(n):
            for c in idx.get(k, []):
                got[c["path"]] = c
        if not got:
            continue
        hit_names += 1

        def sc(c):
            s = 0.0
            v = vnorm(c["ver"])
            if v and sv and sv not in ("0", "1.0", "1"):
                if v == sv:
                    s += 6
                elif (v.startswith(sv) or sv.startswith(v)) and min(len(v), len(sv)) >= 3:
                    s += 2
            sz = c["size"]
            if sz > 1 and ssz > 1:
                if sz == ssz:
                    s += 4
                else:
                    ratio = min(sz, ssz) / max(sz, ssz)
                    if ratio >= 0.97:
                        s += 1
            # 修改时间越新越靠前（微小权重，只做 tie-break）
            mt = c["modified"]
            if mt[:4].isdigit():
                s += (int(mt[:4]) - 2020) * 0.01
            return s

        ranked = sorted(got.values(), key=sc, reverse=True)[:3]
        for c in ranked:
            ver = c["ver"] or str(a.get("version") or "1.0")
            out.append({
                "name": n,
                "version": ver,
                "size": c["size"],
                "date": c["modified"] or iso_now(),
                "url": f"{PAN_BASE}/d" + urllib.parse.quote(c["path"]),
                "path": c["path"],
            })

    print(f"[pan] 命中应用: {hit_names} / {len(targets)}，输出候选: {len(out)}")
    with open(PAN_OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    print(f"[pan] 已写入 {PAN_OUT} ({os.path.getsize(PAN_OUT)} B)")


if __name__ == "__main__":
    main()
