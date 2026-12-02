"""R4: bounded bursts, fresh-context sending, manual takeover, no extra model critic.

Original IDs stay durable until a batch completes. In-flight HTTP work is never
assumed cancellable: stale results are discarded on completion, and only then
is one replacement request started. All state and GUI work stays on the caller.
"""
from dataclasses import replace
from collections import deque
import math
import time

from draft_data import DraftDataError
from bot_adapter import PrivatePoller
from macos.tracememo_poller import TickStats
from macos.wechat_sender import SenderError
from parallel_delivery import _hash
from r2_poller import R3Poller
from r4_state import R4State


class R4Poller(R3Poller):
    _progress_retry_pause = .5

    def __init__(self, *args, takeover_seconds=30, **kwargs):
        self._stale_jobs = set()
        self._stale_recent = {}
        self._batch_messages = {}
        self._read_order = {}
        self._detected_at = {}
        self._ready_at = {}
        self._last_part_confirmed = {}
        self._takeover_seconds = max(0, min(float(takeover_seconds), 300))
        self._maintenance_at = 0
        super().__init__(*args, **kwargs)
        if not isinstance(self._state, R4State) or not hasattr(self._engine, 'snapshots') or self._receipts is None:
            raise ValueError('R4 requires its own state, engine and receipt ledger')
        self._receipt_timeout = 8.0

    def _note_replacement(self, talker):
        self._stale_recent.setdefault(talker, deque(maxlen=2)).append(time.monotonic())

    def _on_read_snapshot(self, conversation, messages):
        self._read_order[conversation.talker] = {m.message_id: i for i, m in enumerate(messages)}

    def _group(self, key):
        return self._state.batch_state.get(key[0], {}).get(key[1])

    def _forget_group(self, key):
        group = self._group(key)
        for identifier in (group['ids'] if group else [key[1]]):
            self._state.generation_state.get(key[0], {}).pop(identifier, None)
            self._incoming_retry.get(key[0], {}).pop(identifier, None)
            self._engine._handled.pop((key[0], identifier), None)
            self._generation_retry_at.pop((key[0], identifier), None)
            self._detected_at.pop((key[0], identifier), None)
        for bucket in (self._state.generation_state, self._incoming_retry):
            if not bucket.get(key[0]):
                bucket.pop(key[0], None)
        self._drop_group_metadata(key)

    def _drop_group_metadata(self, key):
        self._state.batch_state.get(key[0], {}).pop(key[1], None)
        if not self._state.batch_state.get(key[0]):
            self._state.batch_state.pop(key[0], None)
        self._batch_messages.pop(key, None)
        self._ready_at.pop(key, None)
        self._last_part_confirmed.pop(key, None)
        current = self._engine.batch_inputs.get(key[0], ())
        if current and current[-1].message_id == key[1]:
            self._engine.batch_inputs.pop(key[0], None)

    def _restore_group(self, key):
        group = self._group(key)
        if group is None:
            return
        messages = self._batch_messages.get(key)
        if messages is None:
            by_id = {m.message_id: m for m, _, _ in self._engine.snapshots.get(key[0], [])}
            if any(i not in by_id or by_id[i].outgoing or by_id[i].message_type != 'text'
                   for i in group['ids']):
                raise DraftDataError('合并来信暂时无法完整恢复，保留重试。')
            messages = tuple(by_id[i] for i in group['ids'])
        self._incoming_retry.setdefault(key[0], {}).update({m.message_id: m for m in messages})
        generation = self._state.generation_state.setdefault(key[0], {})
        for message in messages:
            generation.setdefault(message.message_id, self._message_meta(message))

    def _release_unsent(self, key, *, restore):
        meta = self._task_meta(*key)
        # An earlier bubble might already be confirmed. Do not regenerate that
        # batch or erase an unknown attempt; only suppress its remaining parts.
        if self._entry(*key) is not None or meta.get('part_index', 0) > 0:
            if isinstance(meta, dict):
                meta['suppress_remaining'] = True
            if self._entry(*key) is None:
                self._state.clear_retry(*key)
                self._engine.forget(key)
                self._forget_group(key)
            return False
        if restore:
            self._restore_group(key)
        self._state.clear_retry(*key)
        self._engine.forget(key)
        self._engine._handled.pop(key, None)
        self._last_wait_codes.pop(key, None)
        if not restore:
            self._forget_group(key)
        else:
            self._drop_group_metadata(key)
        self._metrics.increment('stale_reply_cancelled')
        if restore:
            self._note_replacement(key[0])
        return True

    def _claim_batch(self, messages):
        new = [m for m in messages if m.message_id not in self._observed_ids[m.talker]]
        if not new:
            return
        super()._claim_batch(new)
        for message in new:
            self._detected_at[(message.talker, message.message_id)] = time.monotonic()
            job = self._jobs.get(message.talker)
            if job is not None and message.message_id not in (self._group(
                    (message.talker, job.message.message_id)) or {}).get('ids', []):
                self._stale_jobs.add(message.talker)
            for identifier in list(self._state.retry_state.get(message.talker, {})):
                group = self._group((message.talker, identifier))
                if group and message.message_id not in group['ids']:
                    meta = self._state.retry_state[message.talker][identifier]
                    if self._entry(message.talker, identifier) is not None:
                        meta['suppress_remaining'] = True
                    elif not meta.get('needs_generation'):
                        # Let the final freshness read restore the old sources
                        # using the same validated snapshot, before GUI work.
                        meta['next_at'] = min(meta.get('next_at', time.time()), time.time())
                        self._send_not_before.pop(message.talker, None)
        self._state.save()

    def _next_generation_message(self, talker, messages):
        pause = self._state.manual_state.get(talker, {})
        if not self._selected_only and time.time() < pause.get('until', 0):
            return None
        recent = self._stale_recent.get(talker)
        if recent and len(recent) == 2 and time.monotonic()-recent[0] < 2.5:
            return None
        order = self._read_order.get(talker, {})
        items = sorted(messages.values(), key=lambda m: (m.timestamp, order.get(m.message_id, 10**9)))
        # Older persisted batch anchors are released before selecting a fresh
        # bounded group; every original source ID remains in generation_state.
        for anchor in list(self._state.batch_state.get(talker, {})):
            if not self._state.has_retry(talker, anchor) and anchor not in self._state.passive_receipts.get(talker, {}):
                self._drop_group_metadata((talker, anchor))
        batch = []
        for message in items:
            if batch and (len(batch) >= 32 or sum(len(m.text) for m in batch) + len(message.text) > 12000):
                break
            batch.append(message)
        if not batch:
            return None
        anchor = batch[-1]
        key = (talker, anchor.message_id)
        if time.time() < self._generation_retry_at.get(key, 0):
            return None
        self._state.batch_state.setdefault(talker, {})[anchor.message_id] = {
            'ids': [m.message_id for m in batch], 'known_after': [m.message_id for m in items[len(batch):]],
            'created_at': time.time()}
        self._batch_messages[key] = tuple(batch)
        self._engine.batch_inputs[talker] = tuple(batch)
        if len(batch) > 1:
            self._metrics.increment('messages_coalesced', len(batch)-1)
        self._state.save()
        return replace(anchor, batch_size=len(batch), message_ids=tuple(m.message_id for m in batch))

    def _drain_generations(self, stats):
        for talker in list(self._stale_jobs):
            job = self._jobs.get(talker)
            if job is None:
                self._stale_jobs.discard(talker)
            elif job.future is not None and job.future.done():
                # Consume exceptions without letting an obsolete result create
                # a reply or owner dialog. Active work is not resubmitted early.
                self._cancel_job(talker)
                self._stale_jobs.discard(talker)
                self._metrics.increment('stale_generation_discarded')
                self._note_replacement(talker)
        return super()._drain_generations(stats)

    def _known_bot_outgoing(self, talker, message, record_key):
        if self._receipts is None:
            return False
        if record_key in self._receipts.used_echoes({record_key}):
            return True
        for identifier, meta in self._state.retry_state.get(talker, {}).items():
            entry = self._entry(talker, identifier)
            if (entry and record_key not in entry['before_ids'] and _hash(message.text) == entry['reply_hash']
                    and math.floor(entry['attempted_at']) <= message.timestamp <=
                    entry.get('finished_at', entry['attempted_at'] + 2) + 2):
                return True
        return False

    def _freshness(self, key):
        rows = self._engine.snapshots.get(key[0], [])
        positions = [i for i, (m, _, _) in enumerate(rows) if m.message_id == key[1]]
        if len(positions) != 1:
            raise DraftDataError('最新对话位置暂时无法核对。')
        group = self._group(key) or {}
        covered = set(group.get('ids', [key[1]]))
        oldest = next((i for i, (m, _, _) in enumerate(rows) if m.message_id in covered), positions[0])
        after = rows[positions[0]+1:]
        for message, record_key, sender in reversed(rows[oldest+1:]):
            if message.outgoing:
                if self._receipts is None or sender != self._receipts.account_id:
                    raise DraftDataError('最新本人消息身份暂时无法核对。')
                if not self._selected_only and not self._known_bot_outgoing(key[0], message, record_key):
                    return 'manual', message
        known_after = set(group.get('known_after', []))
        incoming = [m for m, _, _ in after if not m.outgoing and m.message_type == 'text'
                    and m.message_id not in known_after
                    and self._message_selected(m)]
        if incoming:
            self._read_order[key[0]] = {m.message_id: i for i, (m, _, _) in enumerate(rows)}
            fresh = self._new_messages_for_conversation(incoming, self._state.last_polled_at, TickStats())
            if fresh:
                self._incoming_retry.setdefault(key[0], {}).update({m.message_id: m for m in fresh})
                self._claim_batch(fresh)
            pending = self._incoming_retry.get(key[0], {})
            if any(m.message_id in pending for m in incoming):
                return 'newer', None
        return 'current', None

    def _takeover(self, talker, outgoing):
        previous = self._state.manual_state.get(talker, {})
        if previous.get('source_id') != outgoing.message_id:
            self._state.manual_state[talker] = {'until': time.time() + self._takeover_seconds,
                'source_id': outgoing.message_id, 'source_time': outgoing.timestamp}
            self._metrics.increment('manual_takeover')
        self._cancel_job(talker)
        self._stale_jobs.discard(talker)
        rows = self._engine.snapshots.get(talker, [])
        positions = {m.message_id: i for i, (m, _, _) in enumerate(rows)}
        boundary = positions.get(outgoing.message_id, -1)
        for identifier in list(self._state.retry_state.get(talker, {})):
            key = (talker, identifier)
            group = self._group(key)
            if group and any(positions.get(i, -1) > boundary for i in group['ids']):
                self._release_unsent(key, restore=True)
            else:
                self._release_unsent(key, restore=False)
        for identifier, message in list(self._incoming_retry.get(talker, {}).items()):
            if positions.get(identifier, -1) <= boundary:
                self._incoming_retry[talker].pop(identifier, None)
                self._state.generation_state.get(talker, {}).pop(identifier, None)
        for anchor, group in list(self._state.batch_state.get(talker, {}).items()):
            if not self._state.has_retry(talker, anchor) and anchor not in self._state.passive_receipts.get(talker, {}):
                self._engine._handled.pop((talker, anchor), None)
                self._engine.forget((talker, anchor))
                self._drop_group_metadata((talker, anchor))
        if not self._incoming_retry.get(talker):
            self._incoming_retry.pop(talker, None)
        if not self._state.generation_state.get(talker):
            self._state.generation_state.pop(talker, None)
        self._state.save()

    def _process_decision(self, message, decision, stats):
        key = (message.talker, message.message_id)
        group = self._group(key)
        if decision and decision.get('should_reply'):
            try:
                state, outgoing = self._freshness(key)
            except DraftDataError:
                decision = self._engine._skip(retry=True)
            else:
                if state == 'manual':
                    self._takeover(key[0], outgoing)
                    return
                if state == 'newer':
                    self._restore_group(key)
                    self._engine._handled.pop(key, None)
                    self._engine.forget(key)
                    self._drop_group_metadata(key)
                    self._metrics.increment('stale_reply_cancelled')
                    self._note_replacement(key[0])
                    self._state.save()
                    return
        super()._process_decision(message, decision, stats)
        if decision and decision.get('retry_incoming'):
            return
        if group and decision and decision.get('should_reply'):
            self._ready_at[key] = time.monotonic()
            earliest = min((self._detected_at.get((key[0], i), self._ready_at[key]) for i in group['ids']))
            self._metrics.observe('detected_to_ready_ms', (self._ready_at[key]-earliest)*1000)
            for identifier in group['ids']:
                self._incoming_retry.get(key[0], {}).pop(identifier, None)
        elif group:
            self._forget_group(key)
        self._state.save()

    def _preflight_send_ready(self, message, reply_text):
        if not hasattr(self._sender, 'before_send'):
            return super()._preflight_send_ready(message, reply_text)
        # A final check still refreshes contacts and reads a fresh chat window
        # after the native helper prepares the editor.
        return PrivatePoller._send_ready(self, message, reply_text,
                                         refresh_contacts=False, read_window=False)

    def _send_ready(self, message, reply_text):
        started = time.monotonic()
        try:
            ready = super()._send_ready(message, reply_text)
        finally:
            self._metrics.observe('final_snapshot_ms', (time.monotonic()-started)*1000)
        if not ready:
            return False
        key = (message.talker, message.message_id)
        try:
            state, outgoing = self._freshness(key)
        except DraftDataError:
            self._send_check_deferred = True
            return False
        if state == 'manual':
            self._takeover(key[0], outgoing)
            return False
        if state == 'newer':
            try:
                self._release_unsent(key, restore=True)
            except DraftDataError:
                self._send_check_deferred = True
                return False
            self._state.save()
            return False
        if not self._selected_only and time.time() < self._state.manual_state.get(key[0], {}).get('until', 0):
            self._send_check_deferred = True
            return False
        return True

    def _before_delivery_prepare(self, message, reply_text):
        key = (message.talker, message.message_id)
        if self._entry(*key) is not None:
            raise SenderError('本段已尝试发送，等待回执。', send_attempted=True,
                              code='receipt_already_attempted')
        snapshot = self._engine.receipt_snapshot
        if (snapshot is None or snapshot[:2] != (key[0], self._engine.pending.get(key))
                or any(owner != self._receipts.account_id for owner, _ in snapshot[2])):
            raise SenderError('本次读取的发件账号或回执基线无法核对。', defer_retry=True,
                              retry_after=1, code='context_check_pending')
        self._account_guard()
        self._receipt_baseline = (key, [proof for _, proof in snapshot[2] if proof is not None])

    def _hold_reply(self, message, text, *, code):
        if code == 'ready':
            key = (message.talker, message.message_id)
            group = self._group(key)
            if group:
                # A ready plan supersedes all its generation claims in the
                # same durable write. No covered child can replay after a crash.
                entries = self._state.generation_state.get(key[0], {})
                for identifier in group['ids']:
                    entries.pop(identifier, None)
                if not entries:
                    self._state.generation_state.pop(key[0], None)
        return super()._hold_reply(message, text, code=code)

    def _finish_part(self, key):
        meta = self._task_meta(*key)
        if meta.get('suppress_remaining') and meta.get('reply_parts'):
            meta['reply_parts'] = meta['reply_parts'][:meta.get('part_index', 0)+1]
        entry = self._entry(*key)
        if entry and entry.get('status') == 'confirmed':
            self._metrics.observe('attempt_to_receipt_ms', max(0, time.time()-entry['attempted_at'])*1000)
            if self._state.has_retry(*key):
                now = time.monotonic()
                previous = self._last_part_confirmed.get(key)
                if previous is not None:
                    self._metrics.observe('between_parts_ms', (now-previous)*1000)
                if meta.get('part_index', 0) == 0:
                    group = self._group(key)
                    starts = [self._detected_at[(key[0], i)] for i in group['ids']
                              if (key[0], i) in self._detected_at] if group else []
                    if starts:
                        self._metrics.observe('detected_to_first_receipt_ms', (now-min(starts))*1000)
                self._last_part_confirmed[key] = now
        super()._finish_part(key)
        if not self._state.has_retry(*key) and key[1] not in self._state.passive_receipts.get(key[0], {}):
            self._stale_recent.pop(key[0], None)
            if key in self._ready_at:
                self._metrics.observe('ready_to_complete_ms', (time.monotonic()-self._ready_at[key])*1000)
            group = self._group(key)
            if group:
                starts = [self._detected_at[(key[0], i)] for i in group['ids'] if (key[0], i) in self._detected_at]
                if starts:
                    self._metrics.observe('detected_to_complete_ms', (time.monotonic()-min(starts))*1000)
            marker = getattr(self._sender, 'mark_delivery_confirmed', None)
            if marker and key[0] in self._contacts:
                marker(self._contacts[key[0]]['name'])
            self._forget_group(key)
            self._state.save()

    def prepare(self):
        for talker, groups in self._state.batch_state.items():
            for anchor, group in groups.items():
                if self._state.has_retry(talker, anchor) or anchor in self._state.passive_receipts.get(talker, {}):
                    for identifier in group['ids']:
                        self._state.generation_state.get(talker, {}).pop(identifier, None)
        result = super().prepare()
        for talker, groups in list(self._state.batch_state.items()):
            for anchor, group in list(groups.items()):
                key = (talker, anchor)
                if talker not in self._contacts:
                    self._forget_group(key)
                    continue
                if (not self._state.has_retry(*key) and anchor not in self._state.passive_receipts.get(talker, {})
                        and not any(i in self._state.generation_state.get(talker, {}) for i in group['ids'])):
                    self._drop_group_metadata(key)
        self._state.save()
        return result

    def tick(self):
        stats = super().tick()
        for talker, groups in list(self._state.batch_state.items()):
            for anchor, group in list(groups.items()):
                key = (talker, anchor)
                if (not self._state.has_retry(*key) and anchor not in self._state.passive_receipts.get(talker, {})
                        and not any(i in self._state.generation_state.get(talker, {}) for i in group['ids'])):
                    self._forget_group(key)
        maintenance = getattr(self._sender, 'cleanup_idle_windows', None)
        if maintenance and not self.queue_status()['pending'] and not self._jobs and time.monotonic() >= self._maintenance_at:
            self._maintenance_at = time.monotonic() + 5
            protected = {self._contacts[p]['name'] for p in self._state.passive_receipts if p in self._contacts}
            maintenance(protected)
        return stats

    def clear_delivery_cache(self):
        super().clear_delivery_cache()
        self._state.batch_state.clear()
        self._state.manual_state.clear()
        self._stale_jobs.clear()
        self._stale_recent.clear()
        self._batch_messages.clear()
        self._engine.batch_inputs.clear()
        self._ready_at.clear()
        self._last_part_confirmed.clear()
        self._detected_at.clear()
        self._state.save()

    def pending_reason_summary(self):
        result = super().pending_reason_summary()
        paused = sum(time.time() < row['until'] for row in self._state.manual_state.values())
        return result + (f'；本人接管暂缓 {paused} 人' if paused else '')
