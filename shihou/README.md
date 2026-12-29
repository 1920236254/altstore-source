# 石猴软件源 · AltStore-v2 / LiveContainer 转换说明

- 源站：`https://repo.lxq519.xyz/appstore`
- 构建脚本：`scripts/build_shihou_source.py`
- 自动更新：`.github/workflows/update-shihou-source.yml`（每 3 天 21:42 北京时间重建；改脚本/工作流也会触发）

## 一、源站分析（2026-12-29 实测）

**原生格式**：轻松签 / 全能签 `appstore` JSON（未加密），89,380 字节，顶层字段：

```
name / message / identifier / sourceURL / sourceicon / payURL / unlockURL / apps[]
```

`apps[]` 每条 11 个字段：`name / type / version / versionDate / versionDescription / lock / downloadURL / isLanZouCloud / iconURL / tintColor / size`。

**条目统计**

| 项目 | 数值 |
| --- | --- |
| 条目总数 | 309 |
| 合并历史版本后的应用数 | 300 |
| 多版本应用 | HDmanager、WQ Files、lara-f2、3uFPSync、Awe（各 2 个版本）、Cyanide、FilzaJailed27（各 3 个版本） |
| type=0（应用 / 游戏 / 工具 IPA） | 283 条 |
| type=1（插件 / 越狱工具 / dylib / deb 等） | 26 条 |
| 合计体积 | 约 9.93 GB（最大 iScreen 377.6 MB） |
| 更新日期范围 | 2026-12-25 ～ 2026-12-29 |
| 图标 | `https://repo.lxq519.xyz/icon/<icon>.png?v=0`（实测返回 WEBP 数据） |
| 主题色 | 308 条 `FF2A3C`，1 条 `3CB371` |

**锁定状态（关键）**

- **309 / 309 条 `lock=1`、`downloadURL=""`**，源站公告写明：`一机一码，解锁后可下载全部资源`、`解锁码到期时间：已过期或未解锁本源`。
- 解锁协议（ESign / 轻松签兼容，参考 OpenESign `SourceService` 实现）：
  1. 已解锁设备拉源：`GET <sourceURL>?udid=<设备UDID>` —— 只有源站数据库里已绑定解锁码的 UDID 才会拿到非空 `downloadURL`；
  2. 兑换解锁码：`POST <unlockURL>`（本源源站 `unlockURL` 与源地址相同），`Content-Type: application/x-www-form-urlencoded`，表单 `udid=<UDID>&code=<解锁码>&identifier=石猴软件源`。
- 实测公共请求（不带 UDID / 带任意 UDID / GET 带 code / POST form 或 JSON）全部返回同一份 89,380 字节全锁定 JSON，**没有任何公开直链**。
- 源站前面是 Cloudflare → envoy，请求约一半概率随机返回 503，脚本内置 12 次退避重试（2～6 秒）。

## 二、本目录产物

| 文件 | 大小 | 说明 |
| --- | --- | --- |
| `apps.json` | ~0.9 KB | **严格 AltStore-v2 源**（`source.json` 为同内容别名）：只收录带有效 `.ipa/.tipa` 直链的条目。当前源站全锁 → `apps: []`（0 条）；配置解锁 UDID 后自动补齐 |
| `all-apps.json` | ~180 KB | **全量 AltStore 风格目录**：300 个应用 / 309 条版本记录（`versions[]` 保留历史版本），`downloadURL` 为空串，仅作元数据浏览 |
| `locked-apps.json` | ~30 KB | 当前没有有效 IPA 直链的条目清单：`name / type / latestVersion / versions / reason=locked` |

**转换规则**

- 同名条目合并为 `versions[]`，按更新日期倒序（最新在前），版本日期统一成 UTC `Z`；
- `bundleIdentifier` 按名称合成 `com.shihou.<slug>`（纯中文名用 `app-<md5前8位>`，重名自动 `.altN`）；
- `tintColor` 统一 `#RRGGBB`；`size` 转 int（字节）；`category`：type 0 → `utilities`，type 1 → `developer tools`；
- 同时保留旧版平铺字段 `version / versionDate / versionDescription / downloadURL / size` 做兼容；
- 严格源只收 `downloadURL` 是合法 http(s) 且路径以 `.ipa` / `.tipa` 结尾的版本；其余进 `locked-apps.json`。

## 三、地址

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

- LiveContainer 深链：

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
