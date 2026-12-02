"""Local R8 独立实验版 reply review for the desktop app. Never invokes the sender."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from conversation_learning import ConversationLearning, _TAGS
from launch_experiment import _read_memory, experiment_data_dir
from runtime_prompt import _fact_text
from selected_contacts import valid_id


class ReviewError(Exception):
    pass


def bound_account(data_dir):
    path = data_dir / 'account.json'
    if data_dir.is_symlink() or path.is_symlink():
        raise ReviewError('R8 独立实验版 账号资料无法核对。')
    try:
        info = _read_memory(path, 16384)
    except FileNotFoundError:
        return None
    if not isinstance(info, dict) or set(info) != {'wxid'} or not valid_id(info['wxid']):
        raise ReviewError('R8 独立实验版 账号资料无法核对。')
    return info['wxid']


def scope_for(account):
    return hashlib.sha256(account.encode()).hexdigest()


def open_existing_store(data_dir, account):
    root = data_dir / 'learning'
    scoped = root / scope_for(account)
    if root.is_symlink() or scoped.is_symlink():
        raise ReviewError('R8 独立实验版 本机复盘目录无法核对。')
    if not scoped.is_dir():
        return None
    return ConversationLearning(root, account_id=account, owner_examples_enabled=True)


def candidate_payload(item):
    identifier = item.get('id')
    incoming, candidate = item['incoming'], item['candidate']
    context = item.get('conversation_context') or incoming
    version = item.get('prompt_version', 'unversioned')
    if (not isinstance(identifier, str) or re.fullmatch(r'[a-f0-9]{64}', identifier) is None
            or not _fact_text(incoming, 1000) or not _fact_text(candidate, 1000)
            or not _fact_text(context, 1000) or not _fact_text(item['chat_name'], 256)
            or not _fact_text(version, 100)):
        return None
    relevant = [identifier, item['talker'], item['chat_name'], incoming, candidate, context, version]
    fingerprint = hashlib.sha256(json.dumps(relevant, ensure_ascii=False).encode()).hexdigest()
    created = item.get('created_at')
    if type(created) not in (int, float) or not math.isfinite(created) or created < 0:
        created = None
    return {'id': identifier, 'revisionToken': fingerprint, 'contact': item['chat_name'],
            'incoming': incoming, 'context': context, 'bubbles': candidate.split('\n'),
            'createdAt': created}


def list_feedback(data_dir):
    account = bound_account(data_dir)
    result = {'ok': True, 'accountScope': scope_for(account) if account else None, 'rows': [],
              'approved': 0, 'savedReviews': 0, 'tags': sorted(_TAGS)}
    if not account:
        result['message'] = 'R8 独立实验版 还未完成本机账号绑定。'
        return result
    store = open_existing_store(data_dir, account)
    if store is not None:
        try:
            result['rows'] = [row for item in reversed(store.review_candidates()[-30:])
                              if (row := candidate_payload(item)) is not None and store._safe(row['context'])]
            report = store.feedback_report()
            result['approved'] = report['approved_examples']
            result['savedReviews'] = report['review_records']
        finally:
            store.close()
    if not result['rows']:
        result['message'] = '暂时没有可复盘的候选回复。'
    return result


def verify_existing_feedback(store, *, learning):
    """Avoid replacing a file the existing loader failed to recognize."""
    name, key = ('approved-feedback.json', 'examples') if learning else ('review-feedback.json', 'reviews')
    path = store.directory / name
    try:
        stored = _read_memory(path, 2_000_000)
    except FileNotFoundError:
        return
    if not isinstance(stored, dict) or stored.get('account') != store.account or not isinstance(stored.get(key), list):
        raise ReviewError('旧复盘记录无法核对，已保留原文件。')
    recognized = store._feedback if learning else store.review_feedback()
    if recognized != stored[key]:
        raise ReviewError('旧复盘记录无法核对，已保留原文件。')


def save_feedback(data_dir, request):
    if (not isinstance(request, dict)
            or set(request) != {'id', 'revisionToken', 'accountScope', 'rewrite', 'tag', 'mode', 'confirmed'}
            or request['confirmed'] is not True or request['mode'] not in ('review', 'peer', 'generic')
            or not isinstance(request['tag'], str) or request['tag'] not in _TAGS
            or not _fact_text(request['rewrite'], 1000)):
        raise ReviewError('请确认复盘方式，并填写自己的改写。')
    account = bound_account(data_dir)
    if not account or request['accountScope'] != scope_for(account):
        raise ReviewError('R8 独立实验版 账号已变化，请刷新候选。')
    store = open_existing_store(data_dir, account)
    if store is None:
        raise ReviewError('候选已变化，请刷新后重试。')
    try:
        matches = [item for item in store.review_candidates() if item.get('id') == request['id']]
        if len(matches) != 1:
            raise ReviewError('候选已变化，请刷新后重试。')
        item = matches[0]
        payload = candidate_payload(item)
        if payload is None or payload['revisionToken'] != request['revisionToken']:
            raise ReviewError('候选已变化，请刷新后重试。')
        learning = request['mode'] != 'review'
        rewrite = request['rewrite'].strip()
        if learning and rewrite == item['candidate'].strip():
            raise ReviewError('请用自己的表达改写，再加入学习。')
        verify_existing_feedback(store, learning=learning)
        if bound_account(data_dir) != account:
            raise ReviewError('R8 独立实验版 账号已变化，请刷新候选。')
        fields = dict(context=payload['context'], candidate=item['candidate'], tag=request['tag'],
                      prompt_version=item.get('prompt_version', 'unversioned'))
        if learning:
            store.approve(**fields, talker=item['talker'], approved_reply=rewrite,
                          origin='owner_edited', approved_by_owner=True,
                          generic_style_only=request['mode'] == 'generic')
            message = '已保存为通用表达样本。' if request['mode'] == 'generic' else '已保存为当前联系人的表达样本。'
        else:
            store.record_review(**fields, revision=rewrite)
            message = '已保存本机复盘。'
        return {'ok': True, 'message': message}
    finally:
        store.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description='R8 独立实验版 本机语气复盘')
    parser.add_argument('action', choices=('list', 'save'))
    args = parser.parse_args(argv)
    data_dir = experiment_data_dir(Path.home(), v31=True)
    try:
        if args.action == 'list':
            result = list_feedback(data_dir)
        else:
            raw = sys.stdin.buffer.read(16_385)
            if len(raw) > 16_384:
                raise ReviewError('复盘改写过长，请缩短后再保存。')
            result = save_feedback(data_dir, json.loads(raw))
    except ReviewError as exc:
        result = {'ok': False, 'message': str(exc)}
    except (OSError, ValueError, KeyError, TypeError, RecursionError, AttributeError):
        result = {'ok': False, 'message': '复盘未能完成，请核对本机资料和改写内容。'}
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
