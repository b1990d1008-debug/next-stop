# Codex 主力 + Carbon 备用：给 Claude 的接手说明（2026-11-12）

> 历史交接存档。2026-11-15 用户已改为通过完整 Git 版本交给另一端 Claude 审查/修复，再交回 Codex。当前入口为 `CLAUDE-REVIEW.md`、`CLAUDE-PROMPT.md` 和 `PROGRESS.md` 末尾；下文旧的里程碑状态、禁止切分支和裸 pytest 命令不用于本轮交接。Carbon 通道不属于当前项目运行依赖，也不应因阅读此文而自动调用。

## 0. 分工

用户原话：「我多加了一个carbon给我一起干活，允许codex继续，当gpt没有额度的时候可以让carbon继续。」

| 角色 | 做什么 |
|---|---|
| **Claude**（你） | 定方案、拆任务、验收（看 diff、跑离线测试、浏览器验收），维护 `docs/PROGRESS.md`，里程碑做完问用户要不要存 git 版本 |
| **Codex**（GPT） | **主力实施**：和以前一样，直接在项目里改代码、跑测试、写 PROGRESS.md |
| **Carbon**（谷歌 `gemini-4-carbon`） | **GPT 额度用完时顶上**：Claude 写任务单发给它，它只回补丁；Claude 逐行审核后自己写入项目、跑测试 |

本文件替代 `docs/GEMINI-HANDOFF.md` 里「Codex 不再参与」那一条。两者冲突时以本文件为准；GEMINI-HANDOFF.md 里其余规则照旧。

## 1. 先读这些

1. `AGENTS.md`：项目规则、端口、模型不能改。
2. `docs/GEMINI-HANDOFF.md`：「当前状态」和「不变的规则」两节。
3. `docs/SPEC-v2.md`：§0 规则、§10 里程碑顺序，以及下一个要做的里程碑那一节。
4. `docs/PROGRESS.md`：从末尾往上读，到最近一个完整里程碑为止。
5. `git status`、`git diff --stat`：M2 的改动还在工作区、没提交。**不要 reset、stash、checkout，也不要切分支。**

## 2. 什么时候换成 Carbon

- 默认由 Codex 写代码。Claude 只出方案和验收，不跟 Codex 抢同一批文件。
- **切换由用户决定**：用户在聊天里说「GPT/Codex 没额度了」，或者 Codex 在 PROGRESS.md 里写了额度用完，才改派 Carbon。Claude 不要自己猜。
- 接手前先摸清 Codex 停在哪：
  1. 看 `git status` 和 `git diff`；
  2. 看 PROGRESS.md 末尾 Codex 最后写的内容；
  3. 跑一遍离线测试（见第 6 节），看现在过不过。

  Codex 没做完的改动不要删，接着它的做。
- GPT 额度恢复、用户要换回 Codex 时：Claude 在 PROGRESS.md 末尾写一节「给 Codex 的交接」，写清三件事：
  - Carbon 期间改了哪些文件；
  - 哪些已经验收；
  - 下一步做什么。

  由用户转告 Codex 去读这一节。
- **同一时间只能有一个实施方改代码。** 用户要并行时，只把 Codex 不碰的文件分给 Carbon，并在 PROGRESS.md 里写明谁管哪些文件。

## 3. 和 Codex 怎么沟通

Claude 没法直接给 Codex 发消息，一律通过文件：
- 写给 Codex：在 `docs/PROGRESS.md` 末尾加「## 给 Codex 的……」一节。
- Codex 写给你：在 PROGRESS.md 末尾的「给 Claude 的……」一节。
- 用户负责在两边转告。每次接手都先读 PROGRESS.md 末尾。

## 4. Carbon 通道怎么用

通道在项目外面：`~/carbon-desktop-agent/`。上一个 Claude 会话已经直接用 Bash 跑通过（不用在用户的终端里跑）。

### 4.1 一次任务的流程

1. 在 `~/carbon-desktop-agent/tasks/<短名字>.md` 写任务单，格式照抄 `tasks/m2-fix1.md`。任务单要写清：
   - 现象和原因；
   - 只改哪几处；
   - 哪些代码不许动；
   - 要加什么测试；
   - 输出格式。

   一次只派一个小任务（大约 1–4 个文件）。
