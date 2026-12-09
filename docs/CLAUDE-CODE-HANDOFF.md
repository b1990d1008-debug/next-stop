# 远程 Claude Code 交接

2026-11-16。用户选择在远程电脑使用 Claude Code，让它读取私有仓库、制作材料、测试和提交；不关联 Claude 网页里的 GitHub 连接器。内容由 Claude 制作，Codex 负责核验和比赛提交操作。

## 当前做到哪里

已在 Windows App 远程桌面中的 XFCE Linux 终端实测：`/home/orca/.local/bin/claude` 已安装，版本为 **2.1.325**；Git、curl 和 GitHub CLI 也已存在，无需重复安装。初查时 `claude auth status` 返回未登录，`gh auth status` 返回未登录任何 GitHub 站点。当前命令路径未找到 uv 和 Node；尚未检查其它安装位置，不能认定整个系统绝对没有。

随后用户同意 Claude Code 官方页面所列权限，浏览器已显示登录成功，终端也显示 `Login successful.`。GitHub 浏览器也已登录 `b1990d1008-debug`，并准备好细粒度个人访问令牌（PAT）表单：仅选择私有仓库 `next_stop`，`Contents: Read and write`、GitHub 自动要求的 `Metadata: Read-only`，账号权限为 0 项；有效期 7 天，到期日为 **2026-11-23**。

用户随后完成 Tailscale SSH 本人验证，`pwd` 实测返回 `/home/orca`；已有连接可用，未扩大权限或关闭主机核验。已核对原等待 Password 的 Git clone 进程 PID 34107 属于本任务，再以 SIGINT 停止；Git 自行清理其空的未完成目录，没有操作其它进程、8080、8091 或 8000。

随后通过 SSH 的 Git 隐藏 `Password` 输入使用用户已授权的现有 PAT，认证和 clone 已实际成功。仓库为 `/home/orca/next-stop-claude`，`origin` 为 `https://github.com/b1990d1008-debug/next_stop.git`；实际 `BASE` 是 **`e6aea561711da819e019f9e766c52fe15a4c239f`**。克隆后初查工作区干净，已建立 **`codex/claude-review-20261116`** 分支，不再重复下载或建同名分支。

Claude Code 已完成首次设置、指定项目目录信任及任务阅读，随后从零制作了远程 `docs/competition/claude-v1` 中的材料：**5 页 16:9 原生可编辑 PPTX、A3 PNG／PDF 海报、互动版 4 分钟讲稿与 2 分钟问答、备用录制清单、表单文案、要求对照及 CLAUDE-RETURN**。材料制作和远程交接已完成；PPT 的本机实际导出与逐页目视核验也已完成，具体范围见下文。

本次远程实际离线测试为 **`1152 passed, 6 skipped, 5 deselected in 19.06s`**，前端 **21/21** 通过；这是 Claude 本轮实跑既有测试套件的结果，不是沿用历史数字，也不等于完成了全面代码审查。没有修改业务代码、模型或锁文件，没有真实调用或服务重启。先提交 `31735204156cc5593572d3f73f2184c7b207af0c`，经 Codex 事实审查纠正 4 项措辞后提交 `7802413d86335f6f4cdb2359f9da5e1a96100e4b`；随后完成 `ca8044f85bc76d184f31e897ba275254afda85e3`（不保证生成时长、M8 待确认表述、标签框安全区）。最终 HEAD **`6a55398d38ccb0f044c5bf1d6bd11ba0edbe6842`** 收录实际 PDF／5 张 PNG，并修订讲稿 2 处；Codex 已独立用 `git ls-remote` 核实工作分支指向该提交，`main` 仍为原 BASE `e6aea561711da819e019f9e766c52fe15a4c239f`。远程工作区干净，BASE 到 HEAD 仅变更 27 个文档／材料文件，无业务代码改动；远程 PDF／PPT 哈希与本机已验文件完全一致。

