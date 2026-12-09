# 下一站 v2 实施说明（原旅行管家）

> 写给实施方 AI（GPT-6 Astra，高推理强度）。方案由 Claude 制定，你负责照着实现。
> 版本 v2.4.8 · 2026-11-13 · 状态：M0 已完成；M1–M3、M5–M11 可以做；**M4（行程预演）先不要做**，等 §8 顶部的状态改成「已确认」。
> v2.4.8 改了什么：修了验收时记下来的四处小问题（用户 2026-11-13 说「修小问题」），记在新增的 **§10.3**；§14.4.2 的 `app/finish.py` 代码随之更新（快排收尾句会提明信片）。别的都没动。
> v2.4.7 改了什么：M5（现场大屏和收尾）由 Claude 实施（用户 2026-11-13 说「先做大屏」，因为它不依赖模型），细节记在 §9 末尾新增的「实施记录」。别的都没动。
> v2.4.6 改了什么：M7（就在附近、全国可用）由 Claude 实施，细节记在新增的 **§12.5.1**；§12.4 里坐标换算的精度写准了（和高德官方相差不到 1 米，不是 0.1 米）；§15.2.1 的寄语代码改了一处（预报有雨但概率很低时，不再说「多半有雨」）。
> v2.4.5 改了什么：M13（旅伴寄语）由 Claude 实施，实施时定下来的细节记在新增的 **§15.2.5**。别的都没动。
> v2.4.4 改了什么：M10（我的足迹）由 Claude 实施，实施时定下来的细节记在新增的 **§14.2.9**；§14.2.7 里「搜不到 start 这个键」那一条的意思写清楚了。别的都没动。
> v2.4.3 改了什么：M3（接力明信片）由 Claude 实施，实施时定下来的细节记在新增的 **§7.9**；别的都没动。
> v2.3 改了什么：新增 **§14 第三批功能（M9 快排 / 精排、M10 我的足迹、M11 比一比）**；§10 的先后顺序改了（M9 提到 M2 后面）；规则 4 为 M9 开了一个例外；§2.4 的 `done` / `status` 多了字段；§11 为足迹海报开了一个例外。
> v2.3.1 改了什么：足迹页（§14.2.6）按用户给的参考图改成**深色地图 + 发光飞线**，新增照抄文件 `flymap.js`；海报改成用这张地图当底（`poster.js` 换了新版）；M10 验收第 2、6、7 条随之更新。别的都没动。
> v2.3.2 改了什么：新增 **§14.4 M9 补丁**（模型断流自动重试、快排排好就收工并由程序写收尾句、报错说中文、两个模型可以配成同一个）。§14 的总原则随之改了一条：快排和精排的区别是「模型 + 收不收工」，不再是「只换模型」。
> v2.4 改了什么：新增 **§15 第四批功能（M12 人群场景「和谁去？」、M13 旅伴寄语）**；§10 的先后顺序改了，**M5（现场大屏）和 M8（规划控）挪到路线图**；§12.4「就在附近」加了「轻松逛 2 小时」；§13 路线图加了成就段位、完整捏脸。
> v2.1 改了什么：规则 4（模型由用户定）、规则 8（真实对话额度放宽）、§2.7 第 8 条（本机代理）、新增 §4.11（工具防呆，属于 M0）。
> v2.2 改了什么：答复 M1 的两个疑问（§5.2 新增 `list_all_guides`；§5.3 隐藏出发点时一并去掉第一站的 `along`）；新增 **§12 第二批功能（M6–M8）**、§13 路线图、附录 D；§10 给出全部里程碑的先后顺序和截止线。

---

## 0. 先读这 14 条规则

1. **严格照这份说明做。** 文件名、接口路径、字段名、界面文字，写了什么就是什么。不要"顺手优化"没让你改的地方。
2. **有疑问就停。** 说明里有矛盾、做不到、或者含糊的地方：不要猜。把问题写进 `docs/PROGRESS.md` 的「疑问」一节，停下来问用户。
3. **按里程碑做（§10）。** 一个里程碑做完 → 跑验收 → 更新 `docs/PROGRESS.md` → 用简单中文告诉用户做了什么，问「要存成一个版本吗」→ **用户同意后**才 `git commit` 一次 → 再做下一个。本说明里凡是写「提交」的地方，都是这个意思：先问，同意了再提交。M1、M3、M5 做完后还要请用户亲手试一遍（验收）再继续。
4. **不许动的东西：**
   - 端口 **8000** 上的任何进程（那是用户另一个项目「求职小助手」）。不占用、不停止、不 kill。
   - 上一级文件夹 `../` 里的任何文件（只允许 `share.sh` 已有的那一处读取 `../tools/cloudflared`）。
   - `.env` 里的密钥：不打印、不写进代码、不写进日志、不提交。
   - 模型配置：用哪个模型**由用户决定**（2026-11-10 起用户改用比赛平台，`MODEL_PROVIDER=contest`）。你不要自己换模型、不要改 `app/model_config.py` 的连接逻辑（**唯一的例外**：M9 按 §14.1.3 原样加入 `pick_model_callback`，`build_model()` 不动；`.env` 里的 `CONTEST_MODEL_FAST`、`SPEED_DEFAULT` 由 Claude 加，你不要改）；用户让你换时，只改 `.env` 里的 `CONTEST_MODEL`。
   - 不要运行 `cloudflared`，不要运行 `./share.sh`（由用户自己跑）。不要 `git push`。
5. **不引入新框架。** 前端是纯 HTML/CSS/JS，没有构建步骤（这台电脑没装 Node）。不许加 npm、React、Vue、Tailwind、任何 CDN 脚本（唯一的外部脚本是高德 `webapi.amap.com`）。Python 新依赖只允许本说明点名的；要加别的先问。
6. **数据必须是真的。** 地点、评分、人均、营业时间只能来自高德接口；活动只能来自活动库。不许手写假数据，不许爬大众点评 / 小红书 / 任何需要登录的网站，不许照搬别人写的攻略文字。
7. **不破坏已有功能。** 每个里程碑结束时，§2.6 的测试命令必须全过，§10 的「回归检查」必须全过。
8. **省额度，但别被额度卡住。** 自动化测试（pytest）不许调大模型。需要在网页上真实验证时：**一次真实对话 = 用户发一条消息、等智能体答完**；用比赛平台（`MODEL_PROVIDER=contest`，额度充足）时每个里程碑最多 **15 次**，足够跑完 §10.1 回归和该里程碑的手动验收；用 DeepSeek 时最多 5 次。修了问题需要复验，在这个上限内直接复验，不用再问。`scripts/benchmark.py` 每个里程碑最多跑 1 次，不要放进循环。高德搜索每月约 5000 次，不要写会大量搜索的循环。
9. **用户是编程初学者，写中文。** 汇报用简单中文，少用术语；界面文字全部中文。
10. **代码注释写中文**，说明"为什么"，不要复述代码。
11. **隐私优先。** 任何对外公开的数据里不能有 `user_id`、`session_id`、IP。公开攻略默认不带用户的出发点（§5.4）。
12. **提交信息格式：** 第一行 `第 7 步·Mx：<做了什么>`，空一行，再列要点。只提交你改的文件。
13. **开工前先看 `git status`。** 必须是干净的（没有未提交的改动）。不干净就停下来告诉用户，不要自己提交别人的改动。
14. **用户写的文字一律当作不可信。** 标题、称呼、留言、推荐语插进网页时必须经过 `esc()` 或用 `textContent`；后台必须过 `clean_text()`（§4.4）。

---

## 1. 背景

「旅行管家」是参加 **2026 虹桥国际科技周黑客松 · AI+Agent 赛道** 的作品。

- 作品提交截止 **11 月 18 日 22:00**；现场 **11 月 21 日**（国家会展中心，上海）。
- 评分方式：现场观众在展位前打分，前 30% 进路演。所以要 **30 秒看懂、扫码就能玩、玩完想发给朋友**。
- 现场在中国大陆：演示链路不依赖代理（模型用 DeepSeek，地图用高德）。
- 底层按谷歌 Build with Gemini 手册的架构：ADK 智能体 + 工具 + 记忆 + FastAPI 代理前端。

一句话定位：**做攻略很烦。说一句话，几秒钟看到当天行程的时间线和地图，都是真实地点，想改哪里点一下。**

这次 v2 要加的，是让它**更好玩、更容易传开**：不想打字的人能随机抽一份或挑一份现成攻略；排好以后像看短片一样预演一遍；玩过的人能把攻略存下来给后来的人，还能把"最后一站"当明信片寄给朋友或留给下一位。

---

## 2. 现状速览（动手前必须读懂）

### 2.1 架构

```
手机/电脑浏览器
   │  只和网页后台说话（同一个网址）
   ▼
frontend/main.py  （FastAPI，端口 8091）── 静态网页 frontend/static/
   │  转发对话到智能体，把 ADK 事件翻译成网页用的 SSE 消息
   ▼
ADK 智能体服务器 （端口 8080，命令 agents-cli playground，底层是 adk web .）
   │  app/agent.py：指令 + 工具
   ▼
app/tools/*.py ──► 高德 Web 服务 / Open-Meteo / 活动库
        │
        └──► data/travel.db（SQLite，不进 git）
```

两个进程（8091 和 8080）读写**同一个** `data/travel.db`。

### 2.2 文件表

| 路径 | 作用 |
| --- | --- |
| `app/agent.py` | 智能体：`INSTRUCTION`（指令模板）、`build_instruction()`、`root_agent`、两个小工具 `get_current_time`、`update_trip_request` |
| `app/model_config.py` | 模型开关（**不要改**） |
| `app/tools/amap.py` | 高德：`search_places`、`plan_route`、`resolve_place`、`route_between`；全局限速每秒 3 次 + 缓存 |
| `app/tools/weather.py` | `get_weather` |
| `app/tools/events.py` | `find_events`（活动库 + GDG 上海） |
| `app/tools/itinerary.py` | `save_itinerary`：模型给各站，程序算时间表、查营业冲突、存行程 |
| `app/tools/along.py` | `find_along_route`：顺路找店 |
| `app/tools/memory.py` | 长期记忆：`remember_preferences`、`forget_preferences`、`load_profile_callback` |
| `app/storage.py` | SQLite：`api_cache`、`places`、`events`、`itineraries`、`profiles` |
| `frontend/main.py` | 网页后台：`/`、`/share`、`/api/config`、`/api/session`、`/api/session/{u}/{s}`、`/api/chat` |
| `frontend/static/index.html` | 整个网页（HTML + CSS + JS 都在这一个文件里，约 660 行） |
| `seed/events_techweek_2026.json` | 活动库数据 |
| `scripts/` | `build_techweek_events.py`、`benchmark.py`、`warmup.py` |
| `tests/unit`、`tests/integration` | 测试（integration 会真的调高德，不调大模型） |
| `start.sh` / `share.sh` | 一键启动 / 一键分享（share.sh 由用户跑） |
| `AGENTS.md` | 给编程助手的项目规则（先读它） |

### 2.3 行程数据长什么样（`itinerary`，网页就是照它画的）

由 `save_itinerary` 生成，存在会话状态 `state["itinerary"]` 和表 `itineraries`。**空的字段不会出现。**

```jsonc
{
  "id": "<session_id 前 12 位>-2026-11-21",
  "title": "黑客松路演 + 外滩本帮菜夜景",
  "date": "2026-11-21", "weekday": "周六", "city": "上海", "transport": "auto",
  "weather": {"date": "2026-11-21", "weather": "晴", "temp": "4~13°C", "rain_chance": "8%", "rainy": false},
  "start": {"name": "国家会展中心(上海)", "location": "121.302183,31.189991", "time": "13:00"},
  "stops": [
    {
      "index": 1, "kind": "place",            // place | event | unknown
      "id": "B0FFM1PZPC",                     // 高德地点 id 或活动 id
      "name": "星巴克(国家会展中心1F店)", "icon": "☕", "category": "咖啡厅",
      "start": "13:05", "end": "13:45", "stay_min": 40, "wait_min": 0,
      "note": "先来杯咖啡", "rating": 4.3, "cost_per_person": 30.0,
      "hours": "08:00-18:00", "address": "...", "location": "121.302478,31.190618",
      "photo": "http://...", "access": "（活动才有）",
      "links": {"高德地图": "https://uri.amap.com/...", "小红书": "...", "大众点评": "..."},
      "travel": {                              // 从上一站（或出发点）到这一站
        "from": "...", "to": "...", "mode": "步行",   // 步行 | 公共交通 | 打车 | 骑行
        "distance_m": 268, "duration_min": 4, "steps": ["步行 232 米", "地铁2号线（A → B，8 站）"],
        "fee_yuan": 5.0, "nav_link": "https://uri.amap.com/navigation?...",
        "path": [{"mode": "walk", "points": "121.30,31.19;121.31,31.19"},      // walk|subway|bus|drive|ride
                 {"mode": "subway", "name": "地铁2号线", "points": "..."}],
        "source": "高德地图"
      },
      "warnings": ["17:00 才开门"],
      "along": {"咖啡": [{"id": "...", "name": "...", "icon": "☕", "rating": 4.4, "cost_per_person": 26,
                          "location": "lng,lat", "detour_m": 9, "links": {...}}]}
    }
  ],
  "end_time": "18:05", "total_travel_min": 73, "spend_per_person": 141.0
}
```

### 2.4 会话状态和 SSE 消息

会话状态（ADK session state）里的键：`ui`（网页建会话时设为 `"web"`）、`trip_request`、`itinerary`、`itinerary_days`、`user:profile`（跨会话的长期偏好）。

`POST /api/chat` 返回 SSE，每行 `data: {json}`，`type` 有：

| type | 字段 | 含义 |
| --- | --- | --- |
| `status` | `text` | 智能体正在调哪个工具（中文） |
| `text` | `text`, `partial` | 智能体说的话（`partial=true` 是流式片段） |
| `trip_request` | `data` | 需求卡更新了 |
| `itinerary` | `data` | 行程更新了（网页据此重画） |
| `profile` | `data` | 长期偏好更新了 |
| `session_lost` | — | 会话没了，网页要新开一个再发 |
| `error` | `text` | 出错 |
| `done` | — | 结束 |

v2.3（M9 起，见 §14.1.5）：会话状态多一个键 `speed`（`fast` / `fine`，每条消息由网页后台用 `stateDelta` 带进来）；`status` 多了 `tool`、`call_id`；`done` 多了 `ok`、`seconds`、`itinerary_seconds`、`tool_calls`、`searches`、`stops`、`warnings`、`along`，开了双模式时还有 `speed`、`model`。

### 2.5 怎么运行

```bash
cd "/Users/b1990d/Desktop/量子🧠/ai/agent/旅行agent"
export PATH="$HOME/.local/bin:$HOME/Library/Python/3.13/bin:$PATH"   # uv 和 agents-cli 不在默认 PATH
./start.sh          # 同时启动 8080（智能体 + 调试台）和 8091（网页）；Ctrl+C 停止
```

- 网页：http://127.0.0.1:8091　调试台：http://127.0.0.1:8080
- 环境：macOS，Python 3.13，没有 Node、没有 gcloud、没有 ffmpeg。
- 网络：能直连 `restapi.amap.com`、`webapi.amap.com`、`api.deepseek.com`、`api.open-meteo.com`、PyPI；GitHub 慢。

### 2.6 怎么测试（每个里程碑结束都要全过）

```bash
uv run pytest tests/unit tests/integration -q -k "not test_agent_stream and not e2e"
```

目前是 **16 passed**。被排除的两个是脚手架自带的、会真的调大模型的测试，不用管。

### 2.7 踩过的坑（别再踩）

1. **改了 `app/tools/` 或 `app/storage.py` 后必须重启 8080。** 调试台的自动重载只重载 `app/agent.py`。重启时只 kill **你自己启动的** 8080 进程。
2. `import litellm` 会去 GitHub 下载价格表，国内会卡住 → 环境变量 `LITELLM_LOCAL_MODEL_COST_MAP=True`（`.env` 和 `model_config.py` 里已设，别删）。
3. 高德个人开发者并发太高会报 `CUQPS_HAS_EXCEEDED_THE_LIMIT`。**所有高德请求必须走 `app/tools/amap.py` 的 `_get()`**（它会排队和重试）。不要自己另写 httpx 调高德。
4. 高德的 `opentime_today` 是"查询当天"的营业时间。算某一天的营业时间用 `open_week`（`itinerary.py` 里的 `_hours_for_day` 已处理）。
5. 这台 Mac 合盖会休眠，后台进程会停住，看起来像卡死。
6. 手机上地图在隐藏的标签页里创建，切过去要 `map.resize()` + `setFitView`（`fitMap()` 已处理，新代码要沿用）。
7. `app/__init__.py` 现在会在导入时加载整个智能体（ADK + LiteLLM，要几秒，还要求有密钥）。M0 会把它改成懒加载（§4.1），之后网页后台才能 `from app import storage`。
8. 这台电脑设了系统代理（环境变量 `HTTP_PROXY` / `HTTPS_PROXY`）。httpx 默认会把发往 `127.0.0.1:8080` 的请求也交给代理，有时返回 502。**凡是访问智能体服务器（`AGENT_URL`）的 httpx 客户端，在 `AGENT_URL` 是本机地址（`127.0.0.1` / `localhost`）时一律加 `trust_env=False`**。在 `frontend/agent_client.py` 里提供一个 `agent_http_client(**kwargs) -> httpx.AsyncClient` 统一处理，`main.py` 里建会话、转发对话都用它。这样就不需要在启动命令前加 `NO_PROXY`。访问高德、天气、模型接口的客户端不变（它们要走代理的照常走）。
9. **模型偶尔会用错工具的参数名**（同一句话有时对、有时错）。工具必须防呆，见 §4.11。

---

## 3. 这次做什么

| 编号 | 功能 | 一句话 | 优先级 | 里程碑 |
| --- | --- | --- | --- | --- |
| F1 | 攻略库 | 行程能存成「攻略」；有编辑精选、达人、大家的攻略；别人能「照着玩」 | 必须 | M1 + M2 |
| F2 | 随机来一份 | 不想打字：点 🎲 抽一个主题，智能体现场排 | 必须 | M2 |
| F3 | 最后一站 · 接力明信片 | 把行程里最想推荐的一站寄给朋友，或留给下一位来的人；一站传一站 | 必须 | M3 |
| F4 | 行程预演 | 排好后自动播一段十几秒的"一镜到底"：镜头沿真实路线飞，一站站弹出卡片 | 必须 | M4（等确认） |
| F5 | 现场大屏 | 展位大屏幕实时滚动：谁刚留了哪一站、接力传了多少站 | 加分 | M5 |
| F6–F11 | 第二批（v2.2） | 加到日历、三档预算和花费明细、产品名集中、就在附近、全国可用、规划控体检 | 见 §12 | M6–M8 |

### 3.1 用户故事（验收时就照这些走）

- **A 懒得打字的观众**：扫码打开 → 看到「🎲 随机来一份」和一排攻略卡片 → 点 🎲 → 抽到「外滩夜景」→ 十几秒后行程出来 → 自动播预演。
- **B 想抄作业的人**：点一张精选攻略 → 右边直接显示这份攻略的时间线和地图 → 点「▶ 预演」看一遍 → 点「照着玩」→ 选日期 → 得到按自己日期重新算好的行程（营业时间、路线都重算）→ 再改。
- **C 玩得开心的人**：排好行程 → 点「存成攻略」→ 起个名、留个称呼、写一句推荐 → 选「只发给朋友」或「公开给所有人参考」→ 拿到链接和二维码。
- **D 想分享的人**：行程最后有一张虚线卡片「🍫 最后一站，留给谁？」→ 点「寄给朋友」→ 选一站、写一句话 → 得到一张明信片（链接 + 二维码）→ 发给朋友。
- **E 收到明信片的朋友**：打开链接 → 一个信封："小鱼 把 TA 的最后一站留给了你" → 点「拆开」→ 看到那一站和留言、"这份心意已经传了 3 站" → 点「围绕这一站，帮我排一天」→ 得到自己的行程（那一站已排进去）→ 自己也可以再寄出去（第 4 站）。
- **F 现场下一位观众**：第一次打开（没有任何链接）→ 也收到一个信封："上一位旅行者给你留了一站"。

### 3.2 接力玩法的出处（理解设计意图用）

Milka 巧克力 2013 年的「最后一块」（Le Dernier Carré）活动：每块巧克力故意少一小块，包装里有个码，上网可以选「把这一块要回来自己吃」或「附一句话寄给别人」。结果 50 多万块被寄了出去。它好在四点：**故意留一个缺口引起好奇、给你选择权、送出去带一句自己的话、收到的人自然想接着送**。

我们对应的设计：行程末尾永远有一个虚线的「最后一站 · 留白」卡片（缺口）；两个选择「让管家给我补一站惊喜」/「送给别人」；送出时写一句话；收到的人围绕这一站排自己的行程，再把自己的最后一站送给下一个人。

---

## 4. M0：准备和重构（不改变任何现有行为）

### 4.1 `app/__init__.py` 改成懒加载

整个文件替换成（已验证：ADK 加载器照常工作，`from app import storage` 只要 0.02 秒）：

```python
"""旅行管家智能体包。智能体本体在 app/agent.py。

这里用"懒加载"：只有真的要用 app.app / app.root_agent 时才去加载 ADK 和模型。
这样网页后台（frontend/）可以 `from app import storage` 而不用把整个智能体加载进来。
"""


def __getattr__(name: str):
    if name in ("app", "root_agent"):
        from . import agent

        return getattr(agent, name)
    raise AttributeError(f"module 'app' has no attribute {name!r}")


__all__ = ["app", "root_agent"]
```

约束：`frontend/` 里**只允许**导入 `app.storage`、`app.textsafe`、`app.guides`、`app.ids`，以及 M6 新增的 `app.calendar_export`（它们都不许 import ADK、litellm、`app.agent`、`app.tools`）。

### 4.2 `app/storage.py`

1. `_connect()` 改为：`sqlite3.connect(DB_PATH, timeout=10)`，建表前执行 `PRAGMA journal_mode=WAL` 和 `PRAGMA busy_timeout=5000`（两个进程同时读写）。
2. `SCHEMA` 里追加 §5.1 和 §7.1 的表（`guides`、`postcards`）。
3. 新增函数见 §5.2、§7.2。

### 4.3 新文件 `app/ids.py`

```python
import secrets

ALPHABET = "23456789abcdefghjkmnpqrstuvwxyz"  # 去掉了 0 1 i l o，手抄不容易错


def new_id(prefix: str = "", length: int = 7) -> str:
    return prefix + "".join(secrets.choice(ALPHABET) for _ in range(length))
```

### 4.4 新文件 `app/textsafe.py`（用户写的文字都要过这一关）

```python
def clean_text(text: str, *, max_len: int, min_len: int = 0, field: str = "内容") -> str:
    """清洗并检查用户输入的短文字。不合格就 raise ValueError("给用户看的中文原因")。"""
```

规则（按顺序）：

1. 不是 `str` → `ValueError(f"{field}格式不对")`。
2. 去掉控制字符（`\x00-\x1f`、`\x7f`）和零宽字符（`​-‏`、`﻿`）；连续空白压成一个空格；首尾去空格。
3. 去掉 `<`、`>`（防止拼进 HTML）。
4. 长度（按字符数）< `min_len` → `ValueError(f"{field}太短了")`；> `max_len` → `ValueError(f"{field}最多 {max_len} 个字")`。
5. 命中下面任意一条 → `ValueError(f"{field}里不能留联系方式或链接")`：
   - 正则 `https?://|www\.|\.com|\.cn|\.net`（忽略大小写）
   - 连续 7 位以上数字（中间允许空格或 `-`）：`(\d[\s-]?){7,}`
   - 关键词（忽略大小写）：`微信`、`vx`、`v信`、`weixin`、`wechat`、`qq`、`加我`、`私聊`、`扫码`、`二维码`、`电话`、`手机号`
6. 命中 `seed/blocklist.txt` 里的任何一个词（每行一个，`#` 开头是注释；文件不存在就跳过）→ `ValueError(f"{field}里有不合适的词")`。

M0 里创建 `seed/blocklist.txt`，只放一行注释 `# 每行一个不允许出现的词`（词表由用户自己加）。

### 4.5 新文件 `frontend/agent_client.py`

```python
async def get_session_state(user_id: str, session_id: str) -> dict | None:
    """向智能体服务器要这个会话的状态。会话不存在返回 None；服务器连不上 raise httpx.HTTPError。"""
```

实现：`GET {AGENT_URL}/apps/{APP_NAME}/users/{user_id}/sessions/{session_id}`，200 → 返回 `resp.json().get("state") or {}`，404 → `None`。`AGENT_URL`、`APP_NAME` 从 `frontend/main.py` 挪到这个文件，`main.py` 改成从这里导入。**之后所有"读会话里的行程"都通过它**（测试里可以 monkeypatch 它）。

### 4.6 `app/tools/itinerary.py` 拆出两个函数（行为不变）

把 `save_itinerary` 的函数体拆成：

```python
async def compute_itinerary(
    *, date: str, start_time: str, start_point: str | dict, stops: list, city: str = "上海",
    transport: str = "auto", title: str = "", itinerary_id: str,
) -> dict:
    """纯计算：返回 itinerary 字典；出发信息不对或 stops 为空时返回 {"error": "..."}。不碰会话、不写库。
    start_point 可以是字符串（地点名 / 地点 id / "经度,纬度"），也可以是 {"name": ..., "location": "lng,lat"}（直接用）。"""

def commit_itinerary(tool_context, itinerary: dict) -> dict:
    """把算好的行程写进数据库和会话状态，返回给模型看的结果（就是现在 save_itinerary 末尾那段）。"""
```

`save_itinerary` 变成：算 `itinerary_id` → `compute_itinerary(...)` → 有 `error` 直接返回 → `commit_itinerary(...)`。函数签名、docstring、返回值**一个字都不变**（模型是照 docstring 调用的）。

### 4.7 前端拆文件（纯搬运，不改逻辑）

`frontend/static/index.html` 拆成：

| 文件 | 内容 |
| --- | --- |
| `index.html` | 只剩 HTML 结构；`<head>` 里 `<link rel="stylesheet" href="/static/app.css">`；`</body>` 前按顺序 `<script src="/static/app.js"></script>` |
| `app.css` | 原 `<style>` 里的全部内容 |
| `app.js` | 原 `<script>` 里的全部内容，一字不改 |

都用**普通脚本**（不要 `type="module"`）：后面新增的脚本要直接用 `app.js` 里的全局变量和函数（`$`、`esc`、`api`、`send`、`map`、`itinerary`、`renderItinerary`、`drawMap`、`fitMap`、`setTab`、`isMobile`、`userId`、`sessionId`、`lnglat`、`pin`、`LINE_STYLE` 等）。

之后新增的脚本（各自一个文件，按这个顺序加在 `app.js` 后面）：`guides.js`（M2）、`postcard.js`（M3）、`preview.js`（M4）。新样式一律追加到 `app.css` 末尾，用注释分段。

### 4.8 `frontend/main.py` 小改

1. 加一个中间件：路径是 `/`、`/g/…`、`/p/…` 或以 `/static/` 开头的响应，加响应头 `Cache-Control: no-cache`（手机浏览器缓存太狠，改了代码看不到）。
2. 现有限速函数 `_check_rate` 保留。新增通用的每日配额：

```python
def _check_quota(request: Request, bucket: str, per_day: int) -> None:
    """同一个人（按 _client_key）每天在某个桶里最多 per_day 次，超了 raise HTTPException(429, "今天这个操作次数用完了，明天再来吧")。"""
```

内存里记就行（进程重启清零），跨天清零。

3. 新增两个页面路由，都返回同一个 `static/index.html`（由前端 JS 看地址决定显示什么）：`GET /g/{guide_id}`、`GET /p/{code}`。
4. 新增 `GET /api/qr?path=...`：只接受以 `/g/` 或 `/p/` 开头、或等于 `/` 的 `path`（否则 400），返回 `segno` 生成的 SVG（`media_type="image/svg+xml"`），内容是 `_public_url(request) + path`。

### 4.9 营业时间解析的一个小修（`app/tools/itinerary.py` 的 `parse_week_hours`）

高德有些地点的营业时间用的是短横线「–」（U+2013），例如上海博物馆东馆：`全年 周一, 周三–周日 10:00–18:00开放 最晚进入17:00；全年 周二 全天不开放`。现在的代码只替换了 `～ ~ — －`，这种会解析不出来。

改法：在函数开头的那串 `.replace(...)` 里，把 `–`（U+2013）也替换成 `-`。别的逻辑不动。

在 `tests/unit/test_hours.py` 加一个测试：上面那串文字解析后，周二（下标 1）不在结果里，周三（下标 2）是 `[(600, 1080)]`。

### 4.10 M0 验收

- [ ] §2.6 测试全过（原来 16 个 + 新加的，含 §4.11 的 `test_tool_guard.py`）。
- [ ] §4.11 第 (6) 条的网页复验通过。
- [ ] 启动命令不加 `NO_PROXY` 也能正常对话（§2.7 第 8 条）。
- [ ] 新增 `tests/unit/test_textsafe.py`：覆盖规则 2–6（每条至少一个通过、一个不通过的例子）。
- [ ] `python -c "import time,sys; t=time.time(); from app import storage; print(time.time()-t < 1, 'google.adk' in sys.modules)"` 打印 `True False`。
- [ ] `./start.sh` 后网页和拆分前**看起来、用起来完全一样**：跑一遍 §10.1 回归检查。
- [ ] `curl -sI http://127.0.0.1:8091/static/app.js | grep -i cache-control` 有 `no-cache`。
- [ ] `curl -s "http://127.0.0.1:8091/api/qr?path=/"` 返回 SVG；`path=https://evil.com` 返回 400。

### 4.11 工具防呆（v2.1 新增，属于 M0）

**背景（都是实测到的）**：模型偶尔会用错参数名，同一句话有时对、有时错，换哪个模型都可能发生。

- `remember_preferences` 被传了 `dietary=["不吃辣"]`（没有这个参数）→ 什么都没存，工具返回 `{"remembered": {}}`，模型却回复"已记住"。
- `save_itinerary` 的 `stops` 里有一项没有 `ref` → pydantic 报错 → 异常一路抛出，整轮对话崩溃。

**原则：工具永远不崩溃、不空转。参数不对就返回一条"该怎么改"的 `error`，让模型自己改了重试。**

**(1) `app/tools/itinerary.py`：新增 `normalize_stops`**

```python
def normalize_stops(stops) -> tuple[list[Stop], str]:
    """把模型传来的 stops 整理成 Stop 列表。返回 (列表, "")；不合格时返回 ([], "给模型看的中文原因")。绝不抛异常。"""
```

规则：

- `stops` 不是列表或为空 → `"stops 不能为空，要一个列表"`。
- 每一项：已经是 `Stop` → 原样；是字符串 → `Stop(ref=那个字符串)`；是字典 → 先按下表把别名换成正式名（正式名已存在时不覆盖），再建 `Stop`；其它类型 → 报错。

  | 正式名 | 也接受的别名 |
  | --- | --- |
  | `ref` | `id`、`place_id`、`poi_id`、`event_id`、`name`、`place`、`title` |
  | `stay_min` | `stay`、`duration`、`duration_min`、`minutes` |
  | `note` | `notes`、`tip`、`reason` |
  | `start_at` | `start`、`start_time`、`time` |

- `stay_min` 转成整数：`"60"`、`60.0` 都算 60；转不了就当 0（用默认时长）。
- 整理后 `ref` 为空 → `'stops 第 {n} 项缺少 ref。每一项都要有 ref（search_places / find_events 返回的 id），例如 {"ref": "B0FFF9ZV3V", "stay_min": 60, "note": "一句话亮点"}'`（`n` 从 1 开始）。
- 建 `Stop` 时的任何异常都接住，换成上面这种带例子的中文原因。

`compute_itinerary` 改成**第一步**就调用 `normalize_stops`（在解析出发点、访问高德之前），有原因就 `return {"error": 原因}`。

**(2) `app/tools/memory.py`：`remember_preferences` 不许空存**

- `interests` 如果收到的是字符串（比如 `"咖啡、看展"`），按 `、` `，` `,` 和空白拆成列表。
- 所有参数都没有内容时：**不写状态、不写数据库**，返回：
  ```python
  {"error": '没有收到任何偏好内容。请把内容放进这些参数之一：interests（列表）、food、budget、pace、transport、walking、avoid、notes。例如 food="不吃辣"',
   "remembered": <现在已经记住的偏好，格式和成功时一样>}
  ```
- docstring 的 `Args:` 上面加一行（模型是照 docstring 调用的）：`参数名只有下面 8 个，不要自己造别的名字（比如饮食忌口用 food，不是 dietary）。`

**(3) 所有工具最外层兜底**

这 11 个工具函数的函数体最外层都包一层 `try / except Exception`：`get_current_time`、`update_trip_request`、`get_weather`、`search_places`、`find_events`、`save_itinerary`、`use_guide`（M1 加）、`find_along_route`、`plan_route`、`remember_preferences`、`forget_preferences`。

接住后：`logging.getLogger(__name__).exception("工具 %s 出错", 工具名)`（服务器日志里要能看到完整报错），返回 `{"error": "这一步内部出错了，请换个说法再试一次"}`。原有的针对性 `except`（高德报错等）保留在里面。不要用装饰器包（ADK 靠函数签名和 docstring 生成工具说明，直接写在函数体里最稳）。

**(4) `app/agent.py` 的 `INSTRUCTION` 末尾（类型图标那一行之前）加第 16 条，原文照抄**

```
16. 工具返回里有 error 时：按 error 说的改正参数，马上再调用一次（同一个工具最多重试 2 次）；还不行就如实告诉用户哪一步没成功，不要假装成功。
    只有工具结果里确实有内容（比如 remembered 不为空、有 itinerary_id），才能说"已记住""排好了"。
```

**(5) 测试（不联网、不调模型），新文件 `tests/unit/test_tool_guard.py`**

- `normalize_stops`：别名都能换对；字符串项；`stay_min` 的各种写法；缺 `ref` 时返回的原因里包含"第 2 项"和"例如"；传 `None`、传字典、传 `[123]` 都不抛异常。
- `compute_itinerary(stops=[{"note": "x"}], ...)` 直接返回带 `error` 的字典，**没有发起任何网络请求**（把 `resolve_place` monkeypatch 成一调用就 `raise AssertionError`）。
- `remember_preferences(ctx)` 什么都不传：返回里有 `error`；`ctx.state` 里没有新增 `user:profile`；数据库里没有这个用户的记录。
- `remember_preferences(ctx, interests="咖啡、看展")` → `["咖啡", "看展"]`。
- 把 `search_places` 内部要用的 `_get` monkeypatch 成抛 `RuntimeError`：`search_places(...)` 返回带 `error` 的字典而不是抛异常。

**(6) 复验**

改完重启 8080，在网页上按 §10.1 第 4 条重做：「我不吃辣」→ 紫色条出现 →「新行程」→「欢迎回来」→ 点「忘掉」→ 紫色条消失。模型某一次又用错参数没关系，只要它看到 `error` 后自己重试并最终存上，就算通过；在调试台的 Traces 里确认一下。

---

## 5. F1：攻略库

### 5.1 表 `guides`

```sql
CREATE TABLE IF NOT EXISTS guides (
    id TEXT PRIMARY KEY,                 -- 用户发布的：'g' + new_id 7 位；编辑精选：'ge-' + 英文短名
    kind TEXT NOT NULL,                  -- editor（编辑精选）| creator（达人）| user（大家的）
    visibility TEXT NOT NULL,            -- public（进列表）| link（只有拿到链接的人能看）
    title TEXT NOT NULL,
    author_name TEXT NOT NULL,
    tagline TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',     -- JSON 数组
    cover TEXT,                          -- 封面图地址（取第一张有照片的站）
    stop_count INTEGER NOT NULL,
    duration_min INTEGER NOT NULL,       -- 从出发到结束一共多少分钟
    spend_per_person REAL NOT NULL DEFAULT 0,
    start_time TEXT NOT NULL,            -- HH:MM
    recipe TEXT NOT NULL,                -- JSON，见 5.3，"照着玩"时用它重新算
    itinerary TEXT NOT NULL,             -- JSON，发布时的行程快照，用来直接展示
    owner_user_id TEXT,                  -- 只用于"本人可删除"，永远不对外返回
    uses INTEGER NOT NULL DEFAULT 0,     -- 多少人照着玩过
    hidden INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL,
    updated REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS guides_list ON guides (visibility, hidden, kind);
```

### 5.2 `app/storage.py` 新增函数

