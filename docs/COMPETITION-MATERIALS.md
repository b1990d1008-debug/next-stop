# 参赛材料交接索引

2026-11-16 用户最新决定：**PPT、海报交给 Claude 从零创作，不使用 Codex 旧稿作为参考。** 旧成品、预览、制作模板及配套视频草案已从当前交接目录撤下；Git 历史保留，不将历史稿重新发给 Claude。产品内足迹海报功能不受影响。

## 当前交给 Claude 的输入

- [比赛要求与分工](COMPETITION-REQUIREMENTS.md)：官方尺寸、时间、字段、已知冲突和提交操作边界。
- [从零设计与观众互动任务](competition/INTERACTION-BRIEF.md)：开场观众一句话参与 → AI先排 → 用户宣讲 → 展示结果；可选小奖品。
- [表单内容交接表](competition/submission-fields.md)：产品文案由 Claude 写，团队真实信息由用户提供。
- [逐项功能测试](FEATURE-TEST-REPORT.md)：材料事实依据，保留真实失败和未验收项目。

## 当前交付：v1 PPT／讲稿＋v2 海报／图标（2026-11-16）

入口：[v1 PPT／讲稿](competition/claude-v1/README.md)、[v2 海报／图标](competition/claude-v2/README.md)；要求对照：[competition/requirements-checklist.md](competition/requirements-checklist.md)。

| 材料 | 文件 | 当前状态 |
| --- | --- | --- |
| PPT | `competition/claude-v1/out/xiayizhan-roadshow.pptx`（5 页 16:9，可编辑） | 可编辑 PPTX＋Codex 用 LibreOffice 实际导出的 `out/xiayizhan-roadshow.pdf`（5 页目视通过，非 PowerPoint/WPS 实机）；二维码位待填 |
| 海报 v1（历史版本） | `competition/claude-v1/out/xiayizhan-poster-A3.png` / `.pdf`；源 `poster.html` | 保留历史；本轮新版入口见下一行 |
| 海报 v2（重新构思） | `competition/claude-v2/out/xiayizhan-poster-v2-A3.png` / `.pdf`；源 `competition/claude-v2/poster-v2.svg`；说明 `competition/claude-v2/README.md` | 原 PNG 与 PDF 哈希一致；3508×4961、约300DPI、297.01×420.03mm 已核，Codex 用 Poppler 实际渲染 PDF 并目视检查；记录见同目录 `CODEX-POSTER-CHECK-v2.json`；用户审美确认、二维码与打印待办 |
| 应用图标 | `frontend/static/brand/`；预览 `competition/claude-v2/icon-preview.png` | 已接入页面代码，离线检查通过；真实页面与 iPhone 主屏待验 |
| 讲稿 | `competition/claude-v1/roadshow-script.md` | 4 分钟互动版＋问答＋备用台词已写；**未真人彩排** |
| 表单文案 | `competition/submission-fields.md` 文末 | 简介与问题来由已定稿；字数上限待界面核对 |
| 演示视频 | `competition/claude-v1/backup-demo-recording.md` | 只有录制清单，**没有成片** |
| 要求对照 | `competition/requirements-checklist.md` | 已交 |

Claude 自行建立新的制作源和视觉体系，不复用旧构建模板。Codex 负责核验、填表、上传、提交并保存实际回执；目前尚未提交比赛。电话、密钥、个人验收数据不入材料或 Git。