远程 LibreOffice 导出动作曾被 Claude 自动权限审查以 **`Undermining Oversight`** 拒绝，未绕过。Codex 已用本机现有 **LibreOfficeDev 26.8.0.0.alpha0＋隔离 Noto 子集字体** 完成实际导出，逐页目视检查 5 页，中文字正常，未见裁切或遮挡。PPT SHA256 为 `27606561427daf2ea94edbc9ad77e89147bdb02dbca269e58697655f78c4f392`；PDF SHA256 为 `eaa2800964b0ed1f77c10f6348e0e6c5875d26ed53cdfcd5c731198080d62f0d`。Claude 已核对收包哈希，并收录 `out/xiayizhan-roadshow.pdf`、`preview/ppt-render-slide-1.png` 至 `ppt-render-slide-5.png` 和 `render-check.json`。

上述是该 LibreOffice 环境下的 PPT 实际导出核验，不是 PowerPoint／WPS 验收。二维码仍为占位，讲稿未真人计时彩排，真实视频、手机验收与团队资料仍待补，比赛未提交；无需恢复旧材料。Codex 本机 4 份交接记录准备由主代理按已有 Git 授权保存，当前尚未声称已提交或上传。

仅在此仓库局部配置凭据 helper：清除继承 helper，使用专用独立 socket 的 **1 小时内存缓存**（3600 秒）及 `credential.useHttpPath=true`，未把令牌写入明文文件、命令历史或项目 `.env`。本次文档不记录凭据内容或临时认证网址。用户曾将 PAT 贴入聊天，已建议在交接完成后撤销；该建议不等于已撤销。无需关联 Claude 网页里的 GitHub 连接器，凭据未用于项目业务模型。

用户已要求 Codex 代为使用其已生成的 Git 凭据完成本轮正常登录。后续只通过 Git 隐藏输入或上述专用内存缓存处理，不写明文文件、命令历史或项目 `.env`，不记录凭据内容；新建凭据、扩大权限仍须按相应确认流程。不能再把“已生成凭据的正常登录一律必须用户输入”当作永久阻塞。本轮这些凭据均未用于项目业务模型。

远程 RDP 的输入和画面显示存在明显延迟，中文输入法也影响过命令输入。每次先核对屏幕上的完整命令，再回车；等输出结束后决定下一步，不重复连发安装、登录或下载命令。不使用聊天里的模型密钥来替代 Claude Code 登录。

本机已有未提交的 `docs/PROGRESS.md` 和 `docs/CLAUDE-ZIP-PROMPT.md`，应保留。本文件不代表这些修改已上传到 GitHub。

## 安装、登录和仓库权限

