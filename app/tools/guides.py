"""照着攻略重新计算，发布时的路线和营业时间不直接当成当天结果。"""

from copy import deepcopy
import logging

from google.adk.tools import ToolContext

from .. import storage
from ..stop_notes import saved_note
from .amap import search_places
from .itinerary import _session_ids, commit_itinerary, compute_itinerary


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
    try:
        guide_id = guide_id.strip()
        g = storage.get_guide(guide_id)
        if not g or g["hidden"]:
            return {"error": "没有这份攻略"}
        recipe = deepcopy(g["recipe"])
        stops = recipe["stops"]
        snapshots = g["itinerary"].get("stops", [])
        trusted_notes = {}
        for index, stop in enumerate(stops):
            ref = stop["ref"]
            if g["kind"] == "editor":
                # 保留原编辑出处，不把预置文案称为重新核实过的地图事实。
                note = stop.get("note")
                preserved = saved_note({**stop, "note_source": "editor_guide"}) if isinstance(note, str) and note.strip() else {}
            else:
                # 同一地点可以重复到访；只从同一位置且编号相同的快照补回来源。
                snapshot = snapshots[index] if index < len(snapshots) and snapshots[index].get("id") == ref else {}
                preserved = saved_note(stop) or saved_note(snapshot)
            # 新的自动备注由计算器取真实资料；来源不明的旧文案不再进入重排。
            stop.pop("note", None)
            stop.pop("note_source", None)
            if not storage.get_event(ref) and not storage.get_place(ref):
                found = await search_places(stop["name"], city=g["city"], limit=1)
                places = found.get("places") or []
                stop["ref"] = places[0]["id"] if places else stop["name"]
            if preserved:
                trusted_notes[index] = preserved
        session_id, _ = _session_ids(tool_context)
        it = await compute_itinerary(
            date=date, start_time=start_time.strip() or recipe["start_time"],
            start_point=start_point.strip() or recipe["start_point"], stops=stops,
            city=g["city"], transport=recipe["transport"], title=g["title"],
            itinerary_id=f"{session_id[:12]}-{date}",
            trusted_notes=trusted_notes,
        )
        if "error" in it:
            return it
        it["from_guide"] = {"id": g["id"], "title": g["title"], "author_name": g["author_name"]}
        result = commit_itinerary(tool_context, it)
        used = list(tool_context.state.get("used_guides") or [])
        if guide_id not in used:
            storage.bump_guide_uses(guide_id)
            used.append(guide_id)
            tool_context.state["used_guides"] = used
        result["stops"] = [
            {"ref": stop["id"], "name": stop["name"], "stay_min": stop.get("stay_min", 0),
             "note": stop.get("note", ""), **({"note_source": stop["note_source"]} if stop.get("note_source") else {})}
            for stop in it["stops"]
        ]
        result["guide"] = f"《{g['title']}》by {g['author_name']}"
        return result
    except Exception:
        logging.getLogger(__name__).exception("工具 %s 出错", "use_guide")
        return {"error": "这一步内部出错了，请换个说法再试一次"}
