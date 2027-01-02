# 月色软件源（解锁版）· AltStore-v2 / BariStore / LiveContainer

- 原源：`https://app.ioszz.cn/appstore`（月色源（CN），轻松签 appstore JSON 格式）
  - 浏览器 UA 直接打开会被 403「仅允许签名工具添加」；必须用签名工具 UA（如 `AltStore/2.0`）才能请求
  - 不带 `?format=json` 时返回 `{"appstore_v2":"<长串密文>"}`，带 `?format=json` 才是明文 JSON
- 原源共 4268 个条目（按名称去重后 4145 个应用），**全部 `lock=1`、`downloadURL=""`**，下载需月色授权（永久卡）
- 构建脚本：`scripts/build_ioszz_unlocked.py`（复用 `build_shihou_usable.py` 的目录与直链校验工具）
- 网盘补链：`scripts/fetch_ioszz_pan.py`（遍历月色网盘 `pan.ioszz.cn` 公开目录，为缺链条目找同名 IPA，结果缓存到 `scripts/ioszz_pan_links.json`）
- 自动更新：`.github/workflows/update-ioszz-source.yml`（每 3 天 22:07 北京时间定时跑；手动 dispatch；改脚本/配置即触发）
  - 先跑 `fetch_ioszz_pan.py` 遍历网盘（`continue-on-error: true`，网盘挂了不影响构建），再跑 `build_ioszz_unlocked.py`

## 当前产物（2027-01-02 实测，commit e89ad3b6）

| 文件 | 内容 |
| --- | --- |
| `apps.json` / `source.json`（两个文件内容完全相同） | 月色软件源（解锁版）全量版：**4134 个应用全部收录在同一个源里** —— 2472 个带实测可下载 IPA 直链，1662 个暂无公开直链的以「待解锁」占位条目保留（同一个 `apps` 数组里），AltStore-v2 格式 + 旧版平铺字段（与 `shihou/apps.json` 同款） |
| `locked-apps.json` | 1662 个待解锁条目的明细清单（`no-candidate` 1316、`all-links-failed` 346） |

源顶层 `subtitle`：`共 4134 个应用 · 2472 个可直接安装 · 1662 个待解锁`

### 可直接安装条目（2472 条）

直链来源分布：胡椒源 `alist.hujiao.xyz` 1011、月色网盘 `pan.ioszz.cn` 853、秒签源 `alist.htl123.com` 320、GitHub Releases 194、`pan.xuxuyuan.top` 37、archive.org 34、寻宝兽 `top.xbsrjfx.com` 13、`wp.iosqh.top` 4、raw.githubusercontent.com 3，其余 3 个镜像各 1。全部经 HEAD/Range 实测返回 200/206 且核对版本或字节大小。

### 待解锁占位条目（1662 条）

- `locked: true`、`lock: "1"`、`developerName: "月色软件源 · 待解锁"`
- `downloadURL` 指向原源明文入口 `https://app.ioszz.cn/appstore?format=json`（即点即走原源解锁流程），`unlockURL` 为月色购卡入口 `https://88884420.xyz/`
- `bundleIdentifier` 为 `com.ioszz.app-<8位hash>`（与原源 `app-<hash>` 风格一致，同源内无重复；若撞车自动加 `.altK` 后缀）
- 其余字段（name / version / versionDate / size / iconURL / localizedDescription / category / tintColor / versions 数组 / 平铺字段）均照原源条目填写，`category` 按原源 type 映射（游戏→games、应用/工具→utilities、影音→entertainment、插件包→developer tools、其他→other）
- 直链池（含月色网盘）以后补齐同名 IPA 时，该条目会自动从占位升级为真实直链

原源条目分类（type）：游戏 2662、应用 1072、工具 318、影音娱乐 149、插件资源包 47、其他 20；公告/占位条目（`size<=1`）不收录。合并后源内分类统计：games 2604、utilities 1292、entertainment 157、developer tools 41、other 20、photo 7、social 4、health 4、books 3、education 1、travel 1。

## 地址

- jsDelivr（国内直连推荐）：
  `https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/apps.json`
- jsDelivr 备用：
  `https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/apps.json`
  `https://fastly.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/apps.json`
- 锁定版本（不受分支缓存影响，随时拿最新一版）：
  `https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@e89ad3b6/ioszz/apps.json`
- GitHub Raw（国内 TLS 阻断，用代理/镜像）：
  `https://raw.githubusercontent.com/1920236254/altstore-source/main/ioszz/apps.json`
- gh-proxy 镜像：
  `https://gh-proxy.com/https://raw.githubusercontent.com/1920236254/altstore-source/main/ioszz/apps.json`
- 待解锁清单：
  `https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@main/ioszz/locked-apps.json`

> jsDelivr 的 `@main` 分支别名在边缘节点有最长 12 小时缓存，刚构建完可能短时间仍是旧内容；遇到时用 `@<commit sha>` 的链接可立即拿到最新版，或等缓存过期。

## 构建逻辑

1. 用 UA `AltStore/2.0` 拉 `https://app.ioszz.cn/appstore?format=json` 明文 JSON。
2. 同名条目取 `versionDate` 最新的一条（4268 条 → 4145 个应用）；`size<=1` 的公告/占位条目跳过。
3. 名称归一化（去 `✨`、`- iOSGods.com` 尾巴、`[分类]` 前缀、`(日期)` 后缀、尾部「版/破解版/汉化版/中文版/完整版」变体等）后在直链池找同名候选：
   - 月色网盘 `pan.ioszz.cn`（`scripts/ioszz_pan_links.json`，由 `fetch_ioszz_pan.py` 生成，权重最高）
   - 胡椒源 `hj/apps.json`、秒签源 `rjy/source.json`、APP_HORDE `app-horde/source.json`
   - 寻宝兽 `xbs/apps.json`、石猴 `shihou/apps.json`
   - 6 个公开 AltStore 目录（`build_shihou_usable.load_catalogs`）+ `GITHUB_PICKS` + `shihou_picks_v2.json`
4. 候选按「版本号相等 + 字节大小吻合 + 来源权重」打分，最多 4 轮并发 HEAD/Range 实测，取第一条真实可下载的直链。
5. 拿到直链的条目写入真实 `downloadURL`；找不到候选或四轮实测都失败的条目生成「待解锁」占位 entry（`locked: true`）一并写进同一个 `apps.json`，同时记入 `locked-apps.json` 备查。
