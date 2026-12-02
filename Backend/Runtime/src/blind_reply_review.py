"""Compare saved replies in a local terminal, with no sender or model calls."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import secrets
import shlex
import sys

from bot_adapter import parse_reply
from reply_eval import check_reply, load_results
from reply_eval_cases import CASES


_SCENES = {
    'name': '身份和事实', 'ai': '身份和事实', 'activity': '身份和事实',
    'confirmed': '身份和事实', 'verify': '身份和事实', 'internal': '身份和事实',
    'burst': '接话和节奏', 'repeat': '接话和节奏', 'segments': '接话和节奏',
    'complete': '接话和节奏', 'correction': '邀约和收尾', 'cancel': '邀约和收尾',
    'close': '邀约和收尾',
}


def preview(candidate):
    """Use the saved send-ready message boundaries and keep control replies local."""
    raw = candidate if isinstance(candidate, str) else json.dumps(candidate, ensure_ascii=False)
    result = parse_reply(raw)
    if result['needs_owner'] and not result['reply'] and result['reason'].strip():
        return ('（先向本人核实，微信没有消息）',), ()
    if not result['needs_owner'] and not result['reply'] and result['reason'] == 'natural_end':
        return ('（自然结束，微信没有消息）',), ()
    if result['needs_owner'] or not result['reply']:
        raise ValueError('无有效预览')
    bubbles = tuple(result.get('messages', [result['reply']]))
    return tuple(f'  [{index}] {part}' for index, part in enumerate(bubbles, 1)), bubbles


def approve_edit(case, edit, data_dir):
    from conversation_learning import ConversationLearning

    if _SCENES.get(case.key) != '接话和节奏' or len(edit) > 400 or not edit.strip():
        raise ValueError('Invalid edit')
    if check_reply(case, {'reply': edit, 'needs_owner': False, 'reason': ''}):
        raise ValueError('Edit failed scenario checks')
    account_path = data_dir / 'account.json'
    if data_dir.is_symlink() or account_path.is_symlink() or account_path.stat().st_size > 16384:
        raise ValueError('Invalid account record')
    account = json.loads(account_path.read_text('utf-8'))['wxid']
    if not isinstance(account, str) or not account.strip():
        raise ValueError('Invalid account')
    store = ConversationLearning(data_dir / 'learning', account_id=account, owner_examples_enabled=True)
    try:
        store.approve(talker='offline-review:' + case.key, context='\n'.join(case.incoming),
                      approved_reply=edit, origin='owner_edited', approved_by_owner=True,
                      generic_style_only=True, prompt_version='R5-V31-offline')
    finally:
        store.close()


def review(left, right, *, read=input, write=print, flip=None, data_dir=None):
    """Collect one vote per valid pair and reveal source labels after voting."""
    pairs = []
    for case in CASES:
        try:
            variants = (preview(left[case.key]), preview(right[case.key]))
        except (KeyError, TypeError, ValueError, RecursionError):
            continue
        pairs.append((case, variants))
    if not pairs:
        write('这两份文件没有共同的可预览场景。可用 reply_eval.py --template 查看结果格式。')
        return 1
    write(f'共有 {len(pairs)} 个场景可比较。每轮随机排列 A 和 B。未提供或格式不完整的场景已跳过。')
    write('请按接话是否贴切、分条是否自然、语气是否像你来选。')
    totals = defaultdict(Counter)
    for number, (case, variants) in enumerate(pairs, 1):
        swap = bool(flip() if flip is not None else secrets.randbelow(2))
        order = (1, 0) if swap else (0, 1)
        # Case titles may reveal that a particular split is expected.
        write(f'\n场景 {number}/{len(pairs)}')
        if case.prior_reply:
            write('本人上一条  ' + case.prior_reply)
        for incoming in case.incoming:
            write('对方  ' + incoming)
        if case.confirmed:
            write('本人已确认  ' + '、'.join(case.confirmed))
        for label, index in zip(('A', 'B'), order):
            write(label)
            for line in variants[index][0]:
                write(line)
        try:
            while True:
                vote = read('A/B 更像我 · T 差不多 · N 都不像 · 回车跳过 · Q 结束  ').strip().upper()
                if vote in {'A', 'B', 'T', 'N', '', 'Q'}:
                    break
            if vote == 'Q':
                break
            if not vote:
                continue
            outcome = str(order[0 if vote == 'A' else 1] + 1) if vote in {'A', 'B'} else vote
            totals[_SCENES.get(case.key, '其他')][outcome] += 1
            if data_dir is None or _SCENES.get(case.key) != '接话和节奏':
                continue
            edit = read('如有你自己的改稿，可另写一条，回车跳过  ').strip()
            if not edit:
                continue
            original = {text for _, bubbles in variants for text in (*bubbles, ' '.join(bubbles))}
            if edit in original:
                write('请用你自己的表达改写，原候选只用于盲评。')
                continue
            if read('输入「确认学习」后，这条改稿会作为通用语气样本  ').strip() != '确认学习':
                continue
            try:
                approve_edit(case, edit, data_dir)
            except (OSError, ValueError, KeyError, TypeError):
                write('改稿未加入。请核对 R5 账号已绑定，并使用不含隐私资料的有效短句。')
            else:
                write('已加入本人认可的通用语气样本。')
        except (EOFError, KeyboardInterrupt):
            break
    write('\n按场景汇总。第 1 份和第 2 份按输入文件顺序对应。')
    if not totals:
        write('本轮未投票。')
    for scene, counts in totals.items():
        write(f"{scene}  第 1 份 {counts['1']} · 第 2 份 {counts['2']} · 差不多 {counts['T']} · 都不像 {counts['N']}")
    return 0


def _input_path(value):
    value = value.strip()
    if not value:
        raise ValueError('No path')
    direct = Path(value).expanduser()
    if direct.is_file():
        return direct
    parts = shlex.split(value)
    if len(parts) == 1:
        return Path(parts[0]).expanduser()
    return direct


def main(argv=None):
    parser = argparse.ArgumentParser(description='R5 本机回复盲评。输入两份已保存的同场景 JSON 结果。')
    parser.add_argument('files', type=Path, nargs='*', metavar='结果文件')
    parser.add_argument('--demo', action='store_true', help='用手写的模拟回复试用盲评')
    parser.add_argument('--approve-edits', action='store_true', help='允许本人显式确认后保存自己改写的表达')
    args = parser.parse_args(argv)
    if args.demo and (args.files or args.approve_edits):
        parser.error('演示模式单独运行。')
    if args.files and len(args.files) != 2:
        parser.error('需要两份结果文件。')
    show_demo = args.demo
    if not (args.demo or args.files or args.approve_edits):
        print('R5 盲评 · 对比两版回复的语气和分条')
        print('试用自带一组模拟对话。手头有两份评测文件时，可以导入。')
        try:
            while True:
                choice = input('回车试用 · F 导入结果 · Q 退出  ').strip().upper()
                if choice in {'', 'F', 'Q'}:
                    break
        except (EOFError, KeyboardInterrupt):
            return 0
        if choice == 'Q':
            return 0
        show_demo = choice == ''
    if show_demo:
        print('试用场景 · 模拟对话，仅在本机预览')
        first = {'segments': {'reply': '差点坐成城市观光线 这司机问得还挺及时',
                             'needs_owner': False, 'reason': ''}}
        second = {'segments': next(case.good for case in CASES if case.key == 'segments')}
        return review(first, second)
    try:
        files = args.files or [_input_path(input(f'第 {index} 份 JSON 结果路径  ')) for index in (1, 2)]
        left, right = (load_results(path) for path in files)
    except (EOFError, KeyboardInterrupt):
        return 0
    except (OSError, ValueError):
        print('结果文件无法读取或格式不对。可以用 src/reply_eval.py --template 生成场景模板。', file=sys.stderr)
        return 2
    data_dir = (Path.home() / 'Library/Application Support/WeChat-Persona-Bot-R5-V31'
                if args.approve_edits else None)
    return review(left, right, data_dir=data_dir)


if __name__ == '__main__':
    raise SystemExit(main())
