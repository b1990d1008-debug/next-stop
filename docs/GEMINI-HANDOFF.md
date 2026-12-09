# Gemini 编程接手说明

> 历史交接存档。2026-11-15 用户已改为通过完整 Git 版本交给另一端 Claude 审查/修复，再交回 Codex。当前状态、权限、测试入口与待办以 `CLAUDE-REVIEW.md`、`CLAUDE-PROMPT.md` 和 `PROGRESS.md` 末尾为准。不要据下文旧的 M2/M12 状态、额度或 Carbon 分工重新开工或调用外部助手。

## 协作方式（2026-11-12 用户确认，替换 11-11 的做法）

> **2026-11-12 再次更新**：用户改为「Codex 继续做主力，GPT 额度用完时由 Carbon 顶上」。分工、切换时机和 Carbon 用法见 `docs/CODEX-CARBON-HANDOFF.md`，和本节冲突时以它为准。下面几条只在 Carbon 顶班时适用。

用户原话："让 claude 验收给 carbon 下指令，然后做好给 claude 验收"。

**本聊天的后续明确授权（2026-11-12）**：用户先授权 Codex 直接修复 M2 并测试、重启服务，随后要求「继续 M9，M2 有问题回来改」，现由 Codex 继续 M9；用户又授权 Carbon 参与，并明确「允许，没有上限，Carbon 用最高档位」。本次 Carbon 任务使用 `high`，只返回测试补丁，经 Codex 审核及测试后采用；不调用停用的 OpenCode、不改应用本身的两种模型。以下原分工保留作为历史安排，当前工作以这些后续授权为准。

- **Claude**：按 `docs/SPEC-v2.md` 拆小任务、挑出相关代码片段、给 Carbon 下指令；审核 Carbon 的补丁，自己写入项目；跑离线测试和浏览器验收；更新 `docs/PROGRESS.md`、README；每个里程碑完成后问用户要不要保存 git 版本。
- **Gemini 4 Carbon**（谷歌 AI Studio，模型 `gemini-4-carbon`）：只按 Claude 给的任务写代码，返回补丁，不直接读写项目文件。通道是 `~/carbon-desktop-agent/carbon_code.py`（不在本项目里）：带 `--send` 才会真的调用，SDK 自动重试关闭，单次最坏费用超过上限就不发；每次的提示、回复、补丁和费用存在 `~/carbon-desktop-agent/runs/`。
- ~~Codex 不再参与~~（已作废：Codex 恢复为主力实施方，见 `docs/CODEX-CARBON-HANDOFF.md`）；OpenCode 里的 argon 编程助手（`opencode.json`、`启动Gemini编程.command`）停用，文件保留不删。
- 每次真实调用 Carbon 前，先告诉用户这次大概花多少、征得同意。Carbon 的钱走用户的 AI Studio 预付余额（必须保持大于 0），不充值、不开自动续费。
- 补丁写入前必须由 Claude 逐行审过；`git apply --check` 不过、测试不过、或者改了任务以外的地方，都不算完成。

## 应用本身的模型不变

旅行管家网页调用的仍是比赛平台 `gemini-4-argon`（`MODEL_PROVIDER=contest`）；M9 按 §14.1 再加 `gemini-3.8-flash` 快排。不改 `.env`，不改 `build_model()`。"换成 Carbon"只是换了写代码的助手。

## 当前状态

- M0 `3a7bc4e`、M1 `55528a4`、M2 `b34abbe`、M9 `f96dc68` 已保存。M9 功能验收通过；平台慢导致用时不达标，偏好回归本轮未做，后续必须补上。
- 按用户最新要求实施 SPEC v2.4 §15.1 的 M12：8 类人群卡片、原样种子/接口、固定消息表单，只追加指令第 21 条。保留未提交的浏览器断网中文提示小修，按 Claude 交接纳入 M12；不重置工作区。
- M12 已完成代码，217 项离线测试和前端模拟通过；「给 Claude 的 M12 验收交接」见 PROGRESS.md 末尾。用户已确认全部真实验收最多 3 条，目前 0 / 3，等待 Claude 调整清单，不按专项 3 条另加 15 条理解。没有重启，重启 8080 / 8091 前必须先问用户。M12 网页验收和用户亲手试用后才询问是否保存。
- Carbon 最高档仅用于测试代码，按已给授权发送；本次调用结果与费用单独记进 PROGRESS.md，不把它写测试冒充真实网页验收。
- 后续顺序：M12 → M6 → M3 → M10 → M13 → M11 → M7；M5 / M8 挪到路线图，M4 / §8 仍待确认，不做。11 月 16 日 24:00 后不开新里程碑。

## 不变的规则

- 不读 `.env`、`data/`、凭证文件和密钥；不 push、不部署、不操作 8000 端口；不改 `start.sh` / `share.sh`。
- pytest 不得调用大模型；真实高德集成测试单独运行。
- 每个里程碑完成后先问用户，再提交 git。