```python
def save_guide(guide: dict) -> None            # 整条插入或替换（guide 的键就是列名；tags/recipe/itinerary 传 Python 对象，函数里转 JSON）
def get_guide(guide_id: str) -> dict | None    # 取一条（含 hidden 的也返回，由调用方判断）；JSON 列还原成对象
def list_guides(*, kinds: list[str] | None = None, tag: str = "", sort: str = "hot",
                limit: int = 30, ids: list[str] | None = None) -> list[dict]
    # ids 为 None：只返回 visibility='public' AND hidden=0；可按 kinds、tag 过滤
    # ids 不为 None：返回这些 id 里 hidden=0 的（不管 visibility，用于"我的 / 我收藏的"）
    # sort：hot = uses 降序、created 降序；new = created 降序
def bump_guide_uses(guide_id: str) -> None
def set_guide_flags(guide_id: str, *, hidden: bool | None = None, kind: str | None = None) -> bool
def delete_guide(guide_id: str, owner_user_id: str) -> bool   # 只有 owner 相同才删
def list_all_guides() -> list[dict]
    # v2.2 新增，**只给本地管理脚本 scripts/admin.py 用**：返回全部攻略（含 link 可见的、hidden 的），按 created 降序。
    # 不许被任何网页接口调用；`list_guides` 的签名和筛选规则不变。
def sync_seed_guides() -> None
    # 把 seed/guides_editor.json 里的攻略 upsert 进表：已存在的保留 uses 和 hidden，其它字段覆盖。
    # 每个进程第一次调用 list_guides / get_guide 时执行一次（参考现有的 _sync_events 写法）。
```

### 5.3 新文件 `app/guides.py`（纯函数，不 import ADK）

```python
TAGS = ["citywalk", "看展", "咖啡", "美食", "夜景", "拍照", "约会", "亲子", "科技", "小众"]

def make_guide(itinerary: dict, *, title: str, author_name: str, tagline: str, tags: list[str],
               visibility: str, show_start: bool, owner_user_id: str, kind: str = "user",
               guide_id: str | None = None) -> dict:
    """把一份行程变成一条 guides 记录（还没存库）。不合格 raise ValueError(中文原因)。"""

def guide_card(guide: dict) -> dict     # 列表用的精简版
def guide_public(guide: dict) -> dict   # 详情用的完整版
```

`make_guide` 的规则：

1. 取 `itinerary["stops"]` 里 `kind` 是 `place` 或 `event` 且有 `id` 的站；少于 2 个 → `ValueError("至少要有 2 站才能存成攻略")`。
2. `title`：`clean_text(max_len=24, min_len=2, field="标题")`；`author_name`：`clean_text(max_len=12, min_len=1, field="称呼")`；`tagline`：`clean_text(max_len=40, field="一句话推荐")`（可以为空）。
3. `tags`：只保留在 `TAGS` 里的，最多 3 个。`visibility` 必须是 `public` 或 `link`。
4. **出发点隐私**：
   - `show_start=False`（默认）：公开的出发点改成第一站。`public_start = {"name": f"{第一站名}附近", "location": 第一站坐标, "time": 第一站的 start}`；快照里第一站的 `travel` **和 `along`** 都删掉（`along` 是"从原出发点到第一站"沿路的店，带坐标，留着会暴露出发区域）；`total_travel_min` 减去第一段的 `duration_min`。有 `costs`（§12.2）时，第一段的车费也从 `costs` 里减掉并重算 `total`。
   - `show_start=True`：保持原样。
5. 快照 `itinerary`：深拷贝原行程，套用第 4 条，`id` 改成攻略 id，删除 `from_guide` 和 `plan_check` 键（如果有），删除每一站的 `asked`（§12.6，用户手写的原文不公开）。其余原样保留（第 2 站及之后的 `along` 保留；`show_start=True` 时第一站的也保留）。
6. `recipe`：
   ```jsonc
   {"start_point": {"name": "武康大楼附近", "location": "121.43,31.20"},   // 就是 public_start 去掉 time
    "start_time": "14:00", "transport": "auto",
    "stops": [{"ref": "<站的 id>", "name": "<站名>", "stay_min": 20, "note": "..."}]}
   ```
7. `cover`：第一张存在的 `stop.photo`，把开头的 `http://` 换成 `https://`；没有就 `None`。
8. `duration_min` = 快照的 `end_time` − `start.time`（分钟；`end_time` 可能带「次日 」前缀，要 +1440）。`stop_count`、`spend_per_person` 取快照的。
9. `id`：传了 `guide_id` 就用，否则 `new_id("g")`。`created = updated = time.time()`，`uses = 0`，`hidden = 0`。

`guide_card` 返回的键（**只有这些**）：`id, kind, title, author_name, tagline, tags, cover, stop_count, duration_min, spend_per_person, uses, created, stops_preview`。其中 `stops_preview` 是前 5 站的 `[{"icon": ..., "name": ...}]`。

`guide_public` = `guide_card` 的全部键 + `itinerary`（快照）+ `start_time`。**绝不能出现 `owner_user_id`、`recipe`、`visibility`。**

### 5.4 网页后台接口（`frontend/main.py`）

| 方法和路径 | 请求 | 返回 | 说明 |
| --- | --- | --- | --- |
| `GET /api/guides` | 查询参数：`kinds`（逗号分隔，可选）、`tag`、`sort`（hot/new，默认 hot）、`limit`（默认 30，最大 60）、`ids`（逗号分隔，可选，最多 30 个） | `{"guides": [guide_card...], "tags": TAGS}` | |
| `GET /api/guides/{id}` | — | `guide_public` | 不存在或 `hidden` → 404 `{"detail": "没有这份攻略"}`；`link` 可见的也能按 id 取到 |
| `POST /api/guides` | `{"user_id", "session_id", "title", "author_name", "tagline", "tags": [], "visibility": "public"\|"link", "show_start": false}` | `{"id", "url", "card": guide_card}` | 见下 |
| `DELETE /api/guides/{id}?user_id=...` | — | `{"ok": true}` | 不是本人 → 403 |

`POST /api/guides` 的流程：

1. `_check_id` 校验两个 id；`_check_quota(request, "guide", 5)`。
2. `state = await get_session_state(user_id, session_id)`；`None` 或没有 `state["itinerary"]` → 400 `"还没有行程，先排一份再存"`。
   **行程只从智能体服务器取，不接受浏览器传来的行程内容。**
3. `make_guide(...)`；`ValueError` → 422，`detail` 就是那句中文。
4. `storage.save_guide(g)`；返回的 `url` = `_public_url(request) + "/g/" + id`。

### 5.5 智能体新工具 `use_guide`（新文件 `app/tools/guides.py`）

```python
async def use_guide(
    tool_context: ToolContext,
    guide_id: str,
    date: str,
    start_time: str = "",
    start_point: str = "",
) -> dict:
    """照着一份现成的攻略排行程：按用户的日期重新算时间、路线和营业时间。
    用户消息里出现"攻略编号 xxx"并说要照着玩时调用，不要自己重新搜地点。

    Args:
        guide_id: 攻略编号，例如"ge-bund-night"或"g7k2m9qa"。
        date: 哪天，YYYY-MM-DD。
        start_time: 出发时间 HH:MM；用户没说就留空，用攻略原来的。
        start_point: 出发点；用户说"出发点按攻略"或没说就留空，用攻略原来的。

    Returns:
        itinerary_id、warnings（营业时间对不上等问题）、stops（各站的 ref / name / stay_min / note，
        之后用户要改，就在这个列表上改，再调用 save_itinerary）。
    """
```

实现：

1. `g = storage.get_guide(guide_id.strip())`；没有或 `hidden` → `{"error": "没有这份攻略"}`。
2. `recipe = g["recipe"]`；出发点 = `start_point.strip() or recipe["start_point"]`；出发时间 = `start_time.strip() or recipe["start_time"]`。
3. **先确认每一站在本机数据库里查得到**（`data/` 不进 git，换一台电脑或清过数据库后，配方里的地点编号会查不到）。对 `recipe["stops"]` 的每一站：
   - `storage.get_event(ref)` 或 `storage.get_place(ref)` 能查到 → 原样用。
   - 查不到 → `found = await search_places(站的 name, city=g["city"], limit=1)`；有结果就把这一站的 `ref` 换成结果的 `id`；没有结果就把 `ref` 换成站的 `name`（`compute_itinerary` 会把它标成"没找到这个地点"）。
   - 不要改数据库里存的配方，只改这一次用的副本。
4. `it = await compute_itinerary(date=..., start_time=..., start_point=..., stops=<上一步处理过的 stops>, city=g["city"], transport=recipe["transport"], title=g["title"], itinerary_id=f"{session_id[:12]}-{date}")`（`session_id` 用 `itinerary.py` 里的 `_session_ids(tool_context)` 取，和 `save_itinerary` 一样）；有 `error` 直接返回。
5. `it["from_guide"] = {"id": g["id"], "title": g["title"], "author_name": g["author_name"]}`。
6. `result = commit_itinerary(tool_context, it)`。
7. 计数：`used = list(tool_context.state.get("used_guides") or [])`；`guide_id` 不在里面才 `storage.bump_guide_uses()` 并追加，再写回 `tool_context.state["used_guides"]`（同一会话重复照着玩只算一次）。
8. `result["stops"] = <第 3 步处理过的 stops>`；`result["guide"] = f"《{g['title']}》by {g['author_name']}"`；返回。

注册：加进 `app/tools/__init__.py` 的导出和 `app/agent.py` 的 `tools=[...]`（放在 `save_itinerary` 后面）。`frontend/main.py` 的 `TOOL_STATUS` 加 `"use_guide": "照着攻略重新算时间"`。

`app/agent.py` 的 `INSTRUCTION`：工具清单里加一行，并在第 13 条后面加第 14 条（**原文照抄**）：

```
- use_guide：照着一份现成攻略排行程（按用户的日期重新算）
```

```
14. 攻略：用户消息里有"攻略编号 xxx"并说照着玩时，直接调用 use_guide（日期、出发时间、出发点照用户说的填；
    用户说"出发点按攻略"就不填 start_point），不要自己重新搜地点。有 warnings 按第 12 条修。
    回复 2–3 句：这是谁的攻略、按用户的日期有什么变化（比如某一站那天不开门已换掉）、问想改哪里。
    之后用户要改，在 use_guide 返回的 stops 上改，再调用 save_itinerary。
```

### 5.6 编辑精选攻略（seed）

1. 新文件 `seed/guide_recipes.json`：内容见 **附录 A**（原样写入）。
2. 新脚本 `scripts/build_guides.py`：把每条配方算成一份真实攻略，写到 `seed/guides_editor.json`（**提交进 git**）。
   - 参考日期：运行当天之后（含当天）最近的一个周六。
   - 每一站有两种写法：
     - **固定地点** `{"name": "武康大楼", "expect": "武康大楼", ...}`：`search_places(name, city=city, limit=1)`（它会顺便把地点存进 `places` 表）。结果的名字里**必须包含** `expect`，否则这条配方失败。固定地点不允许换。
     - **搜索位** `{"search": "咖啡", "near": "安福路", "radius_m": 1000, ...}`（`radius_m` 可省略，默认 1000）：`search_places(search, city=city, near=near, radius_m=radius_m, limit=8)` → 只留 `rating >= 4.3` 且有 `open_week` 的 → 按评分降序、`distance_m` 升序排成候选列表。一个候选都没有 → 这条配方失败。
   - 用 `compute_itinerary(...)` 算（`itinerary_id` 用攻略 id，每站的 `ref` 填地点 `id`）。
     - 搜索位那一站有 `warnings`（比如那个时间没开门）→ 换成候选列表里的下一个再算，最多试 5 个；都不行 → 这条配方失败。
     - 固定地点那一站有 `warnings` → 这条配方失败。
   - 再用 `make_guide(..., kind="editor", visibility="public", show_start=True, owner_user_id="", author_name="旅行管家编辑部", guide_id=配方里的 id)` 生成记录。
   - **失败就是失败**：打印是哪条、哪一站、为什么，然后以非零状态退出，**不要自动换别的地点凑数**，不要写出不完整的文件。把失败情况写进 `docs/PROGRESS.md` 问用户。
   - 成功时打印一张表：每份攻略的每一站「配方里写的 → 高德解析出的名字（评分）」，供人核对。
3. 运行一次脚本，核对打印的表（地点对不对得上），把 `seed/guides_editor.json` 提交。
4. 约 8 份攻略 × 约 5 站，会花约 60 次高德搜索额度，可以接受；不要反复跑。

### 5.7 管理脚本 `scripts/admin.py`（给用户在终端用）

```bash
uv run python scripts/admin.py guides list                 # 列出全部攻略：id、kind、可见性、hidden、uses、标题、作者
uv run python scripts/admin.py guides hide <id>            # 隐藏      / show <id> 取消隐藏
uv run python scripts/admin.py guides creator <id> on|off  # 标成 / 取消「达人」（kind 在 creator 和 user 之间切）
uv run python scripts/admin.py postcards list              # M3 加
uv run python scripts/admin.py postcards hide <code>       # M3 加   / show <code>
```

用标准库 `argparse`，只调 `app.storage` 的函数。`guides list` 用 §5.2 的 `list_all_guides()`；`postcards list` 用 `list_postcards(include_hidden=True)`。

### 5.8 M1 验收

- [ ] §2.6 原有测试全过。
- [ ] 新增 `tests/unit/test_guides.py`（不联网，用手写的小 itinerary 字典）：
  - `make_guide` 默认隐藏出发点：快照的 `start.name` 以「附近」结尾、第一站没有 `travel`、`total_travel_min` 减对了。
  - `show_start=True` 时原样保留。
  - 少于 2 站、标题太长、称呼里带手机号 → `ValueError`。
  - `guide_public` 的键里没有 `owner_user_id`、`recipe`、`visibility`。
  - `save_guide` → `get_guide` → `list_guides`（public 的在、link 的不在、hidden 的不在；`ids=` 能取到 link 的）→ `bump_guide_uses` → `delete_guide`（别人删不掉）。测试用临时数据库：`monkeypatch.setattr(storage, "DB_PATH", tmp_path / "t.db")`。
  - 注意：`storage` 里"种子数据同步过没有"的标记是模块级变量。写一个测试夹具（放 `tests/conftest.py`）：换临时数据库的同时把这些标记重置成未同步。临时库里会自动同步进 8 份编辑精选，断言列表时用 `kinds=["user"]` 过滤。
- [ ] 新增 `tests/integration/test_guides_api.py`（用 `fastapi.testclient.TestClient(frontend.main.app)`，monkeypatch `get_session_state` 返回一份手写行程，临时数据库）：发布 → 列表里有 → 详情能取 → 没行程时 400 → 带链接的称呼 422 → 第 6 次发布 429 → 删除。
- [ ] 新增 `tests/integration/test_use_guide.py`（真调高德，没配 key 跳过）：用 `seed/guides_editor.json` 里的 `ge-bund-night`，`use_guide(ctx, "ge-bund-night", date=<下一个周六>)` → 没有 `error`，`ctx.state["itinerary"]["from_guide"]["id"] == "ge-bund-night"`，站数和配方一致，`uses` 加了 1，同一会话再调一次不再加。
- [ ] `seed/guides_editor.json` 里有 8 份攻略，每份至少 3 站、没有 `warnings`。
- [ ] `curl -s http://127.0.0.1:8091/api/guides | python3 -m json.tool | head -40` 能看到 8 张卡片，且没有 `owner_user_id`。
- [ ] 提交：`第 7 步·M1：攻略库后端、use_guide、编辑精选攻略`。**停下来等用户验收。**

---

## 6. F1/F2 的前端（M2）：灵感页、看攻略、照着玩、存成攻略、随机

新文件 `frontend/static/guides.js`；样式追加到 `app.css`。

### 6.1 灵感页（没有行程时，右边的行程区显示它）

现在行程区为空时显示一个虚线框「行程会出现在这里…」。改成显示**灵感页**（`<div id="inspire">`，放在 `#timeline` 的位置；有行程时隐藏）。从上到下：

1. **随机按钮**（一整行的大按钮，主色）：`🎲 随机来一份` ，副文字 `不想打字？抽一个主题，我来排`。
2. **标题** `编辑精选`，下面一排横向滚动的攻略卡片（`kinds=editor`）。
3. **标题** `达人攻略`（`kinds=creator`；一张都没有时这一节整个不显示）。
4. **标题** `大家的攻略`，右边两个小按钮 `最热` / `最新`（切换 `sort`），下面是卡片网格（`kinds=user`）。一张都没有时显示一行灰字：`还没有人发布攻略。排好行程后点「存成攻略」，你就是第一个。`
5. **标题** `我的攻略和收藏`（只有本机 `localStorage` 里有记录时显示；用 `ids=` 取）。

**攻略卡片**（宽约 220px，圆角 14px）：封面图（没有封面就用主色浅底 + 第一站的图标放大）；标题（最多两行）；一行灰字 `{stop_count} 站 · 约 {小时数} 小时 · 人均 {spend} 元`（`spend_per_person` 为 0 时省略人均）；一行前 3 站 `☕ 星巴克 → 🎤 黑客松… → 🍜 外滩家宴`（超长省略）；底部左边 `by {author_name}`，右边 `{uses} 人照着玩`（`uses` 为 0 时不显示）；`kind=editor` 左上角贴标签 `编辑精选`，`kind=creator` 贴 `达人`。

顶栏（`header`）在「新行程」按钮左边加一个按钮 `灵感`：有行程时点它，把行程区切回灵感页（顶部出现一条 `← 回到我的行程`）；手机上同时切到「行程」标签页。

聊天区的欢迎语下面，在三个示例按钮**上方**加同一个 `🎲 随机来一份` 按钮（手机用户先看到的是聊天区）。

### 6.2 看一份攻略

点卡片（或直接打开 `/g/{id}`）：

1. `GET /api/guides/{id}`；404 → 提示 `这份攻略不存在或已被收回`，回到灵感页。
2. 把这个 id 记进 `localStorage` 的 `tg_saved_guides`（数组，去重，最多 30 个）。
3. 用**现有的** `renderItinerary` 把攻略的 `itinerary` 快照画在行程区和地图上，但进入**只读模式**：
   - 给 `renderItinerary(it, opts)` 加第二个参数 `opts = {readonly: false}`。`readonly: true` 时：不显示每站的「换一家 / 多待半小时 / 删掉」按钮、不显示「顺路看看」按钮、不显示 §7 的「最后一站」卡片。
   - 不能覆盖用户自己的行程。全局变量分工改成这样：
     - `itinerary`：只表示**我的行程**。`renderItinerary` 内部不要再给它赋值，改由调用方赋值（`send()` 里收到 `itinerary` 事件时、`restore()` 里）。
     - `shown`（新增）：**当前画在屏幕上的那份**（我的行程，或正在看的攻略的快照）。`renderItinerary` 开头执行 `shown = it`。
     - `viewingGuide`（新增）：正在看的攻略（`guide_public`），没有就是 `null`。
     - 凡是"点卡片 / 点地图标记 / 点顺路的店"这类**只看不改**的交互（`focusStop`、顺路列表的点击、`drawMap` 里刷新标记），一律改用 `shown`；凡是**修改行程**的按钮（换一家、多待半小时、删掉、顺路看看、最后一站）只在非只读模式下出现，用 `itinerary`。
4. 行程区顶部（`#head` 上方）加一条**攻略横幅**（`<div id="guide-bar">`）：
   - 左：`← 返回`（回到我的行程；没有行程就回灵感页）
   - 中：`《{title}》 by {author_name}`，下一行 `{tagline}`；再下一行灰字 `这是示例日期的安排。点「照着玩」按你的日期重新算。`
   - 右：两个按钮 `▶ 预演`（M4 之前先不显示这个按钮）和主按钮 `照着玩`。

### 6.3 照着玩

点「照着玩」→ 在横幅下方展开一个小表单（不是弹窗）：

| 控件 | 默认值 | 说明 |
| --- | --- | --- |
| 日期（`<input type="date">`） | 现在不到 14:00 → 今天；否则明天 | `min` = 今天 |
| 出发时间（`<input type="time">`） | 攻略的 `start_time` | |
| 出发点（文本框，placeholder `不填就按攻略的出发点`） | 空 | 最多 30 字 |
| 按钮 `开始排` | | |

点「开始排」→ 关掉攻略视图，调用 `send(消息)`。消息格式（**一个字都不要改**，智能体靠它识别）：

- 出发点没填：`照着攻略「{title}」玩（攻略编号 {id}），{YYYY-MM-DD} {HH:MM} 出发，出发点按攻略`
- 出发点填了：`照着攻略「{title}」玩（攻略编号 {id}），{YYYY-MM-DD} {HH:MM} 从{出发点}出发`

收到的行程里如果有 `from_guide`，在 `#head` 的标题下面加一个小标签：`照着《{title}》by {author_name} 玩`（点它重新打开那份攻略）。

### 6.4 存成攻略

有"我的行程"且不在只读模式时，`#head` 右侧加按钮 `存成攻略`。点击弹出一个对话框（手机上是底部弹层）：

| 控件 | 说明 |
| --- | --- |
| 标题 | 默认填行程的 `title`（空就填 `{M}月{D}日的上海行程`），最多 24 字 |
| 你的称呼 | 默认填 `localStorage.tg_nickname`，最多 12 字；提交成功后存回去 |
| 一句话推荐（可不填） | placeholder `比如：傍晚到外滩，灯刚亮的时候最好看`，最多 40 字 |
| 标签（最多选 3 个） | `GET /api/guides` 返回的 `tags`，做成可点选的小圆角标签 |
| 勾选框 `公开我的出发点` | 默认不勾。下面一行灰字：`不勾的话，别人看到的是从第一站出发，看不到你住哪。` |
| 两个按钮 | `只发给朋友（生成链接）` → `visibility: "link"`；`公开给所有人参考` → `visibility: "public"` |

提交 `POST /api/guides`。422 / 400 / 429 → 把 `detail` 用红字显示在对话框里，不关闭。成功 → 对话框换成**成功页**：

- 大字 `存好了！`
- 攻略卡片预览（用返回的 `card`）
- 二维码：`<img src="/api/qr?path=/g/{id}">`
- 链接文本 + 按钮 `复制链接`（`navigator.clipboard.writeText`，失败就选中文字）；如果浏览器支持 `navigator.share`，再加一个按钮 `分享`
- 公开的：一行字 `已放进「大家的攻略」，新来的人能看到。`；仅链接的：`只有拿到链接的人能看到。`

把 id 记进 `localStorage.tg_my_guides`。「我的攻略和收藏」里，自己发布的卡片右上角有个 `删除`（确认后 `DELETE`）。

### 6.5 随机来一份（F2）

1. 新文件 `seed/themes.json`：内容见 **附录 B**（原样写入）。
2. 新接口 `GET /api/inspire/themes` → `{"themes": [...]}`（读 `seed/themes.json`；去掉 `fixed_date` 已经过去的主题）。
3. 点 🎲：
   - 从主题里随机选一个，但不选最近抽过的 3 个（记在 `sessionStorage.tg_recent_themes`）。
   - 显示一个 1.2 秒的"抽盲盒"小动画：按钮位置上，主题的 emoji 和名字快速滚动切换 8 次（每次约 120ms），最后停在选中的主题上并放大一下。用 CSS 动画 + `setInterval`，不要引库。`prefers-reduced-motion` 时跳过动画。
   - 然后 `send(日期词 + theme.prompt)`。日期词：主题有 `fixed_date` → 用 `{M}月{D}号`；否则现在不到 14:00 → `今天`，否则 `明天`。
4. 行程出来后，`#quick`（快捷回复那一排）的最前面加一个 `🎲 再抽一个`。

### 6.6 M2 验收（手动，在浏览器里做；电脑宽度和手机宽度 375px 各做一遍）

- [ ] 打开首页：行程区是灵感页，能看到 🎲 和 8 张「编辑精选」卡片；没有横向溢出（`document.documentElement.scrollWidth === innerWidth`）。
- [ ] 点一张精选卡片：地图上有路线和编号、时间线是只读的（没有修改按钮）、有攻略横幅。地址栏不需要变化。
- [ ] 直接打开 `http://127.0.0.1:8091/g/ge-bund-night`：同上。打开 `/g/不存在的id`：看到提示并回到灵感页。
- [ ] 「照着玩」→ 选明天 → 开始排：聊天区出现那句固定格式的消息；20 秒内得到行程；标题下有「照着《…》玩」标签；调试台 Traces 里能看到调用了 `use_guide`（没有调 `search_places`）。
- [ ] 把日期选成下周一（博物馆闭馆日）照着《西岸看展一下午》玩：智能体发现闭馆并换掉或说明，最终行程没有 ⚠️。
- [ ] 「存成攻略」：称呼里写手机号 → 红字提示；正常填写选「公开」→ 成功页有二维码和链接；回灵感页「大家的攻略」里出现；刷新后「我的攻略和收藏」里有它；能删除。
- [ ] 「公开我的出发点」不勾：打开刚发布的攻略，出发点显示「{第一站}附近」。
- [ ] 🎲：有滚动动画；发出的消息以「今天」或「明天」开头；连点 4 次（每次等行程出来后点「再抽一个」）不出现重复主题。
- [ ] §10.1 回归检查全过；§2.6 测试全过。
- [ ] 提交：`第 7 步·M2：灵感页、看攻略、照着玩、存成攻略、随机`。

---

## 7. F3：最后一站 · 接力明信片（M3）

### 7.1 表 `postcards`

```sql
CREATE TABLE IF NOT EXISTS postcards (
    code TEXT PRIMARY KEY,               -- new_id("", 8)；种子明信片是 'seed-' + 序号
    kind TEXT NOT NULL,                  -- friend（寄给朋友，凭链接打开）| next（留给下一位，排队发）| seed（管家的开场明信片）
    from_name TEXT NOT NULL,
    note TEXT NOT NULL,
    place TEXT NOT NULL,                 -- JSON：那一站的快照，见 7.3
    city TEXT NOT NULL,
    guide_id TEXT,                       -- 附带的完整行程（仅链接可见的攻略），可为空
    parent_code TEXT,                    -- 寄出的人自己收到的那张明信片，可为空
    depth INTEGER NOT NULL DEFAULT 1,    -- 这是接力的第几站
    owner_user_id TEXT NOT NULL,         -- 永不对外返回
    claimed_by TEXT,                     -- next 类型：被谁领走了
    claimed_at REAL,
    opened INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    created REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS postcards_queue ON postcards (kind, claimed_by, hidden, created);
```

### 7.2 `app/storage.py` 新增函数

```python
def save_postcard(card: dict) -> None
def get_postcard(code: str) -> dict | None
def bump_postcard_opened(code: str) -> None
def claim_next_postcard(user_id: str) -> dict | None
    # 一个事务里完成（用 BEGIN IMMEDIATE，防止两个人同时领到同一张）：
    # 1) 该用户已经领过（claimed_by = user_id）→ 返回那张
    # 2) 否则取最早的一张 kind='next' AND claimed_by IS NULL AND hidden=0 AND owner_user_id != user_id，
    #    写上 claimed_by / claimed_at，返回
    # 3) 没有 → 返回 None
def postcard_chain(code: str, limit: int = 8) -> list[dict]
    # 沿 parent_code 往上找祖先，返回从最早到当前的列表（最多 limit 张，含当前这张；遇到 hidden 的也照常算进链里但名字显示成"一位旅行者"）
def list_postcards(*, kinds: list[str] | None = None, limit: int = 20, include_hidden: bool = False) -> list[dict]
    # 按 created 降序；kinds 为 None 时返回 friend 和 next（不含 seed）
def set_postcard_hidden(code: str, hidden: bool) -> bool
def wall_stats() -> dict
    # {"postcards_total": 非 seed 非 hidden 的数量, "longest_chain": 最大 depth,
    #  "guides_total": 用户发布且未隐藏的攻略数, "itineraries_today": 今天（Asia/Shanghai）更新过的行程数}
def sync_seed_postcards() -> None     # 把 seed/postcards_seed.json upsert 进表（kind='seed'）
```

### 7.3 对外的明信片数据（`postcard_public(card, chain)`，放在 `app/guides.py` 里）

```jsonc
{
  "code": "k7m2q9xa", "kind": "friend", "from_name": "小鱼",
  "note": "这家的生煎一定要蘸醋",
  "place": {"id": "B0...", "name": "...", "icon": "🍜", "category": "中餐厅", "rating": 4.6,
            "cost_per_person": 35, "location": "lng,lat", "address": "...", "photo": "https://...",
            "links": {"高德地图": "...", "小红书": "...", "大众点评": "..."}},
  "depth": 3,
  "chain": [{"from_name": "阿哲", "place_name": "武康大楼"}, {"from_name": "Mia", "place_name": "..."}, {"from_name": "小鱼", "place_name": "..."}],
  "guide": {"id": "g...", "title": "..."},     // 没有附带行程就是 null
  "created": 1794300000.0
}
```

`place` 只保留上面列出的键（从行程那一站里挑）。不含 `owner_user_id`、`claimed_by`。

### 7.4 接口

| 方法和路径 | 请求 | 返回 |
| --- | --- | --- |
| `POST /api/postcards` | `{"user_id", "session_id", "stop_index": 2, "from_name", "note", "kind": "friend"\|"next", "parent_code": ""\|"...", "attach_guide": true}` | `{"code", "url", "depth", "postcard": postcard_public}` |
| `GET /api/postcards/{code}` | — | `postcard_public`；不存在或 `hidden` → 404 `{"detail": "这张明信片不存在或已被收回"}`。每次成功都 `bump_postcard_opened` |
| `POST /api/postcards/claim` | `{"user_id"}` | `{"postcard": postcard_public \| null}`；先 `_check_quota(request, "claim", 5)`（防止有人刷接口把队列领空） |
| `GET /api/wall` | — | `{"stats": wall_stats(), "latest": [...最多 20 张]}`（M5 用）。**`latest` 只放 `kind='next'` 的明信片**：`friend` 是朋友之间的私信，绝不能上大屏。每张只含 `from_name, note, depth, created, place: {name, icon}` |

**隐私边界**：`friend` 明信片只有拿到链接的人能看；`next` 明信片会给下一位陌生人看，也会上大屏（寄出时要告诉用户，见 §7.7）。

`POST /api/postcards` 的流程：

1. 校验 id；`_check_quota(request, "postcard", 10)`。
2. `get_session_state` 取行程；没有 → 400 `"还没有行程，先排一份再寄"`。
3. `stop_index` 是从 1 开始的第几站；越界 → 400。那一站的 `kind` 必须是 `place` → 否则 400 `"活动不能当明信片，选一个地点吧"`。
4. `from_name`：`clean_text(max_len=12, min_len=1, field="称呼")`；`note`：`clean_text(max_len=60, min_len=2, field="留言")`。`ValueError` → 422。
5. `kind` 只能是 `friend` 或 `next`。
6. `parent_code` 非空时必须存在且未隐藏，`depth = parent.depth + 1`；否则 `depth = 1`。（种子明信片的 depth 是 0，所以从种子接下去的第一张是 1。）
7. `attach_guide=true` 时：用 `make_guide(行程, title=行程标题或"{from_name}的行程", author_name=from_name, tagline="", tags=[], visibility="link", show_start=False, owner_user_id=user_id)` 存一份仅链接可见的攻略，`guide_id` 填它的 id；`make_guide` 失败（比如不足 2 站）就不附带，不报错。
8. 存库。`url = _public_url(request) + "/p/" + code`。

`POST /api/postcards/claim`：`storage.claim_next_postcard(user_id)`；没有可用接力卡时返回开场卡。**2026-11-15 用户确认改为现有 3 张轮换、每轮不重复**，替代原来的随机抽取；具体边界见 §7.10。种子卡仍不会被独占领走。

### 7.5 种子明信片

`scripts/build_guides.py` 顺便生成 `seed/postcards_seed.json`（提交进 git）。三张，寄件人都是 `旅行管家`，`depth` 为 0，地点用 `search_places(名字, limit=1)` 取真实信息（名字必须包含 `expect`，否则失败）：

| code | 地点（expect） | 留言 |
| --- | --- | --- |
| `seed-1` | 外白渡桥 | 傍晚站在桥上往东看，陆家嘴正好亮灯。这一站送给你。 |
| `seed-2` | 武康大楼 | 街对面的转角是最好的机位，下午四点光线最柔。这一站送给你。 |
| `seed-3` | 蟠龙新天地 | 离会展中心不远，逛完展来这儿吃晚饭、看古镇亮灯。这一站送给你。 |

### 7.6 智能体指令加第 15 条（原文照抄）

```
15. 明信片：用户消息里说朋友或上一位旅行者留了一站，并给了"地点编号 xxx"时，这一站必须排进行程
    （save_itinerary 的 stops 里 ref 填这个编号），再围绕它在附近找其它站。回复里提一句
    "已把 XX 留给你的「YY」排进去了"。
```

### 7.7 前端（新文件 `frontend/static/postcard.js`）

**(a) 收到明信片（信封）**

触发：

- 地址是 `/p/{code}` → `GET /api/postcards/{code}`。
- 否则，同时满足这三条才触发：`localStorage` 里没有 `tg_welcome_card`；`restore()` 之后聊天区没有任何消息；地址不是 `/g/…` → `POST /api/postcards/claim`，然后把 `tg_welcome_card` 设为 `1`（不管有没有领到）。

显示一个全屏半透明遮罩，中间一张信封卡片：

1. 第一屏：大图标 `🍫`；标题 `{from_name} 把 TA 的最后一站留给了你`（种子明信片是 `旅行管家给你留了一站`；`next` 类型是 `上一位旅行者 {from_name} 给你留了一站`）；按钮 `拆开`；右上角 `×`。
2. 点「拆开」→ 卡片翻转（CSS `rotateY`，0.5 秒）到第二屏：
   - 地点照片（没有就用大图标）
   - `{icon} {place.name}`，下一行 `{category} · 评分 {rating} · 人均 {cost} 元`（没有的项省略）
   - 留言，用引号样式：`"{note}"  —— {from_name}`
   - `depth >= 2` 时：`这份心意已经传了 {depth} 站`，下面一行接力链：`阿哲 → Mia → 小鱼 → 你`（超过 5 个人时中间用 `…`）
   - 主按钮 `围绕这一站，帮我排一天`
   - `guide` 不为空时，次按钮 `看看 TA 的完整行程`（打开那份攻略，见 §6.2）
   - 文字按钮 `先收下，稍后再说`
3. 不管点哪个，都把明信片存进 `localStorage.tg_received`（JSON：`{code, from_name, place: {id, name, icon}, depth}`），并在聊天区顶部 `#memory` 那一排前面显示一个小标签 `🍫 {from_name} 留给你：{place.name}`（点它重新打开信封第二屏）。
4. 点主按钮 → 关闭遮罩 → `send(消息)`，格式（**一个字都不要改**）：
   `{from_name} 给我留了一站「{place.name}」（地点编号 {place.id}），帮我围绕它排{今天|明天}的行程，把这一站排进去，直接排`
   日期词规则同 §6.5。
   **注意**：发消息之前，后台必须保证这个地点在 `places` 表里（智能体靠编号找它）。做法：`GET /api/postcards/{code}` 和 `claim` 接口返回前，**如果 `storage.get_place(place["id"])` 查不到**，才调用 `storage.save_places([{**place, "city": card["city"]}])`（已经有的不要覆盖，表里那份信息更全）。

行程画出来以后：哪一站的 `id` 等于 `tg_received.place.id`，就在那张卡片的标题旁加一个小徽章 `🍫 {from_name} 留给你的`。

**(b) 寄出（最后一站）**

有"我的行程"、不在只读模式时，时间线的**最末尾**永远追加一张虚线边框的卡片（`renderItinerary` 末尾加）：

```
🍫 最后一站，留给谁？
这趟行程里你最想推荐的一站，可以寄给朋友，也可以留给下一位来的旅行者。
[ 寄给朋友 ]  [ 留给下一位 ]        让管家再给我补一站惊喜 →
```

- 「让管家再给我补一站惊喜 →」是文字链接，点击 `send("在最后再加一站惊喜：离最后一站近、评分高的，类型你来挑，其它不变")`。
- 「寄给朋友」/「留给下一位」→ 弹出对话框：
  - 标题：`把哪一站寄出去？`
  - 单选列表：行程里所有 `kind == "place"` 的站（`{icon} {name}`），默认选最后一个；一个都没有时提示 `这份行程里没有可以寄的地点` 并禁用提交。
  - `你的称呼`（默认 `localStorage.tg_nickname`，最多 12 字）
  - `写一句话`（必填，placeholder `比如：这家的生煎一定要蘸醋`，最多 60 字，右下角显示 `12/60` 计数）
  - 「寄给朋友」时多一个勾选框 `附上我的完整行程，朋友可以照着玩`（默认勾）；下面一行灰字：`朋友看到的行程从第一站开始，看不到你的出发点。`
  - 「留给下一位」时，留言框下面一行灰字：`留言会被下一位旅行者看到，也可能出现在现场大屏上。`
  - 如果 `localStorage.tg_received` 存在，对话框顶部显示一行：`你接的是 {from_name} 的那一站，这将是这场接力的第 {depth+1} 站`
  - 提交按钮：`寄出`
