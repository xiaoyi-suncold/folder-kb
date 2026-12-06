# DSH 插件兼容性与移植判定

> 标签：DSH,插件,版本兼容,踩坑

## 结论

DSH 插件能否装上，**只由 package.json 里的 `peerDependencies` 中 `@deepseek-ai/dsh-*` 的版本范围决定**，`engines.dsh` 缺失不代表兼容。装不上时先看 `plugin_manager` 报的 requirements 原文，再决定是换版本、豁免、还是自己移植。

## 机制

`dsh plugin add` / `plugin_manager` 在 pnpm 装包之后会读插件的 `peerDependencies`，逐个比对宿主实际提供的 `@deepseek-ai/dsh-*` 版本。任何一个不满足就整体回滚，报 `error.code: "incompatible-version"`，profile 的 package.json 与 bundles 都不落盘。

所以三类失败要分开处理：

| 现象 | 真实原因 | 处理 |
| --- | --- | --- |
| `engines.dsh` 不满足 | 插件声明了 DSH 版本区间 | 换兼容版本，或升级 DSH |
| `engines.dsh` 缺失但装不上 | peerDependencies 里的 `@deepseek-ai/dsh-*` 范围对不上 | 同上，缺 engines 不能当兼容证据 |
| 包已 deprecated | 上游改名或弃坑 | 找继任包，或自己移植 |

## 实现

判断一个包能不能装（不联网也能做）：

```bash
npm view <包名>@<版本> peerDependencies engines.dsh deprecated --json
```

拿到宿主版本：

```bash
node -e "console.log(require('<DSH_INSTALL_DIR>/package.json').version)"
```

强制豁免（**只在明确接受崩溃/数据丢失风险时用**）：

```text
plugin_manager action=set_version_exemption
  target="<包名>@<精确版本>"
  runtimeVersion="<精确 dsh 版本>"
  enabled=true
  acceptRisk=true
```

## 边界与失败模式

- 豁免只在**精确版本对**上生效，插件或 DSH 一升级就失效，要重新授予。
- 用豁免强装旧 API 的插件，典型崩溃点是宿主**删掉了的服务**。实测一例：`@deepseek-ai/dsh-settings` 0.2.2 删掉了 `settingsNamespace` / `installSettingsSection`，只保留 `SettingsForms` 服务类；旧插件 import 这些符号会在加载阶段直接抛错，而不是降级。
- `application: "failed"` 是**原子失败**，profile 干净，重试无副作用。

## 在本项目里的落点

本次把 `dsh-github-connector`（上游全系列只面向 dsh 0.1.0-rc.6）移植到本机 dsh 0.2.2-rc.5，做法是：保留 REST 与工具层，删掉 Typert Remote / `installSettingsSection`，Config 改成带 `.volatile()` 的 `Schema.object` 导出，git 操作改走 `child_process.spawnSync`。产物在 `plugins/dsh-github-connector`。

## 验证记录

实测（2026-12-01，dsh 0.2.2-rc.5）：

- `@linxin666/dsh-ssh@latest`(0.4.22) → 拒绝，requirements `{"@deepseek-ai/dsh":">=0.2.3-alpha.2"}`；改装 0.4.21 成功。
- `dsh-connector-github@0.1.3` → 拒绝，requirements 六个 `@deepseek-ai/dsh-*` 全是 `^0.1.0-rc.6`。
- 移植后 `plugin_manager install_bundle file:<path>` → `application: "applied"`，`exitCode: 0`，会话内立即出现 42 个 `github_*` 工具。

## 来源

npm registry 元数据 · DSH ASAR 内 d.ts 反查 · 本地实测
