# 寻宝兽软件源 · LiveContainer / AltStore-v2 解锁版

由 `scripts/build_xunbaoshou_source.py` 自动生成（`update-chunked-sources.yml` 每周二重建，改动脚本也会触发）。

## 地址

- 完整源（1049 个 IPA）：

  ```
  https://raw.githubusercontent.com/1920236254/altstore-source/HEAD/xbs/source.json
  ```

- LiveContainer 一键添加：

  ```
  livecontainer://source?url=https%3A%2F%2Fraw.githubusercontent.com%2F1920236254%2Faltstore-source%2FHEAD%2Fxbs%2Fsource.json
  ```

- 分块小源（LiveContainer 单源 >50 个应用只显示搜索框，这里按分类拆成每页 ≤50 个）：
  - 索引：`chunks/index.json`（含每个小源的 URL 与 `livecontainer://source?url=...` deep link）
  - 网页版索引：`chunks/index.html`
  - 小源文件：`chunks/xbs/games-01..08.json`（374）、`utilities-01..12.json`（574）、`entertainment-01..03.json`（101）

## 生成逻辑

1. 拉取 `https://top.xunbaoshou.com/appstore`（ESign/轻松签源，1056 条，其中 919 条 `lock=1`、`downloadURL` 为空）。
2. 拉取文件站 `https://top.xbsrjfx.com`（AList v3.58.0）的 `/api/fs/list`：`/ipa/rj`（683 个文件）与 `/ipa/yx`（391 个文件）。该 AList 的 guest 角色拥有 `/ipa` 读取权限，接口直接返回每个文件的 `sign` 签名；拼成 `/d/ipa/{rj|yx}/{文件名}?sign=...` 即可 302 下载（`:0` 不过期）。
3. 按「名称相似度 + 版本号 + 文件大小」把源条目与 AList 文件一一匹配，转换成 AltStore-v2 的 `apps[].versions[]` 结构（`bundleIdentifier` 按名称合成 `com.xunbaoshou.<slug>`）。
4. 输出 `xbs/source.json`；未收录条目写入 `xbs/locked-apps.json`：
   - 公告 1 条（type 0）跳过
   - 非 IPA 5 条（4 个 zip + 1 个 .xbs 插件）
   - AList 上找不到文件 1 条（爱笔思画 X 14.0.9，云盘只有 14.1.2 / 14.1.4）

## 注意

- 图标 URL 统一升级为 https。
- 直链里的 `sign` 由 AList token 计算；站长更换 token 或关闭游客权限后，重跑脚本即可重新取链。
- `xbs/source.json` 的 `identifier` 保持 `com.xunbaoshou.appstore.livecontainer`，已订阅用户刷新即可更新。
