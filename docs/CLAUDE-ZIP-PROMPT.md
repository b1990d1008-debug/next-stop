# 源码包上传后发给远程 Claude

> 历史备用方案，当前不再使用。用户随后选择远程 Claude Code＋独立 Git 认证，已成功下载仓库并在工作分支交回新材料。当前入口见 [远程 Claude Code 交接](CLAUDE-CODE-HANDOFF.md)；不要重复向旧网页会话上传源码包或发送下面的旧任务。

2026-11-16：用户选择暂不关联 GitHub。这段用于在“下一站比赛交付物”原对话上传 `next-stop-claude-source-25fea3c.zip` 后接续。上传前不要声称 Claude 已收到文件。完整任务书已经在包内。

```text
暂时不关联 GitHub，改用这份当前源码 ZIP。请先确认能解压并读取；它没有 .git、历史 bundle、真实 .env、私人数据，以及我已否定的旧 PPT／海报／模板。

解压后进入 next-stop/，先读 TRANSFER-MANIFEST.json，里面记录本机来源 HEAD 与远程 BASE；当前文件来自本机 25fea3c，远程对应 e6aea56。这次用源码包工作，所以原 docs/CLAUDE-PROMPT.md 中依赖远程 Git 的步骤暂不执行，不要因缺 .git 再停下来要 GitHub 权限，也不要声称已建立远程分支或已推送。完成后交回新增/修改文件、清单或补丁，由 Codex 对照导入 Git。

其余要求继续按包内 docs/CLAUDE-PROMPT.md 执行：先读 AGENTS.md、CLAUDE.md、docs/SPEC-v2.md、docs/PROGRESS.md 最新记录、docs/CLAUDE-REVIEW.md、docs/COMPETITION-REQUIREMENTS.md 和 docs/competition/INTERACTION-BRIEF.md。

重点先完成参赛内容，不要只给大纲：从零制作可编辑的 16:9 PPT（建议3–6页）、A3 300DPI海报（3508×4961px）、4分钟介绍讲稿＋2分钟问答提纲、逐页预览和表单文案。不要参考或恢复Codex旧PPT／海报；旧记录中“v3海报须重排”已被“从零创作”覆盖。

路演开场请一位观众回答“最近有没有什么想去的地方？”，把原话输入现有聊天框，让AI排程时我宣讲，随后展示真实行程，时间够再演示只改一站。互动包含在4分钟内。小礼品只是可选参与感谢，预算和现场是否允许待确认；准备无人回应、AI慢或失败时的真实备用案例，不伪装成现场新生成。

你已说明当前命令行不能联网装依赖，也无法做真实录屏、iPhone验收和实际计时彩排。这些如实标待验，继续做不受影响的内容。未执行的测试不能算通过，继承的1152项结果不能写成你新跑的。未知团队/电话/评分细则不猜，不索要密钥，不换模型、不重启或部署。代码中的规则疑问保持待确认。

完成后更新材料索引、PROGRESS末尾，交 docs/CLAUDE-RETURN.md、requirements-checklist.md、成品和可编辑源文件；清楚列出实际检查、无法验证的项目和修改文件。内容由你制作，Codex核验并负责比赛提交；不要代交比赛。请现在先核对文件，再直接开始已明确的制作部分。
```
