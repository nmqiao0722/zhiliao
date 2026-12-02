"""Small local context cues, never personality judgments or reality facts."""
import re

_INTENTS = {
    '情绪与近况': r'难受|心情|累|烦|委屈|郁闷|崩溃|不开心|状态.{0,3}差|压力',
    '睡眠与梦': r'睡|梦|困|熬夜|失眠',
    '稍等与忙碌': r'等下|等会|稍等|忙|上课|出门|等我|等.{0,5}下楼',
    '游戏与活动': r'游戏|打啥|玩啥|玩什么|打得|哪一种|哪种|开黑',
    '告别与结束': r'拜拜|晚安|先走|不聊|你们玩|真睡',
    '事务与确认': r'修|保养|检查|合适|老师|物理|化学|意见|确认',
    '好奇与兴趣': r'有意思|想听|讲讲|好奇|有趣',
}


def intent_tags(text):
    return frozenset(label for label, pattern in _INTENTS.items() if re.search(pattern, text))


def tokens(text):
    text = text.casefold()
    words = set(re.findall(r'[a-z0-9]{2,}', text))
    for phrase in re.findall(r'[\u4e00-\u9fff]+', text):
        words.update(phrase[i:i+2] for i in range(len(phrase)-1))
    return words


def relevance(incoming, example):
    current, other = tokens(incoming), tokens(example)
    lexical = len(current & other) / max(1, len(current | other))
    shared = intent_tags(incoming) & intent_tags(example)
    return lexical * 5 + min(2, len(shared)) * .75


def conversation_focus(turns):
    """An explicit local scratchpad; all actual wording remains in dialogue."""
    incoming = [turn['text'] for turn in turns if turn.get('role') == 'user']
    sent = [turn['text'] for turn in turns if turn.get('role') == 'assistant']
    latest = incoming[-1] if incoming else ''
    return {
        '当前来信线索': sorted(intent_tags(latest)),
        '对方正在提问': bool(re.search(r'[?？]|怎么|为什么|哪[个里天]|(?:吗|嘛)$', latest)),
        '最近连续反问次数': sum(bool(re.search(r'[?？]|你呢|然后呢', text)) for text in sent[-3:]),
        '最近重复的表达': [text for i, text in enumerate(sent[-3:]) if text in sent[-3:][:i]],
        '使用边界': '仅是当前对话的线索；不能推断好感、人格、关系或新事实。先回应最后一条具体内容，问号多时换成有内容的陈述。',
    }