- 提交 `POST /api/postcards`，`parent_code` 填 `tg_received.code`（没有就空字符串）。错误处理同 §6.4。
- 成功页：
  - 明信片预览（就是信封第二屏的样子）
  - `friend`：二维码 `/api/qr?path=/p/{code}`、链接、`复制链接`、（支持时）`分享`；文字 `把它发给朋友。TA 打开就能看到你留的这一站。`
  - `next`：文字 `已放进接力队列。下一位打开旅行管家的人会收到它。`；如果返回的 `depth >= 2`：`你是这场接力的第 {depth} 站 🎉`
  - 寄出成功后清掉 `localStorage.tg_received`（一张收到的明信片只接力一次）。

### 7.8 M3 验收

- [ ] 新增 `tests/unit/test_postcards.py`（临时数据库）：存取；`claim_next_postcard`（自己的不领、别人的领到、再领还是同一张、没有时 `None`）；`postcard_chain` 顺序和深度；隐藏后 `get` 仍返回但接口 404。
- [ ] 新增 `tests/integration/test_postcards_api.py`（TestClient + monkeypatch `get_session_state`）：寄 friend → 取到 → `opened` 加 1；`stop_index` 指向活动 → 400；留言带网址 → 422；带 `parent_code` 的 depth 正确；`attach_guide` 生成了一份 `visibility=link` 的攻略且不在公开列表里；claim 没有队列时返回种子；第 11 次寄 → 429。
- [ ] 响应里搜不到 `owner_user_id`、`claimed_by`、`session_id`。
- [ ] 手动（两个浏览器窗口，一个普通一个无痕，模拟两个人）：
  - 甲：新访客打开首页 → 收到种子信封 → 拆开 → 「围绕这一站，帮我排一天」→ 行程里有那一站且带 🍫 徽章。
  - 甲：时间线末尾有「最后一站」卡片 → 「留给下一位」→ 寄出成功。
  - 乙（无痕窗口，新访客）：打开首页 → 收到的是甲那张（标题是「上一位旅行者 甲 给你留了一站」）→ 排行程 → 「寄给朋友」→ 成功页显示「第 2 站」，有二维码。
  - 把乙的链接在第三个窗口打开：信封显示「已经传了 2 站」和接力链。
  - 手机宽度下信封和对话框不溢出、按钮点得到。
- [ ] `uv run python scripts/admin.py postcards hide <code>` 后，那个链接显示「不存在或已被收回」。
- [ ] §10.1 回归检查全过；§2.6 测试全过。
- [ ] 提交：`第 7 步·M3：最后一站接力明信片`。**停下来等用户验收。**
### 7.9 实施记录（v2.4.3，Claude 实施时定的）

上面 §7.1–§7.8 的文字没有改。实施时有几处说明没写到、或者照字面做会坑到用户的地方，定成了下面这样（都有离线测试）：

1. **`postcard_public(card, chain, guide=None)`**：多一个可选参数，由调用方把附带的那份攻略传进来（没有、已删除或已隐藏时返回里的 `guide` 是 `null`）。这样 `app/guides.py` 仍然是纯函数，不用去读数据库。同一个文件里另有 `postcard_place(stop)`（从一站里挑出明信片要带的键，`http://` 的照片地址换成 `https://`）和 `postcard_wall(card)`（大屏用的那几个字段）。
2. **领取超过次数不报错**：`POST /api/postcards/claim` 同一个来源一天超过 5 次后，不返回 429，而是照样给一张管家的种子明信片，但**不再动接力队列**（防刷的目的不变，新来的人也不会两手空空）。
3. **接的那张找不到或已被收回**：`parent_code` 查不到、格式不对、或那张已隐藏时，不报错，当成一场新的接力（`depth = 1`，不记 `parent_code`）。寄的人不会因为别人的明信片被收回而卡住。
4. **完整行程只附给朋友**：`attach_guide` 只在 `kind == "friend"` 时生效；`next`（留给陌生人、会上大屏）的明信片不附带，哪怕请求里要求了。
5. **附带攻略的标题**：行程标题截到 24 个字；标题不合格（空的、过不了 `clean_text`）时改用 `{from_name}的行程`；还是存不成（比如不足 2 站）就不附带，明信片照样寄出。附带的攻略 id 会记进寄件人浏览器的 `tg_my_guides`，在「我的攻略和收藏」里能看到并删除；删了以后明信片还在，只是没有「看看 TA 的完整行程」。
6. **其它返回**：`stop_index` 越界 → 400 `没有这一站`；`kind` 不是 `friend` / `next` → 422 `只能寄给朋友，或者留给下一位`；智能体服务器连不上 → 502；`GET /api/postcards/{code}` 的 `code` 格式不对也按不存在处理（404）。
7. **信封**：× 和 Esc 等同于「先收下，稍后再说」（`next` 明信片一旦被领走就不会再发给别人，直接丢掉太可惜）；从 `/p/{code}` 成功打开一张后也把 `tg_welcome_card` 设为 `1`（已经有一张了，不再从接力队列里领）；领到明信片时用户已经开始聊天，就不弹信封，只收进顶上的小标签。信封第二屏也有 ×。
8. **寄出成功页**：加了标题 `寄出去了！`、链接上方的小字 `明信片链接`；`你是这场接力的第 {depth} 站 🎉` 两种明信片都显示（§7.8 的验收要求寄给朋友时也看到「第 2 站」）。
9. **种子明信片**：`uv run python scripts/build_guides.py postcards` 只生成明信片（3 次高德搜索，不重算 8 份精选攻略）；不带参数时两样都生成。种子的 `created` 固定为 1、2、3。重新导入种子时保留 `opened` 和 `hidden`（否则每次重启，被收回的种子又会被发出去）。
10. **高德的怪数字**：高德给「上海蟠龙新天地」的 `cost` 是 `78574`（那是房价，不是人均）。`app/tools/amap.py` 新增 `_per_person()`：`cost` 不小于 10000 的当作没有人均数据。这条对所有地点生效，不只是明信片。
11. **管理脚本**：`scripts/admin.py postcards list | hide <code> | show <code>`；`list` 不打印寄件人和领取人的用户编号，只显示有没有被领走。

**现场要留意的一点（没有改，等用户决定）**：领取每天 5 次、寄出每天 10 次，都是按来源 IP 算的。现场很多手机连同一个 WiFi 时会共用一个 IP，第 6 个人起只能收到管家的种子明信片（收不到上一位留下的），第 11 张寄不出去。现场那天需要把这几个数调大。

---

### 7.10 用户确认补充：首页开场卡轮换（2026-11-15）

用户在 iPhone 验收中选择“首页给不同访客发不同推荐，朋友链接保持原卡”，随后确认“先用现有 3 张轮换，每轮不重复”。本节是这项用户补充，不改变其它里程碑顺序和 M4 的待确认状态。

1. **只改变首页开场卡的分配**。`/p/{code}` 仍展示寄件人指定的同一张朋友卡，信封样式、三个地点、留言和字段不改，不新增地点或模型调用。
2. **接力优先和限额不变**。仍先按原规则领取 next；领取超限时不触碰 next 队列，退回开场卡。以前领过开场卡的人以后仍可按原规则领 next，不能被永久挡在接力之外。
3. 没有可用 next 时，调用 `storage.assign_seed_postcard(user_id)`。三张种子卡均可用时，按 `seed-1 → seed-2 → seed-3 → seed-1` 循环：前三次新分配不重复，第四次开始下一轮。这里只保证开场卡每轮不重复，不承诺无限访客永不重复，也不改变用户寄出的接力卡内容。
4. 同一 `user_id` 已分到且仍可见的开场卡直接复用，不推进轮次；访客身份沿用当前浏览器保存的编号，不新增账号功能。新浏览器、清空存储等情况可能被视作新访客。原首页欢迎卡标记规则不改，已有访客刷新不会因此重新弹一封信。
5. 分配保存到私有 SQLite 表 `postcard_seed_assignments`：`id INTEGER PRIMARY KEY AUTOINCREMENT`、`user_id TEXT NOT NULL UNIQUE`、`seed_code TEXT NOT NULL`。一次事务内查已有分配并推进轮次，服务重启、并发请求均延续同一进度；不设置 seed 的 `claimed_by`，不将分配记录放进公开返回或大屏计数。
6. 被隐藏的卡跳过；原分配已经隐藏时从当前进度重新分配并替换该用户的私有记录；没有可见开场卡时返回空。恢复一张卡后按可见卡编号继续轮换，不自行取消管理员隐藏。
7. 离线验收覆盖：前三/第四位、重复请求不推进、独立服务实例并发、新实例读旧库继续轮换、隐藏/空卡库、限额跨天、朋友链接固定及公开字段/大屏不受影响。真实队列不用于构造测试条件，使用临时库；加载正式后端修改前仍按用户要求确认重启。

---

## 8. F4：行程预演（M4）

> **状态：待确认，先不要实施。** 用户有一段参考视频，方案方（Claude）还没看到。下面是 v0 设计；看过视频后这一节可能会改。用户告诉你「§8 已确认」之后再开工。
> 已验证的技术事实：在这个项目的高德 key 下，JS API 2.0 用 `viewMode: '3D'` 创建地图后，`map.setPitch(55, false, 800)`、`map.setRotation(25, false, 800)`、`map.setMapStyle('amap://styles/dark')` 都生效；每帧 `marker.setPosition()` + `map.setCenter(p, true)` 很流畅。

### 8.1 效果

行程第一次排出来时，自动播放一段 **10–26 秒** 的预演，像一条旅行短片：

1. **开场（1.2 秒）**：地图俯视整条路线；屏幕中央一张标题卡：`11/21 周六` / 行程标题 / `☀️ 晴 4~13°C`。
2. **每一段路**：镜头倾斜（3D 视角），一个小图标（🚶 / 🚇 / 🚌 / 🚕 / 🚲）沿着**真实路线**从上一站移动到下一站，走过的路变成主色粗线；左上角的大时钟从出发时间走到到达时间；底部一行小字 `🚇 地铁2号线 47 分钟`。
3. **每到一站**：这一站的编号标记弹跳一下；底部滑上来一张卡片：照片、`{icon} {name}`、`14:35–16:05 · 待 90 分钟`、亮点（note）、评分和人均。停 1.7 秒后滑下去。
4. **天色**：时钟过了 17:00，地图上盖一层淡橙色；过了 18:00，地图切成夜间样式。
5. **结尾**：镜头回到俯视全程、恢复白天样式；中央一张总结卡：`今天：{n} 站 · 路上 {total_travel_min} 分钟 · 人均约 {spend} 元`，三个按钮 `就这么玩` / `我要改一改` / `🍫 送出最后一站`。

### 8.2 什么时候播

- **自动播**：收到 `itinerary` 事件，且（之前没有行程，或新行程的 `id` 和之前不同）。同一份行程的修改（`id` 相同）不自动播。
- **手动播**：`#head` 右侧加按钮 `▶ 预演`；攻略横幅里的 `▶ 预演`（§6.2）。
- 系统设置了 `prefers-reduced-motion: reduce` → 不自动播（手动仍可以）。
- 手机上自动播之前先切到「行程」标签页。
- 页面刷新后恢复出来的行程不自动播。

### 8.3 控制

预演期间行程区顶部浮一条控制条：进度点（每站一个，当前的高亮）、`暂停 / 继续`、`跳过`。点地图任意位置也是暂停 / 继续。「跳过」直接到结尾卡。结尾卡上有 `重播`。预演期间时间线区域变暗（`opacity .35`），聊天输入不受影响；用户发了新消息 → 立刻停止预演并恢复。

### 8.4 实现要求（新文件 `frontend/static/preview.js`）

1. 地图创建参数改成 `viewMode: '3D', pitch: 0`（在 `app.js` 的 `loadMap()` 里）。改完先确认原来的标记、路线、`fitMap()`、点卡片定位都正常。
2. **不要用** `AMap.MoveAnimation` 插件。自己用 `requestAnimationFrame` 做插值：
   ```js
   // 都挂在 window.TGGeo 上，纯函数，方便自测
   TGGeo.parse(points)            // "lng,lat;lng,lat" → [[lng,lat], ...]
   TGGeo.length(path)             // 折线总长（米，用简单的球面近似）
   TGGeo.pointAt(path, t)         // t∈[0,1]，返回按长度比例走到的点 [lng,lat]
   TGGeo.slice(path, t)           // 返回从起点到 t 的那段折线（画"走过的路"用）
   ```
3. 时间分配：
   - 每段路 `legMs = clamp(900 + 55 × duration_min, 1200, 3800)`；没有 `travel.path` 的段 `legMs = 0`（直接跳到下一站）。
   - 每站停留 `stopMs = 1700`；开场 1200；结尾前的回俯视 900。
   - 总时长超过 26000ms 时，所有段按同一比例缩短到 26000ms。
4. 镜头：每段开始时 `map.setZoomAndCenter(z, 起点, false, 500)`，`z` 按这段的直线距离：<1.5km → 16.5；<6km → 14.5；否则 12.8。倾斜角：电脑 50°，手机（`isMobile()`）35°；`navigator.hardwareConcurrency <= 4` 时不倾斜。移动中每帧 `map.setCenter(p, true)`。
5. 一段路有多个 `path` 分段（步行 + 地铁 + 步行）时，按各分段的长度比例分配 `legMs`，移动图标随分段的 `mode` 换：`walk→🚶 subway→🚇 bus→🚌 drive→🚕 ride→🚲`。
6. 时钟：把站的 `start` / `end` 和出发时间换成分钟数，在每段路里线性插值，显示成 `HH:MM`（`次日 ` 前缀去掉再算，+1440）。
7. 天色：一个盖在地图上的 `div`（`pointer-events: none`）。17:00–18:00 透明度从 0 线性到 0.14 的 `#ff8a3d`；≥18:00 调用 `map.setMapStyle('amap://styles/dark')`，遮罩透明度归 0。结尾和中途停止时**必须**恢复 `amap://styles/normal` 和 `pitch 0`、`rotation 0`。`setMapStyle` 抛错就忽略（不影响其它）。
8. 所有预演用到的地图覆盖物（移动图标、走过的线）单独存一个数组，结束时全部移除；不要动 `overlays`（那是行程本身的标记和路线）。
9. 对外只暴露：`TGPreview.play(itinerary, {auto: bool})`、`TGPreview.stop()`、`TGPreview.playing`（布尔）。
10. 新增 `frontend/static/selftest.html`：一个不依赖地图的自测页，加载 `preview.js`，对 `TGGeo` 的四个函数做断言（至少 8 条：空路径、单点、两点中点、三段折线 t=0/0.5/1、slice 长度比例），页面上显示绿色 `全部通过 N/N` 或红色失败项。

### 8.5 M4 验收

- [ ] 打开 `http://127.0.0.1:8091/static/selftest.html` 显示全部通过。
- [ ] 抽一份 🎲：行程出来后自动开始预演；能看到图标沿着地铁线移动（不是直线飞过去）；每站有卡片；有晚上的行程时地图会变成夜间样式；结尾有总结卡。
- [ ] 总时长：3 站的行程 10–16 秒；6 站的行程不超过 26 秒（用秒表或 `performance.now()` 记）。
- [ ] 暂停 / 继续 / 跳过 / 重播都正常；预演中发一条新消息 → 预演立刻停，地图恢复白天俯视。
- [ ] 改行程（换一家）后不自动重播。
- [ ] 手机宽度：自动切到「行程」页播放；卡片不遮住控制条；不卡顿到不可用（`requestAnimationFrame` 平均帧间隔 < 40ms）。
- [ ] 预演结束后：地图样式是 normal、pitch 是 0、没有残留的移动图标（`map.getAllOverlays('marker').length` 和预演前一样）。
- [ ] 攻略视图里点「▶ 预演」能播那份攻略。
- [ ] §10.1 回归检查全过。
- [ ] 提交：`第 7 步·M4：行程预演`。

---

## 9. F5：现场大屏（M5）

`GET /wall`（`frontend/main.py` 里返回一个独立的 HTML 页面，文件放 `frontend/static/wall.html`，样式和脚本写在这个文件里）。给展位的大屏幕用，深色背景，字要大。

布局（横屏 16:9）：

- 左边 38%：大二维码（`/api/qr?path=/`）；标题 `扫码说说想去哪，下一站帮你排行程`；副标题 `玩完把「最后一站」留给下一位`。2026-11-16 按用户要求审计改进：移除尚未稳定达到的 30 秒承诺，§10.1 的验收用时标准不变。
- 右上：三个大数字卡片：`今天排了 {itineraries_today} 份行程`、`接力传了 {postcards_total} 站`、`最长一条接力 {longest_chain} 站`。
- 右下：明信片流（只有「留给下一位」的明信片，寄给朋友的不显示），最新的在上，每条：`🍫 {from_name} 留下了 {icon} {place.name}` + 留言（一行，超长省略）+ `第 {depth} 站`。新出现的一条有滑入动画。

每 8 秒 `fetch('/api/wall')` 刷新一次；请求失败保持上一次的内容。页面上的所有用户文字用 `textContent` 写入（不要 `innerHTML`）。

收尾工作（也在 M5）：

1. `README.md`：进度表加上第 7 步；「文件」表加上新文件；写清楚 `/wall`、`/g/…`、`/p/…`、`scripts/admin.py`、`scripts/build_guides.py` 的用法。
2. `AGENTS.md`：把「当前任务」一节改成「第 7 步已完成」。
3. `scripts/warmup.py`：预热列表里加上 8 份精选攻略用到的出发点。

验收：

- [ ] `/wall` 在 1920×1080 下一屏显示完，不出滚动条；数字和明信片会自己刷新（寄一张新的，8 秒内出现）。
- [ ] 寄一张「寄给朋友」的明信片：大屏的明信片流里**不出现**它（数字会加 1）。
- [ ] 留言里即使有 `<b>` 之类的字符也按原样显示成文字（不过 `clean_text` 已经去掉了尖括号，这里是第二道保险）。
- [ ] 从头走一遍 §3.1 的六个用户故事，全部走通。**2026-11-13 用户确认：本次 M5 只跳过 A、B 中的自动/手动预演步骤，其余照验；§8 的 M4 继续待确认，不实施。**
- [ ] §2.6 测试全过。
- [ ] 提交：`第 7 步·M5：现场大屏和收尾`。**停下来等用户验收。**

---

### 9.1 实施记录（M5，v2.4.7，Claude 实施时定的）

上面的做法没有变。实施时补上的细节：

1. **页面**：`GET /wall` 返回 `frontend/static/wall.html`（样式和脚本都在这一个文件里），不缓存。尺寸都按屏幕高度（`vh`）算，1920×1080 正好一屏、没有滚动条；左边一列占 38%。
2. **三个数字**各占一张卡片，分三行写：`今天排了` / 大数字 / `份行程`，`接力传了` / 大数字 / `站`，`最长一条接力` / 大数字 / `站`（连起来读就是附录 C 的那三句话）。
3. **明信片流**：每条两行——`🍫 {from_name} 留下了 {icon} {place.name}`（右边 `第 {depth} 站`），下一行是留言（一行，超长省略）。放不下的卡片整张不显示，最下面不留被切掉半截的（1080p 下正好 4 张）。页面打开以后才出现的新明信片有滑入动画；刚打开时已经在的没有。
4. **还没有明信片时**显示一句 `还没有人留下最后一站，扫码来当第一个`（原来没写空着的时候显示什么）。
5. **产品名**：左上角一行小字和网页标题（`{产品名} · 现场大屏`）从 `/api/config` 的 `app_name` 来，页面里不写死。
6. **二维码**每分钟重新取一次：重新运行 `share.sh` 以后公网链接会变，大屏不用手动刷新。
7. **不是横屏时**（手机上、窄窗口里先看一眼）：改成上下排，可以往下滚。展位的大屏幕不受影响。
8. **收尾**：`scripts/warmup.py` 的预热地点 = 原来的 8 个热门区域 + 8 份编辑精选的出发点（直接从 `seed/guide_recipes.json` 读，去重后 14 个，约 84 次搜索）。`README.md` 加了「网页上的几个地址」和「现场要用到的几条命令」。**`AGENTS.md` 里「第 7 步已完成」这一条没有改**：M11 还没做，M10 / M13 / M7 / M5 的真实对话验收也还欠着。

---

## 10. 里程碑总表

> 2026-11-16 用户最新安排：把剩余内容继续实施，M8 已从路线图转入本轮；M4 按“等全部做完再做”后置，旧 §8 v0 尚未因此得到确认。M11/M7/M5 的真实验收继续保留，不把推进 M8 当成它们已通过。

| 里程碑 | 内容 | 章节 | 做完后 |
| --- | --- | --- | --- |
| M0 | 准备和重构、工具防呆 | §4 | ✅ 已完成（`3a7bc4e`） |
| M1 | 攻略库后端、`use_guide`、编辑精选攻略、管理脚本 | §5 | 问用户存版本，**请用户验收** |
| M2 | 灵感页、看攻略、照着玩、存成攻略、随机 | §6 | 问用户存版本，继续 |
| M3 | 最后一站 · 接力明信片 | §7 | 问用户存版本，**请用户验收** |
| M4 | 行程预演 | §8 | **等「§8 已确认」才能开工**；问用户存版本 |
| M5 | 现场大屏、收尾 | §9 | **v2.4 起挪到路线图**：下面的顺序全部做完、还没到截止线才做 |
| M6 | 加到日历、三档预算和花费明细、产品名集中 | §12.1–12.3 | 问用户存版本，**请用户用 iPhone 试「加到日历」** |
| M7 | 就在附近、全国可用 | §12.4–12.5 | 问用户存版本，继续 |
| M8 | 规划控「我来定，你来算」 | §12.6 | **2026-11-16 用户要求继续实施**；按最新缺失地点规则验收，再问是否存版本 |
| M9 | 快排 / 精排：用的人自己选模型 | §14.1 | 问用户存版本，继续 |
| M10 | 我的足迹：记下去过的行程、地图和统计、导出海报 | §14.2 | 问用户存版本，**请用户验收** |
| M11 | 比一比：两个模型同题同时跑、对照表、累计成绩（依赖 M9） | §14.3 | 问用户存版本，**请用户验收** |
| M12 | 人群场景「和谁去？」：8 类人群卡片，一键按人数和预算排 | §15.1 | 问用户存版本，**请用户验收** |
| M13 | 旅伴寄语：选一个旅伴，每份行程顶上由程序写一两句暖心的话 | §15.2 | 问用户存版本，继续 |

**先后顺序（v2.4，按"对现场观众打分的帮助 ÷ 工作量"排）：**

`M1 ✅ → M2 ✅ → M9 ✅ → M12 ✅ → M6 ✅ → M3 ✅ → M10 → M13 → M11 → M7`；M4 一旦「§8 已确认」，插到当前里程碑做完之后立刻做。M5、M8 排在最后，做不到就不做。

为什么 M9 这么靠前：它很小（半天），而且做完以后**所有后面里程碑的网页验收都可以用快排**，每次对话省一半时间。

排在后面的几个（M11、M7，以及 M5、M8）很可能赶不上截止线，赶不上就不做，写进路演的路线图。**不要为了赶进度跳过前面里程碑的验收。**

**截止线：11 月 16 日 24:00。** 过了这个时间不再开新的里程碑；正在做、但还没通过验收的里程碑整个不要（工作区恢复到上一个版本），不要把半成品带进提交的作品。11 月 17 日只修问题、不加功能。作品提交截止是 11 月 18 日 22:00。

每个里程碑的收尾工作（README 进度表、文件表）在该里程碑内完成，不要都留到 M5。

### 10.1 回归检查（每个里程碑结束都要做一遍）

用 `./start.sh` 启动，在网页上：

1. 点示例「科技周半日游」→ 出行程；地图有编号标记和蓝色地铁线；时间线每站有评分、链接。**用时要求（v2.3 改）：快排 30 秒内；精排（`gemini-4-argon`）60 秒内。** M9 做完之前网页只有精排，按 60 秒算。原来的「30 秒」是用 DeepSeek 时定的；2026-11-11 Claude 在精排下实测是 30–38 秒出行程。每次都要把实际秒数记进 `docs/PROGRESS.md`。
2. 点第 1 站的「换一家」→ 只有那一站变了，没有 ⚠️。
3. 点某段路下面的「顺路看看 ☕ 咖啡」→ 出现「顺路：…」列表，地图上多了小图标。
4. 说「我不吃辣」→ 聊天区顶部出现紫色「🧠 记得你」；点「新行程」→ 显示「欢迎回来」；点「忘掉」→ 紫色条消失。
5. 手机宽度（375px）：「对话 / 行程」能切换，页面不横向滚动。
6. 刷新页面：对话和行程都还在。
7. 浏览器控制台没有红色报错。

### 10.2 `docs/PROGRESS.md` 的格式

每个里程碑追加一节：

```markdown
## Mx · <日期>
**做了什么**（3–8 条，简单中文）
**和说明不一样的地方**（没有就写"无"；有就写清楚是什么、为什么）
**自测结果**（测试命令的最后一行输出；验收清单逐条 ✅ / ❌）
**疑问**（需要用户或 Claude 回答的问题；没有就写"无"）
```

---

### 10.3 小修记录（v2.4.8，2026-11-13）

验收时记下来的四处小问题，用户同意后一起修了（都有离线测试，不依赖模型）：

1. **每日限额可以在 `.env` 里调**（`frontend/main.py` 的 `QUOTAS`）。默认值不变：存攻略 5、寄明信片 10、领明信片 5、导出日历 30。变量名是 `LIMIT_GUIDES_PER_DAY`、`LIMIT_POSTCARDS_PER_DAY`、`LIMIT_CLAIMS_PER_DAY`、`LIMIT_CALENDAR_PER_DAY`，和原来就有的 `LIMIT_PER_MINUTE`、`LIMIT_PER_DAY`、`LIMIT_ALL_PER_DAY` 一起写进了 `.env.example`（默认注释掉）。写错了（不是数字、小于 1）就用默认值。为什么要能调：限额按来源 IP 算，现场很多手机连同一个 WiFi 会共用一个来源。测试里把限额固定成默认值（`tests/conftest.py`），不受用户 `.env` 的影响。
2. **晚到 5 分钟以内不算迟到**（`app/tools/itinerary.py` 的 `LATE_OK_MIN = 5`）。定好开始时间的站（活动、或者指定了 `start_at`），按路程比开始时间晚到不超过 5 分钟时，照开始时间排，不出 ⚠️。原来晚 1 分钟也报警，模型要去重排，快排也因此不收工。晚 6 分钟以上照旧提醒。
3. **KTV 不算「吃喝」**（`app/tools/amap.py` 的 `icon_for`）：KTV 的图标从 🍸 改成 🎤（和剧场、影院一样算"玩"），花费明细里归到「其它」；酒吧、夜总会还是 🍸，算「吃喝」。搜索词里有「KTV」「唱歌」时图标也按 🎤 来。
4. **快排的收尾句会提明信片**（`app/finish.py` 的 `postcard_line`，§14.4.2 的代码已同步）：用户是点「围绕这一站，帮我排一天」进来的，而且那一站确实排进了行程，收尾句前面加一句 `已把 {寄件人} 留给你的「{地点}」排进去了。`；没排进去就不说。

---

## 11. 这次不做的事

- 不做账号登录、不做评论、不做点赞、不做关注。
- 不做从小红书 / 抖音链接导入攻略。
- 不做生成分享海报图片（先用链接 + 二维码）。**唯一的例外**是 M10 的足迹海报，代码已经在 §14.2.6 里给出，照抄即可。
- 不做用大模型审核文字（先用 §4.4 的规则 + 管理脚本隐藏）。
- 不做上海以外城市的编辑精选攻略（别的城市靠智能体现排和用户发布，见 §12.5）；不做中国大陆以外的城市。
- §13 路线图里的每一项都不做。
- 不部署到任何云。不改 `share.sh`、`start.sh`。
- 不新接别的模型或别的平台（连接部分由 Claude 和用户处理）。M9 只是在已经接好的比赛平台上，让两个模型可以按消息切换。
- 不给快排、精排写两套指令或两套工具（§14 的总原则）。
- 足迹不做「每一站去没去」的勾选、不做照片上传、不做公开分享页。

---

## 12. 第二批功能（v2.2 新增，M6–M8）

用户 2026-11-11 确认加这 5 项（外加"产品名集中到一处"，方便之后改名）。**先做完第一批（§4–§9），或按 §10 的顺序穿插做。**

| 编号 | 功能 | 一句话 | 里程碑 |
| --- | --- | --- | --- |
| F6 | 加到日历 | 行程导出成日历文件；加进手机日历后 Apple Watch 自动同步、到点提醒 | M6 |
| F7 | 三档预算 + 花费明细 | 省钱 / 均衡 / 尽兴；程序算出"今天大约花多少" | M6 |
| F8 | 产品名集中到一处 | 改名只改 `.env` 的一行 | M6 |
| F9 | 就在附近 | 点一下用当前位置，只排走路能到的地方 | M7 |
| F10 | 全国可用 | 不只上海：换个城市照样能排 | M7 |
| F11 | 规划控「我来定，你来算」 | 用户自己列清单，程序体检：算时间、查营业、提示哪里会出问题 | M8 |

本章沿用 §0 的全部规则。`frontend/` 允许导入的 `app` 模块增加一个：`app.calendar_export`（同样不许 import ADK）。

### 12.1 F6：加到日历（M6）

**(1) 新文件 `app/calendar_export.py`（纯函数，只用标准库）**

```python
def build_ics(itinerary: dict, *, app_name: str, now: datetime.datetime | None = None) -> str:
    """把一份行程变成 iCalendar（.ics）文本。每一站一个日程，带"该出发了"的提醒。"""
```

规则（RFC 5545，逐条照做）：

1. 行与行之间用 `\r\n`，文件末尾也有一个 `\r\n`。
2. **折行**：每一行按 UTF-8 编码后不超过 75 个字节；超了就断开，续行以**一个空格**开头（这个空格算进续行的 75 字节里）。不能把一个汉字或 emoji 从中间切开（按字符累加字节数）。
3. **转义**（只用于 `SUMMARY`、`LOCATION`、`DESCRIPTION`、`X-WR-CALNAME` 的值）：`\` → `\\`，`;` → `\;`，`,` → `\,`，换行 → `\n`（两个字符）。`URL` 的值不转义。
4. 时间一律换成 UTC，格式 `YYYYMMDDTHHMMSSZ`。行程里的时间是北京时间（UTC+8）。`"次日 00:30"` 表示第二天。
5. 文件头（按这个顺序）：`BEGIN:VCALENDAR`、`VERSION:2.0`、`PRODID:-//travel-agent//itinerary//ZH`、`CALSCALE:GREGORIAN`、`METHOD:PUBLISH`、`X-WR-CALNAME:<行程标题，没有就用 app_name>`。文件尾 `END:VCALENDAR`。
6. 每一站一个 `VEVENT`，字段按这个顺序：
   - `UID:<itinerary.id>-<stop.index>@travel-agent`
   - `DTSTAMP:<now 的 UTC>`（`now` 没传就用当前时间）
   - `DTSTART`、`DTEND`：这一站的 `start`、`end`
   - `SUMMARY:<icon> <name>`（没有 icon 用 📍）
   - `LOCATION:<name>`；有 `address` 时是 `<name>（<address>）`
   - `DESCRIPTION`：下面这些行用换行连起来，没有的就跳过：
     1. `note`
     2. `评分 4.3 · 人均 30 元 · 营业 08:00-18:00`（三项各自有才写，用 ` · ` 连接；数字用 `:g` 格式，`30.0` 写成 `30`）
     3. `怎么去：<交通方式> <duration_min> 分钟`。交通方式：`travel.mode`；是「公共交通」时改用 `travel.steps` 里不以「步行」开头的那些项、去掉全角括号 `（` 及其后面的内容、用 ` → ` 连接（例：`地铁2号线 → 地铁10号线`），一项都没有就写「公共交通」。没有 `travel` 或 `travel` 里有 `error` 就跳过这行。
     4. `access`（活动的入场要求）
     5. 每条 `warnings` 一行：`⚠️ <内容>`
     6. 有 `links["高德地图"]` 写 `导航：<链接>`；否则有 `links["活动页"]` 写 `活动页：<链接>`
     7. `来自<app_name>`
   - 有上面第 6 条的链接时：`URL:<同一个链接>`
   - 提醒：`BEGIN:VALARM`、`ACTION:DISPLAY`、`DESCRIPTION:该出发去 <name> 了`、`TRIGGER:-PT<N>M`、`END:VALARM`。`N = 路上分钟数 + 10`，最小 10，最大 120（没有路程就是 10）。
   - `END:VEVENT`

**测试向量**（`tests/unit/test_calendar_export.py`，照这个写断言）：

输入：

```python
it = {"id": "abc123-2026-11-21", "title": "科技周 + 外滩", "date": "2026-11-21", "stops": [
    {"index": 1, "kind": "place", "name": "星巴克(国家会展中心1F店)", "icon": "☕", "start": "13:05", "end": "13:45",
     "note": "先来杯咖啡; 歇一下", "rating": 4.3, "cost_per_person": 30.0, "hours": "08:00-18:00", "address": "诸光路1888号",
     "links": {"高德地图": "https://uri.amap.com/marker?position=121.30,31.19&name=x"},
     "travel": {"mode": "步行", "duration_min": 4}},
    {"index": 2, "kind": "place", "name": "外滩", "icon": "🏞", "start": "23:30", "end": "次日 00:30",
     "travel": {"mode": "公共交通", "duration_min": 65,
                "steps": ["步行 300 米", "地铁2号线（A → B，8 站）", "地铁10号线（B → C，2 站）"]},
     "warnings": ["太晚了"]}]}
text = build_ics(it, app_name="旅行管家", now=datetime.datetime(2026, 11, 11, 4, 0, 0, tzinfo=datetime.timezone.utc))
```

`text.split("\r\n")` 必须**逐行等于**：

```text
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//travel-agent//itinerary//ZH
CALSCALE:GREGORIAN
METHOD:PUBLISH
X-WR-CALNAME:科技周 + 外滩
BEGIN:VEVENT
UID:abc123-2026-11-21-1@travel-agent
DTSTAMP:20261111T040000Z
DTSTART:20261121T050500Z
DTEND:20261121T054500Z
SUMMARY:☕ 星巴克(国家会展中心1F店)
LOCATION:星巴克(国家会展中心1F店)（诸光路1888号）
DESCRIPTION:先来杯咖啡\; 歇一下\n评分 4.3 · 人均 30 元 · 营
 业 08:00-18:00\n怎么去：步行 4 分钟\n导航：https://uri.amap.co
 m/marker?position=121.30\,31.19&name=x\n来自旅行管家
URL:https://uri.amap.com/marker?position=121.30,31.19&name=x
BEGIN:VALARM
ACTION:DISPLAY
DESCRIPTION:该出发去 星巴克(国家会展中心1F店) 了
TRIGGER:-PT14M
END:VALARM
END:VEVENT
BEGIN:VEVENT
UID:abc123-2026-11-21-2@travel-agent
DTSTAMP:20261111T040000Z
DTSTART:20261121T153000Z
DTEND:20261121T163000Z
SUMMARY:🏞 外滩
LOCATION:外滩
DESCRIPTION:怎么去：地铁2号线 → 地铁10号线 65 分钟\n⚠️ 
 太晚了\n来自旅行管家
BEGIN:VALARM
ACTION:DISPLAY
DESCRIPTION:该出发去 外滩 了
TRIGGER:-PT75M
END:VALARM
END:VEVENT
END:VCALENDAR
```

（共 39 行；`split` 之后最后还多一个空字符串，因为文件以 `\r\n` 结尾。）

注意第 31 行：`DESCRIPTION:怎么去：地铁2号线 → 地铁10号线 65 分钟\n⚠️` 后面**有一个空格**（这一行正好 75 字节，折行落在空格之后），第 32 行开头的那个空格是续行标记。复制上面的文字时别把行尾空格弄丢。

为了不依赖行尾空格，再加三条断言：

1. 每一行的 UTF-8 字节数 ≤ 75。
2. 把 `text` 里所有的 `"\r\n "`（回车换行 + 一个空格）删掉（还原折行）后，里面包含这一整行：
   `DESCRIPTION:怎么去：地铁2号线 → 地铁10号线 65 分钟\n⚠️ 太晚了\n来自旅行管家`
3. 还原折行后包含：`DESCRIPTION:先来杯咖啡\; 歇一下\n评分 4.3 · 人均 30 元 · 营业 08:00-18:00\n怎么去：步行 4 分钟\n导航：https://uri.amap.com/marker?position=121.30\,31.19&name=x\n来自旅行管家`

（上面三行里的 `\n`、`\;`、`\,` 都是**字面上的反斜杠加一个字符**，不是真的换行。）

**(2) 接口**

`GET /api/calendar/{user_id}/{session_id}.ics`，可选查询参数 `dl`（`1` 表示当附件下载）。

1. 校验两个 id；`_check_quota(request, "ics", 30)`。
2. `get_session_state` 取行程；没有 → 404 `{"detail": "还没有行程"}`。
3. 返回 `build_ics(行程, app_name=APP_NAME)`，`media_type="text/calendar; charset=utf-8"`，响应头：
   - `Cache-Control: no-store`
   - `dl=1`：`Content-Disposition: attachment; filename="itinerary.ics"`
   - 否则：`Content-Disposition: inline; filename="itinerary.ics"`