2. **先预览、不发送**：

   ```bash
   cd ~/carbon-desktop-agent && unset GOOGLE_GENAI_USE_ENTERPRISE; P="/Users/b1990d/Desktop/量子🧠/ai/agent/旅行agent" && .venv/bin/python carbon_code.py tasks/<短名字>.md --root "$P" --name <短名字> --file "$P/路径:起始行-结束行" --file "$P/另一个路径"
   ```

   预览会打印「最坏费用」和累计花费，不调用模型。
3. 把预计费用告诉用户，**等用户同意**，再在同一条命令末尾加 `--send` 发送 1 次。
4. 结果在 `runs/code-时间-短名字/` 里：
   - `response.md`：回复全文；
   - `patch.diff`：补丁（如果有）；
   - `prompt.md`：实际发出的内容；
   - `meta.json`：token 和费用。

   每次的花费都会追加记到 `runs/carbon_code_ledger.jsonl`。
5. Claude 逐行审核，只改任务范围内的地方，写入项目，跑测试，再把结果记进 PROGRESS.md。在那一节标题里注明「由 Carbon 实施、Claude 审核写入」。

### 4.2 上次补丁套不上的教训（2026-11-12 实测）

第一份补丁（`runs/code-20261112-083953-m2-fix1/patch.diff`）内容是对的，但 `git apply` 报 `corrupt patch`。原因有两个：
1. **hunk 头里的行数写错了。** `git apply --recount` 可以绕过这个问题。
2. **Carbon 编了一行它没看到的上下文。** 给它的 `frontend/main.py:165-176` 正好在改动处后面截断，它在补丁里多写了一行空行。这一条 `--recount`、`-C1`、`patch --fuzz=2` 都救不了，已在临时目录复现确认。

所以：
- `--file` 片段要把改动处**前后各多给 5 行以上**，不要在改动处后面紧贴着截断。小文件直接整份给。
- **建议第一次派活之前先改通道格式**：把 `carbon_code.py` 里的 `SYSTEM`，从「输出 unified diff」改成「输出查找/替换块」。每块写清文件路径、要替换的原文（逐字照抄）和新内容；新文件给全文。同时把 `extract_patch()` 改成能存下这些块。审核后，Claude 用 Edit 工具一块一块写入，原文对不上就不写。
  - 改脚本前先备份：`cp carbon_code.py carbon_code.py.bak-20261112`。
  - 这一步不调用模型、不花钱。
- 如果还是收到 diff：先跑 `git apply --check`。报 corrupt 就试 `git apply --check --recount`。还不行就别硬套，审核后按内容手工写入。

### 4.3 环境和密钥

- **代理**：`socks5h://127.0.0.1:9674`（用户本机的代理软件，要开着）。连不上时，先跑网络自检。这一步不调用模型、不花钱、不用密钥：

  ```bash
  ~/carbon-desktop-agent/.venv/bin/python ~/carbon-desktop-agent/check_network.py
  ```

  两个 Google 地址都显示 `HTTP 404` 就说明网络正常。
- 本机代理会掐断约 60 秒没有数据的连接，所以脚本用的是流式接收（`generate_content_stream` + `include_thoughts`），不要改回一次性返回。思考深度默认 `low`。
- **密钥**存在 macOS 钥匙串（service `carbon-desktop-agent`，account `gemini-api-key`），由 `secrets_store.py` 读取。
  - 绝不打印密钥，也绝不让用户把密钥贴进聊天。
  - 钥匙串里没有密钥时，请用户在自己的终端运行 `~/carbon-desktop-agent/.venv/bin/python ~/carbon-desktop-agent/check_carbon_model.py`。它会弹出原生窗口让用户粘贴，只查一下模型信息，不花钱。
- 环境里可能有 `GOOGLE_GENAI_USE_ENTERPRISE=true`，它会把请求带到 Agent Platform。脚本里已写 `enterprise=False`，命令里也 `unset` 了。保持这样。
- 通道依赖的其他文件（`agent_core.py`、`single_move.py`、`screen_describe.py`）是之前的桌面操作试验，和写代码无关，不要动。

## 5. 钱

