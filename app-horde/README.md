# APP_HORDE 源（LiveContainer / AltStore 风格）

由索引站 [APP_HORDE](https://app-horde.pages.dev) 的公开数据（`data/meta.json` + `data/cats/*.json`）转换生成，共 **15,746** 条应用、**20,802** 个构建，聚合自 AppTesters、CyPwn、Quantum、Quantum+、Accretion、IPAOMTK、WuXu's、SideStore、AltStore、OatmealDome、UTM、iSH、Burrito、Drifty、Provenance、PokeMMO 等 16 个侧载仓库。

## 源地址（可直接添加）

完整版（21.4 MB，每个应用最多保留 8 个历史构建）：

```
https://raw.githubusercontent.com/1920236254/altstore-source/HEAD/app-horde/source.json
```

紧凑版（9.9 MB，只保留最新构建，首次刷新更快）：

```
https://raw.githubusercontent.com/1920236254/altstore-source/HEAD/app-horde/source-compact.json
```

一键添加（LiveContainer 深度链接）：

- 完整版：`livecontainer://source?url=https%3A%2F%2Fraw.githubusercontent.com%2F1920236254%2Faltstore-source%2FHEAD%2Fapp-horde%2Fsource.json`
- 紧凑版：`livecontainer://source?url=https%3A%2F%2Fraw.githubusercontent.com%2F1920236254%2Faltstore-source%2FHEAD%2Fapp-horde%2Fsource-compact.json`

## 使用方式

1. LiveContainer → **源** → 右上角 `+` → 粘贴上面任一地址；或直接点击深度链接。
2. 展开源后选择应用，点「安装」，使用最新构建的下载直链安装。
3. AltStore / SideStore 同样可以添加上述 raw 地址。

## 重新生成

`scripts/app_horde_source.py` 会自动拉取 APP_HORDE 最新数据并重新生成两个 JSON；仓库内置的 Actions 工作流 `.github/workflows/update-app-horde-source.yml` 每周一自动重建，也可以在 Actions 页面手动触发：

```bash
python scripts/app_horde_source.py
# 环境变量可选：HORDE_DATA（数据缓存目录）、HORDE_OUT（输出目录）
```

站点每周一刷新；重跑后把新的 `source.json` / `source-compact.json` 提交到本目录即可。

## 免责声明

- 本目录仅为索引与下载链接聚合，**不托管、不重打包、不扫描任何 IPA**；安装包全部由第三方仓库提供。
- 这些是第三方改版（tweaked）IPA，可能包含解锁功能、注入插件等，存在被吊销证书、封停账号或植入恶意代码的风险。安装前请自行核对 Bundle ID、仓库来源与改版名称；不要侧载银行、支付、二次验证类应用。
- 部分应用在索引中缺少原始 Bundle ID，已按名称补全（`com.apphorde.*`），装入后容器名可能与真实包名不一致。
- 索引中全部构建被标记为疑似失效的条目仍会保留，并在版本说明中加了 ⚠️ 标注；纯 `.deb` / `.dylib` 插件条目已排除。

> 风险自负。与 Apple、各仓库及应用开发者均无隶属关系。
