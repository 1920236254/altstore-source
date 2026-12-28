# 寻宝兽软件源 · AltStore-v2 / LiveContainer 标准源（解锁版）

由 `scripts/build_xunbaoshou_source.py` 自动生成（`update-chunked-sources.yml` 每 3 天自动重建：`cron: "12 13 */3 * *"`，即每月 1/4/7/…/31 号 21:12 北京时间；改动脚本也会触发）。
输出格式为客户端「源」页通用的 **AltStore v2 `apps.json` 格式**（与 UTM Repository、BariStore、SideStore Team Picks 等内置源同款结构）：

- 顶层：`name / identifier / subtitle / description / iconURL / website / tintColor / featuredApps / apps / news`
- app：`name / bundleIdentifier / developerName / subtitle / localizedDescription / iconURL / tintColor / category / screenshotURLs / versions`（另保留 `version / versionDate / versionDescription / downloadURL / size` 旧版平铺字段做兼容）
- version：`version / date（UTC Z，如 2026-12-25T13:57:44Z）/ localizedDescription / downloadURL / size`

## 地址

- 完整源（1049 个 IPA，文件名对齐「添加源」示例的 `apps.json`）：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/main/xbs/apps.json
  ```

- 同内容别名（兼容旧链接 / 旧订阅）：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/main/xbs/source.json
  ```

- jsDelivr 加速镜像（国内网络优先）：

  ```
  https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/xbs/apps.json
  ```

- LiveContainer / SideStore 一键添加 deep link（装到源列表）：

  ```
  livecontainer://source?url=https%3A%2F%2Fraw.githubusercontent.com%2F1920236254%2Faltstore-source%2Fmain%2Fxbs%2Fapps.json
  ```

- 分块小源（单源 >50 个应用时只显示搜索框，这里按分类拆成每页 ≤50 个，每个小源都是独立的合法 AltStore-v2 源，可像截图里一样逐个添加）：
  - 索引：`chunks/index.json`（含每个小源的 URL 与 `livecontainer://source?url=...` deep link）
  - 网页版索引：`chunks/index.html`
  - 小源文件：`chunks/xbs/games-01..08.json`（374）、`utilities-01..12.json`（574）、`entertainment-01..03.json`（101）

## 生成逻辑

1. 拉取 `https://top.xunbaoshou.com/appstore`（ESign/轻松签源，1056 条，其中 919 条 `lock=1`、`downloadURL` 为空）。
2. 拉取文件站 `https://top.xbsrjfx.com`（AList v3.58.0）的 `/api/fs/list`：`/ipa/rj`（683 个文件）与 `/ipa/yx`（391 个文件）。该 AList 的 guest 角色拥有 `/ipa` 读取权限，接口直接返回每个文件的 `sign` 签名；拼成 `/d/ipa/{rj|yx}/{文件名}?sign=...` 即可 302 下载（`:0` 不过期）。
3. 按「名称相似度 + 版本号 + 文件大小」把源条目与 AList 文件一一匹配，转换成 AltStore-v2 的 `apps[].versions[]` 结构（`bundleIdentifier` 按名称合成 `com.xunbaoshou.<slug>`），日期统一转成 UTC `Z`，截图字段用 `screenshotURLs`。
4. 输出 `xbs/apps.json` 与同内容别名 `xbs/source.json`；未收录条目写入 `xbs/locked-apps.json`：
   - 公告 1 条（type 0）跳过
   - 非 IPA 5 条（4 个 zip + 1 个 .xbs 插件）
   - AList 上找不到文件 1 条（爱笔思画 X 14.0.9，云盘只有 14.1.2 / 14.1.4）

## 注意

- 图标 URL 统一升级为 https。
- 直链里的 `sign` 由 AList token 计算；站长更换 token 或关闭游客权限后，重跑脚本即可重新取链。
- `xbs/source.json` 的 `identifier` 保持 `com.xunbaoshou.appstore.livecontainer`，已订阅用户刷新即可更新。