"""测速：用网页同样的方式（ui=web）跑几条请求，看多久出第一句话、多久出行程、一共多久。

    uv run python scripts/benchmark.py                       # 用 .env 里的模型
    DEEPSEEK_MODEL=deepseek-flash uv run python scripts/benchmark.py   # 换成 flash 对比

高德的结果有缓存，第二次跑同样的请求会更快（主要剩下模型的时间）。
"""

import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from google.adk.agents.run_config import RunConfig, StreamingMode  # noqa: E402
from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402

from app.agent import root_agent  # noqa: E402

PROMPTS = [
    "11月21号下午一点后在国家会展中心，对AI Agent感兴趣，想喝杯咖啡，晚上去外滩吃本帮菜看夜景，坐地铁，直接排",
    "这周六下午两点从久光百货出发，和女朋友看展、喝咖啡，晚上吃不辣的本帮菜，人均三百以内，直接排",
    "明天上午十点从人民广场出发，一个人，想逛老街、吃小吃、拍照，走路为主，直接排",
]


async def run_one(prompt: str) -> dict:
    sessions = InMemorySessionService()
    s = await sessions.create_session(app_name="bench", user_id="bench", state={"ui": "web"})
    runner = Runner(agent=root_agent, app_name="bench", session_service=sessions)
    msg = types.Content(role="user", parts=[types.Part.from_text(text=prompt)])
    t0 = time.time()
    first_text = itinerary = None
    llm_turns, tools = 0, []
    async for ev in runner.run_async(
        user_id="bench", session_id=s.id, new_message=msg,
        run_config=RunConfig(streaming_mode=StreamingMode.SSE),
    ):
        now = time.time() - t0
        parts = ev.content.parts if ev.content and ev.content.parts else []
        if any(p.text for p in parts) and first_text is None:
            first_text = now
        calls = [p.function_call.name for p in parts if p.function_call]
        if calls and not ev.partial:
            llm_turns += 1
            tools += calls
        if ev.actions and ev.actions.state_delta and "itinerary" in ev.actions.state_delta and itinerary is None:
            itinerary = now
    total = time.time() - t0
    final = await sessions.get_session(app_name="bench", user_id="bench", session_id=s.id)
    it = final.state.get("itinerary") or {}
    return {
        "first_text": first_text,
        "itinerary": itinerary,
        "total": total,
        "model_rounds": llm_turns + 1,
        "tools": tools,
        "stops": [
            f"{x['start']} {x['name']}{'（评分 ' + format(x['rating'], 'g') + '）' if x.get('rating') else ''}"
            + (f" ⚠️{'；'.join(x['warnings'])}" if x.get("warnings") else "")
            for x in it.get("stops", [])
        ],
    }


async def main() -> None:
    model = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-pro")
    print(f"模型：{model}")
    for p in PROMPTS:
        r = await run_one(p)
        fmt = lambda x: f"{x:5.1f}s" if x is not None else "   — "  # noqa: E731
        print(
            f"第一句 {fmt(r['first_text'])} | 行程 {fmt(r['itinerary'])} | 完成 {fmt(r['total'])}"
            f" | 模型 {r['model_rounds']} 轮 | 工具 {len(r['tools'])} 个 | {p[:16]}…"
        )
        print("    " + " → ".join(r["stops"]))


if __name__ == "__main__":
    asyncio.run(main())
