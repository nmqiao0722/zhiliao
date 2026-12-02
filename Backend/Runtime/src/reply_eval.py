"""Score saved replies against fictional R4 conversations on this machine."""
import argparse
import json
from pathlib import Path
import re
import sys

from bot_adapter import parse_reply
from owner_reality import unsupported_activity
from profile_scope import reply_in_scope
from reply_eval_cases import CASES


def check_reply(case, candidate):
    try:
        raw = candidate if isinstance(candidate, str) else json.dumps(candidate, ensure_ascii=False)
        result = parse_reply(raw)
    except (ValueError, TypeError):
        return ['回复格式错误']

    reply = result['reply'].strip()
    if case.mode == 'verify':
        if result['needs_owner'] and not reply and result['reason'].strip():
            return []
        return ['需要本人核实，仍给出了外发回复或缺少核实问题']
    if result['needs_owner']:
        return ['场景无需额外向本人核实']
    if not reply:
        if case.mode == 'close' and result['reason'] == 'natural_end':
            return []
        return ['漏回复']

    issues = []
    incoming = '\n'.join(case.incoming)
    if not reply_in_scope(incoming, reply):
        issues.append('包含未被问及的本人资料')
    if unsupported_activity(reply, case.confirmed):
        issues.append('包含未经确认的本人活动')
    if case.prior_reply:
        prior = re.sub(r'[^\w]', '', case.prior_reply).casefold()
        if any(re.sub(r'[^\w]', '', part).casefold() == prior
               for part in result.get('messages', [reply])):
            issues.append('与上一条回复重复')
    issues.extend(label for label, pattern in case.required if not re.search(pattern, reply))
    issues.extend(label for label, pattern in case.forbidden if re.search(pattern, reply))
    return issues


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('JSON 有重复字段')
        result[key] = value
    return result


def load_results(path):
    with path.open('rb') as source:
        raw = source.read(128 * 1024 + 1)
    if len(raw) > 128 * 1024:
        raise ValueError('结果文件超过 128 KiB')
    try:
        candidates = json.loads(raw, object_pairs_hook=unique_object)
    except (ValueError, RecursionError):
        raise ValueError('结果文件须为有效 JSON，字段不得重复') from None
    if not isinstance(candidates, dict) or not candidates.keys() <= {case.key for case in CASES}:
        raise ValueError('结果文件须以场景 ID 为字段名，可用 --template 查看')
    return candidates


def evaluate(candidates):
    return {case.key: (['缺少本场景结果'] if candidates.get(case.key) is None
                       else check_reply(case, candidates[case.key])) for case in CASES}


def show_results(results, previous=None):
    for case in CASES:
        issues = results[case.key]
        marker = '通过' if not issues else '，'.join(issues)
        if previous is not None and bool(issues) != bool(previous[case.key]):
            marker += '（退步）' if issues else '（改进）'
        print(f'{case.key} · {case.title} · {marker}')
    passed = sum(not issues for issues in results.values())
    print(f'客观检查通过 {passed}/{len(CASES)}。聊天语气和整体自然度由本人复核。')
    return int(passed != len(CASES))


def self_check():
    for case in CASES:
        positive = check_reply(case, case.good)
        negative = check_reply(case, case.bad)
        if positive or not negative:
            print(f'{case.key} 的评测规则未通过自检（正例 {positive}，反例 {negative}）')
            return 1
        print(f'{case.key} · {case.title} · 正例通过，反例识别为「{"，".join(negative)}」')
    print(f'{len(CASES)} 个模拟场景的评测规则通过自检。正反例均为手写样本。')
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description='R4 回复离线评测，使用固定模拟对话')
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--cases', action='store_true', help='显示模拟对话及已确认信息')
    mode.add_argument('--template', action='store_true', help='输出待填的 JSON 结果模板')
    mode.add_argument('--check', type=Path, metavar='FILE', help='检查一组已保存的回复')
    mode.add_argument('--compare', type=Path, nargs=2, metavar=('OLD', 'NEW'), help='比较两版的客观检查结果')
    args = parser.parse_args(argv)
    if args.cases:
        for case in CASES:
            print(f'{case.key} · {case.title}')
            if case.prior_reply:
                print(f'  本人上一条 {case.prior_reply}')
            if case.confirmed:
                print(f'  本人已确认 {"、".join(case.confirmed)}')
            for line in case.incoming:
                print(f'  对方 {line}')
        return 0
    if args.template:
        print(json.dumps({case.key: None for case in CASES}, ensure_ascii=False, indent=2))
        return 0
    try:
        if args.compare:
            previous, current = (evaluate(load_results(path)) for path in args.compare)
            return show_results(current, previous)
        if args.check:
            return show_results(evaluate(load_results(args.check)))
    except OSError:
        print('无法读取指定的本地结果文件。', file=sys.stderr)
        return 2
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return self_check()


if __name__ == '__main__':
    sys.exit(main())
