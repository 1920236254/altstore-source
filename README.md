# AltStore 源自动生成工作流

监听一批 GitHub 仓库的 Releases，自动生成 / 更新 AltStore（兼容 SideStore）的源 JSON（`apps.json`），无需人工维护版本号、大小和更新日志。

## 目录结构

```
├── .github/workflows/
│   └── update-altstore-source.yml   # 定时 / 手动触发的 Actions 工作流
├── scripts/
│   └── generate_source.py           # 生成器：拉 Releases → 解析 IPA → 写出 JSON
├── manifest.json                    # 监听清单：跟踪哪些仓库、应用元数据
└── apps.json                        # 工作流产出的源 JSON（首次运行后生成）
```

## 快速开始

1. 把本目录所有文件推送到一个 GitHub 仓库（默认分支 `main` 或 `master`）。
2. 编辑 `manifest.json`：在 `apps` 数组里添加要跟踪的 GitHub 仓库和应用元数据（分类只用 `utilities` 工具 / `games` 游戏）。
3. 首次推送后，Actions 会自动跑一次；之后每天 03:00（UTC）定时检查，也可以在仓库 **Actions → Update AltStore Source → Run workflow** 手动触发。
4. 把源地址添加到 AltStore / SideStore：

   ```
   https://raw.githubusercontent.com/1920236254/altstore-source/HEAD/apps.json
   ```

   （用 GitHub Pages 或自己的静态托管也可以，要求 HTTPS 且可匿名访问。）

## manifest.json 字段说明

### `source`（源级信息）

| 字段 | 说明 |
| --- | --- |
| `name` | 源名称，必填 |
| `identifier` | 源的唯一标识，类似 Bundle ID；已有用户订阅后不要修改，否则会出现源冲突 |
| `subtitle` / `description` | 一句话简介 / 完整介绍 |
| `iconURL` / `headerURL` | 源图标、头图 |
| `website` | 源主页链接 |
| `tintColor` | 主题色，十六进制，如 `#3B82F6` |
| `featuredApps` | 推荐位，填 Bundle Identifier 列表，最多展示 5 个 |

### `apps[]`（每个被跟踪的应用）

| 字段 | 默认值 | 说明 |
| --- | --- | --- |
| `repo` | — | 必填，`Owner/Repo` 格式 |
| `assetPattern` | `*.ipa` | fnmatch 风格的附件名匹配，用来在 Release 附件里挑 IPA |
| `stripPrerelease` | `true` | 跳过预发布版和草稿 |
| `maxVersions` | `1` | 每个应用在源里保留的最新版本数量 |
| `maxHistory` | `0` | 额外保留的历史版本数量（用于回滚），0 表示不保留 |
| `readInfoPlist` | `true` | 下载 IPA 读取 `Info.plist`，自动取版本号、构建号、最低系统版本、Bundle ID |
| `bundleIdentifier` | — | 应用 Bundle ID；留空时从 IPA 的 `Info.plist` 读取 |
| `name` | 仓库名 | 应用名称；留空时取 IPA 内显示名 |
| `developerName` | `""` | 开发者名 |
| `subtitle` / `localizedDescription` | `""` | 浏览页一句话简介 / 完整介绍，支持 Markdown |
| `iconURL` | `""` | 图标直链 |
| `screenshots` | `[]` | 截图直链列表 |
| `category` | `utilities` | 只支持两类：`utilities`（工具）、`games`（游戏）；填其他值会按工具处理 |
| `tintColor` | — | 应用页主题色 |
| `minOSVersion` | — | 兜底最低系统版本；IPA 内有 `MinimumOSVersion` 时以 IPA 为准 |
| `permissions` | `{"entitlements": [], "privacy": {}}` | 权限与权限说明，必须与 IPA 实际内容一致，否则 AltStore 会拒绝安装 |

## 工作流行为

- 定时（`schedule`）、手动（`workflow_dispatch`）、以及修改清单 / 脚本后推送（`push`）都会触发。
- 生成器优先读取 IPA 的 `Info.plist`；版本描述直接取 Release 的正文（Markdown）。
- 某个仓库拉取失败（404、限流等）时，会保留上一次 `apps.json` 里的该应用条目，不会清空整个源。
- 检测到 `apps.json` 有变化才提交，提交信息带 `[skip ci]`，避免工作流循环触发。
- `GITHUB_TOKEN` 由 GitHub 自动提供，无需在 Secrets 中配置。

## 本地测试

```powershell
python scripts/generate_source.py
# 可用环境变量覆盖路径：
# $env:MANIFEST="manifest.json"; $env:OUTPUT="apps.json"
```

## 注意事项

- Release 附件必须是**公开可匿名下载**的；私有仓库的 Release 资产 AltStore 无法鉴权下载。
- 定时任务只在仓库默认分支上运行；仓库长期（约 60 天）无活动时，GitHub 可能自动禁用定时工作流。
- 本工作流只生成索引和下载链接，**不签名、不重打包 IPA**；IPA 仍需用开发者证书或自己的 Apple ID 自签安装，免费账号签名通常 7 天需刷新。
- `appPermissions` 要如实填写：AltStore 会把清单里的权限与 IPA 实际 entitlements / 隐私说明做比对，不一致会拒绝安装。