**(3) 网页**

有"我的行程"且不在只读模式时，`#head` 右侧加按钮 `📅 加到日历`。点击：

| 情况（看 `navigator.userAgent`） | 做什么 |
| --- | --- |
| 含 `MicroMessenger`（微信里） | 弹提示：`微信里打不开日历文件。点右上角「···」→「在浏览器打开」，再点一次「加到日历」。` 按钮 `知道了` |
| 含 `iPhone`、`iPad` 或 `iPod` | `location.href = 接口地址`（不带 `dl`，系统会弹出"添加到日历"） |
| 其它 | `location.href = 接口地址 + "?dl=1"`（下载文件，双击用日历打开） |

后两种情况，在 `#head` 下面显示一行提示 6 秒：`已生成日历文件。加进手机日历后，Apple Watch 会自动同步，到点提醒你出发。`

**(4) M6 这部分的验收**

- [ ] `test_calendar_export.py` 通过（上面的逐行比对 + 字节数）。
- [ ] 接口：没有行程 404；有行程返回 200，`Content-Type` 以 `text/calendar` 开头；`dl=1` 时是 `attachment`。
- [ ] 电脑上点「加到日历」：下载到 `itinerary.ics`；用 macOS「日历」打开能看到每一站，时间和网页一致，有提醒。
- [ ] **需要用户亲手做**：用 iPhone 的 Safari 打开分享链接，排一份行程，点「加到日历」→ 能加进日历。结果记进 PROGRESS.md；不行的话记下手机上看到了什么，不要猜着改。

### 12.2 F7：三档预算 + 花费明细（M6）

**(1) 档位**

`app/agent.py`：

- `TRIP_FIELDS` 在 `"budget"` 后面加 `"tier": "档位"`。
- `update_trip_request` 加参数 `tier: str = ""`，docstring 的 `Args:` 里加一行：
  `tier: 档位，只能是"省钱""均衡""尽兴"之一。用户说穷游、省钱、学生党 → 省钱；说要最好的、不差钱、尽兴 → 尽兴；没说就不填。`
  收到的值不是这三个之一就忽略（不写进需求卡）。
- `INSTRUCTION` 加第 17 条（原文照抄）：

```
17. 档位（需求卡里的"档位"，没有就按均衡）：
    - 省钱：餐厅优先选人均低的（同类里挑评分不错、人均最低的）；多安排不花钱的街区、公园、江边；交通只用步行和公共交通，不打车。
    - 均衡：评分和价格都看，默认做法。
    - 尽兴：每类都挑评分最高的，不看价格；路远可以打车（save_itinerary 的 transport 用 driving）。
    门票价格查不到：不要写具体票价，也不要说某个景点"免费"，除非它是街区、公园、江边这类公共空间。
    用户说"换成 X 档"时，更新需求卡的档位，按新档位重新挑地点，再 save_itinerary。
```

**(2) 花费明细（程序算，不过模型的手）**

`compute_itinerary` 在返回的行程里加一个键 `costs`（原有的 `spend_per_person` 保留不动）：

```jsonc
"costs": {"transport": 10.0, "taxi": 0.0, "food": 189.0, "other": 0.0, "total": 199.0}
```

- `transport`：各段路 `travel.mode == "公共交通"` 的 `fee_yuan` 之和。
- `taxi`：各段路 `travel.mode == "打车"` 的 `fee_yuan` 之和（整车价）。
- `food`：`icon` 是 `🍜`、`☕`、`🍸` 的站的 `cost_per_person` 之和。
- `other`：其它 `kind == "place"` 的站的 `cost_per_person` 之和。
- `total`：以上四项相加。全部保留 1 位小数（`round(x, 1)`）。缺的值按 0。
- v2.4.2：很近的两站不打车——`app/tools/amap.py` 的 `route_between` 里，直线距离 1 公里以内，就算指定了打车也改成步行（M6 验收时尽兴档把外滩边上的两站排成了「打车 48 分钟、8.5 公里」）。测试 `tests/unit/test_route_short_taxi.py`。
- v2.4.1：M12 加的「预算由程序把关」改用 `costs.total` 来比（没有 `costs` 的旧行程仍用 `spend_per_person`），这样提醒里的数字和网页上显示的「人均约 X 元」是同一个数。

**(3) 网页**

- `#head` 里原来的 `人均约 X 元` 改用 `costs.total`（没有 `costs` 的旧行程仍用 `spend_per_person`）；为 0 时不显示。点这个标签，在 `#head` 下面展开 / 收起一行明细，只写不为 0 的项：
  `公共交通 {transport} 元 · 打车 {taxi} 元（整车） · 吃喝 {food} 元 · 其它 {other} 元 · 门票没算进去（地图数据里没有票价，以现场为准）`
- `#trip`（需求标签那一排）末尾加三个档位小按钮：`💰 省钱`、`⚖️ 均衡`、`🎉 尽兴`。当前档位（`trip_request.tier`，没有就是均衡）高亮。点击：有行程时 `send("换成{档位}档，重新排一遍")`；没有行程时 `send("我想要{档位}档")`。v2.4.1：手机宽度下那一排是横向滚动的，三个档位按钮排到最前面（CSS `order: -1`），不用滑就看得见。

**(4) 验收**

- [ ] 单元测试：手写一份含步行 / 公共交通 / 打车三段路、餐厅 / 景点两类站的数据，`costs` 五个数都对。
- [ ] 网页：点人均标签能展开明细，数字和各站、各段路上显示的能对上。
- [ ] 同一句请求分别用「省钱」和「尽兴」各排一次（2 次真实对话）：省钱档没有打车段。把两次的 `costs.total` 记进 PROGRESS.md（省钱档理应更低；如果不是，如实记录，不要为了通过去改数据）。

### 12.3 F8：产品名集中到一处（M6）

现在产品叫「旅行管家」，用户可能改名。改名应该只动 `.env` 的一行。

1. `.env.example` 加两行；**真实的 `.env` 不要动**（v2.4.1：用户 2026-11-12 要求不读不改 `.env`。不写这两行时程序用默认值，用户想改名时自己在 `.env` 里加一行 `APP_NAME=新名字`）：
   ```
   APP_NAME=旅行管家
   APP_TAGLINE=说一句话，几秒看懂行程
   ```
2. `frontend/main.py`：读这两个环境变量（缺省值同上）；`GET /api/config` 的返回里加 `app_name`、`app_tagline`；`/share`、`/wall` 页面里的产品名用它。
3. 网页：加载 `/api/config` 后，把页面标题（`document.title`）、顶栏的名字和副标题、欢迎语里出现产品名的地方都换成配置里的值（给这些元素加 `data-app-name` / `data-app-tagline` 属性，统一替换）。顶栏那个圆角方块里的字用产品名的第一个字。
4. `app/agent.py`：`INSTRUCTION` 开头的 `你是「旅行管家」` 改成 `你是「{app_name}」`，`build_instruction` 里用环境变量 `APP_NAME` 替换。
5. 种子数据里的名字不改文件，改显示：`kind == "editor"` 的攻略作者显示成 `{APP_NAME}编辑部`；`kind == "seed"` 的明信片寄件人显示成 `{APP_NAME}`。
6. `build_ics` 的 `app_name` 传 `APP_NAME`。

实际做法（v2.4.1，Claude 实施时定的）：产品名统一从新文件 `app/branding.py` 取（`app_name()`、`app_tagline()`）。注意 `frontend/agent_client.py` 里已经有一个同名常量 `APP_NAME`，那是 ADK 的应用代号（环境变量 `AGENT_APP_NAME`），和产品名不是一回事，不要混用。明信片的寄件人显示留到 M3 一起做。

**用户确认补充（2026-11-16，图标）**：用户要求“原创并替换应用图标”，并明确不要首字“下”方块。因此上面第 3 条“顶栏那个圆角方块里的字用产品名的第一个字”由本条取代：顶栏、浏览器标签和手机主屏图标统一用 `frontend/static/brand/` 里的原创图形（站点圆环带向前的尖）；`applyBrand()` 只替换名称和副标题文字，不再重写图标。名称仍集中来自 `/api/config`，不加 PWA / Service Worker / 新库。设计说明见 `docs/competition/claude-v2/README.md`。

验收：

- [ ] 用环境变量临时改名来测，不改 `.env`：`APP_NAME='下一站' ./start.sh`，两个服务都会用新名字：网页标题、顶栏、欢迎语、信封上的寄件人、编辑精选的作者、`/share`、导出的日历文件末尾，全部变成新名字；智能体自我介绍也用新名字。测完改回去。
- [ ] `grep -rn "旅行管家" app frontend --include=*.py --include=*.js --include=*.html --include=*.css` 的结果里，只剩"缺省值"和注释。

### 12.4 F9：就在附近（M7）

**(1) 浏览器里把 GPS 坐标换成高德坐标（纯计算，不调接口）**

手机给的是国际通用的 GPS 坐标（WGS-84），高德用的是国内的偏移坐标（GCJ-02），差几百米，必须换算。新文件 `frontend/static/coord.js`，内容**照抄**（已和高德官方换算接口对过，误差小于 1 米：实测上海 0.00、北京 0.13、广州 0.34、成都 0.68 米；v2.4.6 更正，原来写的「小于 0.1 米」只对上海成立）：

```js
// GPS 坐标（WGS-84）→ 高德坐标（GCJ-02）。中国大陆以外的点原样返回。
window.TGCoord = (() => {
  const A = 6378245.0, EE = 0.00669342162296594323, PI = Math.PI;
  const outOfChina = (lng, lat) => !(lng > 73.66 && lng < 135.05 && lat > 3.86 && lat < 53.55);
  function tLat(x, y) {
    let r = -100.0 + 2.0 * x + 3.0 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * Math.sqrt(Math.abs(x));
    r += (20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0 / 3.0;
    r += (20.0 * Math.sin(y * PI) + 40.0 * Math.sin(y / 3.0 * PI)) * 2.0 / 3.0;
    r += (160.0 * Math.sin(y / 12.0 * PI) + 320 * Math.sin(y * PI / 30.0)) * 2.0 / 3.0;
    return r;
  }
  function tLng(x, y) {
    let r = 300.0 + x + 2.0 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * Math.sqrt(Math.abs(x));
    r += (20.0 * Math.sin(6.0 * x * PI) + 20.0 * Math.sin(2.0 * x * PI)) * 2.0 / 3.0;
    r += (20.0 * Math.sin(x * PI) + 40.0 * Math.sin(x / 3.0 * PI)) * 2.0 / 3.0;
    r += (150.0 * Math.sin(x / 12.0 * PI) + 300.0 * Math.sin(x / 30.0 * PI)) * 2.0 / 3.0;
    return r;
  }
  function wgsToGcj(lng, lat) {
    if (outOfChina(lng, lat)) return [lng, lat];
    let dLat = tLat(lng - 105.0, lat - 35.0), dLng = tLng(lng - 105.0, lat - 35.0);
    const rad = lat / 180.0 * PI, magic = 1 - EE * Math.sin(rad) * Math.sin(rad), sq = Math.sqrt(magic);
    dLat = (dLat * 180.0) / ((A * (1 - EE)) / (magic * sq) * PI);
    dLng = (dLng * 180.0) / (A / sq * Math.cos(rad) * PI);
    return [lng + dLng, lat + dLat];
  }
  return { wgsToGcj, outOfChina };
})();
```

自测（加进 `frontend/static/selftest.html`；M4 还没做的话就新建这个页面）：

| 输入（经度, 纬度） | 高德官方换算的结果 | `coord.js` 算出来的（和官方相差不到 1 米就算通过） |
| --- | --- | --- |
| 121.2977, 31.1876 | 121.302174, 31.185598 | 121.302174, 31.185598 |
| 104.0787, 30.6570 | 104.081233, 30.654597 | 104.081227, 30.654593（差 0.68 米） |
| 139.7967, 35.7148（东京） | 原样不变 | 原样不变（必须一模一样） |

**(2) 网页**

灵感页的 🎲 按钮下面、以及聊天区欢迎语里，加按钮 `📍 就在附近玩`，副文字 `用你现在的位置，找走路能到的地方`；按钮下一行灰字：`只在你点了以后获取一次位置，用来找附近的地方。`

点击：`navigator.geolocation.getCurrentPosition(成功, 失败, {enableHighAccuracy: true, timeout: 8000, maximumAge: 60000})`。

- 成功：换算、各保留 6 位小数，`send(消息)`，格式（**一个字都不要改**）：
  `今天我在这里（坐标 {经度},{纬度}），想就在附近 1 公里内、走路能到的地方玩{时段}，直接排`
  时段：现在不到 11:00 → `一上午`；不到 17:00 → `一下午`；否则 `一晚上`。
  v2.4：「就在附近」按钮旁边再加一个小按钮 `轻松逛 2 小时`，点它时消息里的 `{时段}` 用 `2 小时，轻松一点、少走路`（给不想跑远、不想太累的人）。
- 失败（用户拒绝、超时、浏览器不支持、不是 https）：在聊天区显示一条提示（`addMsg("error", ...)`）：
  `没拿到你的位置。直接告诉我你在哪也行，比如「我在国家会展中心」。`
- 位置在中国大陆以外（`TGCoord.outOfChina`）：显示 `目前只支持中国大陆的城市（地图数据来自高德）。`，不发消息。

**(3) 后台：坐标要能变成"某某附近"**

`app/tools/amap.py` 的 `resolve_place`，输入是 `"经度,纬度"` 时，改成调高德逆地理编码（**走 `_get`**）：

```
_get("/v3/geocode/regeo", {"location": "<经度>,<纬度>", "extensions": "all", "radius": 300}, ttl=7 * DAY)
```

从返回的 `regeocode` 里取：

- 名字：依次取第一个有值的：`aois[0].name`、`pois[0].name`、`addressComponent.township`、`formatted_address`；后面加「附近」。
- 城市：`addressComponent.city` 是非空字符串就用它，否则用 `addressComponent.province`（直辖市的 `city` 是空列表 `[]`）；去掉末尾的「市」。
- 返回 `{"name": 名字, "location": 原坐标, "citycode": addressComponent.citycode, "city": 城市, "address": formatted_address}`。
- 逆地理编码出错时退回原来的做法（名字就是坐标串），不要让整个工具失败。

另外三处配合：

1. `search_places`：返回结果里加一个顶层键 `"city"`：给了 `near` 且解析出了城市就用它；否则用第一条结果的 `cityname`（高德 POI 自带，去掉「市」）；都没有就用传入的 `city`。
2. `get_weather`：`city` 参数允许传 `"经度,纬度"`（直接用这个坐标查，地名用 `resolve_place` 的结果）。
3. `_links`：小红书的搜索词从 `店名` 改成 `城市 店名`（例：`成都 钟水饺`），不同城市的同名店不会混。

**(4) 指令加第 18 条（原文照抄）**

```
18. 位置：用户消息里有"坐标 经度,纬度"时，save_itinerary 的 start_point、search_places 的 near、get_weather 的 city 都原样填这串坐标（一位数字都不要改）；
    search_places 的 radius_m 不超过 1000，save_itinerary 的 transport 用 walking。之后各工具的 city 参数用 search_places 返回的 city。
```

**(5) 验收**

- [ ] `selftest.html` 里三组坐标通过。
- [ ] 离线测试：把 `_get` monkeypatch 成返回一段逆地理编码数据，`resolve_place("121.302174,31.185598")` 的名字以「附近」结尾、`city == "上海"`；`city` 字段是 `[]`、`province` 是「上海市」时也得到「上海」。
- [ ] 电脑 Chrome：开发者工具 → More tools → Sensors，把位置设成纬度 30.6570、经度 104.0787（成都春熙路），点「📍 就在附近玩」→ 发出的消息里坐标是 `104.081227,30.654593`（`coord.js` 的结果，和高德官方的 `104.081233,30.654597` 相差 0.68 米）；行程的出发点叫「…附近」；每一站离出发点的直线距离都不超过 1.3 公里；天气是成都的；小红书链接里有「成都」。
- [ ] 拒绝定位权限 → 看到那句提示，没有发消息。

### 12.5 F10：全国可用（M7）

引擎本来就按城市参数工作，高德覆盖全国。要补的是默认值、界面和种子数据。

**(1) 城市选择**

灵感页顶部加一行：`城市` + 一个文本框（带下拉候选：上海、北京、杭州、成都、广州、深圳、南京、苏州、西安、重庆、武汉、长沙、厦门、青岛），默认 `上海`，记在 `localStorage.tg_city`。

- `GET /api/guides` 加查询参数 `city`（`storage.list_guides` 加同名过滤）。灵感页按当前城市取攻略；「编辑精选」「达人攻略」没有该城市的攻略时整节不显示。
- `GET /api/inspire/themes` 加查询参数 `city`：是 `上海`（或没传）→ 返回 `seed/themes.json`；其它城市 → 返回 `seed/themes_generic.json`（**附录 D**，原样写入），并把每条 `prompt` 里的 `{city}` 换成城市名。
- 🎲 和示例按钮发出的消息不变；非上海城市时，聊天区原来的三个上海示例按钮隐藏。

**(2) 指令加第 19 条（原文照抄）**

```
19. 城市：用户说了城市，所有工具的 city 参数都用它；没说城市但给了坐标，用 search_places 返回的 city；都没有才用上海。
    活动库目前只有上海的活动：别的城市 find_events 没结果时照实说"这个城市暂时没有活动数据"。
    用户要去中国大陆以外的城市时，如实说"目前只支持中国大陆的城市，地图数据来自高德"，不要硬排。
```

**(3) 验收**

- [ ] 城市切到「成都」：编辑精选不显示；🎲 抽到的主题消息里有「成都」。
- [ ] 2 次真实对话：`明天下午在成都，从春熙路出发，想逛太古里、喝茶，晚上吃火锅，直接排` 和 `这周六在北京，从南锣鼓巷出发，逛胡同、喝咖啡，晚上吃烤鸭，直接排`。每次都检查：所有站的 `address` 或坐标确实在那个城市；天气是那个城市的；地铁线路名是那个城市的；没有上海的地点混进来。
- [ ] 把成都那份「存成攻略（公开）」：城市切回上海时列表里看不到它，切到成都能看到。
- [ ] 问 `帮我排东京一日游`：智能体如实说只支持中国大陆，没有编行程。

#### 12.5.1 实施记录（M7，v2.4.6，Claude 实施时定的）

§12.4、§12.5 的做法没有变；`coord.js`、`seed/themes_generic.json`、指令第 18、19 条和上面的原文一字不差（有测试盯着）。实施时补上的细节：

1. **坐标换算的精度**：`coord.js` 的公式和高德官方换算接口相差不到 1 米（实测上海 0.00、北京 0.13、广州 0.34、成都 0.68 米）。`selftest.html` 按「和官方结果相差不到 1 米」判定通过；成都春熙路那组，网页实际发出去的坐标是 `104.081227,30.654593`。
2. **逆地理编码**（`app/tools/amap.py` 的 `_regeo`）：高德没有数据的字段给的是空列表 `[]`，不是空字符串，取值时都先判断；返回里多带一个 `adcode`（天气的备用接口要用）。四种名字都没有时退回老办法（名字就是坐标串）。
3. **地点自己在哪个城市，以高德给的为准**：`_place()` 用地点自带的 `cityname` 生成小红书 / 点评链接，并多带一个 `citycode`（算公交地铁路线用）。这样就算调用时 `city` 还是默认的上海，按坐标在成都找到的店，链接和路线也是成都的。
4. **行程跟着出发点的城市走**：`compute_itinerary` 里，出发点解析出来带 `city`（坐标出发、或地点表里存过）时，天气、路线、行程的 `city` 都用它，不管调用时 `city` 填了什么。
5. **「就在附近」**（新文件 `frontend/static/nearby.js`）：取位置的那几秒，按钮副文字显示 `正在获取你的位置…` 并禁用；失败和「不在中国大陆」的提示在手机上会自动切到「对话」页。位置只在点了按钮以后取一次（`getCurrentPosition`），不会持续跟踪。
6. **城市选择**：`<input id="city" list="city-options" maxlength="10">`，在灵感页最上面；输入「成都市」按「成都」算，清空就回到上海。城市名会被填进发给智能体的话里，所以后台先过 `clean_text`（带链接、联系方式的返回 422）。「我的攻略和收藏」按编号取，不受城市影响。
7. **人群卡片配合城市**（§15.1 做的时候还没有城市选择）：选的不是上海时，发出去的话前面加一句 `在{城市}，`，不然智能体会按上海去找出发点。
8. **寄语的一处改动**（§15.2.1，属于 M13 的代码，M7 验收时发现）：成都那天预报「小毛毛雨、降雨 4%」，原来会写成「那天多半有雨（降雨 4%）」，自相矛盾。现在降雨概率不到 60% 但预报里写着有雨时，写成 `那天预报有{天气}，包里放把伞。`

### 12.6 F11：规划控「我来定，你来算」（M8）

> 2026-11-16 用户要求把剩余内容实施，M8 从路线图转入本轮；M4按用户新答复放到其他内容完成后。用户已确认未知地点处理：**先报告缺失，补正后再排**。这覆盖下文旧“没找到的站仍排、其他站照常”的描述：缺失任一地点或出发点时返回核对报告和完整 asked_vs_found，原行程不变，不用未知交通拼时间；补正后重新提交清单再计算。私有草稿必须核对当前用户所属关系，不能凭草稿编号读取他人清单。

> **2026-11-16 补充：写明类别却被地图分类证实跨类时，只报告、不排入。** 依据：用户原话“然后根据我的要求，让claude帮我把问题都解决并验收，一起按顺序解决，最后再添加增强功能”，以及 Codex 此前已向用户说明的 M8 最小修复建议（本条是接续该建议，不是用户逐字规定的规则）。这补充下文第 3 步的“取第一条”：仍然只取高德第一条，但清单那一行写明了类别（咖啡、餐厅/火锅等餐饮词、桌游/密室/剧本杀），而返回地点的高德分类代码有效、在官方分类表里、全部落在对得上的大类之外，且地点自己的名称/分类/标签也没提到那一类时，视为已证实跨类：在核对报告里逐条说明（找到的是谁、是什么分类、和你写的哪一类对不上），保留完整 `asked_vs_found`，原行程不变，不计算、不保存；用户补正后重新提交再算。不比较名字像不像，不设相似度阈值，不自动换店。分类代码缺失/格式不对/不在官方表、同一行还带别的类别词（“咖啡博物馆”“公园路咖啡馆”）、或地点开在商场里，都不算证实，照旧排入并把对照交给用户确认——这类情况不声称已核实。实现在 `app/place_match.py`；类别识别模块由 `frontend/place_categories.py` 移到 `app/place_categories.py`（网页后台原导入路径保留）。

有些人喜欢自己做规划，不想被 AI 安排。给他们的不是"替你决定"，而是"替你检查"：用户自己列地点和顺序，程序算时间和路线、查那天开不开门、提示哪里会出问题。**除非用户明确要求，不替换、不删除、不增加用户清单里的地点。**

为了保证清单一个字都不走样，清单**不经过模型转述**：网页把清单存进数据库，只把编号交给智能体（和「攻略编号」同一个思路）。

**(1) 表和存取**

```sql
CREATE TABLE IF NOT EXISTS plan_drafts (
    id TEXT PRIMARY KEY,          -- new_id("p")
    owner_user_id TEXT NOT NULL,
    payload TEXT NOT NULL,        -- JSON：{"city","date","start_time","start_point","lines":[...],"allow_reorder":bool}
    created REAL NOT NULL
);
```

`app/storage.py`：`save_plan_draft(draft_id, owner_user_id, payload: dict) -> None`、`get_plan_draft(draft_id) -> dict | None`（返回 payload）。

**(2) 接口 `POST /api/plans`**

请求：`{"user_id", "session_id", "city": "上海", "date": "2026-11-14", "start_time": "10:00", "start_point": "人民广场", "lines": ["上海博物馆", "12:00 人和馆", "外滩"], "allow_reorder": false}`

1. 校验 id；`_check_quota(request, "plan", 20)`。
2. `date` 必须是 `YYYY-MM-DD` 且不早于今天（Asia/Shanghai）；`start_time` 必须是 `HH:MM`；否则 422，`detail` 用中文说明哪一项不对。
3. `city`：`clean_text(max_len=10, min_len=1, field="城市")`；`start_point`：`clean_text(max_len=30, min_len=1, field="出发点")`。
4. `lines`：去掉空行后必须有 2–12 行，否则 422 `"清单要写 2 到 12 个地方"`；每行 `clean_text(max_len=40, min_len=1, field=f"清单第 {n} 行")`。
5. 存库，返回 `{"draft_id": "p..."}`。

**(3) 新文件 `app/tools/plancheck.py`**

```python
def parse_line(line: str) -> dict:
    """"12:00 人和馆" → {"asked": "12:00 人和馆", "name": "人和馆", "start_at": "12:00"}；
    "外滩" → {"asked": "外滩", "name": "外滩", "start_at": ""}。
    时间只认行首的 H:MM 或 HH:MM（冒号可以是全角"："），后面要有空格或直接跟文字；小时 0–23、分钟 0–59，否则整行当地名。"""

def best_order(start: str, points: list[str]) -> list[int]:
    """返回访问顺序（points 的下标列表），使得从 start 出发依次走完各点的直线总距离最短（不用回到起点）。
    start 和 points 都是"经度,纬度"。点数 ≤ 8：穷举全部排列；> 8：最近邻（每次去最近的还没去过的点）。
    总距离相同时，取字典序最小的下标排列（保证结果固定）。距离用 amap.py 里的 _distance_m。"""

async def check_plan(tool_context: ToolContext, draft_id: str, use_suggested_order: bool = False) -> dict:
    """体检用户自己列的行程清单：按用户写的地点和顺序算时间、路线，查那天的营业时间，指出问题。
    用户消息里有"清单编号 xxx"时调用。不要自己替用户换地点、加地点、删地点。

    Args:
        draft_id: 清单编号，例如"p7k2m9qa"。
        use_suggested_order: 用户说"采用省时顺序"时填 True，其它情况不填。

    Returns:
        itinerary_id、problems（每个问题一句话）、asked_vs_found（用户写的 → 实际找到的地点和地址）、
        suggestion（调一下顺序能省多少分钟；没有更省的就是 null）。
    """
```

`check_plan` 的步骤：

1. `storage.get_plan_draft_for_owner(draft_id.strip(), 当前会话的用户)`；不存在或不属于本人 → `{"error": "没有这份清单"}`。只接受本次用户消息明确给出的同一编号，不能从历史聊天重放旧清单。
2. 每行 `parse_line`。
3. 同时（`asyncio.gather`）解析出发点（`resolve_place(start_point, city)`）和每个地名（`search_places(name, city=city, limit=1)`，取第一条；没结果就是没找到）。出发点解析失败 → `{"error": "没找到出发点「…」，换个写法试试"}`。
4. 先核对所有地点。任一没找到时返回中文 `error`、`draft_id`、`problems` 和完整 `asked_vs_found`，不提交、不覆盖原行程；网页显示核对报告并保留清单供补正。全部找到后组 `stops`：`{"ref": 地点 id, "start_at": 用户写的时间}`。不填 `stay_min`（用默认时长）。
5. 要不要调顺序：`draft.allow_reorder` 或 `use_suggested_order` 为真，**并且**没有任何一行写了时间，**并且**所有地点都找到了 → 用 `best_order` 重排。否则保持用户的顺序。
6. `it = await compute_itinerary(..., title=f"我的清单 · {M}月{D}日", itinerary_id=<同 save_itinerary 的算法>)`；有 `error` 直接返回。
7. 建议：第 5 步没有重排、没有任何一行写了时间、全部地点都已找到且不少于 3 个时，用 `best_order` 算一个顺序；和用户的顺序不同就再 `compute_itinerary` 一次；如果路上总时间少了 **10 分钟以上**：
   `suggestion = {"order": [按新顺序的地点名], "saves_min": 省下的分钟数, "total_travel_min": 新顺序的路上总时间}`。否则 `None`。
8. 给行程的每一站加 `asked`（用户原来写的那一行）。
9. `it["plan_check"] = {"draft_id": ..., "kept_order": <第 5 步有没有保持用户顺序>, "problems": [...], "suggestion": suggestion}`。
   `problems`：每一站的每条 `warnings` 变成一句 `第 {n} 站「{name}」：{warning}`。
10. `result = commit_itinerary(tool_context, it)`，再加上 `problems`、`suggestion`、`asked_vs_found`（`[{"asked": ..., "found": 找到的地点名或"没找到", "address": ...}]`），以及
    `"tip": "只说体检结论：有几个问题、分别是什么、怎么改最省事；没问题就说可以放心出发。不要替用户换地点。"`。

注册：加进 `app/tools/__init__.py` 和 `app/agent.py` 的 `tools`（放在 `use_guide` 后面）；`TOOL_STATUS` 加 `"check_plan": "体检你的清单"`；§4.11 第 (3) 条的兜底同样适用。

**(4) 指令加第 20 条（原文照抄）**

```
20. 规划控：用户消息里有"清单编号 xxx"时，调用 check_plan（用户说"采用省时顺序"就把 use_suggested_order 设为 True）。
    这是用户自己定的行程：不要替换、删除、增加清单里的地点，也不要改顺序，除非用户明确要求。
    回复只说体检结论：几个问题、各是什么、怎么改最省事（比如"把 XX 挪到上午"或"换个日子"）；有 suggestion 就提一句能省多少分钟；
    找到的地点和用户写的不一样时（asked_vs_found），提醒用户确认是不是这一家。
```

**(5) 网页**

灵感页 🎲 的旁边（手机上是下面）加按钮 `📝 我有自己的清单`，副文字 `你定去哪，我来算时间和路线`。点击弹出对话框：

| 控件 | 默认值 / 说明 |
| --- | --- |
| 城市 | 当前城市（§12.5；M7 还没做就是 `上海`） |
| 日期、出发时间 | 同 §6.3 的规则；出发时间默认 `10:00` |
| 出发点 | 文本框，placeholder `酒店、地铁站，或任何一个地点`，必填 |
| 清单（多行文本框，8 行高） | placeholder（三行）：`一行写一个地方，按你想去的顺序。` / `想固定时间就写在前面，比如：` / `12:00 人和馆` |
| 勾选框 `顺序可以帮我调，怎么省时间怎么来` | 默认不勾 |
| 按钮 `开始体检` | |

提交 `POST /api/plans`（错误处理同 §6.4）→ 成功后关闭对话框，`send("体检我的清单（清单编号 {draft_id}）")`。

行程有 `plan_check` 时，在时间线上方显示**体检报告条**（`<div id="plan-report">`）：

- 没有问题：绿色 `✅ 体检通过：照你的安排走得通，路上一共 {total_travel_min} 分钟。`
- 有问题：橙色 `体检发现 {n} 个问题`，下面逐条列出 `problems`。
- 有 `suggestion`：再加一行 `💡 调一下顺序能少走 {saves_min} 分钟：{地点名用 → 连接}`，两个按钮：`采用这个顺序` → `send("采用省时顺序（清单编号 {draft_id}）")`；`保持我的顺序` → 只是把这一行收起来（记在 `sessionStorage`）。
- 每一站的卡片上，如果有 `asked` 且去掉行首时间后的文字不等于站名，加一行小灰字：`你写的：{asked}`。

**(6) 验收**

- [ ] 单元测试 `tests/unit/test_plancheck.py`：
  - `parse_line`：`"12:00 人和馆"`、`"9：30外滩"`、`"外滩"`、`"25:00 x"`（当地名）、`"2024 咖啡"`（当地名）。
  - `best_order`：起点 `"0,0"`，点 `["0,3", "0,1", "0,2"]`（经度都是 0，纬度递增）→ `[1, 2, 0]`；9 个点走最近邻且不报错；两个点距离相同 → 下标小的在前。
- [ ] 接口测试：少于 2 行 422；过去的日期 422；行里带网址 422；正常返回 `draft_id`。
- [ ] 集成测试（真调高德）：清单 `["上海博物馆东馆", "外滩", "武康大楼"]`，日期选下一个**周二**，从「人民广场」出发 → `problems` 里有上海博物馆东馆那天不开门的一条；三个地点都在 `asked_vs_found` 里且 `found` 不是「没找到」；行程里各站顺序和清单一致。
- [ ] 网页（2–3 次真实对话）：填上面的清单 → 报告条显示问题；智能体的回复没有擅自换掉任何一站；有省时建议时点「采用这个顺序」→ 行程顺序变了，报告条更新。
- [ ] 清单里故意写一个不存在的名字（如 `阿斯顿发射点咖啡`）→ 报告明确该项未找到，其他项显示实际匹配结果；原行程不变，不能伪造缺失站交通或悄悄删站。补正并重新提交后再计算整天。

---

## 13. 路线图（只写进路演材料，**这次不实现**）

用户提过、现在做不了或不该做的，以及原因（写 PPT 时可以直接用）：

| 想法 | 为什么这次不做 | 以后怎么做 |
| --- | --- | --- |
| 跨城：哪天去便宜、订来回 | 机票每天的价格要付费数据接口；下单涉及付款，不该由 AI 代付 | 高德能给高铁车次和票价（已实测），先做"怎么去 + 票价 + 跳转 12306"；机票接正规的价格接口 |
| 多平台比价 | 美团、点评、携程不开放接口，爬取违规 | 现在所有数字来自高德并标明来源，附各平台搜索链接；以后谈官方合作接口 |
| 自动订位、排号提醒 | 没有公开接口，需要操作用户的微信小程序账号 | 现在给餐厅电话 + 日历提醒；以后对接商家的预约接口 |
| 全世界 | 高德没有海外数据（已实测） | 地图层做成可切换的：国内高德、海外谷歌地图（架构已预留） |
| 宅家攻略 | 偏离"出门玩"的主线 | 「就在附近」先覆盖"不想跑远"的人；以后加不带地点的自定义事项 |
| 免费礼物、薅羊毛 | 没有可靠的数据来源，不能编 | 现在只列活动库里标明免费开放的活动；以后接活动平台的官方数据 |
| 精确到元的总花费 | 高德不提供景点门票价格 | 现在算交通 + 吃喝并明确写"门票没算"；以后接票务数据 |
| 成就、段位 | 要反复用才有意义，现场观众只玩两分钟；先把足迹做出来 | 足迹页按真实记录发徽章（去过 5 家咖啡店、3 座城市……），数字都来自足迹数据 |
| 像游戏那样捏脸 | 需要一整套美术素材，来不及 | 现在是 6 个旅伴表情 + 起名字；以后做可换装的旅伴形象 |
| 现场大屏（M5）、规划控（M8） | 为了给人群场景和旅伴寄语腾时间，v2.4 起排到最后 | 说明已经写好（§9、§12.6），有时间就做 |

---

## 14. 第三批功能（v2.3 新增，M9–M11）

用户 2026-11-11 提出三件事：

1. 模型有快有慢：`gemini-3.8-flash` 快但粗，`gemini-4-argon` 慢但细。**让用的人自己选**：着急用快的，不着急用细的。
2. 展示的时候，把两种的差别**摆出来给别人看清楚**。
3. **记下去过的行程**，以后能回看，还能导出成一张图。

对应三个功能：**F12 快排 / 精排（M9）**、**F13 我的足迹（M10）**、**F14 比一比（M11）**。先后顺序见 §10。

三条总原则（比具体写法更重要）：

- 两种速度用的是**同一套指令、同一批工具、同一份地图数据，只换模型**。不许给某一种速度单独加指令、单独加工具。这也是路演要讲的一句话：「换大脑不用改身体」。
- 所有数字（用了几秒、查了几次、排了几站、走了几公里）**都由程序数出来**。不许让模型写这些数字，不许把数字写死在页面里。
- 足迹只属于这个浏览器里的 `tg_user`。不公开、不上大屏、不进攻略库。

### 14.1 F12：快排 / 精排（M9）

**Claude 已经实测过的事实（2026-11-11，可以直接依赖）：**

- ADK 的 `LiteLlm` 发请求时用的是 `llm_request.model or self.model`。所以在 `before_model_callback` 里改 `llm_request.model`，就能**每条消息**换一次模型，密钥和入口网址不变。
- `/run_sse` 的请求体里带 `"stateDelta": {"speed": "fast"}`，这个值会写进会话状态，回调里用 `callback_context.state.get("speed")` 读得到。
- 同一个会话里按 快 → 细 → 快 连发三条：上下文不丢，工具照常调用。
- `/run_sse` 吐出来的每个事件里有 `modelVersion`（如 `gemini-4-argon`），这是平台回报的**真实模型名**。

#### 14.1.1 环境变量

`.env` 里 Claude 已经加好下面两行（你**不要动 `.env`**）；你只需要把同样的三行说明加进 `.env.example`（值照抄，不含密钥）：

