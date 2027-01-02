#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
月色软件源（app.ioszz.cn/appstore）「解锁版」构建脚本（AltStore-v2 / BariStore / LiveContainer）

背景
----
https://app.ioszz.cn/appstore 是轻松签 appstore 格式：4268 个条目全部 lock=1、downloadURL=""，
需在月色/轻松签客户端里用授权（永久卡）才能下载；浏览器直接打开会被 403「仅允许签名工具添加」，
用非浏览器 UA（如 AltStore/2.0）+ ?format=json 才能拿到明文 JSON。

做法（与 build_shihou_unlocked.py 同一思路：把每个应用的匿名直链补齐）
----------------------------------------------------------------------
按「同名应用 = 同一个 IPA」在多个可匿名下载的直链池里找链接，找到即填进 downloadURL：
  1. 月色网盘 pan.ioszz.cn（公开 OpenList：scripts/fetch_ioszz_pan.py 走盘解析 IPA 名/版本，
     生成 scripts/ioszz_pan_links.json 作为 kind="pan" 的补链池，权重最高）
  2. 胡椒源已解锁直链（仓库 hj/apps.json）
  3. 秒签软件源直链（仓库 rjy/source.json）
  4. APP_HORDE 聚合源直链（仓库 app-horde/source.json）
  5. 寻宝兽解锁版（仓库 xbs/apps.json）
  6. 石猴解锁版（仓库 shihou/apps.json）
  7. 6 个公开 AltStore 目录 + GITHUB_PICKS / shihou_picks_v2.json
所有候选按「版本号是否相等 + 文件字节大小是否吻合 + 来源权重」打分，再逐条 HEAD/Range 实测，
取第一条真实可下载的直链；找不到可下载直链的条目也保留在同一个 apps.json 里（占位条目，locked=true，
lock="1"，downloadURL 指向原源 unlockURL，待解锁），同时写进 ioszz/locked-apps.json 供排查。

产物（IOSZZ_OUT，默认 ioszz/）
  apps.json          月色软件源（解锁版）· AltStore-v2 源（全量 4145 条合并在同一个源；与 shihou/apps.json 同款格式）
  source.json        同内容别名，兼容旧链接
  locked-apps.json   仍缺直链的条目（name / version / type / reason）

环境变量
  IOSZZ_SITE         源地址（默认 https://app.ioszz.cn/appstore?format=json）
  IOSZZ_OUT          输出目录（默认 ioszz）
  IOSZZ_CHECK        1/0 是否实测直链（默认 1）
  IOSZZ_OFFLINE      1 时跳过 6 个公开目录的联网拉取
  HJ_JSON / RJY_JSON / HORDE_JSON / XBS_APPS / SHIHOU_APPS  各直链池路径（默认仓库内相对路径）
  PAN_JSON           月色网盘补链池（默认 scripts/ioszz_pan_links.json，由 fetch_ioszz_pan.py 生成）
