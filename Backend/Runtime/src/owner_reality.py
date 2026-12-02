"""Cheap guard for common invented first-person activities, not a fact checker."""
import re

_ACTIVITY = re.compile(
    r'我(?:这边|也|正好|刚好)?(?:刚刚?|现在|正在?|已经|刚才|今天|这会儿?|晚点|等会儿?|一会儿?|准备|打算|待会儿?)'
    r'[^，。！？!?；;\n]{0,18}(?:吃|喝|睡|醒|洗|忙|歇|出门|上课|下课|上班|下班|健身|打球|打游戏|看球)'
    r'[^，。！？!?；;\n]{0,12}'
    r'|我(?:已经|现在|刚刚?|这会儿?)?(?:到了?|正在?|在)(?:楼下|路上|公司|学校|家里|餐厅|地铁|机场|车站|附近)'
    r'[^，。！？!?；;\n]{0,12}'
    r'|我(?:现在|这就|马上)?(?:过去|过来|来接你|出发了)[^，。！？!?；;\n]{0,12}'
)


def unsupported_activity(text, confirmed=()):
    clean = lambda value: re.sub(r'[\s，。！？!?；;]', '', value).replace('这边', '').replace('本人确认', '')
    facts = [clean(value) for value in confirmed if isinstance(value, str)]
    return any(not any(clean(match.group()) in fact for fact in facts)
               for match in _ACTIVITY.finditer(text))