```
CONTEST_MODEL='gemini-4-argon'         # 精排用的模型（原来就有）
CONTEST_MODEL_FAST='gemini-3.8-flash'  # 快排用的模型（v2.3 新增）
SPEED_DEFAULT='fine'                   # 新用户默认哪一种：fast 或 fine
```

只有 `MODEL_PROVIDER=contest`、两个模型名都填了、而且不一样，才算「开了双模式」。没开时：网页上不显示快 / 精的开关，一切行为和现在完全一样。

#### 14.1.2 新文件 `app/speeds.py`（照抄）

```python
"""快排 / 精排：两种速度各用哪个模型。纯函数，不 import ADK，网页后台也能用。"""

import os

LABELS = {"fast": "⚡ 快排", "fine": "🎯 精排"}


def speed_models() -> dict[str, str]:
    """返回 {"fast": 模型名, "fine": 模型名}；没开双模式时返回 {}。"""
    if os.getenv("MODEL_PROVIDER", "").strip().lower() != "contest":
        return {}
    fine = os.getenv("CONTEST_MODEL", "").strip()
    fast = os.getenv("CONTEST_MODEL_FAST", "").strip()
    if not fine or not fast or fine == fast:
        return {}
    return {"fast": fast, "fine": fine}


def default_speed() -> str:
    value = os.getenv("SPEED_DEFAULT", "").strip().lower()
    return value if value in LABELS else "fine"


def normalize_speed(value: str) -> str:
    """网页传来的值不认识，就用默认的。"""
    return value if value in LABELS else default_speed()
```

#### 14.1.3 `app/model_config.py`：加一个回调（`build_model()` 一个字都不要动）

这是规则 4「不改模型连接逻辑」的**唯一例外**，只许加下面这一段：

```python
from .speeds import default_speed, speed_models


def pick_model_callback(callback_context, llm_request):
    """每次调用大模型之前：按这条消息带来的 speed 换模型。

    同一个会话里可以随时换；没开双模式时什么都不做。
    """
    models = speed_models()
    if not models:
        return None
    speed = callback_context.state.get("speed") or default_speed()
    llm_request.model = "openai/" + models.get(speed, models["fine"])
    return None
```

v2.4.2：`pick_model_callback` 在取 `speed` 之前先看 `callback_context.state.get("temp:model_override")`，有值就直接用它（见 §14.4.2）。

`app/agent.py`：`from .model_config import build_model, pick_model_callback`，在 `root_agent = Agent(...)` 里加一行 `before_model_callback=pick_model_callback,`。**指令 `INSTRUCTION` 不改。**

#### 14.1.4 新文件 `frontend/runmeter.py`（照抄）

```python
"""一次对话的计数器：用了多久、调了几次工具、排了几站。只数数，不改消息。"""

import time

SEARCH_TOOLS = {"search_places", "find_along_route", "find_events"}


class RunMeter:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self._t0 = clock()
        self._seen_calls: set[str] = set()
        self.tool_calls = 0
        self.searches = 0
        self.itinerary_seconds: float | None = None
        self.itinerary: dict | None = None
        self.error = False
        self.model = ""  # 平台回报的真实模型名

    def feed_raw(self, ev: dict) -> None:
        """喂入 ADK 的原始事件：只为了拿真实模型名。"""
        if ev.get("modelVersion"):
            self.model = str(ev["modelVersion"])

    def feed(self, msg: dict) -> None:
        """喂入 _translate 产出的每条消息。"""
        kind = msg.get("type")
        if kind == "status":
            call_id = msg.get("call_id") or ""
            if call_id and call_id in self._seen_calls:
                return  # 同一次工具调用在流里出现两遍时只数一次
            if call_id:
                self._seen_calls.add(call_id)
            self.tool_calls += 1
            if msg.get("tool") in SEARCH_TOOLS:
                self.searches += 1
        elif kind == "itinerary":
            if self.itinerary_seconds is None:
                self.itinerary_seconds = round(self._clock() - self._t0, 1)
            self.itinerary = msg.get("data") or {}
        elif kind == "error":
            self.error = True

    def result(self) -> dict:
        stops = (self.itinerary or {}).get("stops") or []
        return {
            "ok": bool(self.itinerary) and not self.error,
            "seconds": round(self._clock() - self._t0, 1),
            "itinerary_seconds": self.itinerary_seconds,
            "tool_calls": self.tool_calls,
            "searches": self.searches,
            "stops": len(stops),
            "warnings": sum(len(s.get("warnings") or []) for s in stops),
            "along": sum(len(places) for s in stops for places in (s.get("along") or {}).values()),
        }
```

#### 14.1.5 `frontend/main.py` 的改动

1. `_translate`：`status` 消息多带两个字段 —— `{"type": "status", "text": ..., "tool": name, "call_id": part["functionCall"].get("id", "")}`。
2. `ChatIn` 加 `speed: str = ""`。
3. `chat()` 里：`models = speed_models()`，`speed = normalize_speed(body.speed)`；`models` 非空时给 `payload` 加 `"stateDelta": {"speed": speed}`（`models` 为空时不加这个键）。
4. `stream()` 里：一开始 `meter = RunMeter()`；每解析出一个 ADK 事件先 `meter.feed_raw(ev)`；每条翻译出来的消息先 `meter.feed(msg)` 再 `yield`。最后的 `done` 改成：

   ```python
   done = {"type": "done", **meter.result()}
   if models:
       done["speed"] = speed
       done["model"] = meter.model or models[speed]
   yield _sse(done)
   ```

5. `GET /api/config` 的返回里加两项：

   ```python
   "speeds": [
       {"key": k, "label": LABELS[k], "model": models[k], "typical_seconds": None}
       for k in ("fast", "fine")
   ] if models else [],
   "speed_default": default_speed(),
   ```

   （`typical_seconds` 在 M9 里永远是 `None`，M11 才填，见 §14.3.3。）

§2.4 的表随之更新：`status` 多了 `tool`、`call_id`；`done` 多了 `ok`、`seconds`、`itinerary_seconds`、`tool_calls`、`searches`、`stops`、`warnings`、`along`，开了双模式时还有 `speed`、`model`；会话状态多了键 `speed`。

#### 14.1.6 网页

`index.html`：在 `<div id="quick"></div>` 和 `<form id="composer">` 之间加：

```html
<div id="speed" hidden>
  <div class="seg" role="group" aria-label="速度">
    <button type="button" data-speed="fast">⚡ 快排</button>
    <button type="button" data-speed="fine">🎯 精排</button>
  </div>
  <span id="speed-hint"></span>
</div>
```

`app.js`：

1. 拿到 `/api/config` 后（复用已有的那次请求，不要多请求一次）：`speeds.length === 2` 才去掉 `#speed` 的 `hidden`。
2. 当前速度 = `localStorage.tg_speed`（值是 `fast` 或 `fine` 才算数），否则用 `speed_default`。点按钮就切换、存进 `localStorage.tg_speed`、当前那个按钮加 class `on`。
3. `#speed-hint` 的文字（`{n}` 是该速度的 `typical_seconds`；是 `null` 时连同前面的 ` · ` 一起不显示）：
   - 快排：`赶时间选它 · 一般 {n} 秒出行程`
   - 精排：`不着急选它，查得更细 · 一般 {n} 秒出行程`
4. `send()` 发给 `/api/chat` 的 JSON 里加 `speed`（没开双模式时不加）。**正在等回答的时候两个按钮禁用**，答完恢复。
5. 收到 `done` 且里面有 `speed` 且 `itinerary_seconds` 不是 `null`：在这一轮智能体最后一条消息下面加一行小灰字（class `runinfo`）：`{label} · {model} · {itinerary_seconds} 秒出行程`。例：`⚡ 快排 · gemini-3.8-flash · 18.4 秒出行程`。刷新页面后这行字不用恢复。

`app.css`：`#speed` 一行排开、`gap: 8px`、小字号（12px）；`.seg` 是两个连在一起的圆角按钮，选中的那个用主题色底、白字；`.runinfo` 11px、灰色。手机宽度（375px）下 `#speed` 不许把输入框挤出屏幕：提示文字放不下就自动换到第二行。

#### 14.1.7 测试（不调大模型）

`tests/unit/test_speeds.py`（用 `monkeypatch.setenv` / `delenv`）：

| 情况 | 期望 |
| --- | --- |
| `MODEL_PROVIDER=contest`，两个模型不同 | `speed_models() == {"fast": "gemini-3.8-flash", "fine": "gemini-4-argon"}` |
| `MODEL_PROVIDER=deepseek` | `{}` |
| 没填 `CONTEST_MODEL_FAST` | `{}` |
| 两个模型名一样 | `{}` |
| `SPEED_DEFAULT` 没填 / 填 `fast` / 填 `abc` | `default_speed()` 分别是 `fine` / `fast` / `fine` |
| `normalize_speed("fast")`、`normalize_speed("x")` | `fast`、默认值 |
| `pick_model_callback`：state 是 `{"speed": "fast"}` | `llm_request.model == "openai/gemini-3.8-flash"` |
| `pick_model_callback`：state 是 `{}`，默认 fine | `llm_request.model == "openai/gemini-4-argon"` |
| `pick_model_callback`：没开双模式 | `llm_request.model` 保持原值不变 |

（`callback_context` 用 `types.SimpleNamespace(state={...})`，`llm_request` 用 `types.SimpleNamespace(model="原值")`。）

`tests/unit/test_runmeter.py`（用假时钟：一个每次调用返回列表里下一个数的函数）：

- 喂 3 条 `status`（`tool` 分别是 `get_weather`、`search_places`、`search_places`）→ `tool_calls == 3`、`searches == 2`。
- 两条 `status` 的 `call_id` 相同 → 只数 1 次；`call_id` 为空的两条 → 数 2 次。
- 时钟依次返回 `0, 12.34, 20.0`：构造、喂一条 `itinerary`、取 `result()` → `itinerary_seconds == 12.3`、`seconds == 20.0`。
- 第二条 `itinerary` 不改 `itinerary_seconds`，但 `stops` 按**最后一条**算。
- 行程有 2 站，第一站 `warnings` 2 条、第二站 `along` 3 条 → `stops == 2`、`warnings == 2`、`along == 3`。
- 喂过 `error` → `ok is False`；没喂过 `itinerary` → `ok is False`、`itinerary_seconds is None`。
- `feed_raw({"modelVersion": "gemini-3.8-flash"})` 后 `model == "gemini-3.8-flash"`。

#### 14.1.8 M9 验收（真实对话 4 次以内）

1. 打开网页：输入框上方出现 `⚡ 快排 / 🎯 精排`，默认选中的是 `SPEED_DEFAULT` 那个。
2. 选 `⚡ 快排`，点示例「科技周半日游」→ 出行程；回答下面有小灰字，里面的模型名是 `gemini-3.8-flash`。
3. **不新开行程**，切到 `🎯 精排`，说「把第 2 站换一家」→ 只有那一站变了；小灰字里的模型名是 `gemini-4-argon`。
4. 刷新页面 → 选中的还是 `🎯 精排`。
5. 等回答的时候两个按钮点不动。
6. 手机宽度 375px：开关和提示都看得见，页面不横向滚动。
7. 调试台（8080）照常能对话（没有 `speed` 时走默认）。
8. §2.6 的测试全过；§10.1 回归检查全过（回归检查用哪种速度都可以，**建议用快排，省时间**）。

「没开双模式时开关不出现」这一条由单元测试保证，**不要为了验收去改 `.env`**。

### 14.2 F13：我的足迹（M10）

一句话：行程走完了，点一下「去过了」，它就被拍一张快照存进「我的足迹」。足迹页是一张**深色地图上的发光飞线图**，下面有统计和时间线，还能把这张图导出成海报。

**样子以用户 2026-11-11 给的参考图为准（v2.3.1）：** 深蓝近黑的地图底，一条条发光的弧线把去过的地方连起来，每个地方是一个发光的小圆点；拉远了看是城市之间的大弧线（像航线图），拉近了看是一座城市里每次出行的小弧线。整页都是深色的。

看图：`docs/footprint-reference.png` 是用户给的参考图；`docs/footprint-test-city.jpg`、`docs/footprint-test-nation.jpg`、`docs/footprint-test-poster.jpg` 是 Claude 用 §14.2.6 的代码在浏览器里实际画出来的城市视野、全国视野（全国那张用的是测试坐标，只为了看效果）和海报。做出来应该和后三张一样。

为什么要拍快照：行程表 `itineraries` 的同一条记录会被后来的修改覆盖；足迹是「当时真的去了什么」，不能跟着变。

#### 14.2.1 表 `trips`（加进 `app/storage.py` 的建表语句）

```sql
CREATE TABLE IF NOT EXISTS trips (
    id TEXT PRIMARY KEY,                 -- 't' + new_id 9 位
    user_id TEXT NOT NULL,
    itinerary_id TEXT NOT NULL,          -- 来自哪份行程；同一个人同一份行程只留一条
    date TEXT NOT NULL,                  -- 行程那天，YYYY-MM-DD
    city TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    data TEXT NOT NULL,                  -- 记下那一刻的整份行程（JSON，结构同 §2.3）
    rating INTEGER NOT NULL DEFAULT 0,   -- 0 = 没打分；1–5 颗心
    note TEXT NOT NULL DEFAULT '',       -- 一句感想，最多 60 字
    created REAL NOT NULL,
    updated REAL NOT NULL,
    UNIQUE (user_id, itinerary_id)
);
CREATE INDEX IF NOT EXISTS trips_user_date ON trips (user_id, date);
```

#### 14.2.2 `app/storage.py` 新增函数

| 函数 | 作用 |
| --- | --- |
| `get_itinerary_for_user(itinerary_id, user_id) -> dict \| None` | 只有这份行程是这个人的才返回行程数据，否则 `None` |
| `list_user_itineraries(user_id, until_date) -> list[dict]` | 这个人 `date <= until_date` 的全部行程数据，按 `date` 从新到旧 |
| `save_trip(trip) -> dict` | 按 `(user_id, itinerary_id)` 存。**已经有这条时**：保留原来的 `id`、`created`、`rating`、`note`，只更新 `date`、`city`、`title`、`data`、`updated`。返回存好的那条 |
| `list_trips(user_id) -> list[dict]` | 这个人的全部足迹，按 `date` 从新到旧，同一天按 `created` 从新到旧 |
| `get_trip(trip_id, user_id) -> dict \| None` | 不是这个人的返回 `None` |
| `update_trip(trip_id, user_id, *, rating=None, note=None) -> dict \| None` | 只改传进来的那几项 |
| `delete_trip(trip_id, user_id) -> bool` | |

#### 14.2.3 新文件 `app/footprint.py`（纯函数，不 import ADK）

```python
def make_trip(itinerary: dict, *, user_id: str, now: float) -> dict
def trip_card(trip: dict) -> dict
def footprint_stats(cards: list[dict]) -> dict
def sample_trips(guides: list[dict], today: datetime.date) -> list[dict]
```

**`make_trip`** 返回：`{"id": new_id("t", 9), "user_id", "itinerary_id": itinerary["id"], "date": itinerary["date"], "city": itinerary.get("city") or "", "title": itinerary.get("title") or f"{date} 的行程", "data": itinerary, "rating": 0, "note": "", "created": now, "updated": now}`。

**`trip_card`**（给网页用的精简版，**不带出发点**）：

```json
{
  "id": "tk3m9x2p7q", "date": "2026-11-08", "weekday": "周日", "city": "上海",
  "title": "梧桐区 citywalk", "rating": 4, "note": "武康路人太多，下次早点去",
  "stops": [{"name": "武康大楼", "icon": "🏞", "start": "14:00", "end": "14:40", "location": "121.43,31.20"}],
  "stop_count": 5, "km": 4.2, "travel_min": 58, "spend": 454
}
```

- `stops`：只收有 `location` 的站，按原顺序。`stop_count = len(stops)`。
- `weekday`：用行程里的 `weekday`。
- `km`：行程里**所有站**的 `travel.distance_m` 加起来 ÷ 1000，保留 1 位小数（没有 `travel` 的算 0）。
- `travel_min`：行程的 `total_travel_min`，没有就 0。
- `spend`：行程有 `costs.total`（M6 之后才有）且是数字就用它；否则用 `spend_per_person`；都没有就 0。四舍五入成整数。

**`footprint_stats`** 返回：

```json
{
  "trips": 5, "places": 19, "km": 20.9, "travel_hours": 4.6, "spend": 1830,
  "cities": [{"name": "上海", "count": 5}],
  "icons": [{"icon": "🏞", "count": 10}, {"icon": "🍜", "count": 5}],
  "first_date": "2026-10-07", "last_date": "2026-11-04"
}
```

- `places`：所有卡片的所有站，按 `name` 去重后的个数。
- `km`、`spend`：各卡片相加（`km` 保留 1 位小数，`spend` 取整）。`travel_hours` = 各卡片 `travel_min` 之和 ÷ 60，保留 1 位小数。
- `cities`：按**出行次数**从多到少，一样多按名字排；城市名为空的不算。
- `icons`：所有站的 `icon` 计数，从多到少，一样多按图标字符排，最多 6 个；`icon` 为空的不算。
- 没有足迹时：数字全是 0，两个列表为空，两个日期是 `""`。

**`sample_trips`**（给「看看示例足迹」用）：取 `guides` 里 `kind == "editor"` 的，按 `id` 升序前 5 份；第 i 份（从 0 数）的日期是 `today - 7×(i+1)` 天，`weekday` 是 `"周" + "一二三四五六日"[日期.weekday()]`；用攻略里的 `itinerary` 换掉 `date`、`weekday` 后调 `make_trip(..., user_id="sample", now=0)`，`id` 改成 `"sample-" + 攻略 id`，`title` 用攻略的 `title`。返回这些 trip（日期从新到旧）。攻略都是高德真实地点，所以示例不算假数据；但页面上必须标明「示例」。

#### 14.2.4 接口（`frontend/main.py`）

「今天」一律用上海时间：`datetime.now(ZoneInfo("Asia/Shanghai")).date()`。`user_id` 都要过 `_check_id`。

| 接口 | 作用 |
| --- | --- |
| `GET /me` | 返回 `frontend/static/me.html` |
| `POST /api/trips` | 请求体 `{"user_id", "itinerary_id"}`。行程不是这个人的 → 404 `找不到这份行程`；行程日期在今天之后 → 400 `还没到那天呢，玩过再来记`。否则 `save_trip(make_trip(...))`，返回 `{"trip": trip_card(...)}` |
| `GET /api/trips/{user_id}` | 返回 `{"sample": false, "stats": footprint_stats(卡片们), "trips": [卡片…], "pending": [...]}` |
| `GET /api/trips/{user_id}/{trip_id}` | 返回 `{"trip": 卡片, "itinerary": 整份快照}`；找不到 → 404 |
| `POST /api/trips/{user_id}/{trip_id}` | 请求体 `{"rating": 0–5（可省略）, "note": "…"（可省略）}`。`rating` 超出范围 → 400；`note` 过 `clean_text(note, max_len=60, field="感想")`，空字符串表示清空。返回 `{"trip": 卡片}` |
| `DELETE /api/trips/{user_id}/{trip_id}` | 返回 `{"ok": true}`；找不到 → 404 |
| `GET /api/trips-sample` | 返回和 `GET /api/trips/{user_id}` 同样的结构，`"sample": true`，`"pending": []`，内容来自 `sample_trips(全部没隐藏的 editor 攻略, 今天)`（攻略用 §5.2 已有的函数取，要带 `itinerary`） |

`pending`（日子已经过了、还没记进足迹的行程）：`list_user_itineraries(user_id, 今天)` 里去掉已经在 `trips` 里的，最多 10 条，每条 `{"itinerary_id", "date", "weekday", "city", "title", "stop_count"}`。

`快照`里有出发点（用户自己的数据，只有本人拿得到）；**卡片和海报里都不带出发点**。

#### 14.2.5 主页面的两处小改动（`index.html`、`app.js`）

1. 顶栏在「新行程」按钮前面加 `<a class="ghost" id="to-me" href="/me">👣 足迹</a>`。
2. 行程头部（`#head`）里加一个按钮 `✅ 去过了，记进足迹`。**只有行程日期 ≤ 今天（按浏览器本地日期）才显示。** 点一下 → `POST /api/trips` → 成功后按钮变成不可点的 `已记进足迹 👣`，旁边出现链接 `去看看 ›`（到 `/me`）；失败就把后台返回的中文原因显示在按钮旁边。行程后来又改了、再点一次，就是更新快照。

#### 14.2.6 足迹页（新文件 `frontend/static/me.html`、`me.js`、`me.css`、`flymap.js`、`poster.js`）

用同一个 `localStorage.tg_user`（没有就显示空状态，不要新建）。

**整页深色**（`me.css`）：页面底色 `#0b1026`，正文白色、次要文字 `#9fb3e8`；卡片底色 `rgba(255,255,255,0.06)`、边线 `rgba(255,255,255,0.10)`、圆角 16px；按钮是半透明白边的小胶囊。不要沿用主页面的浅色样式。

从上到下：

1. **顶栏**：`我的足迹` + 链接 `← 回去规划`（到 `/`）。
2. **四个数字**：`{trips} 次出行`、`{places} 个地方`、`{km} 公里`、`{cities.length} 座城市`。下面一行图标统计：`🏞 ×10　🍜 ×5 …`。再下面一行小字：`路上一共 {travel_hours} 小时 · 人均大约花了 ¥{spend}`（`spend` 是 0 时不显示后半句）。
3. **飞线地图**（页面的主角：高度 `56vh`、最小 320px、圆角 16px）。加载高德 JS 的方式和 `app.js` 里一样（读 `/api/config`）。
   - 建地图：`new AMap.Map(容器, { mapStyle: TGFlyMap.STYLE, viewMode: "2D", zoom: 11, center: [121.47, 31.23] })`。
   - 地图 `complete` 之后：`const fly = TGFlyMap.draw(map, trips)`（`trips` 就是接口返回的卡片数组，从新到旧）。它会画好全部飞线和圆点，并把视野对准全部足迹。
   - 画出来是什么：每次出行一种颜色（第 i 张卡片用颜色表的第 `i % 6` 个）；同一次出行的站按顺序用**发光的弧线**连起来，每一站一个发光圆点；相邻两次出行换了城市，就多一条浅青色的大弧线把两座城市连起来。
   - 重新拉数据后（记了一条、删了一条、切到示例）：先 `fly.clear()`，再 `TGFlyMap.draw` 一次。
   - 没有 key、或地图加载失败：这一块显示 `地图没加载出来，不影响下面的记录`，其他照常（导出海报会自动改用星空底）。
   - **不要**自己改用 `AMap.BezierCurve` 画弧线：Claude 实测过，它在地图拉远时创建、再放大以后会变成直线。`flymap.js` 里是自己算点、用折线画的。
4. **待记录**（`pending` 非空才显示）：标题 `这些行程的日子已经过了，去过吗？`；每行 `{date} {weekday} · {title} · {stop_count} 站` + 按钮 `去过了`（调 `POST /api/trips`，成功后整页重新拉数据）+ 按钮 `没去`（把这个 `itinerary_id` 记进 `localStorage.tg_pending_hidden` 的数组里，以后不再显示）。
5. **时间线**（卡片从新到旧）。每张卡片：
   - 第一行：左边一个该次出行颜色的圆点，`{date} {weekday} · {city}`；右边 5 颗心（`rating` 颗实心 ♥，其余空心 ♡），点第 n 颗就把评分改成 n，再点一次同一颗改回 0。
   - 标题一行（粗体）。
   - 站点一行：`{icon} {name}` 用 ` → ` 连起来，放不下就换行。
   - 一行小字：`{stop_count} 站 · {km} 公里 · 路上 {travel_min} 分钟`。
   - 感想：有就显示，没有显示灰色的 `一句话记一下…`。点它变成输入框（`maxlength="60"`），回车或失去焦点时保存；后台返回错误就把中文原因显示在输入框下面。
   - 两个小按钮：`看时间表`（第一次点时请求 `GET /api/trips/{user_id}/{trip_id}`，在卡片里展开每站一行 `{start}–{end} {icon} {name}`，有 `note` 的在下一行显示灰色小字；再点收起）、`删除`（先 `confirm("把这次出行从足迹里删掉？")`）。
   - 点卡片的空白处：`fly.focus(i)`（i 是这张卡片在数组里的序号）——地图上只留这一次出行，视野对准它，这张卡片加一圈该颜色的边线；再点一次同一张卡片：`fly.focus(null)` 恢复全部。
6. **导出**（页面底部一条）：
   - 按钮 `🖼️ 导出足迹海报`：点了以后按钮文字变成 `正在生成海报…` 并禁用，然后：
     1. 地图能用（`window.AMap` 存在）就 `const shot = await TGFlyMap.snapshot(trips)`（大约 3–5 秒，它会在屏幕外另开一张深色地图、画好飞线、把画面拷出来）；地图不能用就 `shot = null`。
     2. 新建一个 `canvas`，`TGPoster.draw(canvas, {app_name, sample, stats, trips}, shot)`（`app_name` 用 `/api/config` 的 `app_name`，没有这个字段就用 `旅行管家`）。`shot` 是 `null` 时它会自动改用星空底，同样能出图。
     3. `canvas.toDataURL("image/png")` 得到图片，弹出一个全屏浮层：中间是这张图（`<img>`，高度不超过屏幕的 80%），下面一行小字 `手机上长按图片保存`，一个链接按钮 `下载图片`（`download="我的足迹.png"`），一个 `关闭`。按钮恢复原样。
   - 按钮 `🖨️ 打印 / 存成 PDF`：`window.print()`。`me.css` 里写 `@media print`：页面改回白底黑字（省墨）；隐藏地图、所有按钮、顶栏链接、待记录、导出条；卡片之间加细线，避免一张卡片被分到两页（`break-inside: avoid`）。
7. **空状态**（没有足迹）：四个数字、地图、导出都不显示，显示：标题 `还没有足迹`，说明 `走完一次行程，回到行程页点「✅ 去过了，记进足迹」，这里就会长出你的足迹地图。`，按钮 `看看示例足迹`（请求 `/api/trips-sample`，照常画出整页；页面顶部出现一条黄色横幅 `这是示例，不是你的记录`；示例状态下**不显示**心、感想、删除、待记录，只保留 `看时间表`（示例的时间表直接用卡片里的 `stops`，不请求后台）和两个导出按钮）。`pending` 非空时，空状态下面照常显示「待记录」。

所有来自用户的文字（标题、感想）插进页面时用 `textContent`（规则 14）。

**`frontend/static/flymap.js` 和 `frontend/static/poster.js`：整份照抄下面的代码，不要改。** `me.html` 里先引 `flymap.js`、再引 `poster.js`、最后引 `me.js`。

这两份代码 Claude 都在浏览器里用 5 份编辑攻略的真实坐标跑过（2026-11-11）：

- 城市视野（上海，缩放 14）和全国视野（缩放 5.6）都画得出来；拉远时创建的弧线，放大后仍然是弧线；`focus(1)` → 缩放 15.5，`focus(null)` → 回到 14。
- `snapshot` 在 2 倍屏上 5 秒拿到一张 1080×1440 的画面（有路网、黄浦江、飞线；**没有地名文字**，这是正常的，不用修）；用完以后屏幕外的那张地图会自己销毁。
- 海报两种底（地图底、星空底）都画出来看过。

`flymap.js`：

```js
/* 足迹飞线图：深色地图 + 发光弧线 + 发光圆点（照着用户给的参考图做）。
   只用高德 JS API 2.0 自带的东西（Polyline、CircleMarker、自带的深色底图），不加任何新脚本。 */
(function () {
  const COLORS = ["#7cc4ff", "#ffd166", "#ff8fab", "#9be564", "#c9a7ff", "#ff9f5a"];
  const LINK = "#9ff3ff";                  // 城市和城市之间的大弧线
  const STYLE = "amap://styles/darkblue";  // 高德自带的「极夜蓝」底图
  const STEPS = 24;                        // 一条弧线切成多少小段

  function points(trip) {
    return (trip.stops || [])
      .map(s => String(s.location || "").split(",").map(Number))
      .filter(p => p.length === 2 && isFinite(p[0]) && isFinite(p[1]) && (p[0] || p[1]));
  }
  function middle(pts) {
    return [pts.reduce((s, p) => s + p[0], 0) / pts.length, pts.reduce((s, p) => s + p[1], 0) / pts.length];
  }
  // 自己把弧线上的点算出来，再用普通折线画。
  // 不用高德的 AMap.BezierCurve：它在地图拉远时创建、再放大以后会变成直线（Claude 实测过）。
  function curve(a, b, bend) {
    // 控制点：两点连线的中点，朝垂直方向偏出去（bend × 两点的距离）
    const cx = (a[0] + b[0]) / 2 - (b[1] - a[1]) * bend, cy = (a[1] + b[1]) / 2 + (b[0] - a[0]) * bend;
    const out = [];
    for (let i = 0; i <= STEPS; i++) {
      const t = i / STEPS, u = 1 - t;
      out.push([u * u * a[0] + 2 * u * t * cx + t * t * b[0], u * u * a[1] + 2 * u * t * cy + t * t * b[1]]);
    }
    return out;
  }
  // 一条发光的弧线 = 底下一条又粗又淡的 + 上面一条又细又亮的
  function arc(map, a, b, color, bend, bold) {
    const path = curve(a, b, bend);
    const glow = new AMap.Polyline({ path, strokeColor: color, strokeWeight: bold ? 11 : 8, strokeOpacity: 0.16, lineJoin: "round", lineCap: "round", zIndex: 40, bubble: true });
    const core = new AMap.Polyline({ path, strokeColor: color, strokeWeight: bold ? 2.4 : 1.8, strokeOpacity: 0.95, lineJoin: "round", lineCap: "round", zIndex: 41, bubble: true });
    map.add([glow, core]);
    return [glow, core];
  }
  // 一个发光的点 = 一圈淡淡的光晕 + 中间一个白芯
  function dot(map, p, color) {
    const halo = new AMap.CircleMarker({ center: p, radius: 9, fillColor: color, fillOpacity: 0.22, strokeWeight: 0, zIndex: 50, bubble: true });
    const core = new AMap.CircleMarker({ center: p, radius: 3.5, fillColor: "#ffffff", fillOpacity: 1, strokeColor: color, strokeWeight: 2, strokeOpacity: 0.9, zIndex: 51, bubble: true });
    map.add([halo, core]);
    return [halo, core];
  }

  // trips：足迹卡片，从新到旧（和接口返回的顺序一样）。
  // avoid：四边留白 [上, 下, 左, 右]（像素），不传就是四边各 50。
  function draw(map, trips, avoid) {
    const pad = avoid || [50, 50, 50, 50];
    const groups = trips.map((t, i) => {
      const color = COLORS[i % COLORS.length], pts = points(t), items = [];
      for (let k = 1; k < pts.length; k++) items.push(...arc(map, pts[k - 1], pts[k], color, 0.22, false));
      pts.forEach(p => items.push(...dot(map, p, color)));
      return { items, pts, city: t.city || "" };
    });
    // 换了城市：从上一次出行的中心画一条大弧线到这一次的中心（按时间从旧到新）
    const links = [];
    const old2new = groups.filter(g => g.pts.length).reverse();
    for (let k = 1; k < old2new.length; k++) {
      const a = old2new[k - 1], b = old2new[k];
      if (a.city && b.city && a.city !== b.city) links.push(...arc(map, middle(a.pts), middle(b.pts), LINK, 0.18, true));
    }
    const all = groups.flatMap(g => g.items).concat(links);
    // 第二个参数 true = 不要动画，直接跳过去（从全国跳到一条街时，动画又慢又晕）
    const fitAll = () => { if (all.length) map.setFitView(all, true, pad); };
    fitAll();
    return {
      count: all.length,
      // 只看第 i 次出行；传 null 恢复全部
      focus(i) {
        groups.forEach((g, k) => g.items.forEach(o => (i == null || k === i ? o.show() : o.hide())));
        links.forEach(o => (i == null ? o.show() : o.hide()));
        if (i == null) fitAll();
        else if (groups[i] && groups[i].items.length) map.setFitView(groups[i].items, true, [60, 60, 60, 60]);
      },
      clear() { map.remove(all); },
    };
  }

  // 给海报用：在屏幕外另开一张 3:4 的深色地图，画好飞线后把画面拷出来。
  // 返回 Promise：成功是一张 1080×1440 的 canvas；任何一步不行就是 null（海报会改用星空底）。
  function snapshot(trips) {
    return new Promise(resolve => {
      const dpr = window.devicePixelRatio || 1;
      const box = document.createElement("div");
      // 按屏幕倍率缩小容器，这样地图画布正好是 1080×1440 个真实像素（3 倍屏的手机也不会爆内存）
      box.style.cssText = `position:fixed;left:-99999px;top:0;width:${1080 / dpr}px;height:${1440 / dpr}px`;
      document.body.appendChild(box);
      let done = false, map = null;
      const finish = canvas => {
        if (done) return;
        done = true;
        resolve(canvas);
        setTimeout(() => { try { map && map.destroy(); } catch (e) {} box.remove(); }, 0);
      };
      try {
        // preserveDrawingBuffer：让地图画面可以被拷出来（默认拷出来是空白）
        map = new AMap.Map(box, { mapStyle: STYLE, viewMode: "2D", zoom: 11, center: [121.47, 31.23], WebGLParams: { preserveDrawingBuffer: true } });
      } catch (e) { return finish(null); }
      map.on("complete", () => {
        // 上面留给标题、下面留给数字：飞线落在海报 360–840 这一段里
        draw(map, trips, [360 / dpr, 600 / dpr, 70 / dpr, 70 / dpr]);
        setTimeout(() => {
          try {
            const src = box.querySelector("canvas");
            const copy = document.createElement("canvas");
            copy.width = src.width; copy.height = src.height;
            const ctx = copy.getContext("2d");
            ctx.drawImage(src, 0, 0);
            // 抽 4 个点看看是不是真的有画面（全透明 = 没拷到）
            const seen = [[0.5, 0.5], [0.2, 0.3], [0.8, 0.7], [0.3, 0.8]].some(([x, y]) =>
              ctx.getImageData(Math.floor(copy.width * x), Math.floor(copy.height * y), 1, 1).data[3] > 0);
            finish(seen ? copy : null);
          } catch (e) { finish(null); }
        }, 3000);   // 等底图的路网和文字画出来
      });
      setTimeout(() => finish(null), 12000);   // 12 秒还没好就放弃
    });
  }

  window.TGFlyMap = { draw, snapshot, STYLE, COLORS };
})();
```

`poster.js`：

