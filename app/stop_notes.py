"""程序选择备注来源；模型的 note/source 参数不是资料凭证。"""
import math
import re
from collections import Counter

from .textsafe import clean_text


_TARGET = r"(?:(?P<target>这一站|这站|本站|第[一二三四五六七八九十\d]+站)的?)?"
_WRITE = re.compile(
    rf"^(?:请)?(?:只)?(?:把|给)?{_TARGET}备注"
    r"(?:(?:改为|改成|写成|写为|设为|设置为)\s*[:：]?|\s*[:：])\s*(.+)$",
    re.S,
)
_CLEAR = (
    re.compile(rf"^(?:请)?(?:只)?(?:清空|删除){_TARGET}备注[。.!！]?$"),
    re.compile(rf"^(?:请)?(?:只)?把{_TARGET}备注(?:清空|删除)[。.!！]?$"),
)
_KEEP_OTHERS = re.compile(r"[,，]\s*其[他它](?:站)?(?:都)?(?:不改|保持不变)[。.!！]?$")
TARGETS_KEY = "temp:note_targets"


def _matches_target(match, index, allow_unscoped):
    target = match["target"] or ""
    if not target.startswith("第"):
        return allow_unscoped
    number = target[1:-1]
    digits = {word: n for n, word in enumerate("零一二三四五六七八九")}
    if number.isdecimal():
        ordinal = int(number)
    elif number in digits:
        ordinal = digits[number]
    elif number.count("十") == 1:
        tens, units = number.split("十")
        if (tens and tens not in digits) or (units and units not in digits):
            return False
        ordinal = digits.get(tens, 1) * 10 + digits.get(units, 0)
    else:
        return False
    return index is not None and ordinal == index + 1


def explicit_user_note(note, text, *, index=None, allow_unscoped=True):
    """只认明确写入指令中的原文，不把否定、条件或引用片段当用户备注。"""
    if not isinstance(note, str) or not isinstance(text, str):
        return False
    text = text.strip()
    if note == "":
        return any(match and _matches_target(match, index, allow_unscoped)
                   for pattern in _CLEAR if (match := pattern.fullmatch(text)))
    # 只认整条明确写入指令；引用/条件前缀不能靠换行、分号绕过。
    match = _WRITE.fullmatch(text)
    if not match or not _matches_target(match, index, allow_unscoped):
        return False
    written = _KEEP_OTHERS.sub("", match[2].strip()).strip()
    candidates = (written, written.rstrip("。.!！").strip())
    for candidate in candidates:
        if len(candidate) >= 2 and (candidate[0], candidate[-1]) in (("「", "」"), ("“", "”"), ('"', '"'), ("『", "』")):
            candidate = candidate[1:-1]
        try:
            if clean_text(candidate, max_len=300, field="本站备注") == note:
                return True
        except ValueError:
            pass
    return False


def saved_note(stop):
    """只携带服务器先前记录的手写/编辑原稿来源，不认证无来源旧备注。"""
    if isinstance(stop, dict) and stop.get("note_source") in ("user", "editor_guide") and isinstance(stop.get("note"), str):
        return {"note": stop["note"], "note_source": stop["note_source"]}
    return {}


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0


def automatic_note(info):
    """只选真实解析资料中的一项，带出处；不推算套餐、折扣或人均分摊。"""
    if info.get("kind") == "event":
        access = info.get("access")
        if isinstance(access, str) and access.strip():
            return {"note": f"活动资料：{access.strip()}", "note_source": "event"}
        return {"note": ""}
    cost = info.get("cost_per_person")
    if _number(cost):
        return {"note": f"高德人均参考价：{cost:g}元，实际以店内为准。", "note_source": "map"}
    rating = info.get("rating")
    if _number(rating) and 0 < rating <= 5:
        return {"note": f"高德评分：{rating:g}。", "note_source": "map"}
    category = info.get("category")
    if isinstance(category, str) and category.strip():
        return {"note": f"高德分类：{category.strip()}。", "note_source": "map"}
    return {"note": ""}


def notes_for_save(stops, state, text, *, invocation_id=""):
    """输入 Stop 不带可信来源；沿用只查服务器当前行程，新增只认手写指令。"""
    old_stops = (state.get("itinerary") or {}).get("stops", [])
    def visits(refs):
        counts, keys = {}, []
        for ref in refs:
            counts[ref] = counts.get(ref, 0) + 1
            keys.append((ref, counts[ref]))
        return keys
    old_keys = visits(s.get("id") for s in old_stops)
    keys = visits(stop.ref for stop in stops)
    old = dict(zip(old_keys, old_stops))
    before = Counter(s.get("id") for s in old_stops)
    after = Counter(stop.ref for stop in stops)
    for stop in old_stops:
        ref = stop.get("id")
        if stop.get("note_source") == "user" and stop.get("note") and max(before[ref], after[ref]) > 1 and before[ref] != after[ref]:
            return {}, "同一地点的到访次数改变了，不能确认原手写备注属于哪一次。请先在“编辑这一站”核对或清理相关备注，再调整重复站点；原行程未改变。"
    # 第N站指向用户发消息时已有清单，不能随模型这次重排而错贴到另一家店。
    # 同一地点可能当天去两次，不能用 ref 把两次到访的备注折叠成一条。
    cached = state.get(TARGETS_KEY)
    target_refs = ([s.get("id") for s in old_stops] if old_stops else [s.ref for s in stops])
    if invocation_id and isinstance(cached, dict) and cached.get("invocation_id") == invocation_id:
        target_refs = cached["refs"]
    indices = {key: index for index, key in enumerate(visits(target_refs))}
    notes = {}
    matched = False
    for index, (key, stop) in enumerate(zip(keys, stops)):
        if explicit_user_note(stop.note, text, index=indices.get(key), allow_unscoped=len(stops) == 1):
            notes[index] = {"note": stop.note, "note_source": "user"}
            matched = True
        elif retained := saved_note(old.get(key)):
            notes[index] = retained
    if not matched and (_WRITE.fullmatch(text.strip()) or any(pattern.fullmatch(text.strip()) for pattern in _CLEAR)):
        return {}, "没有确认要修改的站或备注原文。请写“第几站备注改为：……”；也可以先选择“编辑这一站”，再写“本站备注改为：……”。原行程未改变。"
    if invocation_id:
        # 只缓存本轮目标身份，不缓存备注值，后续保存仍沿用刚确认的新备注。
        state[TARGETS_KEY] = {"invocation_id": invocation_id, "refs": target_refs}
    return notes, ""
