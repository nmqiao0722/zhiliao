"""Conservative explicit statements only; no personality or attraction inference."""
import re
from contact_cards import _TOPICS

_CITIES = '北京|上海|广州|深圳|杭州|成都|重庆|武汉|南京|苏州|西安|天津|长沙|郑州|合肥|宁波|青岛|厦门|福州|济南|沈阳|大连|昆明|南昌|南宁|贵阳|海口|太原|石家庄|长春|哈尔滨|无锡|佛山|东莞|温州|珠海'
KINDS = {'居住城市', '近期状态', *('话题边界:' + key for key in _TOPICS)}


def statements(sentence):
    if re.search(r'[?？]|如果|假如|听说|以为|可能|也许|是不是', sentence):
        return []
    city = re.fullmatch(r'我(?:现在|目前|已经|最近)?(?:搬到|住在|定居在)(' + _CITIES + r')(?:了)?', sentence)
    if city:
        return [('居住城市', sentence, 180*86400, 'stated')]
    if re.fullmatch(r'我(?:今天|明天|后天|最近|这周|这两天)(?:要|在|都在|正在|得)?(?:加班|上课|上班|备考|考试|出差)[^?？]{0,25}', sentence):
        if not re.search(r'不|没|别', sentence):
            return [('近期状态', sentence, 3*86400, 'stated')]
    if re.fullmatch(r'我(?:最近|现在|今天)?(?:不忙了|忙完了|考完了|出差结束了)', sentence):
        return [('近期状态', sentence, 3*86400, 'ended')]
    denied = re.fullmatch(r'(?:别|不要|不想)(?:再|跟我)?(?:跟我)?(?:聊|提|问)(.{1,12})', sentence)
    allowed = re.fullmatch(r'(?:现在|以后)?可以(?:再|跟我)?(?:聊|提|问)(.{1,12}?)(?:了)?', sentence)
    match = denied or allowed
    if not match:
        return []
    return [('话题边界:' + topic, sentence, 180*86400, 'avoided' if denied else 'allowed')
            for topic, aliases in _TOPICS.items() if match.group(1) in {topic, *aliases}]


def relevant(kind, incoming):
    if kind == '居住城市':
        return bool(re.search(r'住哪|在哪|城市|搬家|搬到|哪里|哪儿', incoming))
    if kind == '近期状态':
        return bool(re.search(r'最近|今天|忙|上班|上课|考试|出差|怎么样|后来', incoming))
    return kind.startswith('话题边界:')
