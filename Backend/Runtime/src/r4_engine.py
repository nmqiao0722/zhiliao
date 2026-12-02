"""Reuse validated reads for live freshness and whole-burst understanding."""
from dataclasses import replace
import time
from bot_adapter import BotEngine
from draft_data import DraftDataError, _timestamp, _record_key, _source_id
from macos.tracememo_poller import Conversation, parse_messages


def ordered_messages(records, conversation):
    # Parse singly: the upstream list parser sorts equal-second IDs lexically.
    # Source order is the only available ordering within an integer second.
    result = [m for row in records for m in parse_messages([row], conversation)]
    return sorted(result, key=lambda m: m.timestamp)


class R4Engine(BotEngine):
    require_v30 = True
    default_context_turn_limit = 12

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.snapshots = {}
        self.receipt_snapshot = None
        self.batch_inputs = {}
        self.review_context = {}

    def _window(self, contact, message=None):
        self.receipt_snapshot = None
        self._context_turn_limit = max(self.default_context_turn_limit, len(self.batch_inputs.get(contact['talker'], ()))+6)
        return super()._window(contact, message)

    def _after_window_read(self, contact, records, anchor):
        conversation = Conversation(contact['talker'], contact['name'], False)
        # The enclosing window loader validated all session IDs and timestamps.
        rows = sorted(records, key=_timestamp)
        cutoff = int(time.time()) - 60
        recent_outgoing = []
        for row in reversed(rows):
            stamp = _timestamp(row)
            if stamp < cutoff:
                break
            if row.get('isSender') is True:
                proof = (_record_key(contact['talker'], row, stamp)
                         if _source_id(row) and isinstance(row.get('content'), str) else None)
                recent_outgoing.append((row.get('senderId'), proof))
        self.receipt_snapshot = (contact['talker'], _record_key(contact['talker'], anchor, _timestamp(anchor)),
                                 recent_outgoing)
        index = next(i for i, row in enumerate(rows) if row is anchor)
        rows = rows[max(0, min(index-40, len(rows)-128)):]
        snapshot = []
        seen = set()
        for row in rows:
            for message in parse_messages([row], conversation):
                proof = _record_key(contact['talker'], row, _timestamp(row))
                sender = row.get('senderId')
                if sender is not None and not isinstance(sender, str):
                    raise DraftDataError('会话记录的发件人格式无法核对。')
                identity = (message.message_id, proof, sender)
                if identity not in seen:
                    snapshot.append((message, proof, sender))
                    seen.add(identity)
        self.snapshots[contact['talker']] = snapshot
        while len(self.snapshots) > 256:
            self.snapshots.pop(next(iter(self.snapshots)))

    def _incoming_text(self, message):
        group = self.batch_inputs.get(message.talker, ())
        if group and group[-1].message_id == message.message_id:
            return '\n'.join(item.text for item in group)
        return message.text

    def _render_prompt(self, window):
        group = self.batch_inputs.get(window.contact['talker'], ())
        if group:
            window = replace(window, incoming_text='\n'.join(item.text for item in group))
        self.review_context[window.contact['talker']] = '\n'.join(
            ('本账号已发：' if turn['role'] == 'assistant' else '对方：') + turn['text']
            for turn in window.turns[-6:])[-1000:]
        return super()._render_prompt(window)
