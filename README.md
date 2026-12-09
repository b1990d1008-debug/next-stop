# 下一站（旅行 Agent，原旅行管家）

参加 2026 虹桥国际科技周黑客松 · AI+Agent 赛道。
方案文档：https://claude.ai/artifact/6iT8HZDYz3V7juCZvPfhRG · 项目简介：[project_brief.md](project_brief.md)

**当前进展与交接（2026-11-16）**：用户要求保存全部现有成果，交给另一端 Claude 审查和修复，再由 Codex 继续。先看 [Claude 接手说明](docs/CLAUDE-REVIEW.md)；可直接复制 [Claude 提示词](docs/CLAUDE-PROMPT.md)。完整记录见 [PROGRESS.md](docs/PROGRESS.md) 顶部和末尾，旧日期的测试数和“未保存”状态为历史。

当前精排为比赛平台 `gemini-4-argon`，快排为 `gemini-3.8-flash`，未经用户要求不切换。原 14 个里程碑中已有 13 个的代码；2026-11-16 按用户“继续实施剩余内容”的要求加入 M8 清单体检，真实验收待做。新增制作画布、小画、全类别候选、整天日历、交通详情、单站对话编辑、私密建议箱和链接＋正文导入已有实现。M4 预演按用户要求最后做，旧设计仍待确认；M11/M7/M5 及手机验收尚未结案。本轮未保存的内容不能当成已上传 GitHub。

