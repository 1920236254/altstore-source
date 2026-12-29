# 石猴软件源（解锁版）· AltStore-v2 / BariStore / LiveContainer

- 原源：`https://repo.lxq519.xyz/appstore`（轻松签 appstore JSON，全部条目 `lock=1`、`downloadURL=""`）
- 构建脚本：`scripts/build_shihou_unlocked.py` + `scripts/shihou_picks_v2.json`
- 自动更新：`.github/workflows/update-shihou-source.yml`（每 3 天 21:42 北京时间，push 脚本/配置即触发）

## 当前产物（2026-12-29 实测）

| 文件 | 内容 |
| --- | --- |
| `apps.json` / `source.json` | 石猴软件源（解锁版）：**285 / 344** 个应用带实测可下载 IPA 直链，AltStore-v2 格式 + 旧版平铺字段 |
| `locked-apps.json` | 剩余 59 个仍缺直链的条目（多为 `.dylib`/付费插件/无公开 Release 的私有应用） |

直链来源分布：公开 AltStore 目录 + GitHub Releases 258 条、寻宝兽 AList 17 条、胡椒已解锁 AList 10 条；全部经 HEAD/Range 实测返回 200/206 并核对版本与字节大小。

## 地址

- jsDelivr（国内直连推荐）：
  `https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@main/shihou/apps.json`
- jsDelivr 备用：
  `https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/shihou/apps.json`
- GitHub Raw（国内 TLS 阻断，用代理/镜像）：
  `https://raw.githubusercontent.com/1920236254/altstore-source/main/shihou/apps.json`
- gh-proxy 镜像：
  `https://gh-proxy.com/https://raw.githubusercontent.com/1920236254/altstore-source/main/shihou/apps.json`

## 构建逻辑

1. 拉石猴原源，同名条目取 `versionDate` 最新的一条（344 个应用）。
2. 按「同名应用 = 同一 IPA」在 4 个直链池找候选：
   - 石猴自身 `downloadURL`（当前全空，未来源站放开后自动生效）
   - 寻宝兽 AList 游客签名直链（`top.xbsrjfx.com/ipa/rj`、`/ipa/yx`，1083 个文件）
   - 胡椒已解锁直链（`hj/apps.json`，5810 条）
   - 6 个公开 AltStore 目录 + `GITHUB_PICKS` + `shihou_picks_v2.json`（18 个经字节大小 1:1 核准的 GitHub Releases）
3. 候选按「版本相等 + 大小吻合 + 来源权重」打分，最多 4 轮并发 HEAD/Range 实测，取第一条可下载直链。
4. 找不到直链的条目写入 `locked-apps.json`，不放进 `apps.json`，保证整源能被 AltStore / SideStore / LiveContainer 的 `JSONDecoder` 解码。
