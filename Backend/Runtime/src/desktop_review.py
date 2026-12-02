"""Read-only blind review input for the macOS desktop panel."""
import argparse
import json
from pathlib import Path
import secrets
import sys

from blind_reply_review import _SCENES, preview
from reply_eval import load_results
from reply_eval_cases import CASES, reply


def _display(candidate):
    labels, bubbles = preview(candidate)
    return [{'text': text, 'isBubble': bool(bubbles)} for text in bubbles or labels]


def build_review(first, second, *, swap=lambda: bool(secrets.randbelow(2))):
    pairs = []
    skipped = 0
    for case in CASES:
        if case.key not in first and case.key not in second:
            continue
        try:
            responses = [_display(first[case.key]), _display(second[case.key])]
        except (KeyError, TypeError, ValueError, RecursionError):
            skipped += 1
            continue
        a_index = int(swap())
        context = []
        if case.prior_reply:
            context.append({'label': '本人上一条', 'text': case.prior_reply})
        context.extend({'label': '对方', 'text': text} for text in case.incoming)
        context.extend({'label': '本人已确认', 'text': text} for text in case.confirmed)
        pairs.append({'id': case.key, 'scene': _SCENES.get(case.key, '其他'), 'context': context,
                      'a': responses[a_index], 'b': responses[1 - a_index], 'aSource': a_index + 1})
    return {'pairs': pairs, 'skipped': skipped}


def main(argv=None):
    parser = argparse.ArgumentParser(description='本机桌面盲评资料')
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument('--demo', action='store_true')
    choice.add_argument('--files', nargs=2, type=Path, metavar=('FIRST', 'SECOND'))
    args = parser.parse_args(argv)
    if args.demo:
        # Deliberately written offline. No live messages or user files needed.
        first = {'segments': reply('差点坐成城市观光线 这司机问得还挺及时')}
        second = {'segments': next(case.good for case in CASES if case.key == 'segments')}
    else:
        try:
            first, second = (load_results(path) for path in args.files)
        except (OSError, ValueError):
            print('无法读取这两份结果。请选择同一场景模板导出的 JSON。', file=sys.stderr)
            return 2
    result = build_review(first, second)
    if not result['pairs']:
        print('两份结果没有共同的可预览场景。', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
