# 胡椒 iOS 合并源 · AltStore-v2 / LiveContainer 标准源

由 `scripts/build_hujiao_source.py` 自动生成（`update-chunked-sources.yml` 每 3 天自动重建：`cron: "12 13 */3 * *"`，即每月 1/4/7/…/31 号 21:12 北京时间；改动脚本也会触发）。

把胡椒的两个加密源合并成一个源：

- 实用工具源 `https://app.hujiao.xyz/appstore`
- 休闲游戏源 `https://game.hujiao.xyz/appstore`

输出格式为 AltStore v2 `apps.json` 标准结构（与 UTM Repository、BariStore、SideStore Team Picks 等内置源同款）：

- 顶层：`name / identifier / subtitle / description / iconURL / website / tintColor / featuredApps / apps / news`
- app：`name / bundleIdentifier / developerName / subtitle / localizedDescription / iconURL / tintColor / category / screenshotURLs / versions`（另保留 `version / versionDate / versionDescription / downloadURL / size` 旧版平铺字段做兼容）
- version：`version / date（UTC Z）/ localizedDescription / downloadURL / size`

## 地址

- 完整合并源（5860 条，文件名对齐「添加源」示例的 `apps.json`）：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/main/hj/apps.json
  ```

- 同内容别名：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/main/hj/source.json
  ```

- jsDelivr 加速镜像（国内网络优先）：

  ```
  https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/hj/apps.json
  ```

- LiveContainer / SideStore 一键添加 deep link：

  ```
  livecontainer://source?url=https%3A%2F%2Fraw.githubusercontent.com%2F1920236254%2Faltstore-source%2Fmain%2Fhj%2Fapps.json
  ```

- 分块小源（单源 >50 个应用时 LiveContainer 只给搜索框，这里按分类拆成每页 ≤50 个，可逐个添加浏览）：
  - 索引 `chunks/index.json` / 网页 `chunks/index.html`
  - 小源文件 `chunks/hj/games-*.json`、`chunks/hj/utilities-*.json`、`chunks/hj/entertainment-*.json`

## 解密与生成逻辑（2026-12 实测）

1. 两个源站都返回 `{"appstore":"<base64 密文>"}`，base64 解码后与明文等长——是 nuosike 软件源系统的「固定密钥流 XOR 流加密」。
2. 配套加密服务 `https://api.nuosike.com/api.php` 是开放接口：POST `content=base64(明文)` 返回 `base64(密文)`，且 `密文 = 明文 XOR keystream`。提交全 0 明文即可拿到 keystream 本身（一条请求可拿 1.4MB 以上，长度与请求等长）。
3. 脚本每次构建实时向该接口取当前 keystream，再与源站密文逐字节 XOR 得到明文 JSON；对方换密钥流也会自动跟上。
4. 合并两份源：跳过公告（type 0，共 9 条）与插件（type 5，dylib/deb/zip 等 109 条），跨源/源内完全相同的条目去重 3 条，合计 **5860 条**应用元数据（游戏 3933、工具 1725、影音/娱乐 202）。
5. `bundleIdentifier` 按名称合成 `com.hujiao.<slug>`（纯中文名称用名称哈希兜底，重名自动 `.altN`），日期统一转 UTC `Z`，图标 http 统一升级 https。

## 直链现状（重要）

胡椒把绝大部分下载直链锁在**付费解锁码**后面：`/appstore` 对未解锁设备（`UDID` 为空或不匹配已绑定的 `fa_kami` 记录）下发的 `downloadURL` 一律是空串；文件站 `alist.hujiao.xyz` 的游客权限也已关闭（`Guest user is disabled`，与寻宝兽的游客可读 AList 不同），无法像寻宝兽那样从文件站补齐。

- 当前 `hj/apps.json` 里 **带直链、可直接安装的只有 2 条**：`Forward 1.3.19`（源站 `lock=0` 免费条目）与 `屠杀者1 2.28`（站长把直链误填进了 `size` 字段，脚本已自动识别并还原）。
- 其余 **5858 条**保留完整元数据（图标 / 版本 / 更新日期 / 简介），`downloadURL` 为空串：LiveContainer 里可搜索、浏览，点安装会弹「缺少下载链接」；每条无直链的条目都记在 `hj/locked-apps.json`（`reason: no-url`）。
- 一旦源站开始下发直链（例如站长放开 / 有可用解锁码的头信息），不需要改脚本，下一次自动构建会把直链自动填上；`downloadURL` 与 `size` 两种补链路径都已写好。

## 注意

- `hj/source.json` 的 `identifier` 保持 `com.hujiao.appstore.merged.livecontainer`，已订阅用户刷新即可更新。
- `chunks/hj/*` 分块里同样只含元数据（直链状态与主源一致）。
