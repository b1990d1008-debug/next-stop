"""只识别用户明确指定的本份行程人均上限；不猜普通预算描述。"""

import re


# 与现有保存预算上限的范围一致：这里只接住 10–99999 元的整数。
# 不接受范围、小数、多个金额，也不把单店或同行总额当作人均全程预算。
_CLAUSE = re.compile(
    r"(?:请)?(?:把|将)?(?:这份行程|全程)[：:]?"
    r"(?:的)?(?:预算)?(?:改成|改为|调整为|调整到|设为|定为|控制在)?"
    r"[：:]?人均(?P<amount>[1-9][0-9]{1,4})元以内"
)
_CLAUSES = re.compile(r"[^，,；;。!！\n]+")
_UNCERTAIN = re.compile(
    r"如果|假如|假设|要是|若|只要|除非|否则|的话|前提|视情况|"
    r"可能|或许|考虑|暂定|不要|不用|不需要|不想|不打算|不按|不是|并非|"
    r"取消|撤销|别把|别改|别设|别用|别按|不设|不限|无上限|没限制|不限制|"
    r"能不能|可不可以|要不要|可以吗|行不行|好吗|总共|合计|总额|共用预算|共同预算|所有人|全部人"
)
_EXTERNAL = re.compile(
    r"攻略|清单编号|分享|链接|笔记|引用|示例|比如|例如|听说|网友|作者|"
    r"他说|她说|朋友说|别人说|朋友的|别人的|文章|网页|正文|原文|原句|转发|转述|参考|"
    r"例子|样例|模板|复制|摘录|模型回复|https?://|[>`“”‘’「」『』\"']",
    re.IGNORECASE,
)
_MULTIDAY = re.compile(
    r"(?:[2-9]|[1-9][0-9]+|[二三四五六七八九十两]+)天|多天|多日|每天|每日|分天|"
    r"第[一二三四五六七八九十0-9]+天|明后天|今天和明天|明天和后天"
)
_NUMBER = r"[0-9零〇一二三四五六七八九十百千万两点]+"
_MONEY = re.compile(rf"({_NUMBER})(?:元|块钱?|人民币|rmb)", re.IGNORECASE)
_BUDGET_NUMBER = re.compile(
    rf"(?:人均|预算|餐费|交通费|费用|花费|价格|票价|上限|限额|单价|总额|合计|总共|"
    rf"晚饭|午饭|晚餐|午餐|门票)"
    rf"(?:[：:=]|为|是|改成|改为|约|大约|大概|共|一共|各|每人|每位|最多|不超过|"
    rf"在|控制在|调整为|调整到|设为|定为|由|从|花)*"
    rf"({_NUMBER})"
)


def explicit_trip_budget(text: str) -> str | None:
    """返回明确的本份行程上限，否则不修改任何预算。

    只接收完整独立分句，如“全程人均200元以内”或
    “把这份行程改成人均150元以内”。后面的执行失败说明不属于条件句，
    因此“超预算优先换最贵的；实在压不下来就说明超了多少”仍可正常识别。
    """
    if not isinstance(text, str) or not text or len(text) > 8000:
        return None
    # 只拒绝金额中间的数字空格，不把日期与出发时间间的空格当成金额分隔。
    # 不能把“人均1 50元”合并成150；小数、疑问、引用和条件仍走普通理解流程。
    if re.search(r"人\s*均\s*[0-9]+(?:\s+[0-9]+)+\s*元|[0-9]\.[0-9]|[?？]", text):
        return None
    compact = re.sub(r"[^\S\n]+", "", text)
    if _UNCERTAIN.search(compact) or _EXTERNAL.search(compact) or _MULTIDAY.search(compact):
        return None
    # 多个具体日期可能是分天要求，不能把一个数字冒充每天的共同上限。
    dates = re.findall(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}|[0-9]{1,2}月[0-9]{1,2}[日号]", compact)
    if len(set(dates)) > 1:
        return None

    candidates = []
    for clause in _CLAUSES.finditer(compact):
        matched = _CLAUSE.fullmatch(clause[0])
        if matched:
            span = (clause.start() + matched.start("amount"), clause.start() + matched.end("amount"))
            candidates.append((matched["amount"], span))
    if len(candidates) != 1:
        return None
    amount, span = candidates[0]
    # 识别金额的位置而非去重后的值：同一数值写了两次也可能有两个不同作用域。
    amounts = {match.span(1) for pattern in (_MONEY, _BUDGET_NUMBER) for match in pattern.finditer(compact)}
    if amounts != {span}:
        return None
    # 另一金额可能省略“元”，如“后来又改成200”。只放过明确的日期、时间和人数等计数。
    remainder = compact[:span[0]] + compact[span[1]:]
    remainder = re.sub(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}|[0-9]{1,2}月[0-9]{1,2}[日号]", "", remainder)
    remainder = re.sub(r"(?:[01]?[0-9]|2[0-3])[:：][0-5][0-9]", "", remainder)
    remainder = re.sub(r"[0-9]+(?:个人|人|位|个朋友|位朋友|站|个地点|个景点|个项目|小时|分钟|号|日|点半?)", "", remainder)
    if re.search(r"[0-9]", remainder):
        return None
    return f"全程人均{amount}元以内"
