# Coding Agent Guide

## 本项目（先读这一段）

- 项目：下一站（原旅行管家），参加虹桥国际科技周黑客松 AI+Agent 赛道。需求和功能见 `project_brief.md`。
- 用户写中文，是编程初学者：回复用简单中文，少用术语。
- 模型：用户于 2026-11-10 明确改用比赛平台的谷歌 `gemini-4-argon`。`.env` 使用 `MODEL_PROVIDER=contest`、`CONTEST_API_BASE=https://api.openai-next.com/v1`、`CONTEST_MODEL=gemini-4-argon`。`gemini` 渠道是谷歌原生接口，不适用于这份平台密钥；DeepSeek 配置保留作备用。未经用户要求不要再切换模型。
- 数据：国内用高德（`AMAP_WEB_KEY` 后台，`AMAP_JS_KEY` + `AMAP_JS_SECURITY_CODE` 网页地图）。不要编造地点、评分、价格、活动；也不要爬大众点评或小红书，只给搜索链接。
- 密钥只放 `.env`（已被 git 忽略），不要写进代码或打印出来。
- 端口：调试台 8080，自己的网页 8091。8000 是用户另一个项目「求职小助手」在对外分享，不要占用、不要停它。
- 工具路径（未加进 PATH）：`~/Library/Python/3.13/bin/uv`、`~/.local/bin/agents-cli`。
- 只有用户要求时才 git commit；不要部署到谷歌云，除非用户明确要求。

## 当前任务（2026-11-16，优先于历史排期）

