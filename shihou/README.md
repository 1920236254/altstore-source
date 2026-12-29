# 石猴软件源 · AltStore-v2 / LiveContainer 转换说明

- 源站：`https://repo.lxq519.xyz/appstore`
- 构建脚本：`scripts/build_shihou_source.py`（原源严格转换）、`scripts/build_shihou_usable.py`（可用直链版）
- 自动更新：`.github/workflows/update-shihou-source.yml`（每 3 天 21:42 北京时间重建原源）；`.github/workflows/update-shihou-usable.yml`（每周一 22:17 北京时间重建可用直链版）

## 一、源站分析（2026-12-29 实测；源站条目实时增长：18:10 为 309 条 / 300 应用，22:20 已增至 336 条 / 327 应用）

**原生格式**：轻松签 / 全能签 `appstore` JSON（未加密），89,380 字节，顶层字段：

```
name / message / identifier / sourceURL / sourceicon / payURL / unlockURL / apps[]
```

`apps[]` 每条 11 个字段：`name / type / version / versionDate / versionDescription / lock / downloadURL / isLanZouCloud / iconURL / tintColor / size`。

**条目统计**

| 项目 | 数值 |
| --- | --- |
| 条目总数 | 336（18:10 快照 309） |
| 合并历史版本后的应用数 | 327（18:10 快照 300） |
| 多版本应用 | HDmanager、WQ Files、lara-f2、3uFPSync、Awe（各 2 个版本）、Cyanide、FilzaJailed27（各 3 个版本） |
| type=0（应用 / 游戏 / 工具 IPA） | 310 条（18:10 快照 283） |
| type=1（插件 / 越狱工具 / dylib / deb 等） | 26 条 |
| 合计体积 | 约 9.93 GB（最大 iScreen 377.6 MB） |
| 更新日期范围 | 2026-12-25 ～ 2026-12-29 |
| 图标 | `https://repo.lxq519.xyz/icon/<icon>.png?v=0`（实测返回 WEBP 数据） |
| 主题色 | 308 条 `FF2A3C`，1 条 `3CB371` |

**锁定状态（关键）**

- **336 / 336 条 `lock=1`、`downloadURL=""`**，源站公告写明：`一机一码，解锁后可下载全部资源`、`解锁码到期时间：已过期或未解锁本源`。
- 解锁协议（ESign / 轻松签兼容，参考 OpenESign `SourceService` 实现）：
  1. 已解锁设备拉源：`GET <sourceURL>?udid=<设备UDID>` —— 只有源站数据库里已绑定解锁码的 UDID 才会拿到非空 `downloadURL`；
  2. 兑换解锁码：`POST <unlockURL>`（本源源站 `unlockURL` 与源地址相同），`Content-Type: application/x-www-form-urlencoded`，表单 `udid=<UDID>&code=<解锁码>&identifier=石猴软件源`。
- 实测公共请求（不带 UDID / 带任意 UDID / GET 带 code / POST form 或 JSON）全部返回同一份全锁定 JSON（18:10 为 89,380 字节，22:20 为 97,044 字节），**没有任何公开直链**。
- 源站前面是 Cloudflare → envoy，请求约一半概率随机返回 503，脚本内置 12 次退避重试（2～6 秒）。

## 二、本目录产物

| 文件 | 大小 | 说明 |
| --- | --- | --- |
| `apps.json` | ~0.9 KB | **严格 AltStore-v2 源**（`source.json` 为同内容别名）：只收录带有效 `.ipa/.tipa` 直链的条目。原源全锁时为 `apps: []`（0 条）；配置解锁 UDID 后自动补齐 |
| `all-apps.json` | ~180 KB | **全量 AltStore 风格目录**：300 个应用 / 309 条版本记录（`versions[]` 保留历史版本），`downloadURL` 为空串，仅作元数据浏览 |
| `locked-apps.json` | ~30 KB | 当前没有有效 IPA 直链的条目清单：`name / type / latestVersion / versions / reason=locked` |
| `usable-apps.json` | ~382 KB | **可用直链版 AltStore-v2 源**：239 / 326 个应用，直链全部经校验可下载，添加即可装（见第五节） |
| `usable-report.json` | ~52 KB | 可用直链版的对应关系（`resolved[]`）、未收录清单（`missing[]`）与说明（`notes`） |

**转换规则**

- 同名条目合并为 `versions[]`，按更新日期倒序（最新在前），版本日期统一成 UTC `Z`；
- `bundleIdentifier` 按名称合成 `com.shihou.<slug>`（纯中文名用 `app-<md5前8位>`，重名自动 `.altN`）；
- `tintColor` 统一 `#RRGGBB`；`size` 转 int（字节）；`category`：type 0 → `utilities`，type 1 → `developer tools`；
- 同时保留旧版平铺字段 `version / versionDate / versionDescription / downloadURL / size` 做兼容；
- 严格源只收 `downloadURL` 是合法 http(s) 且路径以 `.ipa` / `.tipa` 结尾的版本；其余进 `locked-apps.json`。

## 三、地址

- **可用直链版（AltStore / SideStore / LiveContainer 添加这个，239 / 326 个应用带已验证直链，添加即装）**：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/main/shihou/usable-apps.json
  ```

  jsDelivr 镜像：`https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/shihou/usable-apps.json`

  LiveContainer 深链：`livecontainer://source?url=https%3A%2F%2Fraw.githubusercontent.com%2F1920236254%2Faltstore-source%2Fmain%2Fshihou%2Fusable-apps.json`

