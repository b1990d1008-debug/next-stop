# 下一站参赛材料：交给 Claude 从零制作

用户于2026-11-16明确不使用Codex旧PPT/海报。当前目录只交需求、产品事实和比赛规则；旧成品、预览、模板及配套视频草案已撤下，不作为设计输入。Git历史只作版本追踪，Claude不要从历史恢复旧稿来改。

先读：

- [比赛要求](../COMPETITION-REQUIREMENTS.md)
- [从零设计与观众互动任务](INTERACTION-BRIEF.md)
- [表单文案与资料清单](submission-fields.md)
- [逐项功能测试](../FEATURE-TEST-REPORT.md)

Claude从零决定PPT叙事、字体、配色、构图与海报设计，在本目录新建制作源、成品和预览。PPT为16:9、建议3–6页；海报A3、297×420mm、300DPI、3508×4961px。不要沿用旧六页结构或将旧海报改尺寸后交付。

路演按用户意图：开场请一位观众用普通话说“最近有没有想去的地方”，立即交给现有AI排程；用户宣讲后展示实际结果。介绍与互动总计4分钟，问答另2分钟。小奖品是可选参与致谢；种类、预算及现场允许情况待核对，不与评分挂钩。

当前交付为 **v1 PPT／讲稿＋v2 海报／应用图标**，见 [claude-v1/README.md](claude-v1/README.md)、[claude-v2/README.md](claude-v2/README.md) 和 [要求对照](requirements-checklist.md)。v1 PPT 已由 Codex 使用 LibreOffice 实际导出 PDF，并逐页目视核对5页；不是 PowerPoint／WPS 实机验收。v2 海报已核对原 PNG、PDF 哈希，并由 Codex 使用 Poppler 实际渲染 PDF，检查整图和图标浅深底小图预览；记录见 [CODEX-POSTER-CHECK-v2.json](claude-v2/CODEX-POSTER-CHECK-v2.json)，不是手机或打印实测。用户审美确认、二维码、真人彩排和真实视频仍待办。后续交付继续同步 `../COMPETITION-MATERIALS.md`；不能把源代码、脚本或字幕当成成片，也不把离线测试当作实际手机验收。

不新增项目运行依赖，不放密钥、私人号码、验收身份或原始访问参数。中间检查和私人原始录屏分别放已忽略的 `.build/`、`source-captures/`；公开素材需脱敏。内容由Claude制作，比赛提交由Codex执行。