- 价格：11/30 前每百万 token 输入 $2、输出 $10；**12/1 起翻倍**，到时改 `carbon_code.py` 顶部的 `PRICE_IN_PER_M` / `PRICE_OUT_PER_M`。
- 参考：上次一个两处 bug 的修复任务，输入约 3.7k、输出约 1.6k token，花了约 $0.023，用时 17 秒。
- 已花费：
  - 写代码通道：确认的约 $0.023，另有一次断线没确认的最多约 $0.09；
  - 之前的连通性和桌面试验：约 $0.017。
- 扣费顺序：先扣用户 AI Studio 账户里符合条件的 GCP 额度（£75.18，能不能用在 Carbon 上还没确认），再扣 Prepay 预付余额。**Prepay 必须大于 0，请求才会被处理**（上次看大约 £1.70）。
- 收到 402 或额度相关报错时，说明预付余额用完了：立刻停下告诉用户。**不充值、不开自动续费**，这些只能由用户自己决定、自己操作。
- **每次带 `--send` 之前**，先告诉用户预计花多少，等用户同意。用户给了预算时（比如「这个里程碑 $1 以内不用每次问」），按预算来，并在每次调用后报一下累计花费。

## 6. 验收（不管谁写的代码，标准一样）

- diff 只动任务范围内的地方。不改模型配置、`.env`、`start.sh`、`share.sh`、`build_model()`。
- 离线测试不调用大模型：

  ```bash
  cd "/Users/b1990d/Desktop/量子🧠/ai/agent/旅行agent" && ~/Library/Python/3.13/bin/uv run pytest tests/unit tests/integration -q -k 'not test_agent_stream and not e2e'
  ```

  M2 修复后的基线是 `143 passed, 5 deselected`。
- 跑 `git diff --check`。
- 浏览器验收：在 http://127.0.0.1:8091 上，用 Claude 自己的浏览器测电脑宽度和 375×812 手机宽度。真实对话消息要按 SPEC 给的条数省着用。
- 结果写进 PROGRESS.md。里程碑通过后先问用户，同意了才 `git commit`。

## 7. 现在停在哪（2026-11-12）

- **M2**：
  - 代码已由 Codex 修完，143 项测试通过；
  - 真实天气行程已验证（9.79 秒出行程），真实消息用了 18 / 20 条；
  - 8080/8091 已在用户允许下重启，加载的是新代码。
- **只差 Claude 的两项浏览器复验**，见 PROGRESS.md 末尾「给 Claude 的最后两项 M2 复验」：
  1. 电脑宽度：成功页二维码图片能显示。
  2. 375 手机宽度：二维码能显示，弹层能滚到底，复制链接等按钮能点到。

  这两项都不调用模型。复验完删掉自己新建的测试攻略，把结果写进 PROGRESS.md，然后问用户要不要提交 M2。
- 之后的顺序：M9 → M6 → M3 → M11 → M10 → M7 → M5 → M8。M4（§8）待确认，不做。**11 月 16 日 24:00 后不开新里程碑。**

## 8. 不变的规则

- 不读 `.env`、`data/`、凭证文件和密钥；不 push、不部署；不碰 8000 端口（用户另一个项目在用）；不改 `start.sh` / `share.sh`。
- 只停止自己启动的进程。
- 应用本身用的模型不变：网页仍调比赛平台的 `gemini-4-argon`，M9 再加 `gemini-3.8-flash` 快排。Carbon 只是「写代码的助手」，不要把它接进应用。
- OpenCode 里的 argon 编程助手（`opencode.json`、`启动Gemini编程.command`）停用，文件保留，不删。
- 不要碰 `/Users/b1990d/Desktop/量子🧠/面试题目`（用户的另一个项目）。
- 跟用户说话：
  - 用简单中文，用户是编程初学者；
  - 给用户的命令每次只给一组，要能整段复制，不带 `#` 注释行；
  - 写明会不会调用模型、会不会花钱。

## 9. 参考

- Carbon 的接入调查和测试记录：`~/Library/Application Support/Claude/side-session-notes/local_6229129b-a559-4209-b59b-0185dc28a55b/carbon-stage-AB-findings-2026-11-12.md`
- 写代码通道和 M2 验收交接：`~/Library/Application Support/Claude/side-session-notes/local_396fde56-21eb-4bfb-8b9a-a889ad6cd67c/carbon-code-channel-2026-11-12.md`
- 官方文档：
  - [Carbon 模型页](https://aistudio.google.com/docs/models/gemini-4-carbon)
  - [计费](https://aistudio.google.com/docs/billing)
