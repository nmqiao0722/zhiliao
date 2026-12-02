"""Bounded local retrieval of verified owner examples; no model or I/O."""
import re
from dialogue_features import relevance


_SCENE_CUES = {
    '解释': re.compile(r'怎么办|为什么|怎么(?:弄|做|取|搞|冲|调|拍|解决)|说说原因'),
    '改期': re.compile(r'改(?:期|成|到|约|天|周)|取消|不去了|先别约'),
    '结束': re.compile(r'晚安|拜拜|明天再聊|先走了|不聊了'),
    '倾听': re.compile(r'好难受|心情很差|好委屈|好烦|压力好大'),
}


def reply_scene(text):
    """Use explicit local wording, with no guess for ambiguous situations."""
    hits = [scene for scene, pattern in _SCENE_CUES.items() if pattern.search(text)]
    return hits[0] if len(hits) == 1 else None


def select_examples(examples, incoming, *, context=lambda item: item.incoming,
                    reply=lambda item: item.reply, limit=3, prefer_scene=False):
    current_scene = reply_scene(incoming) if prefer_scene else None
    scored = []
    for index, item in enumerate(examples):
        text = context(item)
        score = relevance(incoming, text)
        if score > 0:
            same_scene = current_scene is not None and reply_scene(text) == current_scene
            scored.append((same_scene, score, index, item))
    scored.sort(key=lambda row: row[:3], reverse=True)
    selected, used = [], set()
    for _, _, _, item in scored:
        normalized = re.sub(r'\s+', '', reply(item)).casefold()
        if normalized in used:
            continue
        selected.append(item)
        used.add(normalized)
        if len(selected) == limit:
            break
    return tuple(selected)


def style_summary(replies):
    replies = list(replies)
    if len(replies) < 4:
        return '认可样本尚少，只参考具体原话，不推断固定口头禅或人设。'
    # A median length becomes a numeric target for the model and biases every
    # reply towards short fragments. Keep measurements out of its instructions.
    return ('已确认原话只用于理解本人表达，不从样本频率推断固定人格：'
            '短句、完整陈述和自然分条都可用；不固定字数、不故意删标点、不每句重复样本的用词。'
            '不从例句继承经历、地点、关系或称呼。V30和本人最新补丁优先。')
