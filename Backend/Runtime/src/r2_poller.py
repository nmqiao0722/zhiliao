"""R3: fair ready queue, asynchronous receipt queries and late DB readback."""
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
import math
import time

from parallel_delivery import ExperimentalPoller, _hash
from bot_adapter import PrivatePoller, _WAIT_LABELS
from macos.tracememo_poller import Conversation, TraceMemoError
from macos.wechat_sender import SenderError
from draft_data import DraftDataError
from performance_metrics import PerformanceMetrics


@dataclass
class _ReceiptProbe:
    future: Future
    receipt_id: str
    attempted_at: float
    active: bool
    discard: bool = False


class R3Poller(ExperimentalPoller):
    _active_receipt_slots = 2
    _passive_receipt_slots = 1

    def __init__(self, *args, metrics=None, send_budget=2, **kwargs):
        super().__init__(*args, **kwargs)
        self._metrics = metrics or PerformanceMetrics()
        self._dispatching = False
        self._send_budget = max(1, min(int(send_budget), 4))
        self._last_peer = ''
        self._send_not_before = {}
        self._receipt_pool = ThreadPoolExecutor(max_workers=self._active_receipt_slots,
                                                thread_name_prefix='receipt-read')
        self._late_receipt_pool = ThreadPoolExecutor(max_workers=self._passive_receipt_slots,
                                                     thread_name_prefix='receipt-late')
        self._receipt_jobs = {}
        self._receipt_next = {}
        self._passive_ttl = 86400

    def _advance(self, job, stats, *, initial=False, response=None):
        if not initial and job.future is not None:
            self._metrics.observe('model_request_ms', job.future.result()[1])
        return super()._advance(job, stats, initial=initial, response=response)

    def _process_decision(self, message, decision, stats):
        if decision and decision.get('should_reply') and decision.get('messages'):
            parts = decision['messages']
            key = (message.talker, message.message_id)
            self._state.retry_state.setdefault(key[0], {})[key[1]] = {
                'reply_parts': list(parts), 'part_index': 0}
            self._engine._pending_text[key] = parts[0]
            decision = {**decision, 'text': parts[0]}
        return super()._process_decision(message, decision, stats)

    def _task_meta(self, talker, incoming):
        return (self._state.retry_state.get(talker, {}).get(incoming)
                or self._state.passive_receipts.get(talker, {}).get(incoming) or {})

    def _receipt_id(self, talker, incoming):
        index = self._task_meta(talker, incoming).get('part_index', 0)
        # Preserve the original single-message key for compatibility. Later
        # parts use a deterministic separate namespace, never another incoming ID.
        return incoming if index == 0 else 'part:' + _hash(incoming) + ':' + str(index)

    def _entry(self, talker, incoming):
        return self._receipts.get(talker, self._receipt_id(talker, incoming))

    def _finish_part(self, key):
        meta = dict(self._task_meta(*key))
        parts, index = meta.get('reply_parts', []), meta.get('part_index', 0)
        active = self._state.has_retry(*key)
        self._state.clear_retry(*key)
        self._remove_passive(*key)
        if active and index + 1 < len(parts):
            if any(secret in parts[index + 1] for secret in self._engine._secrets):
                self._engine.forget(key)
                self._state.save()
                raise DraftDataError('后续分条内容无法核对，已停止本条回复。')
            meta.update(part_index=index + 1, reply_text=parts[index + 1],
                        next_at=time.time(), defer_code='ready', attempts=0)
            self._state.retry_state.setdefault(key[0], {})[key[1]] = meta
            self._engine.pending[key] = meta['source_key']
            self._engine._pending_text[key] = parts[index + 1]
        else:
            # A late passive echo resolves uncertainty but must not send a
            # stale remaining clause after newer conversations have continued.
            self._engine.forget(key)
        self._state.save()

    def _record_wait_reason(self, key, code):
        # A miss before the final send action is retryable, including the third
        # miss. The base implementation used to silently discard it here.
        if code in {'sidebar_target_pending', 'sidebar_overlay_pending',
                    'title_not_confirmed', 'sidebar_budget_exhausted'}:
            meta = self._state.retry_state.get(key[0], {}).get(key[1])
            if meta is not None:
                count = self._location_failures.get(key, 0) + 1
                self._location_failures[key] = count
                meta.update(defer_code=code, location_failures=count,
                            next_at=time.time() + min(10, 2 + count))
                if self._engine.pending.get(key):
                    meta['source_key'] = self._engine.pending[key]
            if self._last_wait_codes.get(key) != code:
                self._last_wait_codes[key] = code
                print('待发原因：' + _WAIT_LABELS[code] + '；保留重试，其他联系人继续。', flush=True)
            return
        return super()._record_wait_reason(key, code)

    def _before_delivery_prepare(self, message, reply_text):
        if self._receipts is None:
            return
        key = (message.talker, message.message_id)
        if self._entry(*key) is not None:
            raise SenderError('本段已经尝试发送，等待记录核对。', send_attempted=True,
                              code='receipt_already_attempted')
        # Keep the parent's read/account validation, but its receipt lookup
        # uses the root ID, which can already be confirmed for a later part.
        try:
            before = [identifier for identifier, _, _ in self._outgoing_records(
                message, from_time=int(time.time()) - 60)]
        except (DraftDataError, OSError, TraceMemoError):
            raise SenderError('回执基线暂时不可用，保留本段重试。', defer_retry=True,
                              retry_after=1, code='context_check_pending') from None
        self._account_guard()
        self._receipt_baseline = (key, before)

    def _send_guarded_reply(self, message, reply_text, stats, *, retry_attempt=0):
        if self._receipts is None:
            return PrivatePoller._send_guarded_reply(self, message, reply_text, stats,
                                                     retry_attempt=retry_attempt)
        if self._check_receipt(message, reply_text, stats):
            return
        key = (message.talker, message.message_id)
        receipt_id = self._receipt_id(*key)
        plan = dict(self._task_meta(*key))
        fingerprint = self._engine.pending.get(key)
        old_hook, sent_before = self._sender.before_commit, stats.sent
        self._receipt_baseline = None
        def commit():
            if self._receipt_baseline is None or self._receipt_baseline[0] != key:
                raise SenderError('回执基线尚未核对，未发送。', defer_retry=True,
                                  retry_after=1, code='context_check_pending')
            self._receipts.attempt(key[0], receipt_id, reply_text,
                                   self._receipt_baseline[1], time.time())
        self._sender.before_commit = commit
        try:
            PrivatePoller._send_guarded_reply(self, message, reply_text, stats,
                                             retry_attempt=0)
        finally:
            self._sender.before_commit = old_hook
            self._receipt_baseline = None
            meta = self._state.retry_state.get(key[0], {}).get(key[1])
            if meta is not None:
                # Upstream retries replace metadata; retain the whole plan.
                for field in ('reply_parts', 'part_index', 'source_key', 'suppress_remaining'):
                    if field in plan:
                        meta[field] = plan[field]
        entry = self._receipts.get(key[0], receipt_id)
        if entry is not None:
            if hasattr(self._receipts, 'finish_attempt'):
                self._receipts.finish_attempt(key[0], receipt_id, time.time())
            stats.sent = sent_before
            if fingerprint:
                self._engine.pending[key] = fingerprint
                self._engine._pending_text[key] = reply_text
            self._state.retry_state.setdefault(key[0], {}).setdefault(key[1], {}).update(plan)
            self._hold_reply(message, reply_text, code='awaiting_receipt')
            self._check_receipt(message, reply_text, stats)

    def _send_reply(self, message, reply_text, stats, *, retry_attempt=0):
        if not self._dispatching:
            # Model completion only commits the ready draft. A separate fair
            # dispatcher controls the one physical WeChat window.
            if not self._state.has_retry(message.talker, message.message_id):
                self._hold_reply(message, reply_text, code='ready')
            return
        started = time.perf_counter()
        self._metrics.increment('send_attempt')
        try:
            return super()._send_reply(message, reply_text, stats, retry_attempt=retry_attempt)
        finally:
            self._metrics.observe('send_attempt_ms', (time.perf_counter() - started) * 1000)

    def _hold_reply(self, message, text, *, code):
        key = (message.talker, message.message_id)
        now = time.time()
        previous = dict(self._state.retry_state.get(key[0], {}).get(key[1], {}))
        self._state.schedule_deferred_retry(*key, now, text, 1, **self._message_meta(message))
        meta = self._state.retry_state[key[0]][key[1]]
        for field in ('reply_parts', 'part_index', 'source_key', 'suppress_remaining'):
            if field in previous:
                meta[field] = previous[field]
        meta['defer_code'] = code
        if code == 'ready':
            meta['next_at'] = now  # New drafts have no artificial one-second wait.
        if self._engine.pending.get(key):
            meta['source_key'] = self._engine.pending[key]
        self._state.save()

    def _allowed_peer(self, talker):
        contact = self._contacts.get(talker)
        return contact is not None and self._conversation_allowed(Conversation(talker, contact['name'], False))

    def _remove_passive(self, talker, incoming):
        entries = self._state.passive_receipts.get(talker, {})
        entries.pop(incoming, None)
        if not entries:
            self._state.passive_receipts.pop(talker, None)

    def _retire_active(self, message, stats):
        key = (message.talker, message.message_id)
        entry = self._entry(*key)
        if entry is None or entry['status'] == 'confirmed':
            return
        was_active = self._state.has_retry(*key)
        self._receipts.unknown(key[0], self._receipt_id(*key))
        meta = {**self._task_meta(*key), **self._message_meta(message)}
        meta['expires_at'] = entry['attempted_at'] + self._passive_ttl
        self._state.passive_receipts.setdefault(key[0], {})[key[1]] = meta
        self._state.clear_retry(*key)
        self._engine.forget(key)
        if was_active:
            stats.delivery_unknown = getattr(stats, 'delivery_unknown', 0) + 1
            self._metrics.increment('receipt_unknown')

    def _check_receipt(self, message, reply_text, stats):
        entry = self._entry(message.talker, message.message_id)
        if entry is None:
            return False
        key = (message.talker, message.message_id)
        if entry['status'] == 'confirmed':
            self._finish_part(key)
        elif entry['status'] == 'unknown' or time.time() - entry['attempted_at'] >= self._receipt_timeout:
            self._retire_active(message, stats)
        elif self._task_meta(*key).get('defer_code') != 'awaiting_receipt':
            self._hold_reply(message, reply_text, code='awaiting_receipt')
        return True

    def _send_one_due_reply(self, talker, stats):
        if self._dispatching:
            return PrivatePoller._send_one_due_reply(self, talker, stats)
        # The parent's scan/generation pass is never allowed to drive the GUI.
        for identifier, meta in self._state.retry_entries(talker):
            if meta.get('needs_generation'):
                self._restore_legacy_incoming(talker, identifier, meta)
                return False
            if self._receipts is not None and self._entry(talker, identifier) is not None:
                self._check_receipt(self._retry_message(talker, identifier, meta),
                                    self._state.retry_text(talker, identifier), stats)
        return False

    def _receipt_targets(self, stats):
        targets = {}
        if self._receipts is None:
            return targets
        for talker, entries in list(self._state.retry_state.items()):
            if not self._allowed_peer(talker):
                continue
            for identifier, meta in list(entries.items()):
                entry = self._entry(talker, identifier)
                if entry is None:
                    continue
                message = self._retry_message(talker, identifier, meta)
                self._check_receipt(message, meta.get('reply_text', ''), stats)
                if entry['status'] != 'confirmed':
                    targets[(talker, identifier)] = message
        for talker, entries in list(self._state.passive_receipts.items()):
            for identifier, meta in list(entries.items()):
                if not self._allowed_peer(talker) or meta['expires_at'] < time.time():
                    self._remove_passive(talker, identifier)
                    continue
                targets[(talker, identifier)] = self._retry_message(talker, identifier, meta)
        # Passive queries are bounded; tombstones remain in the durable ledger.
        passive = [(meta['expires_at'], talker, identifier) for talker, entries in self._state.passive_receipts.items()
                   for identifier, meta in entries.items()]
        for _, talker, identifier in sorted(passive)[:-512]:
            self._remove_passive(talker, identifier)
            targets.pop((talker, identifier), None)
        return targets

    def _read_receipt(self, message, *, from_time, to_time, active):
        reader = getattr(self._engine.client, 'raw_receipt_chatlog', None)
        if callable(reader):
            reader = partial(reader, timeout=1.5 if active else 2.5)
            return self._outgoing_records(message, from_time=from_time, to_time=to_time, raw_reader=reader)
        return self._outgoing_records(message, from_time=from_time, to_time=to_time)

    def _receipt_progress(self, stats):
        targets = self._receipt_targets(stats)
        for key in list(self._receipt_next):
            if key not in targets:
                self._receipt_next.pop(key, None)
        for key, job in list(self._receipt_jobs.items()):
            if key not in targets:
                job.discard = True
                job.future.cancel()
            if not job.future.done():
                # A canceled running request still occupies its physical slot.
                continue
            self._receipt_jobs.pop(key)
            if job.discard:
                continue
            self._account_guard()
            if not self._allowed_peer(key[0]):
                continue
            if self._receipt_id(*key) != job.receipt_id:
                continue
            entry = self._entry(*key)
            if (entry is None or entry['status'] == 'confirmed'
                    or entry['attempted_at'] != job.attempted_at):
                continue
            try:
                records = job.future.result()
            except Exception:
                self._receipt_next[key] = time.time() + 2
                continue  # Pure read worker; no account checks or state writes.
            before = set(entry['before_ids'])
            candidates = {identifier for identifier, stamp, text in records
                if identifier not in before and math.floor(entry['attempted_at']) <= stamp <= entry.get('finished_at', entry['attempted_at'] + 2) + 2
                and isinstance(text, str) and _hash(text) == entry['reply_hash']}
            matches = candidates - self._receipts.used_echoes(candidates)
            if len(matches) == 1:
                self._receipts.confirm(key[0], job.receipt_id, next(iter(matches)))
                self._finish_part(key)
                self._receipt_next.pop(key, None)
                stats.sent += 1
                self._metrics.increment('receipt_confirmed')
                if entry['status'] == 'unknown':
                    stats.late_confirmations = getattr(stats, 'late_confirmations', 0) + 1
                    self._metrics.increment('receipt_late_confirmed')
            else:
                self._receipt_next[key] = time.time() + (5 if entry['status'] == 'unknown' else .5)
        targets = self._receipt_targets(stats)
        free = {True: self._active_receipt_slots, False: self._passive_receipt_slots}
        for job in self._receipt_jobs.values():
            free[job.active] -= 1
        # Late reconciliation cannot borrow the current-reply slots. Start the
        # oldest due probe in each lane before another probe from that lane.
        now = time.time()
        for key, message in sorted(targets.items(), key=lambda item: (
                not self._state.has_retry(*item[0]), self._receipt_next.get(item[0], 0))):
            active = self._state.has_retry(*key)
            if not free[active] or key in self._receipt_jobs or now < self._receipt_next.get(key, 0):
                continue
            entry = self._entry(*key)
            if entry is None or entry['status'] == 'confirmed':
                continue
            pool = self._receipt_pool if active else self._late_receipt_pool
            future = pool.submit(self._read_receipt, message, active=active,
                                 from_time=math.floor(entry['attempted_at']) - 2,
                                 to_time=math.ceil(entry.get('finished_at', entry['attempted_at'] + 2) + 2))
            self._receipt_jobs[key] = _ReceiptProbe(future, self._receipt_id(*key), entry['attempted_at'], active)
            free[active] -= 1

    def _dispatch_ready(self, stats):
        ready = []
        for talker, entries in self._state.retry_state.items():
            if not entries or not self._allowed_peer(talker) or time.time() < self._send_not_before.get(talker, 0):
                continue
            identifier, meta = min(entries.items(), key=lambda pair: (pair[1].get('message_timestamp', 0), pair[0]))
            if meta.get('needs_generation') or not self._state.retry_ready(talker, identifier, time.time()):
                continue
            if self._receipts is None or self._entry(talker, identifier) is None:
                ready.append(talker)
        ready.sort()
        if ready:
            index = next((i for i, talker in enumerate(ready) if talker > self._last_peer), 0)
            ready = ready[index:] + ready[:index]
        for talker in ready[:self._send_budget]:
            self._account_guard()
            self._last_peer = talker
            self._dispatching = True
            try:
                PrivatePoller._send_one_due_reply(self, talker, stats)
            finally:
                self._dispatching = False
            code = getattr(self._sender, 'last_error_code', '')
            if code == 'sidebar_scan_progress' and hasattr(self, '_progress_retry_pause'):
                self._send_not_before[talker] = time.time() + self._progress_retry_pause
            elif code.startswith('sidebar_') or code == 'title_not_confirmed':
                self._send_not_before[talker] = time.time() + 2
            else:
                self._send_not_before.pop(talker, None)

    def tick(self):
        started = time.perf_counter()
        stats = super().tick()
        try:
            self._receipt_progress(stats)
            self._dispatch_ready(stats)
            self._receipt_progress(stats)
            return stats
        finally:
            self._state.save()
            self._account_guard()
            stats.tick_ms = max(0, round((time.perf_counter() - started) * 1000))
            self._metrics.observe('tick_ms', stats.tick_ms)
            self._metrics.save_if_due()

    def clear_delivery_cache(self):
        if self._receipts is not None:
            for talker, entries in self._state.retry_state.items():
                for identifier in entries:
                    if self._entry(talker, identifier) is not None:
                        self._receipts.unknown(talker, self._receipt_id(talker, identifier))
        for job in self._receipt_jobs.values():
            job.discard = True
            job.future.cancel()
        self._receipt_next.clear()
        self._state.passive_receipts.clear()
        self._send_not_before.clear()
        super().clear_delivery_cache()
        invalidate = getattr(self._sender, 'invalidate_navigation_cache', None)
        if callable(invalidate):
            invalidate()

    def close(self):
        if self._closed:
            return
        for job in self._receipt_jobs.values():
            job.future.cancel()
        self._receipt_jobs.clear()
        self._receipt_pool.shutdown(wait=False, cancel_futures=True)
        self._late_receipt_pool.shutdown(wait=False, cancel_futures=True)
        try:
            super().close()
        finally:
            if self._receipts is not None and hasattr(self._receipts, 'close'):
                self._receipts.close()
            self._metrics.close()
