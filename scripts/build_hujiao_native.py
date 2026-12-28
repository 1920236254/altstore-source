#!/usr/bin/env python3
"""
把已构建的 hj/apps.json（AltStore-v2）还原成胡椒原生 appstore 格式。

输出两份（都在 HJ_OUT 目录）：
  hj/appstore.json      明文原生格式，结构与 https://app.hujiao.xyz/appstore
                        解密后的 JSON 完全一致（name/message/identifier/sourceURL/
                        sourceicon/payURL/unlockURL/UDID/Time/apps[...]）
  hj/appstore.enc.json  源站同款加密外壳 {"appstore": base64(明文 XOR keystream)}，
                        地址可直接当胡椒源地址喂给支持胡椒/nuosike 格式的客户端

环境变量：
  HJ_OUT     输入/输出目录（默认 hj）
  HJ_ORACLE  密钥流服务（默认 https://api.nuosike.com/api.php）
"""
import base64
import datetime
import json
import os
import re
import time
import urllib.parse
import urllib.request

OUT_DIR = os.environ.get("HJ_OUT", "hj")
ORACLE = os.environ.get("HJ_ORACLE", "https://api.nuosike.com/api.php")
UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
      "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")

CAT_TO_TYPE = {"games": "2", "entertainment": "3"}


def http_bytes(url, data=None, timeout=180, retries=3):
    h = {"User-Agent": UA, "Accept": "*/*"}
    if data is not None:
        h["Content-Type"] = "application/x-www-form-urlencoded"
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


def fetch_keystream(length):
    """向 nuosike 加密服务提交全 0 明文，拿回同长度的 keystream。"""
    zeros = b"\x00" * length
    payload = urllib.parse.urlencode(
        {"content": base64.b64encode(zeros).decode("ascii")}).encode("utf-8")
    raw = http_bytes(ORACLE, data=payload, timeout=180)
    ks = base64.b64decode(raw.decode("ascii").strip())
    if len(ks) != length:
        raise RuntimeError(f"keystream 长度不符: 期望 {length}, 实际 {len(ks)}")
    return ks


def xor_bytes(a, b):
    n = min(len(a), len(b))
    x = int.from_bytes(a[:n], "big") ^ int.from_bytes(b[:n], "big")
    return x.to_bytes(n, "big")


def iso8(date_z):
    """'2026-07-14T17:42:23Z' -> '2026-07-15T01:42:23+08:00'（源站原始格式）"""
    try:
        dt = datetime.datetime.strptime(str(date_z), "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone(datetime.timedelta(hours=8))).strftime(
            "%Y-%m-%dT%H:%M:%S+08:00")
    except Exception:  # noqa: BLE001
        return str(date_z or "")


def main():
    src_path = os.path.join(OUT_DIR, "apps.json")
    with open(src_path, "r", encoding="utf-8") as f:
        d = json.load(f)
    apps = d.get("apps", [])

    out_apps = []
    for a in apps:
        v = (a.get("versions") or [{}])[0]
        tint = (a.get("tintColor") or "#018084").lstrip("#")
        if not re.fullmatch(r"[0-9a-fA-F]{6}", tint):
            tint = "018084"
        out_apps.append({
            "name": a.get("name") or "",
            "type": CAT_TO_TYPE.get(a.get("category"), "1"),
            "version": v.get("version") or a.get("version") or "1.0",
            "versionDate": iso8(v.get("date") or a.get("versionDate") or ""),
            "versionDescription": (v.get("localizedDescription")
                                   or a.get("localizedDescription") or ""),
            "lock": "0",
            "downloadURL": v.get("downloadURL") or a.get("downloadURL") or "",
            "isLanZouCloud": "0",
            "iconURL": a.get("iconURL") or "",
            "tintColor": tint,
            "size": v.get("size") or a.get("size") or 0,
        })

    icon = d.get("iconURL") or (
        "https://app.hujiao.xyz/uploads/20250215/7a4ef3c1315731bdf71e73eea24ecb55.png")
    native = {
        "name": "胡椒\u2022实用工具+休闲游戏整合源",
        "message": ("app.hujiao.xyz/appstore 与 game.hujiao.xyz/appstore 解密合并，"
                    "直链已补全\r\n官网：https://hujiao.xyz"),
        "identifier": "休闲游戏+实用工具=胡椒源",
        "sourceURL": "https://raw.githubusercontent.com/1920236254/altstore-source/main/hj/appstore.json",
        "sourceicon": icon,
        "payURL": "https://du.oifk.xyz",
        "unlockURL": "https://app.hujiao.xyz/appstore",
        "UDID": "",
        "Time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "apps": out_apps,
    }

    blob = json.dumps(native, ensure_ascii=False, separators=(",", ":"))
    out_plain = os.path.join(OUT_DIR, "appstore.json")
    with open(out_plain, "w", encoding="utf-8") as f:
        f.write(blob)
    print(f"appstore.json: {len(blob.encode('utf-8')) / 1024 / 1024:.2f} MB, apps={len(out_apps)}")

    try:
        nb = blob.encode("utf-8")
        ks = fetch_keystream(len(nb))
        enc = xor_bytes(nb, ks)
        wrapper = json.dumps({"appstore": base64.b64encode(enc).decode("ascii")},
                             separators=(",", ":"))
        out_enc = os.path.join(OUT_DIR, "appstore.enc.json")
        with open(out_enc, "w", encoding="utf-8") as f:
            f.write(wrapper)
        print(f"appstore.enc.json: {len(wrapper) / 1024 / 1024:.2f} MB")
    except Exception as e:  # noqa: BLE001
        print("enc 生成失败:", e)


if __name__ == "__main__":
    main()