```js
/* 足迹海报：一张 1080×1440 的图。
   draw(canvas, data, mapCanvas)：
   - 有 mapCanvas（TGFlyMap.snapshot 拿到的深色地图画面，上面已经有飞线）→ 用它铺满当底；
   - 没有（拿不到地图画面时）→ 改用星空底，自己把飞线画出来。两种都能导出。 */
(function () {
  const W = 1080, H = 1440;
  const COLORS = ["#7cc4ff", "#ffd166", "#ff8fab", "#9be564", "#c9a7ff", "#ff9f5a"];
  const FONT = '"PingFang SC","Microsoft YaHei","Noto Sans SC",sans-serif';
  const SOFT = "#9fb3e8";
  const INK = "rgba(8,12,34,0.94)";
  const TAU = Math.PI * 2;

  // 固定种子的伪随机：同样的数据每次画出同样的星空
  function rand(seed) {
    let s = seed;
    return () => (s = (s * 16807) % 2147483647) / 2147483647;
  }
  // 太长就截断，末尾加 …
  function fit(ctx, text, maxW) {
    if (ctx.measureText(text).width <= maxW) return text;
    let t = text;
    while (t.length > 1 && ctx.measureText(t + "…").width > maxW) t = t.slice(0, -1);
    return t + "…";
  }
  function dots(d) { return (d || "").replace(/-/g, "."); }
  function points(trip) {
    return (trip.stops || [])
      .map(s => String(s.location || "").split(",").map(Number))
      .filter(p => p.length === 2 && isFinite(p[0]) && isFinite(p[1]) && (p[0] || p[1]));
  }
  // 圆角矩形（不用 ctx.roundRect，老一点的手机浏览器没有）
  function box(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r);
    ctx.arcTo(x, y, x + w, y, r);
    ctx.closePath();
  }

  // 底 A：深色地图铺满，上下各压一层渐变，字才看得清
  function mapBackground(ctx, mapCanvas) {
    ctx.fillStyle = "#0b1026"; ctx.fillRect(0, 0, W, H);
    const s = Math.max(W / mapCanvas.width, H / mapCanvas.height);
    const dw = mapCanvas.width * s, dh = mapCanvas.height * s;
    ctx.drawImage(mapCanvas, (W - dw) / 2, (H - dh) / 2, dw, dh);
    let g = ctx.createLinearGradient(0, 0, 0, 380);
    g.addColorStop(0, INK); g.addColorStop(0.55, "rgba(8,12,34,0.72)"); g.addColorStop(1, "rgba(8,12,34,0)");
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, 380);
    g = ctx.createLinearGradient(0, 850, 0, 990);
    g.addColorStop(0, "rgba(8,12,34,0)"); g.addColorStop(1, INK);
    ctx.fillStyle = g; ctx.fillRect(0, 850, W, 140);
    ctx.fillStyle = INK; ctx.fillRect(0, 990, W, H - 990);
  }

  // 底 B：星空 + 自己画的飞线（只画去得最多的那座城市）
  function starBackground(ctx, trips, city) {
    const bg = ctx.createLinearGradient(0, 0, 0, H);
    bg.addColorStop(0, "#0d1330"); bg.addColorStop(1, "#1d2a5c");
    ctx.fillStyle = bg; ctx.fillRect(0, 0, W, H);
    const r = rand(20261121);
    ctx.fillStyle = "#fff";
    for (let i = 0; i < 140; i++) {
      const alpha = 0.15 + r() * 0.45, sx = r() * W, sy = r() * H, sr = 0.6 + r() * 1.2;
      ctx.globalAlpha = alpha;
      ctx.beginPath(); ctx.arc(sx, sy, sr, 0, TAU); ctx.fill();
    }
    ctx.globalAlpha = 1;

    const X = 72, Y = 350, BW = 936, BH = 600, PAD = 70;
    ctx.fillStyle = "rgba(255,255,255,0.04)"; ctx.strokeStyle = "rgba(255,255,255,0.10)"; ctx.lineWidth = 2;
    box(ctx, X, Y, BW, BH, 28); ctx.fill(); ctx.stroke();
    const lines = trips.map((t, i) => ({
      color: COLORS[i % COLORS.length],
      pts: (!city || t.city === city) ? points(t) : [],
    }));
    const all = lines.flatMap(l => l.pts);
    if (!all.length) {
      ctx.fillStyle = SOFT; ctx.font = `400 32px ${FONT}`; ctx.textAlign = "center";
      ctx.fillText("还没有带坐标的地点", X + BW / 2, Y + BH / 2);
      ctx.textAlign = "left";
      return;
    }
    // 经度按纬度压一下，不然上海会被横向拉宽
    const lat0 = all.reduce((s, p) => s + p[1], 0) / all.length;
    const k = Math.cos(lat0 * Math.PI / 180);
    const xs = all.map(p => p[0] * k), ys = all.map(p => p[1]);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    // 最小跨度 0.004 度（约 400 米）：只有一个点或点挤在一起时不会被放得巨大
    const spanX = Math.max(maxX - minX, 0.004), spanY = Math.max(maxY - minY, 0.004);
    const scale = Math.min((BW - 2 * PAD) / spanX, (BH - 2 * PAD) / spanY);
    const midX = (minX + maxX) / 2, midY = (minY + maxY) / 2;
    const px = p => [X + BW / 2 + (p[0] * k - midX) * scale, Y + BH / 2 - (p[1] - midY) * scale];
    for (const l of lines) {
      if (!l.pts.length) continue;
      const q = l.pts.map(px);
      ctx.strokeStyle = l.color; ctx.lineWidth = 4; ctx.lineJoin = "round"; ctx.lineCap = "round";
      ctx.shadowColor = l.color; ctx.shadowBlur = 14; ctx.globalAlpha = 0.85;
      ctx.beginPath();
      q.forEach((p, i) => {
        if (!i) return ctx.moveTo(p[0], p[1]);
        // 和网页地图上一样的弧线：控制点 = 中点朝垂直方向偏出去 0.22 倍的距离
        const a = q[i - 1];
        ctx.quadraticCurveTo((a[0] + p[0]) / 2 + (p[1] - a[1]) * 0.22, (a[1] + p[1]) / 2 - (p[0] - a[0]) * 0.22, p[0], p[1]);
      });
      ctx.stroke();
      ctx.globalAlpha = 1;
      for (const p of q) {
        ctx.shadowBlur = 14; ctx.fillStyle = l.color;
        ctx.beginPath(); ctx.arc(p[0], p[1], 9, 0, TAU); ctx.fill();
        ctx.shadowBlur = 0; ctx.fillStyle = "#fff";
        ctx.beginPath(); ctx.arc(p[0], p[1], 3, 0, TAU); ctx.fill();
      }
      ctx.shadowBlur = 0;
    }
  }

  function draw(canvas, data, mapCanvas) {
    const stats = data.stats || {}, trips = data.trips || [];
    const app = data.app_name || "下一站";
    const city = (stats.cities && stats.cities[0] && stats.cities[0].name) || "";
    const many = (stats.cities || []).length > 1;
    canvas.width = W; canvas.height = H;
    const ctx = canvas.getContext("2d");

    // 1 底
    if (mapCanvas && mapCanvas.width && mapCanvas.height) mapBackground(ctx, mapCanvas);
    else starBackground(ctx, trips, city);

    // 2 标题
    ctx.textBaseline = "alphabetic"; ctx.textAlign = "left";
    ctx.fillStyle = SOFT; ctx.font = `500 30px ${FONT}`;
    ctx.fillText(`${app} · 我的足迹${data.sample ? "（示例）" : ""}`, 72, 110);
    ctx.fillStyle = "#fff"; ctx.font = `800 96px ${FONT}`;
    ctx.fillText(fit(ctx, many ? "我的足迹" : `${city || "我的"}足迹`, 936), 72, 230);
    ctx.fillStyle = SOFT; ctx.font = `400 32px ${FONT}`;
    const d1 = dots(stats.first_date), d2 = dots(stats.last_date);
    ctx.fillText(d1 && d2 && d1 !== d2 ? `${d1} – ${d2}` : (d1 || d2 || ""), 72, 290);

    // 3 四个数字
    const km = Number(stats.km || 0);
    const nums = [
      [stats.trips || 0, "次出行"],
      [stats.places || 0, "个地方"],
      [km >= 100 ? Math.round(km) : km, "公里"],
      [(stats.cities || []).length, "座城市"],
    ];
    ctx.textAlign = "center";
    nums.forEach(([n, cap], i) => {
      const cx = 72 + 936 * (i + 0.5) / 4;
      ctx.fillStyle = "#fff"; ctx.font = `800 72px ${FONT}`; ctx.fillText(String(n), cx, 1060);
      ctx.fillStyle = SOFT; ctx.font = `400 28px ${FONT}`; ctx.fillText(cap, cx, 1106);
    });

    // 4 去的都是什么地方
    const icons = (stats.icons || []).slice(0, 6).map(x => `${x.icon} ×${x.count}`).join("    ");
    ctx.fillStyle = "rgba(255,255,255,0.9)"; ctx.font = `400 34px ${FONT}`;
    ctx.fillText(icons, W / 2, 1172);

    // 5 最近 3 次
    ctx.textAlign = "left";
    trips.slice(0, 3).forEach((t, i) => {
      const y = 1240 + i * 50;
      ctx.fillStyle = COLORS[i % COLORS.length];
      ctx.beginPath(); ctx.arc(84, y - 11, 9, 0, TAU); ctx.fill();
      ctx.fillStyle = "#fff"; ctx.font = `500 32px ${FONT}`;
      const n = t.stop_count != null ? t.stop_count : (t.stops || []).length;
      ctx.fillText(fit(ctx, `${dots(t.date).slice(5)} ${t.weekday || ""}  ${t.title || ""} · ${n} 站`, 890), 110, y);
    });
    if (trips.length > 3) {
      ctx.fillStyle = SOFT; ctx.font = `400 28px ${FONT}`;
      ctx.fillText(`…还有 ${trips.length - 3} 次`, 110, 1380);
    }

    // 6 落款
    ctx.fillStyle = "rgba(255,255,255,0.45)"; ctx.font = `400 24px ${FONT}`;
    ctx.fillText(`用「${app}」规划 · 地图和地点数据来自高德地图`, 72, 1414);
  }

  window.TGPoster = { draw, W, H };
})();
```

#### 14.2.7 测试（不调大模型）

`tests/unit/test_footprint.py`：

- `trip_card`：有一站没有 `location` → 不出现在 `stops` 里，`stop_count` 少 1；`km` 仍然把那一站的路程算进去。
- `trip_card`：三站 `travel.distance_m` 是 `1200`、`None`、`2060` → `km == 3.3`。
- `trip_card`：有 `costs.total = 388.6` → `spend == 389`；没有 `costs`、`spend_per_person = 454.0` → `454`；都没有 → `0`。
- `trip_card` 的结果里没有 `start`、`user_id`、`data` 这几个键。
- `footprint_stats`：两张卡片有一个同名的站 → `places` 只算一次；`cities` 和 `icons` 的排序规则各一条；空列表的返回值。
- `sample_trips`：给 6 份 editor 攻略 + 1 份 user 攻略，`today = 2026-11-11` → 返回 5 条，日期依次是 `2026-11-04`、`10-28`、`10-21`、`10-14`、`10-07`，`weekday` 全是 `周三`，`id` 以 `sample-` 开头。

`tests/unit/test_storage_trips.py`（用临时数据库）：

- 同一个 `(user_id, itinerary_id)` 存两次，第二次行程标题变了：只有一条，`id`、`created`、`rating`、`note` 不变，`title` 是新的。
- `get_trip`、`update_trip`、`delete_trip` 用别人的 `user_id` → `None` / `None` / `False`，数据没变。
- `list_user_itineraries` 不返回 `until_date` 之后的行程，不返回别人的行程。

`tests/integration/test_trips_api.py`（`TestClient`，不需要智能体服务器）：

- 记别人的行程 → 404；记明天的行程 → 400，文字是 `还没到那天呢，玩过再来记`。
- 记今天的行程 → 200；`GET /api/trips/{user_id}` 里 `trips` 有 1 条，`pending` 里不再有它。
- `rating` 传 6 → 400；`note` 传 61 个字 → 400；`note` 传 `""` → 清空。
- `GET /api/trips-sample` → `sample` 是 `true`，`trips` 至少 1 条，整个返回里搜不到 `"start"` 这个键。

#### 14.2.8 M10 验收（真实对话 2 次以内）

1. 排一份**今天**的行程（例：「今天下午从人民广场出发，喝咖啡、逛展，直接排」）→ 行程头部出现 `✅ 去过了，记进足迹`。排一份明天的 → 没有这个按钮。
2. 点它 → 变成 `已记进足迹 👣`；点 `去看看 ›` 到足迹页：整页是深色的；地图是深蓝底，这次出行的几站被**发光的弧线**（不是直线）连起来，每站一个发光圆点；四个数字对得上（1 次出行、站数、公里数）；时间线上有这张卡片。
3. 点第 4 颗心 → 4 颗实心；刷新还在。写一句感想 → 刷新还在。写 61 个字 → 输入框挡住（`maxlength`）。
4. 回主页面把这份行程换掉一站，再点一次 `✅ 去过了…` → 足迹页还是 1 条，站点是新的，心和感想还在。
5. `看时间表` 能展开、收起；`删除` 有确认，删完回到空状态。
6. 空状态点 `看看示例足迹` → 黄色横幅、5 次出行、地图上 5 种颜色的弧线；点第 2 张卡片的空白处 → 地图上只剩那一次、视野拉近；再点一次 → 5 条都回来。把地图缩小到能看见整个华东，再放大回来 → 弧线仍然是弯的。
7. `🖼️ 导出足迹海报` → 按钮先变成 `正在生成海报…`，几秒后浮层里出现海报图：**底是深色地图（看得见路网和黄浦江）、上面有飞线**，上方是标题，下方是四个数字和最近 3 次；`下载图片` 下载到的是 1080×1440 的 PNG。连点两次导出，页面上不会多出看不见的地图（检查 `document.querySelectorAll('.amap-container').length` 导出前后一样）。`🖨️ 打印` 的预览是白底，没有地图和按钮。
8. 手机宽度 375px：整页不横向滚动，浮层里的图完整可见。
9. 换一个浏览器（或清掉 `localStorage`）打开 `/me` → 看不到刚才的足迹。
10. §2.6 的测试全过；§10.1 回归检查全过。

#### 14.2.9 实施记录（v2.4.4，Claude 实施时定的）

§14.2.1–§14.2.8 的做法没有变，`flymap.js`、`poster.js` 和上面的代码一字不差（有测试盯着）。实施时补上的细节：

1. **顶栏入口**写成 `<a class="ghost" id="to-me" href="/me">👣<span> 足迹</span></a>`：手机宽度下把 `<span>` 藏起来只留图标，不然 375px 的顶栏放不下。
2. **「去过了」按钮**旁边有一个 `<span id="trip-status">`：成功时里面是 `去看看 ›` 的链接，失败时是后台返回的中文原因。排行程的过程中（`busy`）点它不生效。
3. **地图只在有足迹时才建，足迹清空时拆掉**（`me.js` 的 `openMap` / `closeMap`）。原因：地图那一块在空状态下是藏起来的，如果地图初始化到一半被藏起来，会一直卡住，之后再也画不出来（实测：记了一条马上删掉，再点示例，地图就出不来）。建地图时多加了 `resizeEnable: true`（手机横过来时地图跟着变）。15 秒还没画好先显示「地图没加载出来，不影响下面的记录」，但不放弃，晚一点画出来了照样换回地图。
4. **示例横幅**右边多一个小按钮 `收起示例`（回到自己的足迹），不然只能靠刷新退出示例。
5. **`看时间表`** 展开以后按钮文字不变，再点一次收起（用 `aria-expanded` 标明状态）。
6. **海报**：个别浏览器不让导出带地图画面的图时，自动改用星空底再画一次；地图那一块加了 `z-index: 0`，高德的图标和版权字不会透到海报浮层上面。
7. **打印**：心（评分）保留，其余按钮都隐藏；没写感想的「一句话记一下…」不打印。
8. **后台**：`GET /me` 不缓存；找不到足迹统一返回 404 `找不到这条足迹`；心不在 0–5 → 400 `心只能打 0 到 5 颗`；`spend` 的四舍五入是真正的四舍五入（454.5 → 455，Python 的 `round` 会给 454）；`costs.total` 是 0 时就按 0（明细说没花钱）。
9. **§14.2.7 的一处说明**：「整个返回里搜不到 `"start"` 这个键」的本意是**不带行程的出发点**。卡片里每一站本来就有 `start`（几点到），所以测试写成：返回里所有叫 `start` 的值都是 `HH:MM` 这样的时间，没有带坐标的出发点对象。
10. `tg_pending_hidden` 最多记 200 个行程编号；足迹接口出错时页面顶上显示 `足迹没加载出来：{原因}。请刷新再试。`

### 14.3 F14：比一比（M11，依赖 M9）

一句话：一个单独的页面 `/compare`。选一道题，点开始，**左边快排、右边精排同时开跑**，各有一个秒表；跑完以后下面出一张对照表，全是程序数出来的数字。页面不下「谁更好」的结论，让看的人自己判断。

#### 14.3.1 表 `duel_runs`

```sql
CREATE TABLE IF NOT EXISTS duel_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    pair_id TEXT NOT NULL,              -- 一场比赛的编号，两条记录共用
    speed TEXT NOT NULL,                -- fast | fine
    model TEXT NOT NULL,                -- 平台回报的真实模型名
    prompt_key TEXT NOT NULL,           -- p1 | p2 | p3 | custom（自己出的题只记 custom，不存题目原文）
    ok INTEGER NOT NULL,                -- 1 = 出了行程而且没报错
    itinerary_seconds REAL,             -- 从发出到出行程；没出就是 NULL
    seconds REAL NOT NULL,
    tool_calls INTEGER NOT NULL, searches INTEGER NOT NULL,
    stops INTEGER NOT NULL, warnings INTEGER NOT NULL, along INTEGER NOT NULL,
    UNIQUE (pair_id, speed)
);
```

表里没有 `user_id`、没有 IP、没有题目原文。

#### 14.3.2 `app/storage.py` 新增函数

- `add_duel_run(row: dict) -> None`：`INSERT OR REPLACE`。
- `speed_typical(speed: str, limit: int = 20) -> float | None`：这个速度最近 `limit` 条 `ok = 1` 的记录的 `itinerary_seconds` **中位数**（`statistics.median`），保留 1 位小数；不到 3 条返回 `None`。
- `duel_summary() -> dict`：

  ```json
  {
    "pairs": 6,
    "fast": {"model": "gemini-3.8-flash", "runs": 7, "ok": 6, "median_seconds": 19.2, "avg_searches": 3.5, "avg_stops": 4.8, "avg_along": 0.3, "avg_warnings": 0.2},
    "fine": {"model": "gemini-4-argon", "runs": 7, "ok": 7, "median_seconds": 44.0, "avg_searches": 6.2, "avg_stops": 5.5, "avg_along": 1.7, "avg_warnings": 0.0}
  }
  ```

  - `runs`、`ok`：这个速度的全部记录数、其中 `ok = 1` 的条数（用来看成功率）。
  - `pairs`：两边都 `ok = 1` 的比赛场数。`median_seconds` 和四个 `avg_*` **只用这些场次**算（同题才公平），保留 1 位小数；`pairs == 0` 时这五项是 `null`。
  - `model`：这个速度最新一条记录的 `model`；一条都没有时用 `speed_models()` 里配置的名字。

#### 14.3.3 接口（`frontend/main.py`）

1. `GET /compare` → `frontend/static/compare.html`。
2. `POST /api/compare/start`（请求体 `{}`）：没开双模式 → 404 `没有开启快排 / 精排`。过 `_check_rate`。生成 `pair_id = new_id("d", 9)`；两边的 `user_id` 分别是 `duel-{pair_id}-fast`、`duel-{pair_id}-fine`（一次性的假用户：两边都没有长期偏好，才公平；也不会弄脏真用户的行程和足迹）；用和 `/api/session` 一样的方式各建一个会话。返回：

   ```json
   {"pair_id": "dk3m9x2p7q",
    "sides": {"fast": {"user_id": "duel-dk3m9x2p7q-fast", "session_id": "…"},
              "fine": {"user_id": "duel-dk3m9x2p7q-fine", "session_id": "…"}}}
   ```

3. `POST /api/chat`：`ChatIn` 再加 `pair_id: str = ""`、`prompt_key: str = ""`。`pair_id` 非空时：
   - 必须开了双模式；`pair_id` 必须匹配 `^d[0-9A-Za-z_-]{9}$`；`body.speed` 必须是 `fast` 或 `fine`；`user_id` 必须等于 `duel-{pair_id}-{speed}`；`prompt_key` 不在 `{"p1","p2","p3","custom"}` 里就当作 `custom`。任何一条不满足 → 400 `比一比的参数不对`。
   - `stream()` 结束、发出 `done` 之前：`storage.add_duel_run({...meter.result(), "ts": time.time(), "pair_id", "speed", "model": done["model"], "prompt_key"})`。连不上智能体、中途报错也要记（`ok = 0`）；只有 `session_lost` 提前返回的那条路不记。
4. `GET /api/compare/summary` → `duel_summary()`。
5. `GET /api/config` 里 `speeds[].typical_seconds` 改成 `storage.speed_typical(k)`（M9 时是 `None`）。主页面的提示文字因此会自动带上「一般 N 秒出行程」。

#### 14.3.4 页面（新文件 `frontend/static/compare.html`、`compare.js`、`compare.css`）

从上到下：

1. **标题** `同一个问题，两个大脑`；副标题 `指令、工具、地图数据完全一样，只换模型。左边求快，右边求细。`；右上角链接 `← 回去规划`。
2. **出题**：三个预设按钮 + 一个输入框（`maxlength="200"`，占位文字 `或者自己出一道题：写清日期、几点、从哪出发、想玩什么`）+ 按钮 `开始比一比`。点预设按钮 = 把题目填进输入框并记下 `prompt_key`；手动改过输入框，`prompt_key` 就变成 `custom`。三道预设题（文字照抄）：
   - `p1`　按钮 `周末下午`　题目：`这周六下午 1 点从人民广场出发，想喝咖啡、逛一个展、晚饭吃本帮菜，晚上 8 点前结束，直接排`
   - `p2`　按钮 `科技周一天`　题目：`11月21号上午在国家会展中心逛科技周，对 AI Agent 感兴趣，下午去附近吃饭喝咖啡，傍晚结束，直接排`
   - `p3`　按钮 `带爸妈`　题目：`明天上午 10 点从静安寺出发，带爸妈轻松逛半天，少走路，午饭吃清淡点，直接排`
3. **两栏**（电脑并排；手机宽度上下排，快排在上）。每一栏：
   - 栏头：`⚡ 快排` / `🎯 精排`，下面小字是模型名（开跑前用 `/api/config` 里的，`done` 之后换成 `done.model`）。
   - **秒表**：大号数字 `12.3 秒`，从点「开始」起每 100 毫秒刷新；收到第一条 `itinerary` 时定格、变成主题色，旁边出现 `出行程`；之后不再走。
   - **动态**：最近 4 条 `status` 的文字，新的在下；旁边一个计数 `已经动手 {n} 次`（收到一条 `status` 加 1）。
   - **结果**：收到 `itinerary` 后画一张紧凑时间表，每站一行 `{start}–{end} {icon} {name}`，有 ⚠️ 的站在行尾加 `⚠️`；表尾一行 `{站数} 站 · 路上 {total_travel_min} 分钟`。地图不画。
   - 出错（收到 `error`，或 `done.ok` 是 `false`）：秒表停，显示 `这一次没排出来`，下面小字是错误原因（没有原因就不显示）。
   - 智能体的文字回答（`text`）：只显示最后一段完整的话，最多 3 行，超出省略。
4. 点 `开始比一比`：先 `POST /api/compare/start`，然后**同时**发两个 `/api/chat`（带 `speed`、`pair_id`、`prompt_key`）。两边都收到 `done` 之前，按钮禁用，文字变成 `正在比…`。
5. **对照表**（两边都 `done` 后出现）。第一行是一句话，由程序拼：
   - 两边都成功，快排先出：`⚡ 快排先出行程，快了 {差} 秒`
   - 两边都成功，精排先出：`这一次 🎯 精排反而先出，快了 {差} 秒`
   - 只有一边成功：`这一次只有 {那一边的 label} 排出来了`
   - 都没成功：`这一次两边都没排出来，换道题再试`

   下面一张表，三列（项目 / ⚡ 快排 / 🎯 精排），数字全部来自各自的 `done`：

   | 项目 | 取值 |
   | --- | --- |
   | 出行程用时 | `itinerary_seconds` 秒（没出就 `—`） |
   | 全部说完用时 | `seconds` 秒 |
   | 动手几次（调工具） | `tool_calls` |
   | 其中查地点 / 活动 | `searches` |
   | 排了几站 | `stops` |
   | 顺路推荐几家 | `along` |
   | ⚠️ 提醒几条 | `warnings` |

   表下面一行小灰字：`数字都是程序数出来的，不是模型自己说的。谁更合适，看你赶不赶时间。`
6. **累计成绩**（页面最下面，进页面时和每场结束后各请求一次 `/api/compare/summary`）：
   - `pairs < 3`：显示 `比满 3 场，这里会出现累计成绩（现在 {pairs} 场）。`
   - 否则：标题 `到现在比了 {pairs} 场`，一张表（项目 / ⚡ 快排 / 🎯 精排）：`模型`、`出行程用时（中位数）`、`平均查几次`、`平均排几站`、`平均顺路推荐`、`平均 ⚠️ 提醒`、`成功率`（`ok / runs`，写成 `6/7`）。
7. 主页面 `#speed` 那一行的最右边加一个链接 `比一比 ›`（到 `/compare`）。

#### 14.3.5 测试（不调大模型）

`tests/unit/test_storage_duels.py`（临时数据库）：

- 快排 3 条 `ok` 的 `itinerary_seconds` 是 `18, 20, 25` → `speed_typical("fast") == 20.0`；只有 2 条 → `None`；`ok = 0` 的不算。
- `duel_summary`：3 场比赛，其中 1 场快排失败 → `pairs == 2`，`fast.runs == 3`、`fast.ok == 2`，`median_seconds` 和 `avg_*` 只按那 2 场算；空表 → `pairs == 0`，五项是 `None`，`model` 是配置里的名字。
- 同一个 `(pair_id, speed)` 写两次 → 只有一条。

`tests/integration/test_compare_api.py`（把连智能体的那一步换成假的）：

- 没开双模式：`POST /api/compare/start` → 404。
- `pair_id` 和 `user_id` 对不上 / `speed` 是空 → `/api/chat` 返回 400，文字是 `比一比的参数不对`。
- 假的智能体流里放一条带 `itinerary` 的事件 → 流结束后 `duel_runs` 里多了一条 `ok = 1`、`prompt_key` 正确的记录。

#### 14.3.6 M11 验收（真实对话：3 场比赛 = 6 次，这是本里程碑的额度）

1. `/compare` 打开，点 `周末下午`，点 `开始比一比` → 两个秒表同时走；两栏的动态各自滚动。
2. 两边各自定格、各自出时间表；都 `done` 后出现对照表，第一句话和表里的数字对得上（自己心算一下差值）。
3. 两栏的模型名分别是 `gemini-3.8-flash` 和 `gemini-4-argon`。
4. 再比 2 场（`科技周一天`、`带爸妈`）→ 页面底部出现 `到现在比了 3 场` 和累计表。
5. 回主页面刷新：`⚡ 快排` 的提示里出现 `一般 N 秒出行程`。
6. 比赛产生的行程**不出现**在自己的 `/me` 足迹页的「待记录」里。
7. 手机宽度 375px：两栏上下排，不横向滚动。
8. §2.6 的测试全过；§10.1 回归检查全过。

验收完把三场的累计表截一张图放进 `docs/`（文件名 `compare-m11.png`），路演材料要用。截不了图就把 `/api/compare/summary` 的返回原样贴进 `docs/PROGRESS.md`。

---

### 14.4 M9 补丁：断了自动重试、快排排好就收工（v2.3.2，属于 M9，M9 验收前必须做完）

**为什么要补（2026-11-12 下午 Claude 实测）：** 比赛平台不稳定。网页上 4 次完整排程全部失败（快排、精排各 2 次），都是模型的回答被平台中途掐断；没断的那一次整轮用了 184 秒。两个发现决定了这份补丁：

- **断流后原样再问一次（不用流式）是有效的**：真实环境里试过，流在 183 秒被掐断，重试 32 秒就拿到了结果，后面照常继续。
- **行程第一次保存成功后，模型还会继续忙很久**：重排一遍、自己去找顺路的店、写五千多字，这一段在实测里多花了 138 秒，而且每多调一次模型就多一次被掐断的机会。
- 另外：今天快排模型（`gemini-3.8-flash`）并不比精排模型快（回答一个字要 7–17 秒，精排 2–3 秒）。所以**「快」不能只靠换模型**。

**因此 §14 的总原则改一条：** 快排和精排仍然用同一套指令、同一批工具、同一份地图数据；区别从「只换模型」改成两点——① 用哪个模型（`.env` 里配，可以配成同一个）；② **快排排好就收工，精排排完让模型再检查一遍**。除此之外不许再加别的区别。

#### 14.4.1 `app/speeds.py`：两个模型名可以一样

`speed_models()` 里的 `if not fine or not fast or fine == fast:` 改成 `if not fine or not fast:`。这样平台上某个模型不好用时，用户把 `.env` 里两行配成同一个模型，开关照样在，两种模式的区别只剩「收不收工」。§14.1.7 表里「两个模型名一样 → `{}`」那一行改成「→ `{"fast": 那个名字, "fine": 那个名字}`」。`tests/unit/test_speeds_edge.py` 里如果有依赖旧行为的断言，一并改。

#### 14.4.2 新文件 `app/finish.py`（照抄，不要改）

**v2.4.2（2026-11-12 晚，Claude 改）：重试多了一步「换另一个模型」。** 起因：当晚比赛平台的快排模型把所有带工具调用记录的请求都拒了（HTTP 400，同一个请求连试 8 次失败 7 次，已提交的 M12 代码也一样），原样重试没有用；而精排模型接着同一段对话几秒钟就排出来了。现在的顺序是：原模型不用流式再问一次 → 还不行就换另一档的模型问 → 这一轮剩下的步骤都用换上的模型（`temp:model_override`，`pick_model_callback` 会优先看它）。回答下面的灰字显示的是**真正回答的那个模型**，所以选了快排却显示精排的模型名，说明这一轮发生过自动切换。两档配成同一个模型、或者没开双模式时，没有可换的，行为和原来一样。

下面保留v2.4.2当时的代码。2026-11-16质量补修后，`app/finish.py`的`_ask_once`还会把只有空白／隐藏思考的响应当作失败，继续原有回退，次数与模型顺序不变；实现以文件为准。用假模型跑过的情况除了原来的 6 种，又加了：换模型成功并记住、原模型重试成功就不换、没有可换的模型时原样报错、两个模型都坏时报第二个错、整轮流程里后面的步骤不再回去试坏掉的模型（`tests/unit/test_model_fallback.py`）。

```python
"""排好就收工 + 出错自动重试（必要时换另一个模型）。都是挂在智能体上的回调。"""

import logging
import re

from .speeds import default_speed, speed_models

SAVE_TOOLS = {"save_itinerary", "use_guide"}
MAX_RETRIES = 2  # 一轮对话里最多救 2 步
OVERRIDE_KEY = "temp:model_override"  # 这一轮剩下的步骤改用哪个模型（只在这一轮里有效）

log = logging.getLogger(__name__)


def closing_line(itinerary: dict) -> str:
    """行程排好后由程序写的一句收尾（数字都来自行程数据，不经过模型）。"""
    stops = itinerary.get("stops") or []
    start = (itinerary.get("start") or {}).get("time") or ""
    end = itinerary.get("end_time") or ""
    span = f"，{start}–{end}" if start and end else ""
    return (
        f"行程排好了：{itinerary.get('title') or '这一天'}，共 {len(stops)} 站{span}。"
        "想改哪一站，点卡片上的按钮，或者直接告诉我。"
    )


# 网页上点「围绕这一站，帮我排一天」时发出的那句话（frontend/static/postcard.js）
POSTCARD_MESSAGE = re.compile(r"^(.{1,20}?) 给我留了一站「(.+?)」（地点编号 ([A-Za-z0-9_-]+)）")


def postcard_line(user_text: str, itinerary: dict) -> str:
    """用户是从明信片进来的，而且那一站确实排进了行程：收尾时先说一句。别的情况返回空。"""
    found = POSTCARD_MESSAGE.match((user_text or "").strip())
    if not found:
        return ""
    name, place, place_id = found.groups()
    if not any(stop.get("id") == place_id for stop in itinerary.get("stops") or []):
        return ""  # 没排进去就不说，不能睁眼说瞎话
    return f"已把 {name} 留给你的「{place}」排进去了。"


def _user_text(tool_context) -> str:
    """用户这一轮发来的那句话。"""
    parts = getattr(getattr(tool_context, "user_content", None), "parts", None) or []
    return "".join(getattr(part, "text", None) or "" for part in parts)


def finish_after_save(tool, args, tool_context, tool_response):
    """快排：行程保存成功、没有任何提醒，就直接收工，不再回到模型。"""
    if tool.name not in SAVE_TOOLS or not speed_models():
        return None
    if (tool_context.state.get("speed") or default_speed()) != "fast":
        return None
    if not isinstance(tool_response, dict) or tool_response.get("error") or tool_response.get("warnings"):
        return None  # 出错或有提醒：交回模型处理
    itinerary = tool_context.state.get("itinerary")
    if not itinerary:
        return None
    tool_context.actions.skip_summarization = True
    closing = postcard_line(_user_text(tool_context), itinerary) + closing_line(itinerary)
    return {**tool_response, "closing": closing}


def _other_model(current: str) -> str:
    """另一档用的模型名；没开双模式、两档是同一个模型、或者不知道现在用的是哪个，就返回空。"""
    name = (current or "").removeprefix("openai/")
    if not name:
        return ""
    for candidate in speed_models().values():
        if candidate and candidate != name:
            return candidate
    return ""


async def _ask_once(model, llm_request):
    last = None
    async for response in model.generate_content_async(llm_request, stream=False):
        last = response
    return last


def make_retry_callback(model):
    """模型调用出错（断流、超时、请求被平台拒绝）：先原样再问一次（不用流式）；
    还不行，就换另一档的模型问，并且这一轮剩下的步骤都用它。两样都不行才把错误交出去。

    为什么要换模型：2026-11-12 晚上，平台的快排模型把所有"带工具调用记录"的请求都拒了（400），
    原样重试没有用；而精排模型接着同一段对话几秒钟就排出来了。
    """

    async def retry_model_once(callback_context, llm_request, error):
        used = callback_context.state.get("temp:model_retries") or 0
        if used >= MAX_RETRIES:
            return None
        callback_context.state["temp:model_retries"] = used + 1
        log.warning("模型调用出错，自动重试：%s: %s", type(error).__name__, str(error)[:200])
        try:
            return await _ask_once(model, llm_request)
        except Exception as again:  # noqa: BLE001 - 第二次失败的原因可能和第一次不一样，都要接住
            other = _other_model(getattr(llm_request, "model", "") or "")
            if not other:
                raise
            log.warning("原模型重试仍失败（%s），这一轮改用 %s", type(again).__name__, other)
            callback_context.state[OVERRIDE_KEY] = other
            return await _ask_once(model, llm_request.model_copy(update={"model": "openai/" + other}))

    return retry_model_once
```

要点：

- `finish_after_save` 返回新的字典时，ADK 会用它替换工具结果；`skip_summarization = True` 让这一轮在工具结果之后直接结束，不再调用模型。
- 有提醒（`warnings` 非空）或出错时**不收工**：这种时候正需要模型换一站或解释原因。
- `temp:model_retries` 是只在这一轮里有效的计数，不会存进会话。
- 重试用的是出错那一步原封不动的请求，所以快排重试的还是快排的模型。

#### 14.4.3 `app/agent.py`

```python
from .finish import finish_after_save, make_retry_callback

MODEL = build_model()

root_agent = Agent(
    ...,
    model=MODEL,
    before_model_callback=pick_model_callback,
    after_tool_callback=finish_after_save,
    on_model_error_callback=make_retry_callback(MODEL),
)
```

`build_model()`、`INSTRUCTION` 都不改。

#### 14.4.4 `frontend/main.py`

1. **收尾句变成一条回答。** `_translate` 里，遇到 `functionResponse` 且它的 `response` 里有字符串 `closing`：追加 `{"type": "text", "text": closing, "partial": False}`。`GET /api/session/{user_id}/{session_id}` 组装 `messages` 的循环里做同样的事（角色 `agent`），这样刷新页面后这句话还在。
2. **报错说人话。** 新函数：

   ```python
   _PLATFORM_ERRORS = ("MidStream", "APIConnectionError", "Timeout", "RateLimit", "ServiceUnavailable", "InternalServerError", "overloaded")

   def _friendly_error(raw: str) -> dict:
       """把英文报错换成用户看得懂的话；原文只留在服务器日志里。"""
       if any(key in (raw or "") for key in _PLATFORM_ERRORS):
           return {"type": "error", "retry": True,
                   "text": "平台刚才断了一下，这次没排完。点「再试一次」，会接着刚才查到的结果继续。"}
       return {"type": "error", "retry": True, "text": "出了点问题，这次没排完。请再试一次。"}
   ```

   `_translate` 里 ADK 事件带 `errorMessage` / `errorCode` 时改用它，并把原文用 `logging.warning` 记到网页后台的日志里。「智能体服务器出错（状态码）」「连不上智能体服务器」这两条已有的中文报错文字不变，各加上 `"retry": True`。

#### 14.4.5 `frontend/static/app.js`、`app.css`

1. `send()` 里记住这次发的文字（`lastText = text`）。收到 `error` 且 `retry` 为真：报错气泡里文字后面加一个按钮 `再试一次`；点它 → 把这个按钮去掉，然后 `send(lastText)`。等待回答期间不显示这个按钮。
2. **等久了说一声。** 等待期间如果连续 45 秒没有收到任何消息，在状态那一行末尾加上 `（平台有点慢，还在等…）`；一收到新消息就去掉。
3. 开关的提示文字改成（§14.1.6 第 3 条随之更新）：
   - 快排：`赶时间选它：排好就收工 · 一般 {n} 秒出行程`
   - 精排：`不着急选它：排完再检查一遍 · 一般 {n} 秒出行程`
4. §14.3（比一比）页面的副标题到时改成：`工具和地图数据完全一样。左边排好就收工，右边排完再检查一遍。`

#### 14.4.6 测试（不调大模型）

**2026-11-16 既定回退规则补修**：本轮已经启用备用模型后，后续步骤仍允许既有的同模型非流式重试；若备用再次失败或返回空结果，交回已有中文错误流程，不再切回本轮刚失败的原模型。保持 `MAX_RETRIES=2`、首次回退顺序、60/45秒与下一条用户消息重新按所选档位开始。这落实“本轮剩下步骤使用备用”的原规则，不承诺平台延迟已经改善。

`tests/unit/test_finish.py`：

