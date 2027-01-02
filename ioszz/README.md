# 月色软件源（解锁版）· AltStore-v2 / BariStore / LiveContainer

- 原源：`https://app.ioszz.cn/appstore`（月色源（CN），轻松签 appstore JSON 格式）
  - 浏览器 UA 直接打开会被 403「仅允许签名工具添加」；必须用签名工具 UA（如 `AltStore/2.0`）才能请求
  - 不带 `?format=json` 时返回 `{"appstore_v2":"<长串密文>"}`，带 `?format=json` 才是明文 JSON
- 原源共 4268 个条目（按名称去重后 4145 个应用），**全部 `lock=1`、`downloadURL=""`**，下载需月色授权（永久卡）
- 构建脚本：`scripts/build_ioszz_unlocked.py`（复用 `build_shihou_usable.py` 的目录与直链校验工具）
- 网盘补链：`scripts/fetch_ioszz_pan.py` → `scripts/ioszz_pan_links.json`（走 `pan.ioszz.cn` 公开 OpenList 目录，5672 个 IPA）
- 自动更新：`.github/workflows/update-ioszz-source.yml`（每 3 天 22:07 北京时间定时跑；手动 dispatch；改脚本/配置即触发）

## 当前产物（2027-01-02 实测，第二轮含月色网盘补链）

| 文件 | 内容 |
| --- | --- |
| `apps.json` / `source.json` | 月色软件源（解锁版）：**2478 / 4145** 个应用带实测可下载 IPA 直链，AltStore-v2 格式 + 旧版平铺字段（与 `shihou/apps.json` 同款） |
| `locked-apps.json` | 剩余 1656 个仍缺直链的条目（`no-candidate` 1316、`all-links-failed` 340）；首轮 2508（2027 / 481）已有 852 个补上直链 |
| `scripts/ioszz_pan_links.json` | 月色网盘匹配池：857 个应用 / 1109 条候选直链（`https://pan.ioszz.cn/d/<路径>`） |

直链来源分布（按域名）：`alist.hujiao.xyz` 1019 条、`pan.ioszz.cn`（月色网盘）854 条、`alist.htl123.com` 317 条、`github.com` 194 条、`pan.xuxuyuan.top` 37 条、`archive.org` 34 条、`top.xbsrjfx.com` 13 条、其余 11 条；全部经 HEAD/Range 实测返回 200/206 且核对版本或字节大小。

分类分布：games 1349、utilities 965、entertainment 121、other 20、photo 7、social 4、health 4、developer tools 3、books 3、education 1、travel 1。

原源条目分类（type）：游戏 2662、应用 1072、工具 318、影音娱乐 149、插件资源包 47、其他 20；6 个公告/占位条目（`size<=1`）不收录。

## 地址

- jsDelivr（国内直连推荐）：
  `https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/apps.json`
  （分支级 CDN 缓存 12 小时，刚推送后可能短暂滞后；急用可换下行 cdn 或加 commit sha）
- jsDelivr 备用：
  `https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/apps.json`
- 锁定当前版本（2478）：
  `https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@3a959b25/ioszz/apps.json`
- GitHub Raw（国内 TLS 阻断，用代理/镜像）：
  `https://raw.githubusercontent.com/1920236254/altstore-source/main/ioszz/apps.json`
- gh-proxy 镜像：
  `https://gh-proxy.com/https://raw.githubusercontent.com/1920236254/altstore-source/main/ioszz/apps.json`

## 构建逻辑

1. 用 UA `AltStore/2.0` 拉 `https://app.ioszz.cn/appstore?format=json` 明文 JSON。
2. 同名条目取 `versionDate` 最新的一条（4268 条 → 4145 个应用）；`size<=1` 的公告/占位条目跳过。
3. 名称归一化（去 `✨`、`- iOSGods.com` 尾巴、`[分类]` 前缀、`(日期)` 后缀等）后在直链池找同名候选：
   - 月色网盘 `pan.ioszz.cn`（`fetch_ioszz_pan.py` 公开 OpenList 走盘：解析 `App名_版本.ipa` 得到名/版本，按同名 + 版本/大小打分，最多 3 候选，权重 3.0）
   - 胡椒源 `hj/apps.json`、秒签源 `rjy/source.json`、APP_HORDE `app-horde/source.json`
   - 寻宝兽 `xbs/apps.json`、石猴 `shihou/apps.json`
   - 6 个公开 AltStore 目录（`build_shihou_usable.load_catalogs`）+ `GITHUB_PICKS` + `shihou_picks_v2.json`
4. 候选按「版本号相等 + 字节大小吻合 + 来源权重」打分，最多 4 轮并发 HEAD/Range 实测，取第一条真实可下载的直链。
5. 找不到可下载直链的条目写入 `locked-apps.json`，不放进 `apps.json`，保证整源能被 AltStore / SideStore / LiveContainer 的 `JSONDecoder` 解码。
6. 网盘补链是累积的：`fetch_ioszz_pan.py` 的目标 = 当前 `locked-apps.json` ∪ 上次 `ioszz_pan_links.json` 里的名字，防止下一轮把已补上的条掉掉。