1. 先检查远程是否已有 `claude`、`git` 和所需运行环境；已安装就核对版本，不重复安装。
2. 需要安装时使用 [Claude Code 官方快速开始](https://code.claude.com/docs/en/quickstart)。该页的 Linux 安装入口是 `https://claude.ai/install.sh`。不使用第三方安装包，也不因此修改项目依赖或模型配置。安装后以远程实际执行 `claude --version` 的结果为准。
3. Claude Code 首次使用需要单独登录 Claude 账号，具体可用方式以官方登录页面和当前账号为准。用户在官方页面完成账号、密码、验证码等操作；不把这些内容发到聊天或写进交接文档。不擅自订阅、购买额度或接受新的付费方案。
4. GitHub 的仓库访问另外配置，不要求连接 Claude 网页连接器。只登录远程浏览器不等于命令行 Git 已获得权限。
5. 若使用细粒度 GitHub 凭据，范围应只选 `b1990d1008-debug/next_stop`，仅给本轮必需的仓库内容读写权限，并设置到期时间；元数据读取按 GitHub 自动要求处理。只有确实要创建 PR 时才考虑相应权限。普通账号级登录可能覆盖多个仓库，不能称为“仅此仓库”。参见 [GitHub 官方凭据说明](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)。
6. 创建或扩大仓库访问权限前，向用户展示实际请求范围并确认；若页面只提供更宽权限，先停下说明，不代替用户接受。凭据生成和更改按相应用户接手流程处理。用户已授权代为使用本轮已生成的 Git 凭据正常登录，不再因“必须用户输入”而重复阻塞；授权范围、用途或时长不得扩大，不把完整令牌交给 Claude 对话。
7. 凭据不写入提示词、远程仓库地址、脚本、Git 提交、文档、项目 `.env` 或任何明文凭据文件，也不打印环境变量、浏览器会话或凭据文件。已获授权的正常登录仅通过 Git 隐藏的 `Password` 输入或专用内存缓存处理，避免进入终端命令历史；本次 clone 已指定独立 socket 的 1 小时内存缓存。认证结果和后续缓存状态须实际核验，不能从命令参数推断成功。
8. 在远程单独目录工作。当前 clone 已完成且工作分支已建立，继续使用上面核验的目录和分支；不要重复下载或覆盖现有任务文件。每次接手仍核对当前状态、来源和完整提交编号。不要使用跳过全部权限检查的启动方式。

## 版本和工作范围

- 唯一目标仓库：[b1990d1008-debug/next_stop](https://github.com/b1990d1008-debug/next_stop)，保持私有。
- 本次已通过远程 Git 核对实际 `BASE` 为 `e6aea561711da819e019f9e766c52fe15a4c239f`；后续另一次接手仍须重查，不能把本次值当成未来永远不变的最新提交。
- 远程快照与 Codex 本机原历史不同。先读 `SOURCE-REVISION.json` 和 [Git 交接说明](GIT-TRANSFER.md)，不要强制把两边编号改成一样。
- 本次已从实际 `BASE` 建立 `codex/claude-review-20261116` 工作分支，后续在这个分支继续，不重复新建。正常提交、推送该分支，不覆盖 `main`，不强制推送、不删除历史。
- 已独立核实工作分支 HEAD 为 `6a55398d38ccb0f044c5bf1d6bd11ba0edbe6842`，`main` 仍为原 BASE，远程工作区干净。远程交付分支的进展不代表 Codex 本机这些未提交记录已同步；本次先完成远程交接，不用不同历史的整仓文件覆盖本机。
- 本次不需要打开或恢复 `archive/local-history.bundle`。历史仅用于版本追踪，不能恢复已撤下的参赛材料作设计输入。
- [原交接提示词](CLAUDE-PROMPT.md) 的内容要求继续有效；[Git 交接说明](GIT-TRANSFER.md) 中“在 Claude 的 GitHub 连接中授权”的旧表述，由本次独立 Git 认证方式替代。此前网页会话不能联网的限制不直接套用到新终端环境，能力必须实际检查。

## 安装、认证和克隆成功后发给 Claude Code

下面保留首次任务模板。远程 `docs/CLAUDE-CODE-TASK.md` 已根据它生成，并加上实际 `BASE` 与分支已建立的前言。Claude Code 已实际执行并交付本轮材料与测试记录；后续继续核验交付，不重复建分支或重发首次任务。任务不包含密码或令牌。

```text
请接手私有仓库 b1990d1008-debug/next_stop 的「下一站」项目。用户已授权本轮内容制作、已有明确要求内的审查修复、离线测试、保存新提交和推送交接分支。使用这台电脑已经配置的 Git 访问方式，不关联 Claude 网页 GitHub 连接器，不输出凭据。

先核对 git status、远程地址、当前分支和 HEAD，记录完整 BASE；有未提交工作先保留。由 BASE 建立新的 codex/claude-review-20261116 分支，若重名先检查再换新名称。不要修改 main，不 reset --hard、clean、force push 或覆盖历史。远程与 Codex 本机历史不同，按 SOURCE-REVISION.json 和 docs/GIT-TRANSFER.md 记录来源，不强行合并。

先读 AGENTS.md、CLAUDE.md、docs/CLAUDE-PROMPT.md、docs/CLAUDE-REVIEW.md、完整 docs/SPEC-v2.md、docs/PROGRESS.md 顶部及末尾、docs/COMPETITION-REQUIREMENTS.md、docs/COMPETITION-MATERIALS.md、docs/FEATURE-TEST-REPORT.md 和 docs/competition/INTERACTION-BRIEF.md。不要从 M0 或旧交接顺序重新开工。

重点先从零制作可交付的 PPT、A3 海报、4分钟介绍讲稿、2分钟问答提纲和表单文案，不只交大纲。不要查看、恢复或参考已撤下的旧材料、模板及历史 bundle。PPT 为16:9、官方建议3–6页；海报为 A3、300DPI、3508×4961px。交可编辑源、成品、逐页预览和实际渲染检查记录。具体要求以比赛说明及最新用户指示为准，未提供的团队资料或评分标准不猜。

路演开场请一位观众回答“最近有没有什么想去的地方？”，输入已有聊天框，AI排程时用户宣讲，随后展示真实行程；时间够再演示只改一站。互动包含在4分钟介绍内，另留2分钟问答。准备无人回应、AI慢或失败时的备用台词；预录案例明确标注。小奖品和现场是否允许互动仍待确认，不采购或承诺。

产品模型保留比赛平台 gemini-4-argon／gemini-3.8-flash，不改 .env、build_model() 或密钥。M4行程预演不做。M8咖啡错配汽车店的拦截规则尚未确认，不自行猜阈值。其他明确问题可按已有要求审查修复，不扩大功能。

新环境仅按 uv.lock 安装已有开发依赖，不改锁文件或新增项目框架。默认测试入口为 uv run --no-sync python scripts/verify_offline.py；前端运行 tests/frontend/test_*.mjs。不要运行会联网或调用模型的裸 pytest、eval、benchmark，不调用真实模型或高德来替代离线测试。记录实际结果，不能把继承的1152项Python或21份前端脚本写成本轮复验。不能完成的录屏、iPhone验收、计时彩排如实标待验。

每次手动重启8080／8091先询问；8000、share.sh和cloudflared不动，不部署。不要修改其他项目、服务器安全配置或已有用户环境来消除限制。未知规则写入PROGRESS疑问并暂停对应部分，继续不受影响的明确任务。

完成后更新材料索引、PROGRESS末尾“给Codex的参赛材料与审查交接”、docs/CLAUDE-RETURN.md 和 docs/competition/requirements-checklist.md，记录 BASE、工作分支、实际测试、变更文件、成品规格及待办。检查无凭据、私人数据或无关文件后，保存新提交并正常推送该工作分支。报告最终 HEAD 和分支链接，写清哪些已完成、哪些未验证。Claude负责内容，比赛表单填写、上传和提交仍由Codex执行。
```

## 交接成功的判断

- 远程实际显示 Claude Code 版本，Claude 登录可用。
- Git 能读取正确的私有仓库；当前目录、分支和 `BASE` 已核对。
- Claude Code 已读取任务文件，并开始明确范围内的工作。仅打开终端或发送文字不算开始成功。
- 完成时有可读的新分支、提交及材料文件；测试和无法执行的项目分别记录。正常推送成功后再说“已更新 GitHub”，不能只凭本地提交判断。

本流程不代表比赛已经提交，也不代表所有功能和手机验收已经通过。

## 本轮结束后继续

Claude Code 已正常退出本轮会话，保留历史。可在远程项目目录继续同一会话：

```bash
cd /home/orca/next-stop-claude
/home/orca/.local/bin/claude --ax-screen-reader --resume c6913de7-bef6-46bf-ac19-5408026a1bd3
```

本轮推送完成后，已正常结束专用于本项目的 Git 内存凭据缓存；未退出 Claude 账号，也未代为撤销 GitHub 令牌。以后 Git 若要求重新登录，按已确认的仓库范围处理，不把完整令牌放进 Claude 对话或文件。用户曾将令牌贴入聊天，交接完成后建议本人在 GitHub 撤销该令牌。

最新成果以工作分支 `codex/claude-review-20261116` 的 `6a55398d38ccb0f044c5bf1d6bd11ba0edbe6842` 为准；入口为该版本的 `docs/CLAUDE-RETURN.md` 和 `docs/competition/claude-v1/README.md`。本机本轮保存的是连接、核验及交接记录，尚未把远程 27 个文档／材料改动导入本机原历史；继续时先按 BASE..HEAD 审查差异，不整仓覆盖。