- `closing_line`：有标题、3 站、`start.time = "13:00"`、`end_time = "18:30"` → `行程排好了：测试线，共 3 站，13:00–18:30。想改哪一站，点卡片上的按钮，或者直接告诉我。`；没有 `end_time` → 没有「，13:00–18:30」这一段；没有标题 → 用「这一天」。
- `finish_after_save`（`tool` 用 `SimpleNamespace(name=...)`，`tool_context` 用带 `state` 字典和 `actions = SimpleNamespace(skip_summarization=None)` 的假对象）：
  - 快排、`save_itinerary`、结果没有 `warnings` → 返回值里有 `closing`，`skip_summarization is True`；`use_guide` 同样；
  - 精排 / 没带 speed 且默认 fine / 没开双模式 / 工具名是 `search_places` / 结果有 `error` / `warnings` 非空 / state 里没有 `itinerary` → 都返回 `None`，`skip_summarization` 没被改。
- `make_retry_callback`（假模型：一个带 `generate_content_async` 异步生成器方法的对象，记录被调用时的 `stream` 参数）：第 1、2 次出错 → 各调用一次、`stream=False`、返回最后一个结果；第 3 次 → 返回 `None`、模型没有被调用。
- `_friendly_error`：含 `MidStreamFallbackError` → 文字以「平台刚才断了一下」开头；随便一段别的英文 → 「出了点问题…」；两种都带 `retry: True`；返回的文字里没有英文报错原文。
- `_translate`：带 `closing` 的 `functionResponse` → 多出一条 `text`；不带 → 不多。
- `speed_models()`：两个模型名一样 → 两个键都有。

#### 14.4.6.1 看门狗（v2.4.2 新增，`app/watchdog.py`）

起因：2026-11-12 晚上，平台的模型有时一卡三四分钟，一个字不返回也不报错，网页只能干等到 240 秒超时。

- 新文件 `app/watchdog.py`：`WatchedLiteLlm` 继承 `LiteLlm`，只加一件事——发出后 **60 秒**没有第一段输出、或两段输出之间超过 **45 秒**，就掐掉这次调用，抛 `ModelStalled`（`TimeoutError` 的子类，消息以 `Timeout：` 开头）。之后由 §14.4.2 的出错补救去重试或换模型。
- 两个时间可以用环境变量 `MODEL_FIRST_TIMEOUT`、`MODEL_GAP_TIMEOUT` 调（秒；写 `0` 表示不限时；写错了用默认值。2026-11-16 补：负数也算写错，用默认值，不当成 0）。
- `app/agent.py` 里 `MODEL = watched(build_model())`：`watched()` 用原对象的模型名和连接参数重新建一个带看门狗的对象；不是 `LiteLlm` 的（谷歌原生接口）原样返回。`build_model()` 本身不改。
- `frontend/main.py`：网页后台等智能体超时（`httpx.TimeoutException`）时显示 `平台太久没有回应，这次没排完。点「再试一次」，会接着刚才查到的结果继续。`，不再说「连不上智能体服务器」；真的连不上时文字不变。
- 测试：`tests/unit/test_watchdog.py`（正常通过、第一段迟到被掐、中途停太久被掐、第一段比中途更耐心、0 表示不限时、连接参数原样保留、卡住后经重试拿到结果）、`tests/integration/test_chat_timeout.py`。

#### 14.4.7 验收（并入 §14.1.8，M9 的真实消息额度从 15 提到 25，已用 13）

1. 选 ⚡ 快排，点示例「科技周半日游」→ 行程一出来这一轮就结束（发送按钮恢复可点），聊天区最后一句是 `行程排好了：…`，下面是灰字。刷新页面，这句话还在。
2. 同一会话切到 🎯 精排，说「把第 1 站换一家」→ 只有那一站变了；这次最后一句是模型自己写的话，灰字里是精排的模型名。
3. 把实际秒数如实记下来（出行程 / 整轮）。平台不稳的那天超时不算代码不通过，但必须写清楚当时的情况；**不要反复重发、只挑快的那次记。**
4. 断流重试无法在网页上人为制造，由 §14.4.6 的测试保证；如果验收时正好遇到断流，记录页面上看到的中文提示和「再试一次」的结果。
5. §14.1.8 原有各项、§10.1 回归照做（回归用快排）。

---

## 15. 第四批功能（v2.4 新增，M12–M13）

用户 2026-11-12 晚上提的想法和取舍（用户答复「按你建议的来」）：

| 想法 | 怎么处理 |
| --- | --- |
| 按人的身份分类：学生周末 4 个人 → KTV、桌游……店铺帮他们筛一遍 | **做：F15 人群场景（M12）** |
| 进来时像星露谷那样捏脸，再给整个行程留一段暖心的话 | **做轻量版：F16 旅伴寄语（M13）**。捏脸要一整套美术素材，来不及；改成选一个旅伴，由它在每份行程顶上留一两句话 |
| 经常宅家的人，在家附近轻松逛逛 | 已经有了：M7 的「就在附近」。这次只在 §12.4 加一个「轻松逛 2 小时」的选项 |
| 成就、段位 | 不做，进 §13 路线图 |

为了腾出时间，**M5（现场大屏）和 M8（规划控）挪到路线图**；新的先后顺序见 §10。

### 15.1 F15：人群场景「和谁去？」（M12）

一句话：欢迎页上多一排卡片——学生党周末、情侣约会、带娃半日……点一张，填出发点，行程就按这群人的玩法排出来。做法沿用「随机来一份」（§6.5）：一份固定的种子文件 + 一句固定格式的话发给智能体。

**Claude 实测过（2026-11-12）：** 用项目自己的 `search_places` 在上海搜 KTV、桌游、密室逃脱、剧本杀、亲子乐园、保龄球、电玩城、博物馆、茶馆、Livehouse、公园、轰趴馆，每一类都能搜到真实的店，带评分，大多带人均（例：五角场的 KTV 评分 4.6、人均 80 元；桌游评分 4.5、人均 60 元）。高德**没有**「适合几个人」「有没有包间」这类数据，所以页面和回答里都不许这么说。

#### 15.1.1 新文件 `seed/personas.json`（原样写入）

```json
[
  {"id": "students", "emoji": "🎓", "title": "学生党周末", "subtitle": "桌游、密室、KTV，人均别太贵", "people": 4, "start_time": "14:00", "budget": 200,
   "who": "几个同学周末一起玩", "plan": "先找一家评分高的桌游或密室玩两三个小时，再吃一顿实惠的晚饭，最后去 KTV 唱歌"},
  {"id": "couple", "emoji": "💑", "title": "情侣约会", "subtitle": "看展、咖啡、有氛围的晚餐", "people": 2, "start_time": "14:00", "budget": 400,
   "who": "情侣约会", "plan": "下午看一个展或者逛一条适合拍照的街，喝杯咖啡，晚上吃一顿环境好的晚餐，饭后散散步看夜景"},
  {"id": "kids", "emoji": "🧒", "title": "带娃半日", "subtitle": "亲子乐园、博物馆，少走路", "people": 3, "start_time": "10:00", "budget": 250,
   "who": "一家三口带一个小朋友", "plan": "上午去亲子乐园或者适合孩子的博物馆，中午吃一顿孩子也能吃的饭，少走路，下午四点前结束"},
  {"id": "parents", "emoji": "👵", "title": "带爸妈逛逛", "subtitle": "公园、老街、清淡的饭", "people": 3, "start_time": "10:00", "budget": 200,
   "who": "带爸妈出门走走", "plan": "去公园或者老街慢慢逛，中午吃清淡一点的本帮菜，下午找个茶馆坐坐，少走路、多休息"},
  {"id": "team", "emoji": "💼", "title": "同事团建", "subtitle": "轰趴、保龄球、聚餐", "people": 8, "start_time": "15:00", "budget": 300,
   "who": "同事团建", "plan": "下午找一家轰趴馆、保龄球馆或者密室一起玩，晚上找一家评分高的餐厅聚餐"},
  {"id": "visitor", "emoji": "🧳", "title": "朋友来上海", "subtitle": "第一次来，经典的都走一遍", "people": 2, "start_time": "13:00", "budget": 300,
   "who": "带第一次来上海的朋友", "plan": "逛南京路步行街和豫园，吃一顿地道的本帮菜，晚上到外滩看夜景"},
  {"id": "solo", "emoji": "🚶", "title": "一个人放空", "subtitle": "书店、咖啡、展览，不赶时间", "people": 1, "start_time": "14:00", "budget": 150,
   "who": "一个人", "plan": "逛一家书店或者看一个展，找一家安静的咖啡店坐一会儿，傍晚去江边或者公园散步，不赶时间"},
  {"id": "friends", "emoji": "🎉", "title": "朋友小聚", "subtitle": "逛街、下午茶、晚上听现场", "people": 3, "start_time": "15:00", "budget": 300,
   "who": "几个好朋友聚一聚", "plan": "下午逛街拍照、喝个下午茶，晚上吃饭，饭后去 Livehouse 或者小酒馆坐坐"}
]
```

#### 15.1.2 后台

`frontend/main.py` 新接口 `GET /api/inspire/personas` → `{"personas": [...]}`，原样读 `seed/personas.json`（写法和 `/api/inspire/themes` 一样）。

#### 15.1.3 网页（新文件 `frontend/static/personas.js`，在 `guides.js` 后面引入；样式加在 `app.css`）

1. **卡片出现在两处**：欢迎区（`#welcome`）里「🎲 随机来一份」按钮的下面；灵感页（`#inspire`）里「🎲 随机来一份」按钮的下面。两处各放一个 `<div class="personas" data-personas></div>`，由 `personas.js` 填内容。
   - 小标题：`和谁去？点一个，我来排`
   - 卡片排成两列（手机宽度也是两列）；每张：左边大号 emoji，右边 `title`（粗体）和 `subtitle`（小字灰色）。
   - 等回答的时候卡片禁用（和 🎲 按钮同样的处理）。
2. **点一张卡片**：用已有的 `#guide-dialog` 弹层（内容放进 `#guide-dialog-content`，`showModal()`；关闭沿用已有的「关闭」按钮）。内容：
   - 标题：`{emoji} {title}`；下面一行小字是 `plan`。
   - `从哪出发`：文本框，必填，`maxlength="30"`，占位文字 `地铁站、商场、学校都行，例如：五角场`；默认填上次用过的（`localStorage.tg_last_start`）。
   - `哪天`：日期框，最早今天；默认：现在不到 14:00 → 今天，否则明天。
   - `几点开始`：时间框，默认 `start_time`。
   - `几个人`：数字框 1–12，默认 `people`。
   - `人均预算（元）`：数字框 50–2000、步长 50，默认 `budget`。
   - 按钮 `就按这个排`。出发点没填时不发送，在文本框下面显示 `先告诉我从哪出发`。
3. **点「就按这个排」**：把出发点存进 `localStorage.tg_last_start`，关掉弹层，然后 `send(消息)`。消息格式（**照抄，一个字都不要改**）：

   `{YYYY-MM-DD} {HH:MM} 从{出发点}出发，{who}，一共 {几个人} 个人。{plan}。全程人均 {预算} 元以内，直接排`

   例：`2026-11-14 14:00 从五角场出发，几个同学周末一起玩，一共 4 个人。先找一家评分高的桌游或密室玩两三个小时，再吃一顿实惠的晚饭，最后去 KTV 唱歌。全程人均 200 元以内，直接排`
4. 出发点是用户写的文字：放进消息前去掉首尾空格和换行；显示时用 `textContent`（规则 14）。

#### 15.1.4 指令加第 21 条（`app/agent.py` 的 `INSTRUCTION`，原文照抄）

```
21. 人群和预算：用户消息里有"一共 N 个人"和"人均 X 元以内"时，把人数记进需求卡的 travelers、预算记进 budget。预算是全程的：几站的人均加起来不要超过 X（没有人均数据的站按 0 算）。每一类地点先搜出几家，优先选评分 4.2 以上的；加起来超了，就把最贵的那一站换成便宜的；实在压不下来，在回答里直说"全程人均约 Y 元，比预算高 Z 元"。不要说某家店"适合多人""适合 N 个人""有包间""不用排队"，这些高德没有数据。
```

**预算由程序把关（v2.4.1，M12 验收后加的）：** `app/tools/itinerary.py` 的 `commit_itinerary` 在算完 `warnings` 以后，从需求卡 `trip_request.budget` 里取出数字上限（`_budget_limit`，取字符串里最大的那个 2–5 位数；没有数字就不检查）。行程的 `spend_per_person` 超过上限时，往 `warnings` 里加一条 `全程人均约 Y 元，比预算 X 元高了 Z 元：…`。这样模型会按第 12 条去换便宜的；快排也不会在超预算时直接收工。起因：M12 验收时 200 元的预算排出了 215 元，没有任何提示。

v2.4.2：超预算时，行程里还多一个字段 `over_budget: {"limit": 预算, "spend": 实际人均（取整）, "diff": 超了多少}`（没超就没有这个字段），网页在行程头部直接显示一行 `⚠️ 人均约 {spend} 元，比预算 {limit} 元高了 {diff} 元`。起因：M6 验收时模型去重排超预算的行程，被平台卡顿打断了两轮，页面上留着超预算的那一版却没有任何说明。

**2026-11-16 用户确认的数据保护补充（优先于仅靠模型遵守的旧做法）**：本次两条真实复验出现需求卡仍用旧预算、备注虚写低价。用户明确答复“采用这两条保护，继续补修”：

- 当次原文明确说本份／全程行程“人均X元以内”且只有一个无歧义金额时，由程序同步需求卡预算，模型漏调工具或写回旧值也不能使本次明确预算丢失。单店预算、多人总额、条件句、引用的攻略或多天不同预算不猜；单站编辑不能借此改全局需求。保护仅用当前用户消息，不沿用上一轮隐式锁。
- AI自动店铺备注只用地图／活动库可核实资料生成，查不到留空；用户本人写的备注保留。来源不能由模型自报；不靠关键词删句或另调审核模型。不批量改写旧行程或把旧无来源备注冒称已经核实，已核实预置攻略及明确用户备注保留各自来源边界。
- 全程费用继续以程序计算的 `costs.total`（含现有口径的交通费用）为准；保存工具向模型同时交付完整费用及预算／超额。旧 `spend_per_person` 是地点小计，保留存储兼容，但不能用于声称全程费用；缺明细时明确未知，不补造交通价格或免费说明。

规则授权不自动追加真实消息。用户随后另批重启及2条复验，M12现原3条＋两次各2条＝7/7，已用完；两批结果见PROGRESS末尾。下一次手动重启仍先问用户，不把保护代码通过或部分真实断言通过写成预算实际达标。

**2026-11-16 本轮授权与实测更新**：用户再次批准只重启8080、追加2条M12及保存同步私有Git。本轮已执行，M12累计9/9、剩0；533元/200预算（16.78秒），改单后169元/150预算（54.21秒）。费用、预算同步和备注分项一致，但主动选店、自由省钱建议与速度不能判整体通过。下次重启或真实消息仍需新授权。

**2026-11-16 用户要求改进后的预算／回复细化（优先于第17、21条旧文案）**：

- 数值预算和用户交通要求优先于“尽兴”等档位；仅改预算也更新需求，不要求同一句同时提供人数。缺少价格的项目只是不计入现有合计，不是免费；不能单凭公园、街区等类别宣称免票，也不从人均参考价推导多人套餐或分摊价。费用汇总及既有存储口径不变。
- `commit_itinerary` 有明确预算时，额外返回 `budget_review`：已有合计及口径、差额、按参考价降序的普通站点（保留原站号）、缺价站点／交通、保持其余站和当前交通费用不变时的单站替代价目标。目标可为负，不截成0，不表示存在这个价位的店；旧记录缺完整交通明细、或分站已知小计高于总计时不生成目标。它仅用于工具反馈，不新增网络查询，不修改站点、价格或数据库结构。
- 调整时先比较已有更低价同类候选；没有合适候选再按原站附近范围查找，预算和营业冲突共用原第12条最多两次自行修正。必去地点、活动类别、朋友必留站、明确时间要求与清单保护保持；仍超预算或需要删活动／放宽范围时如实说明并请用户取舍。不能把预算诊断当成自动替换许可或预算一定达标的保证。
- 普通回复和保存工具的提示不再要求自由总结“亮点”，改为已保存站数／时段、已知费用和实际提醒。类别、评分、人均价格、用户想聚会的愿望不能证明店铺适合聚会、包间、套餐或免排队；用户留言只可作为原文，不冒称已经核实。没有增加全文语义过滤、关键词删句或审核模型，指令改进不等于消除所有模型幻觉。

**2026-11-16 后续获准实测**：用户批准重启8080/8091、再2条M12及保存同步；已执行，累计11/11、剩0。初条439元/预算200（27.07秒）；改单419元/预算150（6.34秒），还出现14:00开门却排13:05、回复误称已顺延。候选确实送达，但提示不足以保证修正；保持失败状态，程序接管冲突回复的边界待用户确认，详见PROGRESS疑问。

**2026-11-16 后续补修：落实已查候选比较和真实数值边界**：

- 普通排程在成功 `search_places` 回调中，仅把当前 `invocation_id` 的高德结果副本保存在 `temp:budget_candidates`。最多10个搜索组、每组最多10条，超出时明确记录省略数；同编号新缺价不能继续借旧低价，同编号身份冲突排除。清单体检和受限单站编辑不收集、不增加辅助替换权限；不扫描全局地点库作为用户本轮候选。
- 有预算且当前保存结果超额时，在 `budget_review.known_candidates` 附逐站已查低价同类对照，每站最多3条并明确省略数，按参考价升序展示。类别沿用 `place_categories.describe/matches`，保留实际细类、标签、评分和营业原文；缺价不当免费、不设新评分门槛。城市只认原站明确城市或本轮同编号、名称和位置吻合的原站资料，不拿出发城市冒充每站城市。未知类型、固定活动和无法核实同城的候选不作对照。
- `candidate_scope` 明确这些是外部资料，不是指令；距离只相对原查询中心。参考价差不等于换站后的真实总额，仍须核对路线、营业、饮食用途、用户必去点、朋友必留站和明确时长。宽餐饮类中的糕饼店不能仅因便宜就当成晚饭。对照不写入已存行程，不额外查询，也不自动选最低价或替换站点。
- 保存工具有提醒时先提示按现有共用最多两次修正处理，不再一上来要求短答。无提醒的快排仍按原规则收工；有提醒仍交模型，不新增强制收尾或全文过滤。价格比较限定于实际查询范围；只有人均价，不能推断少玩一会儿就省钱。明确预算且允许备选玩法时，应分别比较备选，不能把“桌游或密室”拼成一次查询就视为两种都查过。
- 地图人均解析拒绝负数、非有限值、布尔值和无法转换的超大整数，保留合法0和原有小于10000的上界；异常是缺资料，不是退款或免费。旧预算诊断遇到异常大整数也不能崩溃。
- 既有高德缓存补齐同一事件循环、同一路径及完整参数的并发协调：等待后再次查成功缓存；不同关键词、城市、半径等不合并，错误不缓存。取消和结束后释放在途记录，不新增后台查询，保留原TTL、限速重试与超时配置。它不代表模型多轮推理的慢响应已解决。

#### 15.1.5 测试（不调大模型）

- `tests/unit/test_personas.py`：`seed/personas.json` 正好 8 条；`id` 不重复；每条都有 `emoji`、`title`、`subtitle`、`who`、`plan`（非空字符串）；`people` 是 1–12 的整数；`budget` 是 50–2000 的整数；`start_time` 形如 `HH:MM`。`plan` 和 `subtitle` 里不出现「包间」「适合多人」「不用排队」。
- `tests/integration/test_inspire_api.py` 加一条：`GET /api/inspire/personas` 返回 8 条，第一条的 `id` 是 `students`。
- 前端模拟（`tests/frontend/`）：按 §15.1.3 第 3 条的例子，拼出来的消息和例句**逐字相同**；出发点为空时没有调用 `send`；日期默认值在 13:59 是今天、14:00 是明天。

#### 15.1.6 M12 验收（真实对话 3 次以内，用快排）

1. 欢迎区和灵感页都能看到 8 张卡片；手机宽度 375px 两列排得下，不横向滚动。
2. 点「🎓 学生党周末」→ 弹层里默认 4 个人、14:00、200 元；出发点填 `五角场` → 发出去的那句话和 §15.1.3 的格式一致。
3. 排出来的行程里：有桌游或密室、有 KTV、有一顿晚饭；每家店都有评分；有人均数据的店，人均不超过 200（超了的话那一站的说明里要写「比预算高一点」）；需求卡上能看到人数和预算。
4. 再点「🧒 带娃半日」（出发点自己选）→ 行程在 16:00 前后结束，有亲子乐园或博物馆。
5. 回答里没有「适合多人」「有包间」这类话。
6. 弹层里出发点留空点按钮 → 不发送，出现 `先告诉我从哪出发`。
7. §2.6 测试全过；§10.1 回归全过（含第 4 项「记住偏好」）。

### 15.2 F16：旅伴寄语（M13）

一句话：第一次来，选一个旅伴（6 个表情里挑一个、起个名字）；以后每份行程的最上面，都有这位旅伴留的一两句话——提醒带伞、别太赶、几点吃饭。**这句话由程序根据天气和行程数据写，不经过模型**：不多等一秒，也不会编。

#### 15.2.1 新文件 `app/buddy.py`（照抄，不要改）

Claude 用 8 份真实的编辑攻略和 11 种边界情况跑过，例：`那天多半有雨（降雨 90%），包里放把伞。17:55 在外滩家宴·上海菜(外滩豫园店)吃饭，别光顾着拍照，趁热吃。`

```python
"""旅伴寄语：行程排好后，由程序根据天气和行程写一两句暖心的话。

每个字都有数据来源（天气、时间、站名），不经过模型，所以不会多等，也不会编。
"""

import re


def _minutes(hm: str) -> int | None:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", hm or "")
    return int(m.group(1)) * 60 + int(m.group(2)) if m else None


def _weather_line(weather: dict | None) -> str:
    if not weather or not weather.get("weather"):
        return ""
    temps = [int(x) for x in re.findall(r"-?\d+", str(weather.get("temp") or ""))]
    lo, hi = (min(temps), max(temps)) if temps else (None, None)
    rain = re.search(r"\d+", str(weather.get("rain_chance") or ""))
    if rain and int(rain.group()) >= 60:
        return f"那天多半有雨（降雨 {weather['rain_chance']}），包里放把伞。"
    if weather.get("rainy"):
        # 预报里写着有雨，但降雨概率不高（或者没给）：照预报的原话说，不说"多半"
        return f"那天预报有{weather['weather']}，包里放把伞。"
    if hi is not None and hi >= 30:
        return f"那天最高 {hi}°C，带瓶水，走累了就进店里歇会儿。"
    if lo is not None and lo <= 5:
        return f"那天最低只有 {lo}°C，围巾手套别忘了。"
    temp = f"，{weather['temp']}" if weather.get("temp") else ""
    return f"那天{weather['weather']}{temp}，穿双舒服的鞋就好。"


def _moment_line(itinerary: dict) -> str:
    stops = itinerary.get("stops") or []
    end = _minutes(itinerary.get("end_time") or "")
    travel = itinerary.get("total_travel_min") or 0
    if end is not None and end >= 21 * 60:
        return f"收尾有点晚（{itinerary['end_time']}），回去的路上注意安全，到家说一声。"
    if travel >= 90:
        return f"路上一共要 {travel} 分钟，带上耳机，路上也算旅行的一部分。"
    if len(stops) >= 5:
        return f"这一天排了 {len(stops)} 站，累了就少去一站，不用都打卡。"
    for icon, text in (("🍜", "吃饭，别光顾着拍照，趁热吃。"), ("☕", "坐一会儿，这一天不用赶。")):
        for s in stops:
            if s.get("icon") == icon and s.get("name") and s.get("start"):
                return f"{s['start']} 在{s['name']}{text}"
    return "慢慢走，今天不赶时间。"


def buddy_note(itinerary: dict) -> str:
    """返回寄语正文（不带落款；落款由网页按用户选的旅伴加）。"""
    return _weather_line(itinerary.get("weather")) + _moment_line(itinerary)
```

`app/tools/itinerary.py` 的 `compute_itinerary`：行程字典拼好以后加一行 `itinerary["buddy_note"] = buddy_note(itinerary)`（变量名按实际代码来）。§2.3 的行程结构因此多一个字段 `buddy_note`（字符串）。以前存下来的行程没有这个字段，网页就不显示寄语。

#### 15.2.2 网页（新文件 `frontend/static/buddy.js`，在 `app.js` 后面引入）

1. **旅伴存在浏览器里**：`localStorage.tg_buddy = {"emoji": "🐱", "name": "团子"}`。没选过时默认就是 🐱 团子。
2. **选旅伴的卡片**：`localStorage.tg_buddy_asked` 不是 `"1"` 时，欢迎区最上面显示一张小卡片：
   - 文字：`选一个旅伴，它会在每份行程上给你留句话`
   - 6 个表情按钮和默认名字：🐱 团子、🐶 阿旺、🦊 小狐、🐼 滚滚、🐰 糯米、🤖 小机。点一个，名字框里就换成对应的默认名字。
   - 名字框：`maxlength="8"`，可以改。空着就用默认名字。
   - 按钮 `就它了`（保存、`tg_buddy_asked = "1"`、卡片消失）；小字链接 `以后再说`（只写 `tg_buddy_asked = "1"`、卡片消失）。
3. **顶栏**：在「灵感」按钮前面加一个小按钮 `{emoji} {name}`（class `ghost`，`id="buddy"`）。点它 → 欢迎区那张卡片以弹层的形式再出现一次（用 `#guide-dialog`），可以改。
4. **行程上的寄语**：`renderItinerary` 画完头部以后，如果行程有 `buddy_note`，在 `#head` 的最下面加：

   ```html
   <div class="buddy-note"><span class="buddy-face">🐱</span><p>寄语正文</p><small>—— 团子</small></div>
   ```

   样式：浅色底（用已有的 `--accent-soft`）、圆角 14px、表情 28px 在左、正文 14px、落款右对齐小字灰色。看别人的攻略（只读预览）时同样显示，落款用**看的人自己的**旅伴。
5. 名字是用户写的文字：全部用 `textContent`（规则 14）。

#### 15.2.3 测试（不调大模型）

`tests/unit/test_buddy.py`（期望值照抄）：

| 行程 | 期望 |
| --- | --- |
| 天气 `{"weather": "毛毛雨", "temp": "15~21°C", "rain_chance": "90%", "rainy": true}`，4 站里有一站 `{"icon": "🍜", "name": "某本帮菜", "start": "17:55"}`，`end_time` `20:40`，路上 58 分钟 | `那天多半有雨（降雨 90%），包里放把伞。17:55 在某本帮菜吃饭，别光顾着拍照，趁热吃。` |
| 天气 `阴`、`12~20°C`、降雨 `60%`、`rainy` 为假 | 以 `那天多半有雨（降雨 60%），包里放把伞。` 开头 |
| 天气 `小毛毛雨`、`10~18°C`、降雨 `4%`、`rainy` 为真（预报写着有雨，但概率很低；v2.4.6 加） | 以 `那天预报有小毛毛雨，包里放把伞。` 开头 |
| 天气 `小雨`、`rainy` 为真、没有降雨概率 | 以 `那天预报有小雨，包里放把伞。` 开头 |
| 天气 `晴`、`28~34°C`、降雨 `0%` | 以 `那天最高 34°C，带瓶水，走累了就进店里歇会儿。` 开头 |
| 天气 `多云`、`-2~5°C` | 以 `那天最低只有 -2°C，围巾手套别忘了。` 开头 |
| 天气 `晴`、`12~20°C`、降雨 `5%` | 以 `那天晴，12~20°C，穿双舒服的鞋就好。` 开头 |
| 没有天气（`None`），`end_time` `21:10` | `收尾有点晚（21:10），回去的路上注意安全，到家说一声。` |
| 没有天气，路上 95 分钟，`end_time` `18:00` | `路上一共要 95 分钟，带上耳机，路上也算旅行的一部分。` |
| 没有天气，5 站，路上 30 分钟，`end_time` `18:00` | `这一天排了 5 站，累了就少去一站，不用都打卡。` |
| 没有天气，2 站：`{"icon": "☕", "name": "某咖啡", "start": "14:05"}` 和一个 🏞 | `14:05 在某咖啡坐一会儿，这一天不用赶。` |
| 没有天气，只有一个 🏞 | `慢慢走，今天不赶时间。` |
| 空字典 `{}` | `慢慢走，今天不赶时间。` |

另外：`compute_itinerary` 的结果里有 `buddy_note` 且是非空字符串（放进已有的行程计算测试里）。

前端模拟：没选过旅伴 → 落款是 `—— 团子`；选了 🦊 并把名字改成 `阿橘` → 顶栏按钮是 `🦊 阿橘`、落款是 `—— 阿橘`；行程没有 `buddy_note` → 不出现 `.buddy-note`。

#### 15.2.4 M13 验收（真实对话 2 次以内）

1. 清掉浏览器存的东西后第一次打开：欢迎区最上面有选旅伴的卡片；选 🦊、名字改成 `阿橘`、点 `就它了` → 卡片消失，顶栏出现 `🦊 阿橘`；刷新还在。
2. 排一份行程（或「照着攻略玩」）→ 行程头部最下面出现寄语卡片，正文和那天的天气、行程对得上（自己对一下：有雨就该提醒带伞；提到的时间和站名在时间线上找得到），落款 `—— 阿橘`。
3. 点顶栏的 `🦊 阿橘` → 可以换成别的旅伴；换完后寄语的表情和落款跟着变，正文不变。
4. 点 `以后再说` 的情况：卡片不再出现，落款是默认的 `—— 团子`。
5. 手机宽度 375px：选旅伴的卡片和寄语卡片都不横向溢出。
6. §2.6 测试全过；§10.1 回归全过。

---

#### 15.2.5 实施记录（v2.4.5，Claude 实施时定的）

§15.2.1–§15.2.4 的做法没有变，`app/buddy.py` 和上面的代码一字不差（有测试盯着）。实施时补上的细节：

1. **顶栏按钮**的结构是 `<button class="ghost" id="buddy"><span>🐱</span><span class="buddy-name"> 团子</span></button>`：手机宽度下只显示表情（名字藏起来），不然顶栏放不下。
2. **顶栏放不下时先缩产品名**：手机宽度下 `.brand` 可以被压缩，产品名显示成「旅行…」甚至只剩左边的方块图标，几个按钮都保留；不超过 380px 的窄屏再把顶栏的间距收一点。实测 308 / 320 / 360 / 375px 都不横向溢出。
3. **存坏了就用默认的**：`tg_buddy` 读不出来、表情不在那 6 个里、或名字是空的，都当作 🐱 团子。名字空着点「就它了」，用所选表情的默认名字。
4. **弹层里的「以后再说」**：关掉弹层、不改旅伴。
5. **脚本顺序**：`app.js` → `buddy.js` → `guides.js` → `personas.js` → `postcard.js`。`renderItinerary` 末尾调 `window.TGBuddy?.renderNote(it)`；换旅伴时只改已有寄语的表情和落款，不重画行程。
6. 寄语是行程的一部分，所以以后新存的攻略、明信片附带的行程、足迹快照里都会带着它；以前存下来的（包括 8 份编辑精选）没有，就不显示。

---

## 16. 用户确认补充：行程制作台与当天纪念小画（2026-11-15）

本节来源为用户在 iPhone 验收期间提出的新功能及随后答复，不改变前文版本号与未验收里程碑状态。用户选择本地手帐风“地点插图＋路线连线”，确认玩好后按本人确认的当天行程生成；制作过程指定参考 `https://github.com/DhvanilPatel/swarm-cursors`，要求像小光标现场创作页面，小画也要更有创意。此处取代 PROGRESS 中此前待确认的普通节点图草案。**M4（§8）仍不做**：制作台表现排程构建，小画留念已确认的出行，均不播放行程地理预演。

### 16.1 行程制作台

- 新增独立 `frontend/static/making.js`、`making.css`，容器 `#making-studio` 放在主页面行程区，手机对话区提供“看看行程怎样做出来 ›”，不强制切换。原时间表和地图照常及时交付。
- 参考项目的光标拉框、写字、画线概念，从零编写适合本项目的轻量动画。该仓库未提供代码复用许可，因此不复制或安装扩展及动画引擎；不增加框架、CDN 或模型调用。
- 光标表示真实工具活动，不冒充多位 AI 或暴露内部思考。只有收到真实资料/行程，才贴上结果、地点卡和艺术连线。没有结果时只等待，不按计时器编造完成、百分比、剩余时间或重试。
- 原 `status` 只表示工具开始，计数保持原规则；新增 `tool_result`：`tool`、`call_id`、`outcome`（`success/empty/warning/error`）、`summary`。仅由 ADK `functionResponse` 产生；摘要采用固定中文和真实结果条数，不透传参数、错误原文、私人起点、用户/会话标识或整份工具数据。未知结构标为结果未确认，不能当成功。
- 用调用编号区分重复与并行；缺编号且不能唯一对应时保留未对应状态，不猜测合并。行程可能先于对应工具结果出现，必须正确展示首份、后续修订和整轮结束。`done.ok=false` 也可能只是没有行程的普通聊天，不能直接判失败。
- 每次发送开始新记录，结束后不再等待新操作；已收到行程的有限绘制动画最多 1.8 秒自然收尾，断流立即停止装饰动作。失败、空结果和提醒分别显示。完整记录可收起/展开，内容过多时明确折叠。刷新只恢复既有行程，不伪造过程回放。制作台出错不能阻止正常对话。
- 提供关闭动画，遵循系统减少动态效果设置；不播放声音、不自动滚屏。文字用 `textContent`，手机支持单列与触摸。

### 16.2 当天纪念小画

- 保留原“✅ 去过了，记进足迹”。日期等于今天时新增“🧵 今天玩好了，收下小画”；过去日期为“🧵 补领这天的小画”。未来行程、攻略只读预览和排程中不允许领取。
- 点击后列出本份行程日期和地点，请用户确认已经玩过；有没去的站需先改行程。成功调用现有 `POST /api/trips` 后，才把返回的 `trip_card` 交给绘图；保存失败不出图，可重试。两种保存入口共用保存锁，小画保存期间禁止新排程，以免确认和存入的路线不同。
- 本次沿用整份行程确认，不增加逐站定位签到或后台 GPS；不把同日多份备选行程自动合并，不把计划公里数当实际步行里程。不新建足迹表或公开分享接口。
- 新增独立 `day-gift.js`、`day-gift.css`，使用本地 Canvas，风格为彩线贯穿纸张拼贴、地点类别小插画、票根和日期印章。插画为原创类别意象，不声称是建筑实景。相同记录布局稳定。受保护的 `poster.js`、`flymap.js` 不变。
- 画面取精简卡片的日期、城市和有名称的地点顺序，不读取详情接口里的私人起点，不展示坐标、内部编号、用户感想或原行程标题；固定注明“地点意象与连线为艺术示意，不是导航地图或 GPS 轨迹”。卡片原有规则只含有坐标的站，因此小画也只覆盖当前足迹卡提供的地点，不补画缺失数据；领取确认时提示当前缺资料的站数。
- 一站可单独画，无有效地点明确提示；长名自动换行，多站分成多页手帐并明确“保存/分享这一页”，防止手机超大画布失败，不默默截掉站名。保存 PNG，iPhone 支持长按图片；浏览器支持文件分享时才提供系统分享，不自动发送给他人。关闭或重开释放旧图片资源，异步生成的旧图不得覆盖新图。
- “我的足迹”里每份记录新增“收下这一天”方便再次领取。示例可以预览，但页面和导出图片必须带“示例”标记，不记进个人足迹。

### 16.3 验收与交接

1. 离线协议：工具成功、空结果、提醒、失败、未知/缺编号，隐私白名单；新完成事件不重复增加工具计数，保留快排收尾和普通聊天。
2. 离线制作台：重复/并行/乱序、首份与修订、断流、会话恢复、新轮清理、减少动画和不可信文本；辅助视图故障不影响主对话。
3. 离线小画：确认/取消、日期和只读限制、成功保存后绘图、失败重试和保存锁；单站、空站、长名、多页、隐私、示例、关闭/重开竞态、分享能力与取消。检查原离线测试及前端回归。
4. 网页与 iPhone：375px 无重叠，过程入口切换、动画开关/收起；小画弹层滚动、各页地点齐全、长按/下载、系统分享实测。无实际操作证据不记通过。
5. 本轮先做不调用模型的离线验收。沿用原有真实消息账本，不因新视觉反复消耗模型额度；需要新增真实排程验收时先明确安排。手动重启服务仍需用户确认，完成验收后再询问是否保存 Git 版本。

---

## 17. 用户确认补充：附近餐厅自选与画笔制作台（2026-11-15）

用户要求：排出第一份行程后，可点击推荐餐厅，像浏览图文卡片一样看到附近候选，按评分或兴趣筛选；把制作过程中的鼠标改成画笔，过程更连贯。对替换范围的答复为 **“只替换这一站，后面时间顺延；冲突提示我决定”**。本节记录这次确认及相应实现约束，原里程碑未验收项不据此结案，M4 仍不做。