- **2026-11-16 最新加载与复验（1580项补丁）**：用户已批准本轮重启8080、8091、追加2条M12并保存同步私有Git。两个服务已加载，6项无模型HTTP检查通过。本机1580项Python（6跳过、5排除，6.40秒）与21份前端通过。真实第10条27.07秒：439元/预算200/超239，收到更低价候选仍未修正；第11条6.34秒：419元/预算150/超269，14:00开门却排13:05，回复误称已顺延。预算同步、金额和自动备注分项有效，预算选店、营业处理与回复可靠性未通过；两次低于30秒不等于历史慢响应已解决。M12现11/11、剩0；未再改业务代码或增加调用，保存同步结果见PROGRESS末尾。
- **上一批已加载与真实结果（1489项）**：本轮预算诊断、客观回复要求及备用模型不绕回补丁，本机1489项Python（6跳过、5排除）与21份前端通过。用户已批准只重启8080、追加两条M12和保存同步Git；8080已加载，8091未重启。两条真实结果：16.78秒，533元/预算200/超333，未主动优化；54.21秒，533→193→169元/预算150/超19，三玩法保留、预算与费用/备注一致，但仍超预算且超过30秒。已查候选的比较及自由回复的省钱建议仍需完善。M12现在9/9，剩0；不能再发或挪用其它额度。同步完成编号以PROGRESS末尾为准。
- **当前由 Codex 接续**：用户明确同意“由Codex继续下一批”。Claude恢复尝试实际返回账号 `on hold`，没有读取下一批任务；不能沿用先前额度恢复时间宣称它正在工作。按 `docs/CLAUDE-NEXT-BATCH.md` 检查质量问题、校正文档和准备剩余验收；本批先交复核，不自动提交、重启或调用真实模型。
- **先读当前入口**：完整 `docs/SPEC-v2.md`（同一会话已读完整时核对新增修改）、`docs/PROGRESS.md` 末尾、`docs/FEATURE-TEST-REPORT.md`、`docs/CLAUDE-RETURN.md` 最新节。实际验收步骤见 `docs/NEXT-ACCEPTANCE.md`。历史从M0/M10开工的顺序不再适用。
- **上一批已加载版本**：13个里程碑已有代码。本机当时全量 **1458项Python通过、6跳过、5排除（6.75秒）**；同批前端21/21已通过，之后前端代码未再变。上一批已落实明确预算同步、费用返回、交通细节、自动备注来源及旧预算预览保护。1449项阶段已获准第二次重启8080/8091并通过8项无模型加载检查；之后发现的日期/时间空格误拒已补9项回归，**该小补丁已获准只重启8080并通过4项无模型检查**，8091进程未变；该空格边界没有追加真实模型复验。
- **第一阶段已加载的历史**：此前修复三条静默失败路径，新增35项回归，当时1247项Python/前端21/21通过；用户随后批准8080/8091重启及M12追加最多2条，服务已重启，8项无模型加载检查通过。这8项不覆盖之后新增的保护。
- **本批真实验收分项有效，尚未全面通过**：前两条失败保留：200元排出362元且备注矛盾；改150元后总260元却按旧200元告警，回复漏交通并编写套餐。根因是模型未更新需求卡、工具只返地点小计、自由备注缺少来源核对。第二次获准加载后追加第3条15.83秒：496元/预算200/超296，3站备注均为真实地图价格，但未主动找便宜店、自由回复“非常适合聚会”无来源；预算程序被日期空格误拒，此条由模型写对200。第4条41.29秒：模型未调更新工具，程序成功记150，总270/超120，地图备注与回复金额一致；仍未达预算且超快排30秒目标。日期空格问题已离线补修，不能把这些分项结果写成整体通过。
- **新保护边界**：预算只自动同步明确单一的“这份行程/全程人均10–99999元以内”整数要求；没有明确范围、条件/引用、多个金额、单店/多人总额及多天歧义不猜。自动备注使用实际资料；手写只接受明确原文并绑定站点，旧无来源备注不批量修改或认证。重复到访的对应关系不能确定时保留旧行程并中文澄清。预算变化后的旧候选/编辑/确认预览要求重开。不能据此保证预算一定压达标或所有最终自由回复都不会编造。
- **已完成的上一阶段**：双端各1212项/前端21/21；M8跨类及否定资料保护、负数超时配置、公开攻略预算提示已修。上一阶段16项加载检查和M8正常清单→跨类只报告且旧行程不变→补正重算三条真实链路通过，该实际错配案例已关闭；旧失败证据保留。本批新8项加载检查另记，不混用次数。
- **剩余工作**：当前1580项补丁已加载，M12两条仍业务失败；先处理预算选店、未处理营业冲突和回复误称已解决的问题，程序保护边界见PROGRESS疑问。网页与iPhone日历、定位、分享、返回及动画观感仍待验；M4按用户要求最后做，旧§8仍待确认，增强功能后置。
- **真实消息账本**：M8 6/15、M5 10/15、M7 13/15、M11 11/15；M12原3条＋四轮各追加2条＝**11/11，剩0**，本阶段实际8条。不能再发M12测试，不互借或清零；比一比一场算2条。最新范围见PROGRESS末尾；本轮获准保存同步Git不代表下次重启/真实调用已获批。
- **材料状态**：保留Claude的v1 PPT／讲稿与v2海报／原创图标。旧Codex稿不从历史恢复作设计输入。当前只校正文案，精确PPT改稿见 `docs/competition/PPT-CONTENT-UPDATE.md`；文案更新不代表PPTX/PDF已重导。4分钟介绍包含开场一位观众参与，另留2分钟问答；2:00看进展，2:30未完成则转标注清楚的真实预录，默认无奖品。
- **比赛仍未提交**：尺寸、字段与分工见 `docs/COMPETITION-REQUIREMENTS.md`、`docs/COMPETITION-MATERIALS.md`。稳定网址与二维码、真实录屏、真人彩排、团队资料、评分规范及互动/奖品许可仍待补；22:00/24:00冲突按较早22:00准备，不称官方已统一。电话和凭据不入Git，比赛提交与私有Git交接分开。

历史材料制作、旧测试数量和早期未完成状态保留在PROGRESS及Git历史中；不能把“v3海报须重排”“M8仍在路线图/规则待确认”“只做材料不改代码”当作本批限制。代码及素材接回对应关系见 `docs/GIT-TRANSFER.md`。

- 用户本次明确允许保存之前累积的混合工作区，不因旧的“必须干净才开工”重复阻塞该快照。后续接手仍先看 `git status`，不删除或覆盖他人未提交修改。
- 用户要求另一端通过远程仓库接手；仅在目标仓库及访问权限确认后按本次交接上传，不擅自公开或改写远程历史。后续用新提交传递修改，不用 `reset --hard`、强制推送或文件整包覆盖替代版本交接。
- **本项目默认测试入口是 `uv run --no-sync python scripts/verify_offline.py`**，它隔离配置、数据库和网络；不要照后面通用脚手架说明直接运行裸 pytest、eval、benchmark 或真实模型测试。
- **每次手动重启 8080 / 8091 前都先问用户**，已有某次重启授权不自动延续到下一次。8000 和分享隧道不动。

**历史首次实施入口（仅供追溯，当前按上节接续）：**

