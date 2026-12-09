# 给远程 Claude Code 的本轮任务

日期：2026-11-16。以下是用户已确认的制作与审查任务，由 Codex 通过已验证的 Tailscale SSH 送达。

## 已完成的环境准备（优先于后文中未执行时的条件句）

- 当前工作目录：`/home/orca/next-stop-claude`。
- 私有远程：`https://github.com/b1990d1008-debug/next_stop.git`。
- 实测 BASE：`e6aea561711da819e019f9e766c52fe15a4c239f`。
- 已从 BASE 建立 `codex/claude-review-20261116`；请直接沿用，不再另建分支。克隆后工作区原本干净，本任务文件是 Codex 随后加入的已知文件，应保留。
- Claude Code 2.1.325 已经登录，Git 克隆成功。Git 仅配置专用 3600 秒内存缓存；正常使用 Git 即可，不读取、输出或保存凭据，不运行 credential fill，不把密钥发给模型。缓存过期需由 Codex 处理，不自行寻找其他账号或令牌。
- 当前 PATH 可用 python3/git/curl；未找到 uv/node/npm/libreoffice/pdftoppm。需实际检查工具；安装时只使用官方来源和隔离目录，不改变项目依赖/锁文件或其他项目。若材料制作另缺工具，先列出具体包、用途和隔离方案供 Codex 核验。
- 旧 GitHub 网页连接器要求由独立 Git 认证替代。旧“重排 v3 海报”的要求已被用户“从零创作，禁止参考旧稿”覆盖。不得查看或恢复 archive/local-history.bundle 中旧材料。
- 本轮已授权内容制作、明确要求内代码修复、离线测试、新提交与工作分支推送；无需重复向用户索取本轮 Git 保存许可。需要重启仍逐次询问。

## 任务正文

请接手私有仓库 b1990d1008-debug/next_stop 的「下一站」项目。用户已授权本轮内容制作、已有明确要求内的审查修复、离线测试、保存新提交和推送交接分支。使用这台电脑已经配置的 Git 访问方式，不关联 Claude 网页 GitHub 连接器，不输出凭据。

先核对 git status、远程地址、当前分支和 HEAD，记录完整 BASE；有未提交工作先保留。由 BASE 建立新的 codex/claude-review-20261116 分支，若重名先检查再换新名称。不要修改 main，不 reset --hard、clean、force push 或覆盖历史。远程与 Codex 本机历史不同，按 SOURCE-REVISION.json 和 docs/GIT-TRANSFER.md 记录来源，不强行合并。

先读 AGENTS.md、CLAUDE.md、docs/CLAUDE-PROMPT.md、docs/CLAUDE-REVIEW.md、完整 docs/SPEC-v2.md、docs/PROGRESS.md 顶部及末尾、docs/COMPETITION-REQUIREMENTS.md、docs/COMPETITION-MATERIALS.md、docs/FEATURE-TEST-REPORT.md 和 docs/competition/INTERACTION-BRIEF.md。不要从 M0 或旧交接顺序重新开工。

重点先从零制作可交付的 PPT、A3 海报、4分钟介绍讲稿、2分钟问答提纲和表单文案，不只交大纲。不要查看、恢复或参考已撤下的旧材料、模板及历史 bundle。PPT 为16:9、官方建议3–6页；海报为 A3、300DPI、3508×4961px。交可编辑源、成品、逐页预览和实际渲染检查记录。具体要求以比赛说明及最新用户指示为准，未提供的团队资料或评分标准不猜。

路演开场请一位观众回答“最近有没有什么想去的地方？”，输入已有聊天框，AI排程时用户宣讲，随后展示真实行程；时间够再演示只改一站。互动包含在4分钟介绍内，另留2分钟问答。准备无人回应、AI慢或失败时的备用台词；预录案例明确标注。小奖品和现场是否允许互动仍待确认，不采购或承诺。

产品模型保留比赛平台 gemini-4-argon／gemini-3.8-flash，不改 .env、build_model() 或密钥。M4行程预演不做。M8咖啡错配汽车店的拦截规则尚未确认，不自行猜阈值。其他明确问题可按已有要求审查修复，不扩大功能。

新环境仅按 uv.lock 安装已有开发依赖，不改锁文件或新增项目框架。默认测试入口为 uv run --no-sync python scripts/verify_offline.py；前端运行 tests/frontend/test_*.mjs。不要运行会联网或调用模型的裸 pytest、eval、benchmark，不调用真实模型或高德来替代离线测试。记录实际结果，不能把继承的1152项Python或21份前端脚本写成本轮复验。不能完成的录屏、iPhone验收、计时彩排如实标待验。

每次手动重启8080／8091先询问；8000、share.sh和cloudflared不动，不部署。不要修改其他项目、服务器安全配置或已有用户环境来消除限制。未知规则写入PROGRESS疑问并暂停对应部分，继续不受影响的明确任务。

完成后更新材料索引、PROGRESS末尾“给Codex的参赛材料与审查交接”、docs/CLAUDE-RETURN.md 和 docs/competition/requirements-checklist.md，记录 BASE、工作分支、实际测试、变更文件、成品规格及待办。检查无凭据、私人数据或无关文件后，保存新提交并正常推送该工作分支。报告最终 HEAD 和分支链接，写清哪些已完成、哪些未验证。Claude负责内容，比赛表单填写、上传和提交仍由Codex执行。