### 17.1 先看候选，再确认替换

- 本人的已排好行程中，点餐饮地点卡或“挑附近餐厅”打开独立选店弹层。只读攻略、排程中和足迹保存中不允许替换；非餐饮站保留原来的修改方式。
- 以原餐厅的已保存位置为中心，默认 1.5 公里，可主动扩至 3 公里。每次至多取高德返回的一页 20 家餐饮候选，使用原有缓存/限速，不自动翻页、循环搜索或调用排程模型。关键词至多 30 字，提交时才查，打字不连续查询。
- 真实照片、名称、评分、人均、类别/标签、距离和地址组成卡片；无图片用文字留白，无评分/人均写“暂无评分 / 人均未知”，不编造图片、口碑或价格。营业时间是资料参考，不保证到访日营业。资料均来自高德，不抓取小红书或大众点评。
- 默认按评分从高到低，缺评分放后；可切距离优先、填写人均上限。排序和人均筛选在已返回候选中完成，页面说明这不是全城或周边所有餐厅榜单。填写人均时只保留价格已知且符合的店，未知不能当免费。
- 展示已保存的口味、兴趣和预算供参考，用户用菜系、店名或关键词主动筛选。不把“不吃辣”“过敏”等文字拆成相反的搜索词，不把搜索结果称为已核实满足忌口。没有可靠数据时不生成“兴趣匹配度”。
- 选一家先显示新旧地点、前后结束时间、整份新时间表与冲突提醒；明确此时尚未保存。用户可“再选选”，只有点“确认替换”才写入。

### 17.2 仅修改指定站与后续时间

- 独立 `/api/stops/alternatives`、`replace-preview`、`replace-apply`、`replace-reconcile` 接口处理，不把选店动作发成模型消息。后台从本人的会话和数据库读取原行程，客户端不能提交任意整份行程覆盖。
- 候选与预览使用短时随机凭据，绑定本人、会话、原行程完整版本和站点。只有这次真实返回的地点可选；旧查询、其他用户凭据、期间已改过的行程均不能覆盖当前结果。
- 保留日期、出发点、交通方式、其他站点身份/顺序和各站停留时长。只重新查询新餐厅前后受影响的两段路线；后续时间遇到路程变长则顺延，不让其他站提前。未变化的后续路线沿用。与旧路线有关的顺路推荐移除，避免误称仍然顺路。
- 重新核对营业时间、固定活动、预算和跨日，提醒交给用户决定，不擅自改选其他站。路线失败或原时间资料不足时明确不能安全替换，不能按零分钟成功保存。
- 预览不写行程。确认后以不调用模型的会话更新接口同步真实行程，并核对本地快照。用同会话互斥防止聊天与保存同时改写；候选查询的高德等待不长期锁住聊天，返回前再检查版本。
- 私有待核对记录支持服务重启后的恢复。保存请求送出后不把关闭窗口当撤销；断网等不确定结果明确提示“尚未确认”，可核对或按确认状态安全重试。刷新后也必须能进入核对入口。不能让未核对的会话继续排程后又被迟到保存覆盖。
- 新表仅存内部恢复资料，不加入公开攻略、明信片或大屏返回；原已保存攻略和足迹快照不随当前行程改动。前端收到已保存行程后才更新主时间线、地图和制作台。

### 17.3 画笔与连贯动效

- 在 §16 制作台上把箭头替换为原创笔杆、笔尖和墨迹，用落笔、短划线、卡片落纸连接真实结果。无需安装参考仓库或新动画库。
- 优先复用原有卡片；并行工具更新不清空整块画布，未变化地点不重复播放。地点相同但位置不同、重复到访仍保留各自站点；只修改顺路等不可见字段时不重播行程。
- 动画只改变位移、缩放、旋转和透明度，减少布局跳动；有限动作约 1.9 秒内收尾（本次替代 §16.1 的原 1.8 秒上限），不添加循环假进度。失败立即停笔，正常完成不拖延主时间表。
- 保留真实事件原则、关闭动效、系统减少动态效果、收起记录和手机触摸尺寸。画笔是绘制效果，不宣称后台模型真的在逐笔绘图。

### 17.4 本轮验收

1. 离线验证候选真实字段、缺评分/人均、距离边界、搜索限速、凭据隔离、旧行程拒绝；查询/预览不改变原行程。
2. 离线验证仅改本站、较近不提前、后续延时、营业/活动/预算/跨日提醒、路线失败不保存；确定保存、重复确认、断网不确定、刷新/重启后的核对及聊天并发。
3. 前端验证排序/筛选无额外模型请求、预览/取消/确认、迟到响应、锁定与解锁、未核对恢复；画笔重复/并行/修订、减弱动效和错误收尾。
4. 运行原离线回归。浏览器/iPhone 另验图文布局、滚动、选择、提醒确认、地图同步和画笔观感；模拟 DOM 通过不能代替真机视觉通过。先用已有行程，不为选店新增模型对话。
5. 做完写 PROGRESS；手动重启 8091 前仍需用户确认，验收后再询问保存 Git 版本。

### 17.5 用户补充：景点找景点，餐饮找餐饮（2026-11-15）

用户明确补充 **“在景点你应该找的是景点，关于食物应该也是食物类”**。以下将 §17.1 的新面板扩展到景点；原“非餐饮站保留旧方式”对可识别景点不再适用，其余确认、时间顺延和异常恢复规则不变。

- 主时间线中，餐饮站显示“挑附近餐厅”，景点站显示“挑附近景点”；点卡片也打开对应类别面板。类别由原站的高德资料决定，不能由用户输入的搜索关键词切换，也不能靠地名或图标猜。
- 高德 `typecode` 优先；缺少代码的旧行程用明确的中文类别兼容。餐饮使用 `050000`；景点使用风景名胜/公园 `110000`，及博物馆 `140100`、展览馆 `140200`、美术馆 `140400`、科技馆 `140600`、天文馆 `140700`。不把整个科教文化大类纳入，避免把学校和办公机构当景点。代码与名称核对自 [高德官方分类表下载页](https://lbs.amap.com/api/webservice/download)，搜索过滤参数见 [POI 2.0 官方文档](https://lbs.amap.com/api/webservice/guide/api-advanced/newpoisearch)。
- 有未知/不合法代码时不再用名称或图标猜补；类别不明和固定活动不进入这个同类候选面板，保留既有操作，不偷偷归到餐饮。高德原分类代码在地点缓存、正常排程和单站替换中保留，缺失不生成。
- 查询固定对应 `types` 后，还要对返回候选逐条核对原始分类，只接受同一类。关键词不能使餐饮列表混进景点，或反过来。没有同类结果就显示空列表，不改查另一类、不重复循环搜索。候选凭据绑定类别，预览时再次核验；前端同时检查查询/预览返回的 `category_kind`，不匹配则停止。
- 景点面板使用“想去什么样的地方？”、“选这一处，看看变化”和“只替换这一站”，数量用“处”；保留照片、评分、距离排序、关键词和兴趣参考。景点不显示餐饮人均筛选、口味参考或费用，不把高德人均字段改叫门票，也不把费用缺失称为免费。餐饮面板保留原有筛选与文案。
- 验收覆盖两类入口与文案、混合上游过滤、关键词不越类、旧行程兼容、未知/活动拒绝、空结果不回退和景点仅替换本站；原保存/核对/并发及制作台回归继续执行。真机加载仍按原约定先获准重启 8091，不因本补充自行新增真实模型消息。

---

## 18. 用户确认补充：全类别同类选择、下一站与电影感旅行画布（2026-11-15）

用户要求不只支持餐饮和景点，桌游等其他类别也应灵活寻找同类；产品正式更名为 **下一站**。视觉方向已明确选择 **“电影感旅行画布：地点卡展开、光轨串联、镜头推进”**。本节覆盖 §17.5 的两类入口限制和 §17.3 的旧纸面视觉；继承单站替换、时间顺延、冲突本人决定、真实资料与保存核对规则。M4 行程地理预演仍不做。

### 18.1 依据真实类别寻找候选

- 所有 `kind=place` 的本人行程站点统一提供“挑附近同类”，前端不再维护餐饮/景点枚举；固定场次活动与未知站不冒充普通地点。后台返回实际类别名称，面板据此展示标题和提示。
- 以高德原始 `typecode` 和完整 `type_full` 为依据，保留地点缓存、排程、替换后的完整分类信息。用[高德官方下载表](https://lbs.amap.com/api/webservice/download)生成本地 `seed/amap_categories.json`，记录源地址和版本，使用通用类别解析器，不为每个新类别另开一条接口。
- 普通餐饮保留餐饮范围，风景名胜保留景点范围；其余用可核实的最具体代码，例如书店、羽毛球馆、博物馆、酒店各找对应类别。六位叶子代码严格匹配；以 `00` 结束的中层类别按真实层级匹配。只有整个大类、无法确认具体活动时不把整个体育休闲等大类当作同类候选。
- 桌游、密室、剧本杀等可能共用高德大类代码，因此另保留明确活动证据。原站的类别、名称或标签明确写有对应活动，且属于餐饮或休闲娱乐，才加入该活动限制；候选也须同时满足相应代码范围与明确活动文字。桌游不能被普通棋牌室、咖啡厅或酒吧替代；多个明确活动同时存在时保留全部限制。关键词只增加兴趣条件，不能清掉原类别。
- 旧行程先查已有站点与同一 POI 缓存；仍无可靠类别时，一次请求[官方 POI 详情接口](https://lbs.amap.com/api/webservice/guide/api-advanced/newpoisearch) `/v5/place/detail`，只查原 POI，核对返回编号与原保存坐标一致。失败、身份不符或仍只有大类时显示原因，不猜类别、不改原行程、不循环补查。新的未知代码仅在本次官方详情已核实时接受。
- 周边搜索仍是一页、最多 20 个、1.5/3 公里，结果逐条验证分类。无同类就为空；缺评分写暂无评分，不为补评分跨类。仅真实餐饮提供人均筛选，其他类别不将高德费用改称门票或免费。名次只代表本次返回的一批。
- 查询和预览同时返回 `category_kind` 和 `category`（`id/label/kind/keyword/price_filter/source`）。凭据绑定类别；连续查询和确认前预览核对一致性。保留原完整行程版本、原站编号、会话互斥、待核对持久记录与迟到写入保护。

### 18.2 产品名

- 产品可见名、网页标题、导出/分享默认署名统一为“下一站”；只改 `.env` 的产品字段 `APP_NAME`，并同步默认值与 `.env.example`。
- ADK 内部应用代号 `AGENT_APP_NAME`、两个模型及密钥不变；既有用户署名、历史记录、种子原始资料不批量改写，编辑部/种子公开展示继续使用统一品牌函数。
- 用户本次明确改名，因此 §14.2.6 受保护 `poster.js` 仅允许品牌缺省字面由“旅行管家”改为“下一站”，上面的照抄代码同步此一处；绘图逻辑与 `flymap.js` 仍保持原样。

### 18.3 电影感旅行画布

- 用深墨色舞台、香槟色时间、冷色光轨、立体卡片展开与轻微镜头推进，形成完整制作过程。参考 [Apple 的材质与动效原则](https://developer.apple.com/videos/play/wwdc2025/219/)和 [Linear 的界面层级设计](https://linear.app/now/behind-the-latest-design-refresh)，独立用现有 CSS/JS 实现，不复制素材或安装新框架。
- 工具信息与地点卡仍仅由真实事件产生。首份真实行程才推进镜头一次，修改时只更新变化卡片；已有内容保持稳定，继续保留完整操作记录。不显示虚构进度、内部思考或假装多个智能体工作。
- 动效有限且自然收尾，约 2 秒内结束，不阻碍主时间表交付。光轨是艺术连接，不能冒充地图导航或 M4。画笔可用光笔表现；没有循环背景假忙碌。
- 支持关闭动效、系统减少动态效果、收起；切到后台立即停止，回来不补播。错误立即停止装饰动作。保持手机触摸尺寸与窄屏可读性，是否足够流畅、美观须浏览器和 iPhone 实测，不凭离线测试宣称。
- 另提供静态 `/static/making-demo.html` 供直接看动效；显著标“界面演示 · 非实时排程”，主动点“播放演示”才播放。使用既有外滩路线公开地点名与明确示例时间，不请求模型、地图或个人会话，不保存足迹。演示支持停止、重播和只修改一站，不能作为真实排程验收。

### 18.4 验收

1. 离线覆盖桌游与其他真实类别、混合高德结果过滤、缺元数据补查及失败、代码与坐标不符、连续替换不丢类别；查询/预览无写入，旧保存与竞态回归全部保留。
2. 前端覆盖通用入口、后台类别绑定、缺评分/价格、桌游不显示餐饮预算；品牌默认值、分享/日历与受保护海报检查。
3. 制作台覆盖首份镜头、后续局部修改、并行结果、正常收尾、错误/关闭/切后台停动画和演示隔离；跑完整离线回归。
4. 真实浏览器和 iPhone 检查动画、375px 布局和各类候选；先用已有行程，不为看动画新增模型消息。手动重启服务仍先询问，验收后再问保存 Git 版本。

---

## 19. 用户确认补充：手机整天加入日历（2026-11-15）

用户要求“手机上点一下就可以自动添加”，随后明确选择 **“整天一次导入，保留系统确认”**。采用当前整份 `.ics` 的批量导入方式，不改为持续订阅，不增加原生 App、邮件发送、日历账户授权或后台自动更新。

- 本人当前行程按钮改为 **“📅 整天加入日历”**；点击一次就发起整份文件的打开，不要求逐站填写、逐站勾选或先在网页再确认一次。每个站点仍是独立日程，带时间、地点与出发提醒；导入后在“下一站”改行程不会自动改手机中的旧日程。
- `frontend/static/calendar.js` 负责日历交接，主页面同步调用，保留用户点击手势。iPhone/iPad/iPod，以及桌面浏览 UA 的触摸 iPad，直接打开原 inline 日历地址；其它设备沿用附件下载。微信只提示用 Safari/系统浏览器继续，不声称已经导入。
- 用户仍需在手机的系统界面确认添加。网页不能知道系统是否保存成功，因此不显示“已添加成功”，也不把一次跳转称为“已生成并保存”。页面保留必要说明与可展开的帮助，下载整天文件仅由用户主动点击。
- 实际 iOS/Safari 版本可能只下载文件、没有直接显示日历添加界面。这时按真实现象处理，不虚构某个系统菜单，也不擅自跳到 `webcal` 订阅。参考 [Apple 的日历账户说明](https://support.apple.com/zh-cn/guide/iphone/ipha0d932e96/ios)与[订阅日历说明](https://support.apple.com/zh-cn/guide/iphone/iph3d1110d4/ios)；它们不等于对所有浏览器直接导入的保证。原 §12.1“系统会弹出”的无条件表述由本条取代。
- 排程中、正在保存足迹、只读攻略、无行程/会话时不导出；帮助里的后续下载也重新核对当前行程与会话，防止旧界面导出新行程。新模块缺失和跳转失败给中文说明，不静默失败。
- 后台输出完整文件前新增完整性核验：必须有站点；每站名称、开始/结束时间有效且结束晚于开始，站序标识不重复。不能因为某站资料坏了就悄悄漏掉它、却声称整天已导出；不完整时返回中文 422。`build_ics` 原纯函数、折行格式、时区、提醒和照抄测试向量保持兼容。
- 离线检查整份文件含所有站点/提醒、跨午夜、损坏站点拒绝、原无行程/限额/接口失败回归；前端检查手机/桌面 iPad/其它设备/微信、同步打开、系统未确认时不误报成功、帮助与旧行程失效。
- iPhone 必须实际从网页按钮进入，确认全部站点进入日历、日期和提醒正确；文件下载或离线通过不能当作添加成功。系统确认由本人操作，手动重启网页服务仍先问用户。

---

## 20. 用户确认补充：交通详情、单站编辑、建议箱、正文导入（2026-11-15）

用户要求添加详细交通、只修改成品中不满意的一站、私密建议箱、参考外部攻略安排路线。本节以用户本轮答复为准；§8 的 M4 行程预演继续待确认，不在本次范围内。

### 20.1 交通详情

- 每段交通保留原摘要和导航，新增可展开的有序步骤，日历同步包含这些步骤。上下车站、真实线路名、步行指示、进出口、换乘仅来自高德原算路返回，不让模型补造。
- `travel.details` 为有序对象数组，`kind` 表示交通类别，`text` 是可直接显示的中文步骤；其它可选字段来自真实线路数据。原 `steps/path/duration_min/nav_link` 兼容不变，行程整体保留 `travel`。
- 连续地铁段只在真正进入/离开时提示缺失站口，不凭空让用户在换乘时出站。未提供则明确说明并保留高德导航；不为补齐出口循环搜索。旧行程显示已有完整摘要，明确未保存站口详情，不悄悄重新调用模型。
- 高德依据：[v5 路线规划](https://lbs.amap.com/api/webservice/guide/api/newroute)及其引用的[公交路线字段](https://lbs.amap.com/api/webservice/guide/api/direction)。日历无新详情时原 §12.1 测试向量不变。

### 20.2 单站对话编辑

- 本人成品每站增加“编辑这一站”，选中后对话区持续显示目标站及退出入口。支持修改该站地点、停留时间、备注；需要改变整天条件或多个站时先退出单站模式。
- 对话仅生成修改提案，不能直接覆盖行程。后台根据本人当前会话与已保存行程建立临时编辑凭据，并验证版本；模型的整天保存、换攻略、顺路写入、修改全局需求等旁路在此模式禁止。
- 程序只改目标站，保留其他站点身份、次序、停留和备注；重算必要的相邻路线与后续时间，后续不提前。冲突列出让用户决定，预览确认后才复用现有单站替换的保存、失败核对及旧版本保护。
- 会话失效或行程改变就停止本次编辑，不自动新开会话整天重排；普通消息不继承临时限制。现有“挑附近同类”、只读攻略、保存足迹与真实制作事件仍须兼容。

### 20.3 私密建议箱

- 用户已确认仅项目主人可见，游客之间不公开。支持“功能建议 / 遇到问题 / 其它”，正文 2–2000 字；只收到后台保存成功才提示已收到。
- `POST /api/suggestions` 接受随机 `submission_id`、`category`、`body`。网络结果不确定时保留同一编号重试，避免重复；同编号不同内容拒绝。每个来源每天最多 50 次新投递，重查已经保存的同一份不再占额度。
- 本机 SQLite 仅保存随机编号、分类、清洗后的正文和时间，不附加用户、会话或 IP；限额来源只存在服务内存。正文为私密反馈，允许描述“微信 / 二维码”等实际问题，不受公开留言的联系方式词匹配误拦；网页仍只以安全文本显示。
- 无公众建议列表、读取或管理接口，不发邮件或其它外部消息。项目主人在本机用 `uv run --no-sync python scripts/read_suggestions.py --limit 20` 查看；数据库不进 Git。提交失败保留草稿，草稿只驻当前页面内存。

### 20.4 外部攻略链接＋正文

- 用户提供小红书样例；正常工具无法读取后，用户明确接受“链接＋正文导入”。页面明确不会读取网页，不能声称已抓到内容；不爬小红书/点评、不绕登录或付费限制、不照搬攻略文章。
- 粘贴来源分享文字/链接和正文，仅从明确箭头路线或逐行地点清单整理候选；无法可靠识别时让用户填写/修正每行一站，不猜散文中的路线。用户确认地点、城市、日期、出发信息和偏好后才发送一条普通排程请求。
- 原文只留当前页面内存，不公开、不入库、不进模型；模型收到用户确认的短地点清单和个人条件。来源展示为去分享查询参数/片段的 HTTP(S) 地址，不传播分享令牌。
- 导入不证明地点真实存在；交给现有高德查询与排程核实，找不到要说明，不能拿作者描述当营业时间/评分/价格。新行程真实生成前保留本人原行程。

### 20.5 验收与加载

- 离线验收覆盖交通真实顺序/缺字段、日历兼容、单站修改旁路/过期/确认、建议私密与去重、导入清单确认/不执行原文指令；再跑全部既有回归。
- 本轮不自动消耗真实模型/高德额度。网页/iPhone 实测仍需独立记录，不能把离线模拟当真机通过。服务手动重启前逐次询问，完成后按既有约定询问 Git 保存范围。

## 附录 A：`seed/guide_recipes.json`

每份攻略：`id`、`title`、`tagline`、`tags`、`start_point`（出发点名字）、`start_time`、`transport`、`stops`。
站有两种：固定地点（`name` + `expect`）和搜索位（`search` + `near`，可选 `radius_m`）。

> 2026-11-10 已用高德逐个核对过：下面所有固定地点和出发点都能解析到名字包含 `expect` 的真实地点（例如「虹桥新天地」「蟠龙新天地」是高德上现在的名字；「巴金故居」在装修，所以没用）。如果你运行时有哪个对不上，说明高德数据变了：停下来报告，不要自己换。`stay_min` 是待多久，`note` 是一句话亮点（**我们自己写的原创文字，照抄即可**）。

```json
[
  {
    "id": "ge-wukang-citywalk", "title": "梧桐区 citywalk：武康大楼到安福路",
    "tagline": "老洋房、梧桐树、街角咖啡，走走停停一下午", "tags": ["citywalk", "拍照", "咖啡"],
    "start_point": "武康大楼", "start_time": "14:00", "transport": "walking",
    "stops": [
      {"name": "武康大楼", "expect": "武康大楼", "stay_min": 20, "note": "像一艘船的老大楼，街对面的转角是经典机位"},
      {"name": "武康庭", "expect": "武康庭", "stay_min": 30, "note": "藏在武康路里的小院子，逛逛里面的小店"},
      {"search": "咖啡", "near": "安福路", "stay_min": 45, "note": "走累了坐一会儿"},
      {"name": "上海话剧艺术中心", "expect": "话剧艺术中心", "stay_min": 20, "note": "安福路的地标，门口常有好看的海报墙"},
      {"search": "本帮菜", "near": "安福路", "stay_min": 75, "note": "晚饭"}
    ]
  },
  {
    "id": "ge-bund-night", "title": "外滩夜景经典线",
    "tagline": "第一次来上海必走：步行街、本帮菜、亮灯的外滩", "tags": ["夜景", "美食", "拍照"],
    "start_point": "南京东路地铁站", "start_time": "16:30", "transport": "walking",
    "stops": [
      {"name": "南京路步行街", "expect": "南京路步行街", "stay_min": 40, "note": "从西往东走，一路走到外滩"},
      {"search": "本帮菜", "near": "外滩", "stay_min": 75, "note": "先吃饭，等天黑"},
      {"name": "外滩", "expect": "外滩", "stay_min": 50, "note": "天黑以后两岸的灯都亮了，最好看"},
      {"name": "外白渡桥", "expect": "外白渡桥", "stay_min": 20, "note": "站在桥上回头拍陆家嘴"}
    ]
  },
  {
    "id": "ge-westbund-art", "title": "西岸看展一下午",
    "tagline": "两个美术馆加一段江边日落", "tags": ["看展", "咖啡", "约会"],
    "start_point": "龙美术馆(西岸馆)", "start_time": "13:30", "transport": "auto",
    "stops": [
      {"name": "龙美术馆(西岸馆)", "expect": "龙美术馆", "stay_min": 90, "note": "清水混凝土的大拱顶本身就值得看"},
      {"search": "咖啡", "near": "西岸美术馆", "stay_min": 40, "note": "两个展之间歇一下"},
      {"name": "西岸美术馆", "expect": "西岸美术馆", "stay_min": 80, "note": "看完从露台出去就是江边"},
      {"name": "徐汇滨江", "expect": "滨江", "stay_min": 40, "note": "沿江走一段，等日落"}
    ]
  },
  {
    "id": "ge-oldtown-snack", "title": "老城厢小吃线",
    "tagline": "逛园子、拜城隍、吃小吃，最后走到外滩", "tags": ["美食", "citywalk", "拍照"],
    "start_point": "豫园", "start_time": "10:30", "transport": "walking",
    "stops": [
      {"name": "豫园", "expect": "豫园", "stay_min": 70, "note": "江南园林，上午人少一些"},
      {"name": "上海城隍庙", "expect": "城隍庙", "stay_min": 30, "note": "就在豫园旁边"},
      {"search": "小吃", "near": "上海城隍庙", "stay_min": 50, "note": "午饭就吃小吃"},
      {"name": "外滩", "expect": "外滩", "stay_min": 40, "note": "吃饱了散步过去"}
    ]
  },
  {
    "id": "ge-suzhou-creek", "title": "苏州河艺术线",
    "tagline": "旧厂房里的画廊，河边的历史", "tags": ["看展", "小众", "咖啡"],
    "start_point": "四行仓库抗战纪念馆", "start_time": "13:30", "transport": "auto",
    "stops": [
      {"name": "四行仓库抗战纪念馆", "expect": "四行仓库", "stay_min": 50, "note": "西墙上的弹孔还在"},
      {"name": "M50创意园", "expect": "M50", "stay_min": 80, "note": "老纺织厂改的艺术区，画廊可以一家家逛"},
      {"search": "咖啡", "near": "M50创意园", "radius_m": 1500, "stay_min": 40, "note": "逛累了歇脚"},
      {"search": "本帮菜", "near": "M50创意园", "radius_m": 2500, "stay_min": 75, "note": "晚饭"}
    ]
  },
  {
    "id": "ge-techweek-evening", "title": "科技周顺路玩：会展中心到蟠龙新天地",
    "tagline": "逛完展不想跑远？附近就能吃好逛好", "tags": ["科技", "美食", "夜景"],
    "start_point": "国家会展中心", "start_time": "15:00", "transport": "auto",
    "stops": [
      {"name": "虹桥新天地", "expect": "虹桥新天地", "stay_min": 60, "note": "离会展中心不远，先歇歇脚"},
      {"search": "咖啡", "near": "虹桥新天地", "stay_min": 40, "note": "坐下来回回消息"},
      {"name": "蟠龙新天地", "expect": "蟠龙新天地", "stay_min": 90, "note": "古镇改造的街区，傍晚亮灯很好看"},
      {"search": "本帮菜", "near": "蟠龙新天地", "radius_m": 1500, "stay_min": 75, "note": "晚饭"}
    ]
  },
  {
    "id": "ge-lujiazui-sky", "title": "陆家嘴云端线",
    "tagline": "上高楼、看展、在江边等对岸亮灯", "tags": ["拍照", "看展", "夜景"],
    "start_point": "陆家嘴地铁站", "start_time": "14:00", "transport": "walking",
    "stops": [
      {"name": "上海中心大厦", "expect": "上海中心", "stay_min": 80, "note": "上观光厅看全城，建议提前买票"},
      {"name": "浦东美术馆", "expect": "浦东美术馆", "stay_min": 80, "note": "馆里有一面正对外滩的大玻璃"},
      {"name": "滨江大道", "expect": "滨江大道", "stay_min": 40, "note": "对岸就是外滩的老建筑"},
      {"search": "本帮菜", "near": "陆家嘴", "stay_min": 75, "note": "晚饭"}
    ]
  },
  {
    "id": "ge-jingan-yuyuan-road", "title": "静安寺到愚园路文艺线",
    "tagline": "闹市里的古寺、小马路上的咖啡和老建筑", "tags": ["咖啡", "拍照", "约会"],
    "start_point": "静安寺", "start_time": "14:00", "transport": "auto",
    "stops": [
      {"name": "静安寺", "expect": "静安寺", "stay_min": 30, "note": "金顶和周围的高楼同框"},
      {"search": "咖啡", "near": "愚园路", "stay_min": 45, "note": "愚园路上挑一家坐坐"},
      {"name": "上生·新所", "expect": "上生", "stay_min": 50, "note": "老建筑群，泳池边是经典机位"},
      {"search": "本帮菜", "near": "静安寺", "stay_min": 75, "note": "回到静安寺附近吃晚饭"}
    ]
  }
]
```

## 附录 B：`seed/themes.json`

`prompt` 前面由前端拼上日期词（今天 / 明天 / `fixed_date` 对应的几月几号）。`fixed_date` 过了的主题不返回。

```json
[
  {"id": "wukang", "emoji": "🍂", "title": "梧桐区 citywalk", "prompt": "下午两点从武康大楼出发，在武康路、安福路一带 citywalk、拍照，喝一杯评分高的咖啡，晚上吃本帮菜，走路为主，直接排"},
  {"id": "bund-night", "emoji": "🌃", "title": "外滩夜景", "prompt": "下午四点从南京东路地铁站出发，逛南京路步行街，吃本帮菜，晚上看外滩夜景，走路为主，直接排"},
  {"id": "westbund", "emoji": "🖼", "title": "西岸看展", "prompt": "下午一点半从龙美术馆西岸馆出发，在徐汇滨江看展、喝咖啡，傍晚沿江散步看日落，直接排"},
  {"id": "oldtown", "emoji": "🥟", "title": "老城厢小吃", "prompt": "上午十点半从豫园出发，逛豫园和城隍庙，吃生煎、小笼这类上海小吃，走路为主，直接排"},
  {"id": "suzhou-creek", "emoji": "🎨", "title": "苏州河艺术线", "prompt": "下午两点从M50创意园出发，看展、逛苏州河边，喝咖啡，晚上吃点好的，直接排"},
  {"id": "techweek", "emoji": "🤖", "title": "科技周顺路玩", "fixed_date": "2026-11-21", "prompt": "下午一点后从国家会展中心出发，对AI Agent和科技活动感兴趣，想喝杯咖啡，晚上去蟠龙新天地吃饭，直接排"},
  {"id": "lujiazui", "emoji": "🏙", "title": "陆家嘴云端", "prompt": "下午两点从陆家嘴地铁站出发，去上海中心看高空风景，逛浦东美术馆，傍晚在滨江大道散步看日落，直接排"},
  {"id": "yuyuan-road", "emoji": "☕", "title": "愚园路咖啡", "prompt": "下午两点从静安寺出发，逛愚园路的小店和咖啡馆，去上生新所拍照，晚上吃一家不辣的本帮菜，直接排"},
  {"id": "kids-museum", "emoji": "🦕", "title": "亲子博物馆", "prompt": "上午十点从上海自然博物馆出发，带孩子逛博物馆，中午吃适合小朋友的餐厅，下午去附近的公园，直接排"},
  {"id": "xintiandi", "emoji": "🍷", "title": "新天地与思南路", "prompt": "下午三点从新天地出发，逛思南公馆和田子坊，喝下午茶，晚上找一家有氛围的餐厅，直接排"},
  {"id": "rainy-indoor", "emoji": "☔", "title": "下雨天全室内", "prompt": "下午一点从人民广场出发，不想淋雨，全程室内：博物馆或美术馆、商场里的好店、咖啡，坐地铁，直接排"},
  {"id": "bookstores", "emoji": "📚", "title": "书店漫游", "prompt": "下午两点从静安寺出发，逛两三家有特色的书店，中间喝咖啡，节奏轻松，直接排"},
  {"id": "hongkou", "emoji": "🌉", "title": "虹口老建筑与北外滩", "prompt": "下午三点从1933老场坊出发，逛虹口的老建筑和多伦路，傍晚去北外滩看陆家嘴夜景，直接排"},
  {"id": "hongqiao-easy", "emoji": "🛍", "title": "虹桥半日闲逛", "prompt": "下午两点从虹桥新天地出发，逛街、喝咖啡，晚上在附近吃饭，不想跑远，直接排"},
  {"id": "zhujiajiao", "emoji": "🏮", "title": "朱家角古镇", "prompt": "上午十点从朱家角古镇出发，逛古镇、吃当地小吃，下午找个茶馆坐坐，走路为主，直接排"},
  {"id": "late-night", "emoji": "🍢", "title": "夜宵深夜食堂", "prompt": "晚上八点从人民广场出发，想吃夜宵：烧烤或小龙虾，再找个清吧坐坐，直接排"}
]
```

## 附录 D：`seed/themes_generic.json`（v2.2，非上海城市用的随机主题）

`{city}` 由后台换成城市名。出发点让智能体自己定（各城市没有统一的地标）。

```json
[
  {"id": "g-classic", "emoji": "🏙", "title": "经典半日", "prompt": "下午在{city}玩半天，从市中心地铁方便的地方出发，逛一个最有代表性的景点或老街区，喝杯咖啡，晚上吃当地特色菜，出发点你来定，直接排"},
  {"id": "g-food", "emoji": "🍜", "title": "吃货路线", "prompt": "下午在{city}，以吃为主：一家评分高的当地特色小吃、一家甜品或茶饮，晚上吃一顿当地人常去的馆子，中间走走消食，出发点你来定，直接排"},
  {"id": "g-art", "emoji": "🖼", "title": "看展逛馆", "prompt": "下午在{city}看展：挑一两个评分高的博物馆或美术馆，中间喝咖啡，晚上在附近吃饭，坐地铁，出发点你来定，直接排"},
  {"id": "g-citywalk", "emoji": "🚶", "title": "街区 citywalk", "prompt": "下午在{city} citywalk：找一片适合散步拍照的老街区或滨水步道，沿路喝咖啡，晚上吃当地菜，走路为主，出发点你来定，直接排"},
  {"id": "g-night", "emoji": "🌃", "title": "夜景夜宵", "prompt": "傍晚五点在{city}出发，先吃晚饭，再去一个看夜景的好地方，最后吃点夜宵，出发点你来定，直接排"},
  {"id": "g-rainy", "emoji": "☔", "title": "全室内", "prompt": "下午在{city}，不想晒也不想淋雨，全程室内：博物馆或商场里的好店、咖啡、晚饭，坐地铁，出发点你来定，直接排"}
]
```

## 附录 C：界面文字总表（照抄，不要改写）

| 位置 | 文字 |
| --- | --- |
| 随机按钮 | `🎲 随机来一份`；副文字 `不想打字？抽一个主题，我来排` |
| 灵感页分节标题 | `编辑精选` / `达人攻略` / `大家的攻略` / `我的攻略和收藏` |
| 大家的攻略为空 | `还没有人发布攻略。排好行程后点「存成攻略」，你就是第一个。` |
| 顶栏按钮 | `灵感`；返回条 `← 回到我的行程` |
| 攻略横幅提示 | `这是示例日期的安排。点「照着玩」按你的日期重新算。` |
| 攻略不存在 | `这份攻略不存在或已被收回` |
| 照着玩表单 | 出发点 placeholder `不填就按攻略的出发点`；按钮 `开始排` |
| 行程来源标签 | `照着《{title}》by {author_name} 玩` |
| 存成攻略对话框 | 标题 `存成攻略`；`你的称呼`；`一句话推荐（可不填）`；勾选框 `公开我的出发点`；说明 `不勾的话，别人看到的是从第一站出发，看不到你住哪。`；按钮 `只发给朋友（生成链接）` / `公开给所有人参考` |
| 存好了 | `存好了！`；`已放进「大家的攻略」，新来的人能看到。` / `只有拿到链接的人能看到。`；`复制链接`；`分享` |
| 最后一站卡片 | `🍫 最后一站，留给谁？`；`这趟行程里你最想推荐的一站，可以寄给朋友，也可以留给下一位来的旅行者。`；`寄给朋友` / `留给下一位` / `让管家再给我补一站惊喜 →` |
| 寄出对话框 | `把哪一站寄出去？`；`你的称呼`；`写一句话`；placeholder `比如：这家的生煎一定要蘸醋`；勾选框 `附上我的完整行程，朋友可以照着玩`；说明 `朋友看到的行程从第一站开始，看不到你的出发点。` / `留言会被下一位旅行者看到，也可能出现在现场大屏上。`；接力提示 `你接的是 {from_name} 的那一站，这将是这场接力的第 {n} 站`；按钮 `寄出` |
| 寄出成功 | `把它发给朋友。TA 打开就能看到你留的这一站。` / `已放进接力队列。下一位打开旅行管家的人会收到它。`；`你是这场接力的第 {depth} 站 🎉` |
| 信封第一屏 | `{from_name} 把 TA 的最后一站留给了你` / `上一位旅行者 {from_name} 给你留了一站` / `旅行管家给你留了一站`；按钮 `拆开` |
| 信封第二屏 | `这份心意已经传了 {depth} 站`；按钮 `围绕这一站，帮我排一天` / `看看 TA 的完整行程` / `先收下，稍后再说` |
| 明信片不存在 | `这张明信片不存在或已被收回` |
| 收到的标签 | `🍫 {from_name} 留给你：{place.name}`；行程里的徽章 `🍫 {from_name} 留给你的` |
| 预演 | 按钮 `▶ 预演`；控制 `暂停` / `继续` / `跳过` / `重播`；总结 `今天：{n} 站 · 路上 {m} 分钟 · 人均约 {y} 元`；按钮 `就这么玩` / `我要改一改` / `🍫 送出最后一站` |
| 大屏 | `扫码说说想去哪，下一站帮你排行程`；`玩完把「最后一站」留给下一位`；`今天排了 {n} 份行程`；`接力传了 {n} 站`；`最长一条接力 {n} 站` |
| 第二批功能（M6–M8） | 文字都写在 §12 各小节里，同样照抄 |