- 严格源（AltStore / SideStore / LiveContainer「添加源」填这个）：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/main/shihou/apps.json
  ```

- jsDelivr 加速镜像：

  ```
  https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/shihou/apps.json
  ```

- 全量目录：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/main/shihou/all-apps.json
  ```

- LiveContainer 深链（严格源）：

  ```
  livecontainer://source?url=https%3A%2F%2Fraw.githubusercontent.com%2F1920236254%2Faltstore-source%2Fmain%2Fshihou%2Fapps.json
  ```

## 四、解锁后如何自动补直链

1. 在轻松签 / 全能签里给石猴源输入解锁码完成解锁（绑定该设备 UDID）；
2. GitHub 仓库 **Settings → Secrets and variables → Actions → New repository secret**：
   - `SHIHOU_UDID` = 已解锁设备的 UDID（必需；轻松签设置里可复制）；
   - `SHIHOU_CODE` = 解锁码（可选：脚本会先 POST `unlockURL` 兑换绑定，再带 `?udid=` 拉取）；
3. 手动 **Actions → Update Shihou Source → Run workflow**，或等每 3 天的定时任务；
4. 重建后 `shihou/apps.json` 自动收录带直链的 `.ipa/.tipa` 条目，`versions[].downloadURL` 变为源站直链；`all-apps.json` 同步带上直链。

## 五、可用直链版 `usable-apps.json`（2026-12-29 新增）

原源 327 个应用全部 `lock=1`、`downloadURL=""`，公共接口拿不到任何直链；官方解锁码只通过公众号「iOS折腾笔记」一机一码发放。
`usable-apps.json` 换了一条路：把 327 个应用逐个对应到**公开上游**的真实 IPA（6 个公开 AltStore 目录 + GitHub Releases），
只收录直链经 HTTP 校验可下载的条目，**没有任何锁定，添加源即可直接安装**。

| 项目 | 数值 |
| --- | --- |
| 收录应用 | **239 / 326**（2026-12-29 22:20 Actions 构建；直链全部通过 HEAD/Range 校验；源站随后又新增 1 个应用，下次定时重建自动刷新） |
| 未收录 | 87（多为越狱插件 dylib/deb、付费上架 App 或暂无公开包的新应用） |
| 来源分布 | Baka 聚合源 66、laincat 52、AltGallery 42、GitHub Releases 51、jls 16、braless 11、AltGallery-Added 1 |
| 构建脚本 | `scripts/build_shihou_usable.py`（`SHIHOU_CHECK=1` 逐条校验；`GITHUB_PICKS` 固化 51 个官方 Release 直链） |
| 对应关系/未收录清单 | `usable-report.json`（`resolved[]`：石猴名 → 上游源/仓库、版本、直链；`missing[]`：未收录名单；`notes`：死链说明） |
| 自动更新 | `.github/workflows/update-shihou-usable.yml`（每周一 14:17 UTC 重建，也可手动 Run workflow） |

**匹配口径**

1. 名称归一化（去 `[分类]` 前缀、括号日期、空格/下划线/连字符/点、全半角）后的精确同名；
2. 字节大小（`size`）与最新版本号双重核对的别名（`ALIASES` 21 条，如 `Blazify→blazify-ios`、`Coop→Coop-release`、`抖多→DouDuo`、`3uFPSync→3uFPSync-iOS`、`iBox→iBox_2.1.8`、`Shu→Shu文件管理器_1.2.4全权限`）；
3. 目录里没有的，用 GitHub 仓库搜索 + Releases 资产匹配（官方 Release URL，版本固定不漂移）；
4. 打分：版本相等 +4、字节大小相等 +3、优先 laincat/braless/altgallery/agadded、GitHub 官方 Release +1，`iosqh.top` / `tianshio.cn` 中转链接 −1。

**未收录的 87 个**（完整名单见 `usable-report.json` 的 `missing[]`）：越狱插件/主题/dylib/deb（WCLiquidGlass.dylib、WeChatiPad登陆.dylib、DyKit、DYYY++、Loon 巨魔版/TF、FakeVersion、ChatGPTEncoreFix、SiriProMax、快手插件、抖音插件合集、小红书插件合集、抖音侧边底栏、小红书红薯液态、AntForest、Cookie、kiokuyomi、appicondance、iosdump、Debs 等）、
付费 App Store 应用（Shadowrocket、Loon、Stash、Quantumult X、小红书、快手、快手赛博版、UU远程、SenPlayer、Minis、Doka相机、元书输入法、Lifestack、黄白助手、Mac小助手、3106 等）、
以及暂无公开 IPA 的新应用（AltBridge、Bluebox、Bookself、CF优选、DF Download Manager、Eroko、Icarus、IPA Icons、JM Reader、Ledger、LibreTV、Lyric Float、MOM、MyVPN、NeonPlayer、NS Connect、Oni、Clash回环版、eLoader、Ferro、NHShelf、OpenCode、OpenCode Mobile、OSM、ReelMix、RemoteDesk、iPlayer、Antigravity 汉化版、AirBridge、Dots Bridge、n2n LAN、Skerry、Smart Reminder、Sonalis、Songloft、Sonora、Spanani Store、SSH终端、StarFall、StarScout、SteveCFDNS、StreamLink；Harbor 的上游 dynnx/pier-ios 已 404）。
