# APP_HORDE 源（LiveContainer / AltStore 风格）

由索引站 [APP_HORDE](https://app-horde.pages.dev) 的公开数据（`data/meta.json` + `data/cats/*.json`）转换生成，共 **15,746** 条应用、**20,802** 个构建，聚合自 AppTesters、CyPwn、Quantum、Quantum+、Accretion、IPAOMTK、WuXu's、SideStore、AltStore、OatmealDome、UTM、iSH、Burrito、Drifty、Provenance、PokeMMO 等 16 个侧载仓库。

## 源地址（可直接添加）

推荐（jsDelivr，国内可直连，`@main` 跟随最新构建；整份源 **14.6 MB**，gzip 后约 **1.8 MB**）：

```
https://testingcf.jsdelivr.net/gh/1920236254/altstore-source@main/app-horde/apps.json
```

备用 jsDelivr 节点（内容相同，国内速度可能较慢）：

```
https://cdn.jsdelivr.net/gh/1920236254/altstore-source@main/app-horde/apps.json
https://fastly.jsdelivr.net/gh/1920236254/altstore-source@main/app-horde/apps.json
```

一键添加（LiveContainer 深度链接）：

```
livecontainer://source?url=https%3A%2F%2Ftestingcf.jsdelivr.net%2Fgh%2F1920236254%2Faltstore-source%40main%2Fapp-horde%2Fapps.json
```

> **为什么用 `app-horde/apps.json` 而不是 `app-horde/source.json`**：两个文件内容完全一样（每次构建同时写两份）。但 `source.json` 在 21.4 MB 的旧版本时期被 jsDelivr 的 `@main` 别名缓存成了「HTTP 403 File size exceeded the configured limit of 20 MB」，清缓存后仍不更新；新文件名 `apps.json` 没有这段旧缓存，可立即正常提供（命名也与 `xbs/apps.json`、`hj/apps.json` 一致）。
>
> **为什么不用 raw.githubusercontent.com**：国内网络直连 raw 会一直请求超时（LiveContainer 提示「刷新此源失败。请求超时」），所以统一走 jsDelivr。
>
> **为什么源是「紧凑版」**：jsDelivr 对单个 GitHub 文件有 20 MB 硬上限，超过就 403。现在的输出把每个应用的 `localizedDescription` 截断到 140 字符、不输出 `screenshots`（**应用 15,746 条与构建 20,802 个一个不少，下载链接全部保留**），整份 14.6 MB，能正常过 jsDelivr。

手机上想浏览小列表，可用 `chunks/horde/` 下的分块源（每页 ≤50 个应用，索引见 `chunks/index.json`）。

## 使用方式

1. LiveContainer → **源** → 右上角 `+` → 粘贴上面地址；或直接点击深度链接。
2. 展开源后选择应用，点「安装」，使用最新构建的下载直链安装。
3. AltStore / SideStore / BariStore 同样可以添加上述地址。

## 重新生成

`scripts/app_horde_source.py` 会自动拉取 APP_HORDE 最新数据并重新生成 `source.json`；仓库内置的 Actions 工作流 `.github/workflows/update-app-horde-source.yml` 每 3 天自动重建（每月 1/4/7/…/31 号 21:27 北京时间），也可以在 Actions 页面手动触发：

```bash
python scripts/app_horde_source.py
# 环境变量可选：HORDE_DATA（数据缓存目录）、HORDE_OUT（输出目录）
```

工作流的最后一步会把 `app-horde/source.json` 复制一份为 `app-horde/apps.json` 并一起提交。站点每周一刷新；重跑后两个文件都会自动更新。

## 免责声明

- 本目录仅为索引与下载链接聚合，**不托管、不重打包、不扫描任何 IPA**；安装包全部由第三方仓库提供。
- 这些是第三方改版（tweaked）IPA，可能包含解锁功能、注入插件等，存在被吊销证书、封停账号或植入恶意代码的风险。安装前请自行核对 Bundle ID、仓库来源与改版名称；不要侧载银行、支付、二次验证类应用。
- 部分应用在索引中缺少原始 Bundle ID，已按名称补全（`com.apphorde.*`），装入后容器名可能与真实包名不一致。
- 索引中全部构建被标记为疑似失效的条目仍会保留，并在版本说明中加了 ⚠️ 标注；纯 `.deb` / `.dylib` 插件条目已排除。

> 风险自负。与 Apple、各仓库及应用开发者均无隶属关系。