"""
import concurrent.futures
import datetime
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
try:
    import build_shihou_usable as U  # noqa: E402  复用 norm / check_url / 公开目录 / GITHUB_PICKS
except Exception as _e:  # noqa: BLE001
    raise RuntimeError(f"需要同目录下的 build_shihou_usable.py：{_e}")

REPO_ROOT = os.path.abspath(os.path.join(HERE, os.pardir))
SITE = os.environ.get("IOSZZ_SITE", "https://app.ioszz.cn/appstore?format=json").strip()
OUT_DIR = os.environ.get("IOSZZ_OUT", "ioszz").strip() or "ioszz"
CHECK = os.environ.get("IOSZZ_CHECK", "1") != "0"
OFFLINE = os.environ.get("IOSZZ_OFFLINE", "0") == "1"

HJ_JSON = os.environ.get("HJ_JSON", os.path.join(REPO_ROOT, "hj", "apps.json"))
RJY_JSON = os.environ.get("RJY_JSON", os.path.join(REPO_ROOT, "rjy", "source.json"))
HORDE_JSON = os.environ.get("HORDE_JSON", os.path.join(REPO_ROOT, "app-horde", "source.json"))
XBS_APPS = os.environ.get("XBS_APPS", os.path.join(REPO_ROOT, "xbs", "apps.json"))
SHIHOU_APPS = os.environ.get("SHIHOU_APPS", os.path.join(REPO_ROOT, "shihou", "apps.json"))
PICKS_JSON = os.environ.get("IOSZZ_PICKS", os.path.join(HERE, "shihou_picks_v2.json"))
PAN_JSON = os.environ.get("PAN_JSON", os.path.join(HERE, "ioszz_pan_links.json"))

# 必须用「签名工具」UA 才放行；浏览器 UA 会 403「仅允许签名工具添加」
UA_SIGN = "AltStore/2.0"
UA_BROWSER = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
              "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

# 月色源里 type 字段（轻松签 appstore 约定）：1 应用 / 2 游戏 / 3 影音娱乐 / 4 工具 / 5 插件资源包 / 0 其他
CATEGORY_BY_TYPE = {"1": "utilities", "2": "games", "3": "entertainment",
                    "4": "utilities", "5": "developer tools", "0": "utilities"}

# 占位/公告条目（size 只有 0 或 1 字节，不是真实安装包），不进 apps.json
ANNOUNCEMENT_NAMES = {"软件源-公告", "源集合", "游戏注册说明", "永久卡自助更换授权系统",
                      "月色网盘", "定制问题汇总", "存档文件"}

# 装饰后缀：✨ 表示 iOSGods 破解版，"- iOSGods.com" 是来源尾巴；比对时去掉再找同名
DECO = re.compile(r"[\u2728\u2764\u2b50\u2600-\u27bf\U0001F000-\U0001FAFF\ufe0f]+$")
GODS = re.compile(r"\s*[-–—|]\s*iOSGods(?:\.com)?\s*$", re.I)

POOL_WEIGHT = {"pan": 3.0, "hj": 2.0, "rjy": 2.0, "xbs": 2.0, "shihou": 2.0, "apphorde": 1.5,
               "catalog": 1.0, "picks": 1.0}


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def vnorm(v):
    return re.sub(r"[^0-9a-z.]", "", str(v or "").lower()).lstrip("v")


def is_ipa(url):
    return urllib.parse.urlparse(str(url or "")).path.lower().endswith((".ipa", ".tipa"))


def strip_dec(s):
    s = str(s or "").strip()
    s2 = GODS.sub("", DECO.sub("", s).strip()).strip()
    return s2 or s


def keys_for(name):
    bases = {str(name or ""), strip_dec(name)}
    for b in list(bases):
        if "应用描述" in b:
            bases.add(b.split("应用描述")[0].strip())
    ks = set()
    for b in bases:
        for k in (U.norm(b), U.norm(U.core(b))):
            if k:
                ks.add(k)
    return ks


def display_name(n, limit=60):
    """个别条目把整段描述塞进了名字字段，这里只留名字部分。"""
    s = str(n or "").strip()
    if len(s) > limit:
        s = s[:limit - 1].rstrip() + "…"
    return s


def first_line(text, limit=90):
    for line in str(text or "").replace("\r", "\n").split("\n"):
        line = line.strip(" \t•·-–—* ❶❷❸❹❺❻❽❾✅✨❤️⭐ ")
        if line:
            return line[:limit]
    return ""


def http_get_ex(url, timeout=40, retries=3, ua=UA_BROWSER):
    last = None
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "application/json,*/*"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(1.5 + i * 1.5)
    raise RuntimeError(f"请求失败 {url}: {last}")


def fetch_ioszz():
    """拉月色源明文 JSON（非浏览器 UA + format=json）。"""
    last = None
    for attempt in range(4):
        try:
            body = http_get_ex(SITE, timeout=60, retries=2, ua=UA_SIGN)
            d = json.loads(body.decode("utf-8"))
            if isinstance(d, dict) and isinstance(d.get("apps"), list):
                return d
            # 没带 format=json 时返回的是 {"appstore_v2": "<加密串>"}
            alt = SITE + ("&" if "?" in SITE else "?") + "format=json"
            d = json.loads(http_get_ex(alt, timeout=60, retries=2, ua=UA_SIGN).decode("utf-8"))
            if isinstance(d, dict) and isinstance(d.get("apps"), list):
                return d
            raise RuntimeError("返回里没有 apps 数组")
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"拉取月色源失败: {last}")


# ----------------------------- 直链池 ----------------------------- #
def rec_from_app(a, kind):
    """把各池子里的 AltStore 风格条目统一成候选结构。"""
    if not isinstance(a, dict):
        return None
    u = str(a.get("downloadURL") or "").strip()
    v = str(a.get("version") or "")
    sz = a.get("size")
    dt = a.get("versionDate") or a.get("date")
    desc = a.get("versionDescription") or a.get("localizedDescription") or ""
    if not u or not v or not dt:
        vs = a.get("versions") or []
        if vs and isinstance(vs[0], dict):
            vv = vs[0]
            u = u or str(vv.get("downloadURL") or "").strip()
            v = v or str(vv.get("version") or "")
            sz = sz or vv.get("size")
            dt = dt or vv.get("date") or vv.get("versionDate")
            desc = desc or vv.get("localizedDescription") or ""
    if not u or not is_ipa(u):
        return None
    try:
        size = int(float(sz or 0))
    except Exception:  # noqa: BLE001
        size = 0
    icon = str(a.get("iconURL") or "").strip()
    if icon.startswith("http://"):
        icon = "https://" + icon[7:]
    return {
        "kind": kind, "name": str(a.get("name") or ""), "version": v, "size": size,
        "date": dt, "url": u,
        "rec": {
            "bundleIdentifier": str(a.get("bundleIdentifier") or "").strip(),
            "developerName": str(a.get("developerName") or "").strip(),
            "subtitle": str(a.get("subtitle") or "").strip(),
            "localizedDescription": str(a.get("localizedDescription") or desc or "").strip(),
            "desc": str(desc or a.get("localizedDescription") or "").strip(),
            "iconURL": icon,
            "tintColor": str(a.get("tintColor") or "").strip(),
            "category": str(a.get("category") or "").strip(),
            "screenshots": a.get("screenshots") or a.get("screenshotURLs") or [],
        },
    }


def load_pool(path, kind, label=""):
    if not path or not os.path.exists(path):
        print(f"[pool] {label or kind} 不存在，跳过: {path}")
        return []
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"[pool] {label or kind} 读取失败: {e}")
        return []
    apps = d.get("apps") if isinstance(d, dict) else d
    out = []
    for a in apps or []:
        c = rec_from_app(a, kind)
        if c:
            out.append(c)
    print(f"[pool] {label or kind}: {len(out)} 条可用直链")
    return out


def load_catalog_candidates():
    if OFFLINE:
        return []
    try:
        raw = U.load_catalogs(None)
    except Exception as e:  # noqa: BLE001
        print(f"[pool] 公开目录拉取失败: {e}")
        return []
    out = []
    for c in raw:
        r = c["rec"]
        u = str(r.get("downloadURL") or "").strip()
        if not u or not is_ipa(u):
            continue
        try:
            size = int(float(r.get("size") or 0))
        except Exception:  # noqa: BLE001
            size = 0
        icon = str(r.get("iconURL") or "").strip()
        if icon.startswith("http://"):
            icon = "https://" + icon[7:]
        out.append({
            "kind": "catalog", "name": str(c.get("name") or ""), "version": str(r.get("version") or ""),
            "size": size, "date": r.get("date"), "url": u,
            "rec": {
                "bundleIdentifier": str(r.get("bundleIdentifier") or "").strip(),
                "developerName": str(r.get("developerName") or "").strip(),
                "subtitle": str(r.get("subtitle") or "").strip(),
                "localizedDescription": str(r.get("localizedDescription") or r.get("desc") or "").strip(),
                "desc": str(r.get("desc") or r.get("localizedDescription") or "").strip(),
                "iconURL": icon, "tintColor": str(r.get("tintColor") or "").strip(),
                "category": str(r.get("category") or "").strip(),
                "screenshots": r.get("screenshots") or [],
            },
        })
    print(f"[pool] catalog: {len(out)} 条可用直链")
    return out


def picks_candidates():
    """人工核对的 GitHub Releases 补链（name → (repo, tag, url)）。"""
    picks = dict(getattr(U, "GITHUB_PICKS", {}) or {})
    if PICKS_JSON and os.path.exists(PICKS_JSON):
        try:
            extra = json.load(open(PICKS_JSON, encoding="utf-8"))
            for k, v in extra.items():
                picks.setdefault(k, v)
        except Exception:  # noqa: BLE001
            pass
    out = []
    for name, val in picks.items():
        try:
            repo, tag, url = val
        except Exception:  # noqa: BLE001
            continue
        if not is_ipa(url):
            continue
        out.append({
            "kind": "picks", "name": name, "version": re.sub(r"^(ios-|v)", "", str(tag or "1.0")),
            "size": 0, "date": now_iso(), "url": url,
            "rec": {"bundleIdentifier": "", "developerName": repo.split("/")[0],
                    "subtitle": "", "localizedDescription": "", "desc": "",
                    "iconURL": f"https://github.com/{repo.split('/')[0]}.png?size=512",
                    "tintColor": "", "category": "", "screenshots": []},
        })
    return out


def load_pan_candidates():
    """月色网盘直链池：fetch_ioszz_pan.py 走盘后写出的 [{name, version, size, date, url, path}]。"""
    if not PAN_JSON or not os.path.exists(PAN_JSON):
        print(f"[pool] pan 不存在，跳过: {PAN_JSON}")
        return []
    try:
        raw = json.load(open(PAN_JSON, encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        print(f"[pool] pan 读取失败: {e}")
        return []
    items = raw.get("apps") if isinstance(raw, dict) else raw
    out, seen = [], set()
    for a in items or []:
        if not isinstance(a, dict):
            continue
        u = str(a.get("url") or a.get("downloadURL") or "").strip()
        n = str(a.get("name") or "").strip()
        if not u or not n or not is_ipa(u) or (n, u) in seen:
            continue
        seen.add((n, u))
        try:
            size = int(float(a.get("size") or 0))
        except Exception:  # noqa: BLE001
            size = 0
        out.append({
            "kind": "pan", "name": n, "version": str(a.get("version") or ""),
            "size": size, "date": a.get("date") or a.get("modified") or now_iso(), "url": u,
            "rec": {"bundleIdentifier": "", "developerName": "月色网盘", "subtitle": "",
                    "localizedDescription": "", "desc": "", "iconURL": "", "tintColor": "",
                    "category": "", "screenshots": []},
        })
    print(f"[pool] pan: {len(out)} 条候选直链")
    return out


def add_index(idx, cands):
    for c in cands:
        for k in {U.norm(c["name"]), U.norm(U.core(c["name"]))}:
            if k:
                idx.setdefault(k, []).append(c)


# ----------------------------- 候选打分 ----------------------------- #
def score_candidate(c, sh):
    s = POOL_WEIGHT.get(c["kind"], 0.0)
    v, sv = vnorm(c.get("version")), vnorm(sh.get("version"))
    if v and sv and sv not in ("0", "1.0", "1"):
        if v == sv:
            s += 6
        elif (v.startswith(sv) or sv.startswith(v)) and min(len(v), len(sv)) >= 3:
            s += 2
    try:
        sz, ssz = int(c.get("size") or 0), int(float(sh.get("size") or 0))
        if sz > 1 and ssz > 1:
            ratio = min(sz, ssz) / max(sz, ssz)
            if ratio >= 0.97:
                s += 4
            elif ratio >= 0.8:
                s += 1
    except Exception:  # noqa: BLE001
        pass
    if is_ipa(c["url"]):
        s += 0.5
    return s


def main():
    src = fetch_ioszz()
    all_entries = src.get("apps") or []
    uniq, order = {}, []
    for a in all_entries:
        n = str(a.get("name") or "").strip()
        if not n:
            continue
        if n not in uniq:
            uniq[n] = a
            order.append(n)
        elif str(a.get("versionDate") or "") >= str(uniq[n].get("versionDate") or ""):
            uniq[n] = a
    print("月色源应用数:", len(order), "/ 条目:", len(all_entries))

    pools = []
    pools += load_pan_candidates()
    pools += load_pool(HJ_JSON, "hj", "hj")
    pools += load_pool(RJY_JSON, "rjy", "rjy")
    pools += load_pool(HORDE_JSON, "apphorde", "app-horde")
    pools += load_pool(XBS_APPS, "xbs", "xbs")
    pools += load_pool(SHIHOU_APPS, "shihou", "shihou")
    pools += load_catalog_candidates()
    picks = picks_candidates()
    print("[pool] picks:", len(picks))

    idx = {}
    add_index(idx, pools)
    add_index(idx, picks)

    # 为每个应用挑候选（按分数降序、同 URL 去重）
    cand_lists = {}
    for n in order:
        sh = uniq[n]
        try:
            if float(sh.get("size") or 0) <= 1:  # 公告/占位条目，不是可安装的包
                continue
        except Exception:  # noqa: BLE001
            pass
        if n in ANNOUNCEMENT_NAMES:
            continue
        got = {}
        for k in keys_for(n):
            for c in idx.get(k, []):
                sc = score_candidate(c, sh)
                if c["url"] not in got or sc > got[c["url"]][1]:
                    got[c["url"]] = (c, sc)
        if got:
            cand_lists[n] = [x[0] for x in sorted(got.values(), key=lambda x: x[1], reverse=True)[:4]]

    # 多轮实测：第 1 轮验每个应用得分最高的候选，失败的进入下一轮验次优候选
    chosen = {}
    if CHECK:
        pending = dict(cand_lists)
        for rnd in range(4):
            if not pending:
                break
            jobs = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=24) as ex:
                for n, cl in pending.items():
                    if len(cl) <= rnd:
                        continue
                    c = cl[rnd]
                    jobs[ex.submit(U.check_url, c["url"])] = (n, c)
                for f in concurrent.futures.as_completed(jobs):
                    n, c = jobs[f]
                    try:
                        ok, clen = f.result()
                    except Exception:  # noqa: BLE001
                        ok, clen = False, None
                    if ok and n not in chosen:
                        chosen[n] = c
                        if clen and not c.get("size"):
                            c["size"] = clen
            pending = {n: cl for n, cl in pending.items() if n not in chosen and len(cl) > rnd + 1}
        print(f"实测可下载: {len(chosen)} / 候选应用: {len(cand_lists)}")
    else:
        for n, cl in cand_lists.items():
            chosen[n] = cl[0]

    # ----------------------------- 生成 AltStore-v2 源 ----------------------------- #
    out_apps, excluded = [], []
    used_bid, src_counter = set(), {}
    unlock_url = str(src.get("unlockURL") or src.get("payURL") or "https://app.ioszz.cn/appstore").strip()
    for n in order:
        sh = uniq[n]
        c = chosen.get(n)
        if not c and (n in ANNOUNCEMENT_NAMES or str(sh.get("size")) in ("0", "1")):
            continue  # 公告条目直接跳过，不算缺链
        atype = str(sh.get("type") if sh.get("type") is not None else "0")
        desc_src = str(sh.get("versionDescription") or "").strip()
        if c:
            r = c["rec"]
            desc_full = (r.get("localizedDescription") or desc_src or n).strip()
            desc_ver = (r.get("desc") or desc_src or desc_full).strip()
        else:
            r = {}
            desc_full = desc_src or n
            desc_ver = desc_src or desc_full
            reason = "no-candidate" if n not in cand_lists else "all-links-failed"
            excluded.append({"name": n, "version": str(sh.get("version") or ""),
                             "type": str(sh.get("type") or ""), "reason": reason})

        bid = r.get("bundleIdentifier") or ("com.ioszz." + U.slug(n))
        base, k = bid, 1
        while bid.lower() in used_bid:
            k += 1
            bid = f"{base}.alt{k}"
        used_bid.add(bid.lower())

        tint = str(r.get("tintColor") or sh.get("tintColor") or "").strip().lstrip("#")
        tint = ("#" + tint) if re.fullmatch(r"[0-9a-fA-F]{6}", tint) else "#FF7A00"
        version = str((c or {}).get("version") or sh.get("version") or "1.0")
        date = U.norm_date((c or {}).get("date") or sh.get("versionDate"))
        try:
            size = int((c or {}).get("size") or 0) or int(float(sh.get("size") or 0)) or None
        except Exception:  # noqa: BLE001
            size = None
        icon = str(r.get("iconURL") or sh.get("iconURL") or "").strip()
        if icon.startswith("http://"):
            icon = "https://" + icon[7:]
        if not icon:
            icon = str(src.get("sourceicon") or "")
        category = r.get("category") or CATEGORY_BY_TYPE.get(atype, "utilities")
        shots = r.get("screenshots") or []
        if not isinstance(shots, list):
            shots = []
        url = c["url"] if c else unlock_url

        entry = {
            "name": display_name(n),
            "bundleIdentifier": bid,
            "developerName": r.get("developerName") or ("月色软件源" if c else "月色软件源 · 待解锁"),
            "subtitle": (r.get("subtitle") or first_line(desc_src) or n)[:120],
            "localizedDescription": desc_full,
            "iconURL": icon,
            "tintColor": tint,
            "category": category,
            "screenshotURLs": shots,
            "versions": [{
                "version": version,
                "date": date,
                "localizedDescription": desc_ver,
                "downloadURL": url,
                **({"size": size} if size else {}),
            }],
            # 旧版客户端（AltStore 1.x / 轻签 / LiveContainer 旧 Store）兼容的平铺字段
            "version": version,
            "versionDate": date,
            "versionDescription": desc_ver,
            "downloadURL": url,
            **({"size": size} if size else {}),
        }
        if not c:
            # 缺链占位：和可安装条目合并在同一个源里；downloadURL 指向原源解锁/购卡入口（lock=1），
            # 等直链池（月色网盘等）补齐后下一次构建会自动换成真实 IPA 直链
            entry["locked"] = True
            entry["lock"] = "1"
            entry["unlockURL"] = str(src.get("payURL") or unlock_url)
        out_apps.append(entry)
        kind = c["kind"] if c else "locked"
        src_counter[kind] = src_counter.get(kind, 0) + 1

    ok_count = len(out_apps) - len(excluded)

    icon = str(src.get("sourceicon") or "https://app.ioszz.cn/favicon.svg").strip()
    if icon.startswith("http://"):
        icon = "https://" + icon[7:]
    source = {
        "name": "月色软件源（解锁版）",
        "identifier": "com.ioszz.appstore.livecontainer",
        "subtitle": f"共 {len(out_apps)} 个应用 · {ok_count} 个可直接安装 · {len(excluded)} 个待解锁",
        "description": (
            "月色软件源（https://app.ioszz.cn/appstore）的解锁版 AltStore-v2 / LiveContainer 源，全量 4145 个条目合并在同一个源里。\n"
            "原源为轻松签 appstore JSON，全部条目 lock=1、downloadURL 为空（需月色授权/永久卡）；"
            "本构建把能对上的应用换成可匿名下载的同款 IPA 直链：月色网盘（pan.ioszz.cn 公开目录）、"
            "胡椒源、秒签源、APP_HORDE 聚合源、寻宝兽、石猴解锁版、6 个公开 AltStore 目录与 GitHub Releases，"
            "并逐条 HEAD/Range 实测可下载后写入 downloadURL。\n"
            f"当前 {ok_count} 个可直接安装；其余 {len(excluded)} 个暂无公开直链的条目也保留在源里（developerName 带「待解锁」、locked=true、"
            "downloadURL 指向原源解锁/购卡入口），逐条明细见 ioszz/locked-apps.json，直链池补齐后会自动升级为真实 IPA 链接。"
        ),
        "iconURL": icon,
        "website": "https://app.ioszz.cn/appstore",
        "unlockURL": str(src.get("unlockURL") or "").strip(),
        "payURL": str(src.get("payURL") or "").strip(),
        "tintColor": "#FF7A00",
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

    print("apps:", len(out_apps), "/", len(order), "| 来源:", src_counter, "| 缺直链:", len(excluded))
    print("size:", round(os.path.getsize(os.path.join(OUT_DIR, "apps.json")) / 1024 / 1024, 2), "MB")


if __name__ == "__main__":
    main()