- 方案由 Claude 制定，实施方照着做。先完整读一遍 `docs/SPEC-v2.md`（尤其 §0 的规则和 §2 的现状），再动手。
- 首次实施从M0按里程碑做；当前不重做已完成里程碑。每个里程碑做完跑验收、更新 `docs/PROGRESS.md`，按当次用户授权决定保存，未获保存授权时先询问。
- §8（行程预演，M4）标着「待确认」时不要做。
- v2.4.3时期曾按M10→M13→M11→M7推进，M5/M8曾放路线图；这些是历史排期。现有代码与验收状态以上节和PROGRESS末尾为准。第二批见§12，第三批见§14，第四批见§15，用户后续补充继续有效。
- 快排 / 精排（2026-11-11 用户要求）：同一个比赛平台上两个模型按消息切换，精排 `CONTEST_MODEL=gemini-4-argon`、快排 `CONTEST_MODEL_FAST=gemini-3.8-flash`，`.env` 里已由 Claude 配好。实施方只按 §14.1 加代码，不改 `.env`、不改 `build_model()`。
- 说明里有做不到或说不清的地方：不要猜，写进 `docs/PROGRESS.md` 的「疑问」，停下来问。
- 当前模型为比赛平台的 `gemini-4-argon`（用户于 2026-11-10 明确授权切换，优先于 SPEC-v2 中旧的模型保护规则）；后续里程碑不要自行改模型配置。

## Prerequisites

Install the CLI (one-time):
```bash
uv tool install google-agents-cli
```

---

## Development Phases

### Phase 1: Understand Requirements
Before writing any code, understand the project's requirements, constraints, and success criteria.

### Phase 2: Build and Implement
Implement agent logic in `app/`. Use `agents-cli playground` for interactive testing. Iterate based on user feedback.

### Phase 3: The Evaluation Loop (Main Iteration Phase)
Start with 1-2 eval cases, run `agents-cli eval run`, iterate by making changes and rerunning it until satisfied. Expect 5-10+ iterations. Once you have a baseline, reach for `agents-cli eval compare` (regression diffs), `agents-cli eval analyze` (cluster failure modes), and `agents-cli eval optimize` (auto-tune prompts). See the **Evaluation Guide** for metrics, dataset schema, LLM-as-judge config, and common gotchas.

### Phase 4: Pre-Deployment Tests
Run `uv run pytest tests/unit tests/integration`. Fix issues until all tests pass.

### Phase 5: Deploy to Dev
**Requires explicit human approval.** Run `agents-cli deploy` only after user confirms. See the **Deployment Guide** for details.

### Phase 6: Production Deployment
Ask the user: Option A (simple single-project) or Option B (full CI/CD pipeline with `agents-cli infra cicd`).

## Development Commands

| Command | Purpose |
|---------|---------|
| `agents-cli playground` | Interactive local testing |
| `uv run pytest tests/unit tests/integration` | Run unit and integration tests |
| `agents-cli eval dataset synthesize` | Synthesize multi-turn eval scenarios for your agent |
| `agents-cli eval run` | Run the agent over the eval dataset and grade the traces |
| `agents-cli eval generate` / `agents-cli eval grade` | Decoupled form: produce traces, then grade them |
| `agents-cli eval compare` | Compare two grade-results files (regression check) |
| `agents-cli eval analyze` | Cluster failure modes from grade results |
| `agents-cli eval metric list` | List built-in metrics available in the SDK |
| `agents-cli eval optimize` | Auto-tune agent prompts using eval data |
| `agents-cli lint` | Check code quality |
| `agents-cli infra single-project` | Set up project infrastructure (Terraform) |
| `agents-cli deploy` | Deploy to dev |
| `agents-cli scaffold enhance` | Add deployment target or CI/CD to project |
| `agents-cli scaffold upgrade` | Upgrade project to latest version |

---

## Operational Guidelines for Coding Agents

- **Code preservation**: Only modify code directly targeted by the user's request. Preserve all surrounding code, config values (e.g., `model`), comments, and formatting.
- **NEVER change the model** unless explicitly asked.
- **Model 404 errors**: Fix `GOOGLE_CLOUD_LOCATION` (e.g., `global` instead of `us-east1`), not the model name.
- **ADK tool imports**: Import the tool instance, not the module: `from google.adk.tools.load_web_page import load_web_page`
- **Run Python with `uv`**: `uv run python script.py`. Run `agents-cli install` first.
- **Stop on repeated errors**: If the same error appears 3+ times, fix the root cause instead of retrying.
- **Terraform conflicts** (Error 409): Use `terraform import` instead of retrying creation.
