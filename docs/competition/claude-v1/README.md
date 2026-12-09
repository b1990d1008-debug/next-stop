# Claude v1 参赛材料（2026-11-16，从零创作）

完全由 Claude 依据真实代码、功能测试报告、比赛规格和用户互动意图新做；没有阅读或恢复任何旧稿、预览、模板或历史包。

| 文件 | 是什么 | 规格 |
| --- | --- | --- |
| `out/xiayizhan-roadshow.pptx` | 路演 PPT，可编辑 | 5 页 16:9，原生文本框/形状，无整页图片，约 40 KB |
| `out/xiayizhan-poster-A3.png` | A3 海报成品 | 3508×4961 px，300 DPI，约 863 KB |
| `out/xiayizhan-poster-A3.pdf` | A3 海报 PDF（嵌入上面的 300DPI 图） | 297×420 mm，1 页，约 860 KB |
| `poster.html` | 海报可编辑源 | 改文字后重新运行构建脚本 |
| `build_materials.py` | PPT 版式源＋构建脚本 | 一份版式生成 PPTX 和设计预览 |
| `out/xiayizhan-roadshow.pdf` | PPT 的 PDF（Codex 用 LibreOffice 实际导出） | 5 页，13.333×7.5 in，约 519 KB |
| `preview/ppt-render-slide-1..5.png` | **PPT 实际渲染图**（LibreOffice 导出） | 1600×900 |
| `render-check.json` | Codex 渲染核验记录 | 见下文 |
| `preview/design-preview-slide-*.png` | **设计预览**（同源 HTML 经 Firefox 截图） | 1920×1080；**不是 PowerPoint 渲染** |
| `roadshow-script.md` | 4 分钟互动讲稿、单人操作、备用台词、有奖/无奖版、2 分钟问答、彩排记录表 | 未经真人彩排 |
| `backup-demo-recording.md` | 真实备用演示的录制清单 | **未成片** |

视觉体系：车票纸色底 #F3EEE4、墨色 #1A1D27、站点红 #D9412A、核验绿 #0F6F69；标题 Noto Serif CJK SC，正文 Noto Sans CJK SC。贯穿全套的是一条“地铁线路”：你的一句话 → 真实地点 → 真实路线 → 能照着走的一天。

## PPT 实际导出（Codex，2026-11-16）

Codex 在本机用 **LibreOffice（LibreOfficeDev 26.8.0.0.alpha0）** 把远程提交 `ca8044f` 的 PPTX（sha256 `27606561427daf2e…`，与仓库文件一致）真实导出为 PDF，使用本目录说明的 Noto CJK 子集字体，并逐页目视核对 5 页：中文正常、无可见裁切或意外遮挡。**这不是 PowerPoint/WPS 实机验收。** Claude 收到后核对了全部文件哈希与核验 JSON 一致，PDF 为 5 页、每页 13.333×7.5 英寸，嵌入字体为 Noto Sans/Serif/Mono CJK SC，并看过 5 张渲染图。

| 仓库文件 | Codex 原文件名 | sha256 前 16 位 |
| --- | --- | --- |
| `out/xiayizhan-roadshow.pdf` | `xiayizhan-roadshow-v1.2.pdf` | eaa2800964b0ed1f |
| `preview/ppt-render-slide-1..5.png`（1600×900，**LibreOffice 实际渲染**） | `slide-1..5.png` | 4385500b…、9e95cf07…、4741bc22…、a4c22263…、d3b8dd1e… |
| `render-check.json` | `CODEX-RENDER-CHECK.json` | 305a07650ecbd8cf |

Claude 看渲染图时注意到、未改动的小差异（不影响阅读）：LibreOffice 给卡片和细线画出了浅阴影；中文与数字/英文之间多了间距。另外 PPTX 页面尺寸本身是 16:9（12192000×6858000 EMU），但文件里的尺寸类型标签是构建库默认的 `screen4x3`；LibreOffice 按实际尺寸导出正常，PowerPoint/WPS 是否把它显示成 4:3 选项未验证，需要时可只改这个标签再重导。

## 字体提示

**v1.1 起提供子集字体**（为 Codex 本机导出准备，不进 Git）：Claude 在隔离环境用 fontTools 4.55.0 从系统 Noto CJK（OFL 授权，fsType=0 可嵌入）提取了 PPT 与海报用到的字符（v1.2 为 484 个，只增不减），保留原字体名，共 5 个文件约 1.2 MB：Noto Sans CJK SC Regular/Bold、Noto Serif CJK SC Regular/Bold、Noto Sans Mono CJK SC Regular，附 `ppt-all-text.txt`（PPT 全部文字）、`subset-chars.txt`、许可说明。逐个核对 PPT 全部文字无缺字。注意：子集与正式字体同名，请只装在导出用的隔离字体目录；以后改了 PPT 文字出现新字，需要重新提取。

PPTX 指定 Noto Sans/Serif CJK SC。未装这两种字体的电脑会被办公软件替换成别的中文字体，行宽会略变；导出 PDF 时请在装有 Noto CJK（或手动替换为思源黑体/思源宋体）的电脑上进行，并逐页检查是否溢出。

## 重新构建

构建依赖不属于项目依赖，只装在独立虚拟环境（python-pptx 1.0.2、Pillow 11.0.0、pypdf 5.1.0），需要系统 Firefox 和 Noto CJK 字体：

```bash
<独立venv>/bin/python docs/competition/claude-v1/build_materials.py            # PPTX + 设计预览 + 海报
<独立venv>/bin/python docs/competition/claude-v1/build_materials.py --no-render  # 只出 PPTX
```

## 提交前还要做（Codex）

1. ~~导出 PDF~~：已由 Codex 用 LibreOffice 完成（见上）。PowerPoint/WPS 实机打开仍未验证。
2. 体验链接核验后，生成二维码放进 PPT 第 5 页与海报（`poster.html` 的 `.qr` 区），重新导出。
3. 真人计时彩排一次，填 `roadshow-script.md` 末尾的表；超时就删内容，不挤占问答。
