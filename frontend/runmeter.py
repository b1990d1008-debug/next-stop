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
