"""Recognize a few clear judgmental phrases in casual conversations."""
import re


_EVERYDAY = re.compile(
    r"穿搭|衣服|裙子|裤子|鞋|身高|高半个头|洗澡|回家洗|洗个澡"
    r"|有点[困累]|好[困累]|太累|[困累]了|赶时间|太赶|休息"
)
_LECTURING = re.compile(
    r"(?:^|[。！？!?，,；;\n])\s*(?:这就对了|这样才对|早该这样|听我的)"
    r"|那(?:也|就)?太随意了|别整到(?:人家|别人)家里"
)
_OWN_PLAN = re.compile(r"(?:那我|我(?:还是|就|改成|打算|决定|准备))")
_ASKS_ADVICE = re.compile(r"[?？]|你觉得|怎么办|怎么选|要不要|要不")
_UNASKED_DIRECTION = re.compile(
    r"(?:^|[。！？!?，,；;\n])\s*(?:你(?:就|得|还是|应该)|记得(?:跟|和|给)我说"
    r"|别(?:太晚|赶得太急|歇过头))|出门前(?:跟|和|给)我说"
)
_CLAUSE_BREAK = re.compile(r"(?<=[\u3400-\u9fff])[，,。] *(?=[\u3400-\u9fff])")
_FINAL_STOP = re.compile(r"(?<=[\u3400-\u9fff])。$")
_SHORT_BREAK = re.compile(r"(?<=[\u3400-\u9fff？！?!]) +(?=[\u3400-\u9fff])")
_QUOTE_MARKS = '“”‘’「」『』"'
_DETAILS = re.compile(r"\d|https?://|(?:周[一二三四五六日天]|[一二三四五六七八九十两]+点)")
_DANGLING_END = re.compile(r"(?:比如|例如|因为|如果|虽然|或者|时间是|地点是|地址是|叫作|名字叫)$")
_UNFINISHED_CONDITION = re.compile(r"^(?:如果|要是|虽然|只要|除非|万一)")


def space_short_clauses(text):
    """Lightly format Chinese prose while retaining questions, numbers and quotes."""
    if any(mark in text for mark in _QUOTE_MARKS):
        return text
    return _FINAL_STOP.sub("", _CLAUSE_BREAK.sub(" ", text))


def split_clear_short_clauses(text):
    """Fallback for a long one-bubble answer that already has clear breaks."""
    text = space_short_clauses(text)
    if (len(text.replace(" ", "")) <= 20 or _DETAILS.search(text)
            or any(mark in text for mark in _QUOTE_MARKS)):
        return [text]
    parts = _SHORT_BREAK.split(text)
    if (2 <= len(parts) <= 3 and len(set(parts)) == len(parts)
            and all(len(part) >= 4 for part in parts)
            and not any(_DANGLING_END.search(part) or _UNFINISHED_CONDITION.match(part) for part in parts[:-1])):
        return parts
    return [text]


def unfinished_part_boundary(parts):
    """Catch an explicitly unfinished bubble without scoring natural phrasing."""
    return any(_DANGLING_END.search(part) for part in parts[:-1])


def sounds_lecturing(incoming, parts):
    """Avoid rating someone else's everyday choices; leave factual feedback alone."""
    if not _EVERYDAY.search(incoming):
        return False
    if any(_LECTURING.search(part) for part in parts):
        return True
    decided = _OWN_PLAN.search(incoming) and not _ASKS_ADVICE.search(incoming)
    return bool(decided and any(_UNASKED_DIRECTION.search(part) for part in parts))
