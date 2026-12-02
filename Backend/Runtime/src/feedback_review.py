"""Explicit local owner review. Never imports a sender or accesses production."""
import argparse
import json
from pathlib import Path

from conversation_learning import ConversationLearning


def main(argv=None, *, read=input, write=print):
    parser = argparse.ArgumentParser(description='实验版本机复盘与本人改稿')
    parser.add_argument('--data-dir', type=Path,
        default=Path.home() / 'Library/Application Support/WeChat-Persona-Bot-R5-V31')
    parser.add_argument('--report', action='store_true')
    parser.add_argument('--export', action='store_true')
    args = parser.parse_args(argv)
    production = Path.home() / 'Library/Application Support/WeChat-Persona-Bot'
    target = args.data_dir.resolve()
    if target == production.resolve() or production.resolve() in target.parents:
        write('此入口只处理实验版，未读取原版的数据。')
        return 1
    account_path = target / 'account.json'
    if not account_path.exists():
        write('实验版尚未试运行，没有可复盘消息；原版继续使用。')
        return 0
    try:
        account = json.loads(account_path.read_text())['wxid']
        store = ConversationLearning(target / 'learning', account_id=account, owner_examples_enabled=True)
    except (OSError, ValueError, KeyError, TypeError):
        write('实验版账号资料暂时无法核对，没有读取原版。')
        return 1
    try:
        if args.report:
            write(json.dumps(store.feedback_report(), ensure_ascii=False, indent=2))
            return 0
        if args.export:
            path = target / 'reply-review-feedback.jsonl'
            with path.open('w', encoding='utf-8') as stream:
                path.chmod(0o600)
                for item in store.review_feedback():
                    stream.write(json.dumps(item, ensure_ascii=False) + '\n')
            write('复盘记录已导出；不用于学习本人语气或训练模型。')
            return 0
        rows = store.review_candidates()[-10:]
        if not rows:
            write('实验版还没有候选回复可复盘。')
            return 0
        write('以下是复盘候选，可能尚未发送。你亲自改写后，可选择仅保存或用于 A 学习。')
        for index, item in enumerate(rows, 1):
            write(f"{index}. {item['chat_name']}\n对方：{item['incoming']}\n候选：{item['candidate']}")
        choice = read('选择一条编号，直接回车取消：').strip()
        if not choice.isdigit() or not 1 <= int(choice) <= len(rows):
            return 0
        item = rows[int(choice) - 1]
        replacement = read('输入你自己会发的改写，直接回车取消：').strip()
        if not replacement:
            write('未保存复盘。')
            return 0
        tags = ['太油', '没接住问题', '机械反问', '太冷淡', '太长', '捏造事实', '重复', '像我', '客服腔', '机械碎句', '突然抒情']
        write(' '.join(f'{i + 1}.{tag}' for i, tag in enumerate(tags)))
        tag_choice = read('选择原稿问题编号，留空记为“像我”：').strip()
        tag = tags[int(tag_choice) - 1] if tag_choice.isdigit() and 1 <= int(tag_choice) <= len(tags) else '像我'
        mode = read('输入“保存”仅复盘；“学习”让当前联系人后续参考；“通用”作为跨联系人表达样本：').strip()
        if mode not in {'保存', '学习', '通用'}:
            return 0
        context = item.get('conversation_context') or item['incoming']
        store.record_review(context=context, revision=replacement,
            candidate=item['candidate'], tag=tag,
            prompt_version=item.get('prompt_version', 'unversioned'))
        if mode in {'学习', '通用'}:
            store.approve(talker=item['talker'], context=context, approved_reply=replacement,
                candidate=item['candidate'], origin='owner_edited', approved_by_owner=True,
                generic_style_only=mode == '通用', tag=tag,
                prompt_version=item.get('prompt_version', 'unversioned'))
            write('已加入 A 的本人改稿样本，相关问题下一次生成即可参考；没有发送到微信。')
        else:
            write('已保存复盘，不用于风格学习，也没有向微信发送消息。')
        return 0
    except (OSError, ValueError, TypeError):
        write('改稿未能保存，没有改变微信消息。')
        return 1
    finally:
        store.close()


if __name__ == '__main__':
    raise SystemExit(main())