最近验证（2026-11-16）：**1152项Python离线测试通过，6项联网跳过、5项真实模型/e2e排除；21份前端脚本通过**。逐项测试发现4项问题：已修3项，M8把不存在的咖啡匹配成汽车店的问题仍待明确拦截规则。真实原清单/日历及单站备注预览确认通过；真实网页/iPhone待验。21项加载检查完成于后续修复之前，新的后台补丁需再次获准加载。用户已同意保存同步本轮版本；查看[逐项测试报告](docs/FEATURE-TEST-REPORT.md)、[材料索引](docs/COMPETITION-MATERIALS.md)和[Git交接说明](docs/GIT-TRANSFER.md)。私有远程为[next_stop](https://github.com/b1990d1008-debug/next_stop)。

## 进度

- [x] 第 0 步：装好 uv、agents-cli、ADK；建好文件夹；填好 DeepSeek 和高德密钥
- [x] 第 1 步：用 agents-cli 生成谷歌 ADK 项目；模型开关接上 DeepSeek；智能体能听懂需求、整理出需求卡
- [x] 第 2 步：地图工具（找地点、算路线、查天气），能排出带评分、人均、营业时间、路上用时和链接的真实行程，也能只改其中一站
- [x] 第 3 步：活动雷达（科技周 201 条论坛 / 同期活动 / 黑客松 + GDG 上海实时）；save_itinerary 由程序算时间表、查那天营业时间、存行程
- [x] 第 4 步：网页 http://127.0.0.1:8091 ：左边对话，右边高德地图（真实步行 / 地铁路线）+ 时间线卡片（评分、人均、那天营业时间、链接、换一家 / 多待半小时 / 删掉）；手机上分「对话 / 行程」两页
- [x] 第 5 步：顺路补位（沿真实步行路线画窄带，用高德多边形搜索找路边的店，标在地图上）；长期记忆（记住饮食、兴趣、交通等偏好，下次自动带上，可一键忘掉）
- [x] 第 6 步：分享链接（share.sh：Cloudflare 隧道，只分享网页 8091）+ 扫码页 /share；防滥用限速；提速（默认换 deepseek-flash、时间直接写进指令、先说一句话、骨架屏、高德请求排队防超限、预热脚本）
- [ ] 第 7 步：攻略库、随机来一份、接力明信片等（按 `docs/SPEC-v2.md` v2.4 实施，进度见下表）
- [ ] 第 8 步：找同学试用、参赛材料（海报、PPT、演示视频）

| 第 7 步里程碑（实施顺序） | 当前状态 |
| --- | --- |
| M0：准备、重构、工具防呆 | 已完成并保存为 `3a7bc4e` |
| M1：攻略库后端、照着玩工具、8 份编辑精选、管理脚本 | 已完成并保存为 `55528a4`（含 v2.3.1 说明和足迹参考图） |
| M2：灵感页、看攻略、照着玩、存成攻略、随机 | 已完成并保存为 `b34abbe`；143 项测试与 Claude 网页验收通过；真实消息 18/20 条 |
| M9：快排 / 精排 | 已完成并保存（含 §14.4 补丁：断流自动重试、快排排好就收工、中文报错和「再试一次」）；205 项离线测试通过；Claude 网页验收功能通过，平台慢导致用时不达标，已如实记录；真实消息 17/25 条 |
| M12：人群场景「和谁去？」 | 已完成并保存：8 张人群卡片、按人数和预算排；预算由程序把关。早期专项验收通过；后续带娃真实排程曾因平台中断报错，压回预算能力和无依据说明仍有历史待验项，见 PROGRESS |
| M6：加到日历、三档预算和花费明细、产品名配置 | 已完成并保存：真实对话验收功能通过（省钱 96 元 / 均衡 183 元 / 尽兴 612 元）；同时加了出错自动换模型、看门狗、超预算提示、近处不打车；250 项离线测试通过；平台当晚很不稳，用时不达标；iPhone「加到日历」待用户实测 |
| M3：最后一站·接力明信片 | 已完成并保存：信封、最后一站卡片、寄给朋友 / 留给下一位、接力链、3 张管家的开场明信片、管理命令；304 项离线测试通过；Claude 网页验收和回归检查通过（真实消息 8 条；快排出行程 28.3 秒） |
| M10：我的足迹（深色地图 + 发光飞线） | 已保存为 `c1a5465`；新密钥后真实行程和足迹接口复验通过，地图海报和 375px 等网页补验仍待完成；提交完整性问题见 PROGRESS 末尾 |
| M13：旅伴寄语 | 已保存为 `8a6cf8c`；新密钥后真实行程寄语与天气、站点数据一致，选旅伴和 375px 网页补验仍待完成 |
| M11：比一比 | 已实现并纳入本次交接快照，**验收未全过**；3 场真实比较和 5 条接口回归完成，消息 11/15；浏览器补验待做，科技周示例 63.0 秒超过 60 秒要求 |
| M7：就在附近、全国可用 | 已实现并纳入本次交接快照，**验收未全过**；功能接口复验通过，消息 13/15。94.1 秒样例包含 60 秒超时和重试；流式/非流式对照未采用非流式。网页、真实手机定位和性能结论待补 |
| M5：现场大屏、收尾 | 已实现并纳入本次交接快照，**验收未全过**；主题、照着玩、分享和接力接口通过；偏好漏存已修，记住→新会话继承→忘掉真实复验通过，消息 10/15。网页、完整六故事和用户亲手验收待补，预演继续排除 |
| M8：规划控清单体检 | 已实现表单、私有草稿、地点与时间核对、省时建议；缺失地点先报告、补正后再排，保留原行程。真实高德和原清单模型链路通过，未知地点错配真实失败；网页待验，版本以最新交付为准 |
| M4：行程预演 | 用户要求等其他内容做完再做；§8 旧设计仍待确认 |

每个里程碑先验收、记录，再问是否保存版本。11 月 16 日 24:00 后不再开始新里程碑。详细检查结果在 `docs/PROGRESS.md`。

以下为同日历次实施记录；本次用户已明确授权完整 Git 快照，保存代码不代表把未完成的验收标为通过。

2026-11-15 补修：聊天断流和首次会话、迟到定位、比较题目的日期输入、足迹评分/感想保存及地图清理已完成离线复验。当前完整 Python 测试 **554 passed / 6 skipped / 5 deselected**，**10 份前端离线脚本通过**；真实网页、手机和性能待验项仍保留，不因此把里程碑标为全部完成。

同日验收准备：新增可重复离线入口、临时库网页验收工具和电脑/iPhone演示清单；加入 23 项工具隔离测试后，完整 Python 测试更新为 **577 passed / 6 skipped / 5 deselected**。临时网页已实际启动并完成接口与退出清理检查，仍未代替真实浏览器验收；前端源码本轮未改，10 份脚本沿用上轮结果。

同日用户补充：首页没有可领接力卡时，现有 3 张开场卡按新访客轮换、每轮不重复；同访客重复回退保留原卡，朋友链接保持原卡。分配进度存本机，重启后继续。新增 15 项测试后，全量为 **592 passed / 6 skipped / 5 deselected**；已获用户许可重启 8091 加载，本机和公网朋友卡复核正常，iPhone 后续步骤仍待验。

同日新增功能（SPEC §16）：用户指定参考 `swarm-cursors` 的光标创作过程，并确认本地手帐纪念小画。已实现原创旅行制作台（真实事件驱动光标拉框、写地点、连线）和“今天玩好了”后保存足迹、生成可下载/主动分享的小画；足迹页可再次领取。原地图/海报及模型不变。**615 passed / 6 skipped / 5 deselected，12 份前端离线脚本通过**；已获许可只重启 8091，本机/公网页面及新文件核对正常，浏览器画面和 iPhone 保存/分享仍待验，未提交 Git。

同日选店与画笔优化（SPEC §17）：点餐厅可看附近真实图文候选，按评分/距离、人均和关键词挑选；先看时间变化和提醒，确认后只改这一站，后续时间顺延。选店不调用模型，断网后可核对保存结果。制作台改用原创画笔与有限落墨动作，复用未变化卡片以减少闪动。完整 Python 离线测试 **665 passed / 6 skipped / 5 deselected**，**13 份前端脚本通过**（选店 19 组、制作台 26 组、主聊天 19 组）；最终提示文字修改另复验 28 项接口检查通过。**已获用户许可只重启 8091 加载，本机/公网 27 项加载检查通过；真实高德选店、浏览器和 iPhone 观感仍待验**，没有提交 Git。

同日类别补充（SPEC §17.5）：用户要求景点找景点、餐饮找餐饮。已接入“挑附近景点”，高德查询和返回结果都按原站类别限制，关键词不能跨类；景点面板不再出现餐饮口味、人均或门票误导。完整离线测试更新为 **716 passed / 6 skipped / 5 deselected**，**13 份前端脚本通过**（同类候选 25 组、主聊天 21 组）。**本次已获准只重启 8091 加载，本机/公网 21 项加载检查通过；实际候选与真机交互待验**；未提交 Git。

同日用户扩展（SPEC §18）：产品更名为 **下一站**；同类选择扩展为按高德真实类别处理书店、运动、住宿等，桌游/密室/剧本杀另保留明确活动限制，不再只有餐饮和景点两种入口。制作台升级为电影感旅行画布，提供 [不调用模型的效果演示](http://127.0.0.1:8091/static/making-demo.html)。**745 passed / 6 skipped / 5 deselected，13 份前端脚本通过**；本机/公网演示静态文件 6 项核对通过。已获准仅重启 8091，产品名和通用分类后端已加载，本机/公网 32 项检查通过；真实候选及 iPhone 视觉验收待补，未提交 Git。

同日手机日历补充（SPEC §19）：按用户选择“整天一次导入，保留系统确认”，入口改为“整天加入日历”，支持 iPad 桌面模式、持续说明与手动下载帮助；后台在导出前拒绝漏站/坏时间/重复站序。**756 passed / 6 skipped / 5 deselected，14 份前端脚本通过**。已获准仅重启 8091 加载完整性检查，本机/公网 18 项加载检查通过；iPhone 系统实际添加仍待验，不能把文件打开当成保存成功。

## 文件

| 文件 | 是什么 |
| --- | --- |
| `docs/CLAUDE-REVIEW.md` / `docs/CLAUDE-PROMPT.md` | 当前 Git 交接入口：状态、优先审查项、运行与测试、Claude 回传格式及可复制提示词 |
| `app/tools/plancheck.py` / `app/tool_guard.py` / `frontend/static/plancheck.js` / `plancheck.css` | M8 清单原文解析、地点/路线体检、按本人本轮编号限定执行、缺失报告与省时顺序确认 |
| `docs/COMPETITION-MATERIALS.md` / `docs/competition/` | Claude从零创作的材料任务；旧PPT/海报已撤下，含开场观众互动说明与比赛规格，等待新成品 |
| `app/stop_edit.py` / `frontend/static/stop-edit.js` | 单站对话编辑范围保护、生成提案与确认；不直接覆盖整天行程 |
| `frontend/static/travel-details.js` / `travel-details.css` | 展示高德实际返回的交通步骤和站口，缺失资料明确说明 |
| `frontend/suggestions.py` / `frontend/static/suggestions.js` / `scripts/read_suggestions.py` | 私密建议投递与项目主人本机读取，没有公众建议列表 |
| `frontend/static/guide-import.js` / `guide-import.css` | 来源链接＋正文整理地点，用户确认后按自己条件排程，不抓取小红书 |
| `frontend/making.py` | 制作台工具结果白名单摘要，区分成功、空结果、提醒、失败，不转发私人原文 |
| `frontend/static/making.js` / `making.css` | 真实排程事件驱动的电影感旅行画布、光笔与操作记录；`making-demo.html` 为明确标注的独立演示 |
| `frontend/alternatives.py` / `place_categories.py` / `session_guard.py` | 全类别同类候选、单站替换预览/确认/恢复，与聊天共用会话互斥 |
| `frontend/static/alternatives.js` / `alternatives.css` | 图文选店弹层、排序筛选、确认提醒及断网后核对入口 |
| `tests/unit/test_alternatives.py` / `tests/integration/test_alternatives_api.py` / `test_session_guard_chat.py` | 仅替换本站、数据一致、跨日冲突、断网恢复和聊天并发离线检查 |
| `frontend/static/day-gift.js` / `day-gift.css` | 本地 Canvas 手帐小画、分页保存、iPhone 长按及主动系统分享 |
| `tests/unit/test_making_events.py` / `tests/frontend/test_making.mjs` / `test_day_gift.mjs` | 制作台协议与状态、小画隐私和保存/分享离线检查 |
| `app/agent.py` | 智能体本体：指令、工具 |
| `app/model_config.py` | 大模型开关（`.env` 里的 `MODEL_PROVIDER`） |
| `app/speeds.py` | 双模式配置和默认速度；精排 Argon、快排 Flash，也支持两档同名模型 |
| `app/finish.py` | §14.4 回调：模型出错时非流式重试，快排保存无提醒行程后直接收工 |
| `frontend/runmeter.py` | 按实际事件统计对话用时、工具调用、搜索、站数和提醒 |
| `app/calendar_export.py` | 整天日历完整性核验与 .ics 导出：每站一个日程和出发提醒；纯函数 |
| `frontend/static/calendar.js` / `tests/frontend/test_calendar.mjs` | 同步打开整天日历、设备识别、系统确认说明和帮助；离线检查不代替 iPhone 导入 |
| `app/branding.py` | 产品名和副标题：读环境变量 `APP_NAME` / `APP_TAGLINE`，没写就用默认的 |
| `app/watchdog.py` | 模型调用的看门狗：60 秒没有第一段输出或中途停 45 秒就掐掉，交给 `app/finish.py` 重试或换另一个模型 |
| `app/tools/amap.py` | 高德：`search_places` 找地点、`plan_route` 算路线 |
| `app/tools/weather.py` | `get_weather` 天气（Open-Meteo 16 天，连不上时退回高德） |
| `app/tools/events.py` | `find_events` 活动雷达：本地活动库 + GDG 上海公开接口 |
| `app/tools/itinerary.py` | `save_itinerary`：按顺序的各站 → 程序算到达时间、路线、营业时间冲突，存进数据库和会话状态 |
| `app/guides.py` | 行程转成攻略，隐藏出发点、清除私有清单信息、限制公开字段 |
| `app/tools/guides.py` | `use_guide`：按用户日期重新计算攻略，记录同会话一次使用量 |
| `app/ids.py` / `app/textsafe.py` | 分享短编号、公开文字清洗 |
| `app/tools/along.py` | `find_along_route` 顺路补位：去某一站的路上找路边的店 |
| `app/tools/memory.py` | 长期记忆（ADK 用户状态 + 本机备份）；明确的独立“不吃辣”/忘偏好指令由程序先保存再确认，失败不改状态 |
| `app/storage.py` | 本机数据 `data/travel.db`：接口缓存、地点、活动库、行程、偏好、攻略、明信片、足迹（`trips`）和比较成绩（`duel_runs`，不存题目原文） |
| `seed/events_techweek_2026.json` | 活动库数据（科技周议程 + 同期活动 + 黑客松），由 `scripts/build_techweek_events.py` 从官网生成 |
| `seed/guide_recipes.json` / `seed/guides_editor.json` | 8 条精选配方和已查询高德生成的真实攻略快照 |
| `seed/blocked_words.txt` | 公开文字屏蔽词表 |
| `app/fast_api_app.py` | 智能体服务器（调试台和网页都通过它） |
| `frontend/main.py` | 网页后台代理、攻略发布/列表/详情/删除接口、分享入口与二维码 |
| `frontend/static/index.html` / `app.css` / `app.js` | 网页结构、样式、交互（对话 + 地图 + 时间线） |
| `frontend/static/compare.html` / `compare.js` / `compare.css` | 比一比 `/compare`：同题双模式并行、独立秒表、最终行程、真实计数对照和累计成绩 |
| `tests/frontend/test_compare.mjs` | 比较页 DOM/SSE 离线交互模拟：锁题、计时、行程修订、真实完成与断线、模型名和累计表 |
| `tests/frontend/test_m7_city.mjs` | 城市切换离线交互模拟：取消旧抽取、动画中换城、跨页城市同步、失败清除旧攻略、保留收藏和乱序响应 |
| `tests/frontend/test_wall.mjs` | 大屏离线行为与几何边界模拟：旧响应防倒退、持续慢网、失败保持、动画后裁剪、文字安全和二维码刷新 |
| `tests/frontend/test_guide_publish_state.mjs` | 攻略保存弹层离线检查：关闭/切换表单后的迟到响应、标签加载、复制与分享反馈、本地记账 |
| `tests/frontend/test_postcard_state.mjs` | 明信片寄件离线检查：迟到成功不覆盖草稿、重复提交与重试、只清理本次接力、不误删新收到的卡 |
| `tests/frontend/test_chat_stream.mjs` | 主聊天离线检查：断流与完整结束、中文分包、限额提示、首次建会话和仅一次会话恢复 |
| `tests/frontend/test_nearby_state.mjs` | 定位离线检查：正常发送、轻松两小时、拒绝/境外、旧回调不能插入新聊天或解锁新定位 |
| `tests/frontend/test_me_state.mjs` | 足迹离线检查：评分/感想依次保存、草稿保留、失败后重试、旧页面结果隔离和地图初始化取消 |
| `tests/unit/test_memory_guard.py` / `tests/integration/test_memory_guard_flow.py` | 偏好保护：误识别边界、写库失败、快排/精排零模型处理、跨会话继承、用户隔离与实际网页事件翻译 |
| `tests/unit/test_amap_connection.py` | 高德直连的离线回归：失效系统代理、缓存、凭证不入缓存键及错误处理 |
| `tests/unit/test_seed_rotation.py` / `tests/integration/test_postcards_api.py` | 首页开场卡轮换：重复请求、并发、重启、隐藏卡、next 优先/限额及朋友链接固定；使用临时数据库 |
| `frontend/static/guides.js` | 灵感页、攻略只读预览、照着玩、发布分享、收藏删除和随机主题 |
| `frontend/static/personas.js` / `seed/personas.json` | 8 类人群卡片、出发点/日期/人数/预算表单，按固定格式发给智能体 |
| `frontend/static/wall.html` | 现场大屏 `/wall`：给展位的大屏幕用，左边二维码，右边今天的数字和大家留下的最后一站 |
| `frontend/static/nearby.js` / `coord.js` / `selftest.html` | 「就在附近」：点了以后取一次位置，把 GPS 坐标换算成高德坐标再发给智能体；`/static/selftest.html` 是换算的自测页 |
| `seed/themes_generic.json` | 非上海城市用的 6 个通用随机主题（附录 D），后台把城市名填进去 |
| `app/buddy.py` / `frontend/static/buddy.js` | 旅伴寄语：程序按天气和行程写一两句话（不经过模型）；网页上选旅伴、在行程头部显示寄语和落款 |
| `app/footprint.py` | 我的足迹：把行程拍成快照、做成卡片、算统计、示例足迹（纯函数） |
| `frontend/static/me.html` / `me.js` / `me.css` | 足迹页 `/me`：整页深色，四个数字、飞线地图、待记录、时间线（打心、感想、时间表）、导出海报和打印 |
| `frontend/static/flymap.js` / `poster.js` | 深色地图上的发光弧线和圆点；1080×1440 的足迹海报（地图底，拿不到地图画面时用星空底）。和说明 §14.2.6 里的代码一字不差 |
| `frontend/static/postcard.js` / `seed/postcards_seed.json` | 接力明信片：收到的信封、行程末尾的「最后一站」、寄给朋友 / 留给下一位；3 张管家的开场明信片（高德真实地点） |
| `seed/themes.json` | 附录 B 的 16 个原始随机主题；后台按上海日期排除已过期主题 |
| `tests/frontend/test_m2_state.mjs` | 用标准库模拟 DOM 和接口，检查攻略状态与消息；不代替浏览器验收 |
| `start.sh` | 一键启动 8080 + 8091（只在本机用） |
| `share.sh` | 一键分享：启动服务 + 生成手机能打开的公网链接（复用 ../tools/cloudflared），链接存在 `data/share-url.txt` |
| `scripts/benchmark.py` | 测速：同样 3 条请求，看多久出第一句话、多久出行程 |
| `scripts/verify_offline.py` | 可重复的离线验收入口：禁用真实模型/网络和外部进程，使用临时数据库；不依赖 `/tmp` 脚本 |
| `scripts/acceptance_sandbox.py` / `docs/ACCEPTANCE-SANDBOX.md` | 电脑隔离验收：临时库、随机本机端口、真实种子快照；可测试接力和分享，禁止模型排程，不加载地图密钥 |
| `docs/DEMO-REHEARSAL.md` | 历史电脑与iPhone待验清单；旧材料草稿已撤下，最新状态看逐项测试报告，路演按互动任务另做 |
| `scripts/warmup.py` | 比赛前预热：热门区域和 8 份编辑精选的出发点，常用搜索先查一遍存进缓存（约 80 次高德搜索） |
| `scripts/build_guides.py` | 从附录 A 配方查询高德、核对地点并生成编辑精选（已运行一次，不要反复重建）；加 `postcards` 参数只生成 3 张开场明信片 |
| `scripts/admin.py` | 本地列出全部攻略、隐藏/取消隐藏、设置/取消达人标记；`postcards list / hide <编号> / show <编号>` 查看和收回明信片 |
| `docs/SPEC-v2.md` / `docs/PROGRESS.md` / `docs/GEMINI-HANDOFF.md` | 实施说明、验收记录、Gemini 协作交接 |
| `agents-cli-manifest.yaml`、`pyproject.toml` | 谷歌 agents-cli 的项目配置 |
| `AGENTS.md` / `CLAUDE.md` | 给编程助手看的说明（Claude、Antigravity 都能读） |
| `.env` | 密钥（不进 git）；模板是 `.env.example` |

## 怎么运行

新环境先安装 Python 3.11–3.13 和 uv（本机验证使用 3.13），在仓库根目录用 `uv sync --frozen --group dev` 按锁定依赖安装。`.env`、个人数据、模型/地图密钥不在仓库里；只做离线审查不需要它们。需要运行真实服务时，由用户按 `.env.example` 在新环境安全配置，不把密钥贴进聊天或 Git。现有机器不要覆盖 `.env`。

下面服务命令只在需要启动时使用；操作已有 8080 / 8091 前先核对进程并取得本次重启同意，8000 不动。`agents-cli run` 会真实调用模型，不属于默认验收。

```bash
cd "/Users/b1990d/Desktop/量子🧠/ai/agent/旅行agent"
export PATH="$HOME/.local/bin:$HOME/Library/Python/3.13/bin:$PATH"
agents-cli install      # 装依赖
./start.sh              # 一键启动：调试台 http://127.0.0.1:8080 + 网页 http://127.0.0.1:8091
agents-cli playground   # 只开调试台
agents-cli run "我11月21号下午在国家会展中心，对AI Agent感兴趣"   # 命令行问一句
```

### 不消耗模型额度的检查

在项目目录运行：

```bash
uv run --no-sync python scripts/verify_offline.py
uv run --no-sync python scripts/verify_offline.py --self-check
```

第一条运行 §2.6 的离线测试，固定排除真实模型/e2e；第二条只检查隔离入口。也可以在第一条后面加具体的 `tests/unit/…` 或 `tests/integration/…` 文件，以及 `-k` 缩小范围。临时数据库在退出时删除，不读取项目 `.env`。网页交互和 iPhone 系统操作仍需另验。

接力队列和大屏需要写入测试数据时，按 [隔离验收说明](docs/ACCEPTANCE-SANDBOX.md) 启动专用临时网页，不在正式队列试领。电脑、iPhone 和演示材料的逐项安排见 [验收与演示草稿](docs/DEMO-REHEARSAL.md)。

前端离线检查仅用 Node 标准库；已有 Node 时逐份运行 `tests/frontend/test_*.mjs`，无需 npm 或新框架。缺少 Node/工具时如实记为未执行，不能据 Python 通过声称前端已复验。

## 分享给别人 / 现场扫码

以下分享脚本由用户自己运行，编程助手不执行；它依赖本机已有的 `../tools/cloudflared`，远端离线审查无需此文件。

```bash
./share.sh
```

终端里会打印公网链接；电脑上打开 http://127.0.0.1:8091/share 是大二维码页（放在屏幕上给观众扫，链接变了会自动更新）。

### 网页上的几个地址

| 地址 | 是什么 |
| --- | --- |
| `/` | 主页面：左边对话，右边行程和地图；没有行程时右边是灵感页 |
| `/wall` | **现场大屏**：放在展位的大屏幕上全屏显示（浏览器按 F11 或 ⌃⌘F）。左边是扫码体验的大二维码，右边是「今天排了几份行程、接力传了几站、最长一条接力几站」和大家留给下一位的明信片，每 8 秒自己刷新。只显示「留给下一位」的明信片，寄给朋友的不会出现 |
| `/share` | 只有一个大二维码的扫码页 |
| `/g/攻略编号` | 直接打开一份攻略（只读，可以点「照着玩」）。存成攻略以后得到的链接和二维码就是这个 |
| `/p/明信片编号` | 朋友寄来的明信片：打开是一个信封 |
| `/me` | 我的足迹 |
| `/static/selftest.html` | 自测页（坐标换算对不对） |

### 现场那天先把限额调大

网页有防滥用的限额，都是按来源 IP 算的。现场很多手机连同一个 WiFi，会被当成同一个人，默认的数很快就用完（第 6 个人起领不到上一位留下的明信片，一分钟只能发 6 条消息）。

比赛那天打开 `.env`，加上下面几行（数字可以按现场人数再调），然后重新运行 `./start.sh` 或 `./share.sh`：

```
LIMIT_PER_MINUTE=120
LIMIT_PER_DAY=3000
LIMIT_ALL_PER_DAY=5000
LIMIT_GUIDES_PER_DAY=300
LIMIT_POSTCARDS_PER_DAY=500
LIMIT_CLAIMS_PER_DAY=1000
LIMIT_CALENDAR_PER_DAY=1000
```

每个变量是什么意思、默认是多少，写在 `.env.example` 最后一段。

### 现场要用到的几条命令

都在项目文件夹里运行，都不调用大模型、不花模型的钱。

有人在大屏上留了不合适的话：先列出全部明信片，再按编号收回（收回后大屏上 8 秒内消失，链接也打不开）。

```bash
uv run python scripts/admin.py postcards list
```

```bash
uv run python scripts/admin.py postcards hide 明信片编号
```

攻略也一样：列出全部、隐藏一份、把一份标成「达人攻略」。

```bash
uv run python scripts/admin.py guides list
```

```bash
uv run python scripts/admin.py guides hide 攻略编号
```

```bash
uv run python scripts/admin.py guides creator 攻略编号 on
```

比赛前一晚预热缓存（大约 80 次高德搜索，现场第一次查就很快）。

```bash
uv run python scripts/warmup.py
```

只重新生成三张开场明信片（3 次高德搜索）。不带 `postcards` 会把 8 份编辑精选也全部重算一遍，一般不需要。

```bash
uv run python scripts/build_guides.py postcards
```
运行期间电脑别合盖。网页有限速：每人每分钟 6 条、每天 60 条，所有人每天 1500 条（`.env` 里可以改 `LIMIT_PER_MINUTE` 等）。

## 换模型

改 `.env` 的 `MODEL_PROVIDER`：

- `contest`（当前使用）：通过比赛平台调用谷歌 `gemini-4-argon`。在 `.env` 填 `CONTEST_API_BASE=https://api.openai-next.com/v1`、`CONTEST_MODEL=gemini-4-argon` 和平台的 `CONTEST_API_KEY`。
- `deepseek`（备用；未配置渠道时的代码默认值）：用 `DEEPSEEK_API_KEY`，模型由 `DEEPSEEK_MODEL` 决定（默认 `deepseek-flash`；此前实测出行程 14–17 秒，`deepseek-v4-pro` 19–28 秒）。
- `gemini`：谷歌原生接口入口，和比赛平台不同；使用比赛平台密钥时应选 `contest`。

配置更改后需要重启 8080 的智能体服务。密钥只填 `.env`，不要填进代码或提交到 git。

M9 开启双模式后，输入框上方可选 `⚡ 快排`（`gemini-3.8-flash`）或 `🎯 精排`（`gemini-4-argon`）。可以在同一段对话中切换，正在等待回答时不可切换；选择保存在当前浏览器。回答下面显示这次实际模型名及出行程用时。两种模式使用相同指令、工具和地图数据；快排保存成功且没有提醒就收工，精排排完再检查一遍。两个模型名也可以配置成同一个，但本次没有更改真实 `.env`。

## 用 Gemini 继续开发

本机已安装 OpenCode 2.2.7（`~/.local/bin/opencode`），项目的 `opencode.json` 指定比赛平台 `gemini-4-argon`。

双击项目中的 `启动Gemini编程.command`，或在项目目录运行 `./启动Gemini编程.command`，即可打开编程界面。启动器只从 `.env` 读取平台密钥并传给 OpenCode，不会把密钥写到配置文件。

首次接手时让它阅读 `docs/GEMINI-HANDOFF.md`；继续既有审阅会话可运行：

```bash
./启动Gemini编程.command --session ses_e37ed032dffezh81L5q6KkALuN
```

M0、M1、M2、M9、M12、M6、M3、M10、M13 已有保存版本。M11 真实消息 11/15，浏览器验收及用时问题待确认；M7 功能接口复验完成，真实消息 13/15，隔离非流式对照未显示改善，正式调用方式不变。网页和性能处理仍待补验结论，下一步见 `docs/PROGRESS.md` 末尾。M5 已用 10/15 条消息补真实接口验收；用户授权的明确偏好指令保护已修复，记住、跨会话继承及忘掉复验通过。六故事只排除预演，其余网页步骤和用户验收仍待补。工作区还留有 M7、M5、小修和前次遗漏的依赖，不能直接当作干净基线。不要自行提交或实施待确认的 M4。

## 查看私密建议

网页的“建议箱”仅接收游客反馈，不公开给其他游客。在本项目终端运行下面的命令，查看最近 20 条（内容只在本机数据库中，不会上传到 Git）：

```bash
uv run --no-sync python scripts/read_suggestions.py --limit 20
```

“参考外部攻略”支持粘贴链接和正文，确认想去的地点后重新排程；不会自动读取小红书等网页。单站编辑先预览、确认后才保存。交通详情来自高德，未给地铁口时会说明；旧行程不会自动补查。

## 端口

- 8080：ADK 调试台
- 8091：我们自己的网页（第 4 步）
- 8000 是求职小助手在用，不要占

## 踩过的坑

- 一加载 LiteLLM 就去 GitHub 下载模型价格表，国内会卡住 → `.env` 里设 `LITELLM_LOCAL_MODEL_COST_MAP=True`
- 脚手架默认把运行记录发到谷歌云，没登录谷歌云会启动失败 → 改成开关 `OTEL_TO_CLOUD`，默认关
- 电脑合盖休眠时，后台程序会停住，看起来像"卡死"
- 高德的 `opentime_today` 是"查询当天"的营业时间，不是出行那天的 → 程序解析 `opentime_week`，按出行那天检查
- 高德个人开发者每秒只能调几次，同时搜太多会报 `CUQPS_HAS_EXCEEDED_THE_LIMIT` → 所有高德请求排队（每秒 3 个，`AMAP_QPS`），超了自动重试
- 科技周论坛要「会议通行证」，普通观众通行证只能去开放区域（黑客松、灵感闪聊、AI 沉浸体验等）→ 活动库里每条都写了入场要求

## 现在已知的不足（后面几步解决）

- 测速（scripts/benchmark.py，flash）：第一句 1–5 秒，行程 14–17 秒，完成 20–27 秒（第 2 步时 49 秒）
- 改代码后，调试台的「自动重载」只重载 agent.py，改了 tools 里的文件要重启智能体服务器
- 长期记忆现在存在本机（ADK 的 SQLite 会话库 + data/travel.db），谷歌手册里的 Memory Bank 要谷歌云项目，以后可换
- 记忆按浏览器区分（网页给每个浏览器一个随机编号），没有登录；换手机或清浏览器数据就是新用户
- 高德 JS key 和安全密钥会出现在网页里（高德就是这么设计的）→ 比赛前在高德后台给 JS key 加上域名白名单
- 科技周同期活动的开放时间按 10:00–17:00 记（官网没写具体时间）；议程有变时重新运行 `scripts/build_techweek_events.py`
- GDG 上海目前没有即将举办的活动（最近一场 DevFest 2026 Shanghai 是 11/7）
