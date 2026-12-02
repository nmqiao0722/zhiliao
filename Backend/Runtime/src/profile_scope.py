"""Use only optional, locally confirmed facts relevant to the current question.

The public source contains no default biography. Populate owner-profile.json in
the private application data directory, or point ZHILIAO_OWNER_PROFILE to a
private JSON file. Missing information is never replaced with sample facts.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import unicodedata

from zhiliao_local_paths import data_dir, read_private

_FIELDS = {
    'name': r'名字|姓名|称呼|叫(?:什么|啥)',
    'birth': r'年龄|多大|几岁|哪年|几几|生日|出生',
    'gender': r'性别|男生|女生',
    'school': r'学校|哪所|哪个大学|读哪|在哪上学',
    'major': r'专业|学什么|学的啥',
    'grade': r'年级|大几|几届|哪届',
    'height': r'身高|多高|一米几',
    'fitness': r'健身|运动|锻炼',
    'football': r'足球|踢球|看球',
    'games': r'游戏|打什么|玩什么',
    'relationship': r'恋爱|关系|长期|短期|择偶',
}


def owner_profile():
    """Read a bounded private file without following symlinks or writing state."""
    configured = os.environ.get('ZHILIAO_OWNER_PROFILE', '').strip()
    path = Path(configured).expanduser() if configured else data_dir() / 'owner-profile.json'
    if not path.is_absolute():
        return {}
    try:
        value = json.loads(read_private(path, maximum=16_384))
        if not isinstance(value, dict) or not set(value) <= set(_FIELDS) | {'alias'}:
            return {}
        result = {}
        for key, item in value.items():
            if not isinstance(item, str) or len(item) > 240:
                return {}
            if any(unicodedata.category(char).startswith('C') for char in item):
                return {}
            if item.strip():
                result[key] = item.strip()
        return result
    except (OSError, UnicodeError, ValueError, TypeError):
        return {}


def requested_topics(incoming):
    text = incoming.strip()
    directed = bool(re.search(r'你|您|哪|什么|几|多少|多高|多大|[?？]', text))
    bare_field = any(re.fullmatch(pattern, text) for pattern in _FIELDS.values())
    topics = {key for key, pattern in _FIELDS.items()
              if (directed or bare_field) and re.search(pattern, text)}
    if re.search(r'我叫什么|我的名字|叫我什么|朋友.*(?:名字|叫什么)', text) and not re.search(r'你叫|你的名字|称呼你', text):
        topics.discard('name')
    if re.search(r'爱好|兴趣|平时.*(?:干嘛|做什么)', text) and directed:
        topics.update(('fitness', 'football', 'games'))
    if re.search(r'自我介绍|介绍.*(?:自己|你)|说说你自己', text):
        topics.update(('major', 'games'))
    return topics


def owner_name_reply(incoming):
    """Answer simple name questions only when the local owner supplied a name."""
    pattern = (r'(?:(?:对了|话说|请问|方便问下|方便问一下)[，, ]*)?'
               r'(?:(?:你|您)(?:叫(?:什么(?:名字)?|啥(?:名字)?)|的?(?:名字|姓名)(?:是(?:什么|啥))?)'
               r'|(?:怎么|咋)称呼(?:你|您)?|叫啥|名字|姓名)[呀啊呢吗嘛?？。！! ]*')
    profile = owner_profile()
    name = profile.get('name')
    if not name or not re.fullmatch(pattern, incoming.strip()):
        return None
    alias = profile.get('alias')
    return '我叫' + name + (f' 叫我{alias}就行' if alias else '')


def facts_for_message(incoming):
    topics = requested_topics(incoming)
    selected = [f'{key}: {value}' for key, value in owner_profile().items() if key in topics]
    policy = ('个人资料只使用与当前话题有关且已确认的部分，不主动列个人档案。'
              '已确认资料也不是正在发生的活动，不为接话添加无依据经历。')
    if not selected:
        return policy + '没有已确认的相关个人资料。若回答必须依靠这些资料，向本人核实，不编造。'
    return policy + '本条可用且只与所问相关的事实：' + '；'.join(selected)


def runtime_owner_prompt(source):
    """Keep biography disclosure scoped even for a locally customized prompt."""
    text = re.sub(r'(?ms)^二、用户已确认的信息\s*\n.*?(?=^三、)',
                  '二、本人资料按当前问题提供\n\n仅使用本次程序提供的相关事实。\n\n', source)
    return re.sub(r'\n{3,}', '\n\n', text)


def reply_in_scope(incoming, reply):
    topics = requested_topics(incoming)
    for topic, value in owner_profile().items():
        if topic == 'alias':
            topic = 'name'
        if topic not in topics and value in reply and value not in incoming:
            return False
    return True
