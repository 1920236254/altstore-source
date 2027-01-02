# 月色软件源（解锁版）· AltStore-v2 / BariStore / LiveContainer

- 原源：`https://app.ioszz.cn/appstore`（月色源（CN），轻松签 appstore JSON 格式）
  - 浏览器 UA 直接打开会被 403「仅允许签名工具添加」；必须用签名工具 UA（如 `AltStore/2.0`）才能请求
  - 不带 `?format=json` 时返回 `{"appstore_v2":"<长串密文>"}`，带 `?format=json` 才是明文 JSON
- 原源共 4268 个条目（按名称去重后 4145 个应用），**全部 `lock=1`、`downloadURL=""`**，下载需月色授权（永久卡）
- 构建脚本：`scripts/build_ioszz_unlocked.py`（复用 `build_shihou_usable.py` 的目录与直链校验工具）
- 自动更新：`.github/workflows/update-ioszz-source.yml`（每 3 天 22:07 北京时间定时跑；手动 dispatch；改脚本/配置即触发）

## 当前产物（2027-01-02 实测）

| 文件 | 内容 |
| --- | --- |
| `apps.json` / `source.json` | 月色软件源（解锁版）：**1626 / 4145** 个应用带实测可下载 IPA 直链，AltStore-v2 格式 + 旧版平铺字段（与 `shihou/apps.json` 同款） |
| `locked-apps.json` | 剩余 2508 个仍缺直链的条目（`no-candidate` 2027、`all-links-failed` 481） |

直链来源分布：胡椒源 1018 条、秒签源 358 条、APP_HORDE 139 条、公开 AltStore 目录 / GitHub Releases 56 条、石猴解锁版 42 条、寻宝兽 13 条；全部经 HEAD/Range 实测返回 200/206 且核对版本或字节大小。

原源条目分类（type）：游戏 2662、应用 1072、工具 318、影音娱乐 149、插件资源包 47、其他 20；6 个公告/占位条目（`size<=1`）不收录。

## 地址

- jsDelivr（国内直连推荐）：
  `https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/apps.json`
- jsDelivr 备用：
  `https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/apps.json`
- GitHub Raw（国内 TLS 阻断，用代理/镜像）：
  `https://raw.githubusercontent.com/1920236254/altstore-source/main/ioszz/apps.json`
- gh-proxy 镜像：
  `https://gh-proxy.com/https://raw.githubusercontent.com/1920236254/altstore-source/main/ioszz/apps.json`

## 构建逻辑

1. 用 UA `AltStore/2.0` 拉 `https://app.ioszz.cn/appstore?format=json` 明文 JSON。
2. 同名条目取 `versionDate` 最新的一条（4268 条 → 4145 个应用）；`size<=1` 的公告/占位条目跳过。
3. 名称归一化（去 `✨`、`- iOSGods.com` 尾巴、`[分类]` 前缀、`(日期)` 后缀等）后在 6 个直链池找同名候选：
   - 胡椒源 `hj/apps.json`、秒签源 `rjy/source.json`、APP_HORDE `app-horde/source.json`
   - 寻宝兽 `xbs/apps.json`、石猴 `shihou/apps.json`
   - 6 个公开 AltStore 目录（`build_shihou_usable.load_catalogs`）+ `GITHUB_PICKS` + `shihou_picks_v2.json`
4. 候选按「版本号相等 + 字节大小吻合 + 来源权重」打分，最多 4 轮并发 HEAD/Range 实测，取第一条真实可下载的直链。
5. 找不到可下载直链的条目写入 `locked-apps.json`，不放进 `apps.json`，保证整源能被 AltStore / SideStore / LiveContainer 的 `JSONDecoder` 解码。
