"""Experimental D/E pipeline; no network or GUI work at import time.

Experimental extensions inspired by session isolation and receipt-driven
delivery in the linked research report, extending the bundled MIT poller.
Existing upstream license files and source attribution remain in the bundle.
Immutable model requests and one local fact dialog can run concurrently.
Policy, context, state mutations and the one GUI sender stay on the caller's thread.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import time

from bot_adapter import OwnerFactRequest, PrivatePoller, _plain_text, _CREDENTIAL
from draft_data import DraftDataError, _record_key, _source_id, _timestamp
from core.llm_openai import LLMConfigError
from macos.tracememo_poller import Conversation, PollState, TickStats, TraceMemoError, Poller
from macos.wechat_sender import SenderError


def _hash(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _atomic_json(path, payload, *, serialized=None):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = path.with_suffix(path.suffix + '.tmp')
    # Opening with a restricted mode also protects a new file before rename.
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            if serialized is None:
                json.dump(payload, stream, ensure_ascii=False, indent=2, allow_nan=False)
            else:
                stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


class PipelineState(PollState):
    """Claimed generation IDs and ready replies share one durable commit."""

    def __init__(self, path):
        super().__init__(path)
        self.generation_state = {}
        self.passive_receipts = {}
        if self._path.exists():
            try:
                data = json.loads(self._path.read_text())
                pending = data.get('generation_state', {})
                if not isinstance(pending, dict):
                    raise ValueError()
                for talker, entries in pending.items():
                    if not isinstance(talker, str) or not isinstance(entries, dict):
                        raise ValueError()
                    for identifier, meta in entries.items():
                        if (not isinstance(identifier, str) or not isinstance(meta, dict)
                                or type(meta.get('message_timestamp')) not in (int, float)
                                or not math.isfinite(meta['message_timestamp'])
                                or meta['message_timestamp'] <= 0):
                            raise ValueError()
                self.generation_state = pending
                for entries in self.retry_state.values():
                    for meta in entries.values():
                        if 'reply_parts' not in meta:
                            continue
                        parts, index = meta['reply_parts'], meta.get('part_index')
                        if (not isinstance(parts, list) or not 1 <= len(parts) <= 3
                                or any(not isinstance(part, str) or not part or not _plain_text(part, 4000)
                                       for part in parts)
                                or len(set(parts)) != len(parts)
                                or type(index) is not int or not 0 <= index < len(parts)
                                or not isinstance(meta.get('source_key'), str)
                                or len(meta['source_key']) != 64
                                or meta.get('reply_text') != parts[index]
                                or _CREDENTIAL.search(''.join(parts))
                                or _CREDENTIAL.search(' '.join(parts))):
                            raise ValueError()
                passive = data.get('passive_receipts', {})
                if not isinstance(passive, dict):
                    raise ValueError()
                for talker, entries in passive.items():
                    if not isinstance(talker, str) or not isinstance(entries, dict):
                        raise ValueError()
                    for identifier, meta in entries.items():
                        if (not isinstance(identifier, str) or not isinstance(meta, dict)
                                or type(meta.get('message_timestamp')) not in (int, float)
                                or type(meta.get('expires_at')) not in (int, float)
                                or not math.isfinite(meta['expires_at'])):
                            raise ValueError()
                self.passive_receipts = passive
            except (OSError, ValueError, TypeError, AttributeError):
                raise DraftDataError('实验版任务记录无法核对，未启动发送。') from None

    def save(self, now=None):
        if now is not None:
            self.last_polled_at = now
        _atomic_json(self._path, {
            'last_polled_at': self.last_polled_at,
            'ready_talkers': sorted(self.ready_talkers),
            'seen_ids': self.seen_ids,
            'retry_state': self.retry_state,
            'generation_state': self.generation_state,
            'passive_receipts': self.passive_receipts,
        })


class LegacyReceiptLedger:
    """Account-scoped attempt tombstones; stores hashes, not message bodies.

    An attempt is committed to disk BEFORE the final send action. A crash or
    unknown result can therefore never silently turn it into a fresh send.
    A local DB echo proves presence in that account's outgoing history, not
    delivery to the recipient's device or that the recipient read the message.
    """

    def __init__(self, path, *, account_id):
        if not isinstance(account_id, str) or not account_id.strip():
            raise ValueError('Account identity is required')
        self.path, self.account_id = Path(path), account_id
        self.scope = _hash(account_id)
        self._entries = {}
        if self.path.exists():
            try:
                data = json.loads(self.path.read_text())
                if data.get('version') != 1 or data.get('scope') != self.scope:
                    raise ValueError()
                entries = data['entries']
                if not isinstance(entries, dict):
                    raise ValueError()
                for key, value in entries.items():
                    if (not isinstance(key, str) or len(key) != 64 or not isinstance(value, dict)
                            or value.get('status') not in {'attempted', 'confirmed', 'unknown'}
                            or not isinstance(value.get('reply_hash'), str)
                            or len(value['reply_hash']) != 64
                            or type(value.get('attempted_at')) not in (int, float)
                            or not math.isfinite(value['attempted_at'])
                            or not isinstance(value.get('before_ids'), list)
                            or not all(isinstance(x, str) and len(x) == 64 for x in value['before_ids'])
                            or (value['status'] == 'confirmed' and not isinstance(value.get('echo_id'), str))):
                        raise ValueError()
                self._entries = entries
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                raise DraftDataError('发送回执记录损坏或账号不一致，未启动发送。') from None

    def _key(self, talker, incoming):
        return _hash(json.dumps([self.scope, talker, incoming], ensure_ascii=False))

    def get(self, talker, incoming):
        value = self._entries.get(self._key(talker, incoming))
        return dict(value) if value is not None else None

    def _persist(self, entries):
        _atomic_json(self.path, {'version': 1, 'scope': self.scope, 'entries': entries})
        self._entries = entries

    def attempt(self, talker, incoming, reply, before_ids, now):
        key = self._key(talker, incoming)
        if key in self._entries:
            raise SenderError('本条已有发送尝试，等待回执，不重复点击发送。',
                              send_attempted=True, code='receipt_already_attempted')
        entry = {'status': 'attempted', 'reply_hash': _hash(reply),
                 'before_ids': sorted(set(before_ids)), 'attempted_at': now}
        self._persist({**self._entries, key: entry})

    def used_echoes(self, candidates=None):
        used = {entry['echo_id'] for entry in self._entries.values()
                if entry['status'] == 'confirmed'}
        return used if candidates is None else used.intersection(candidates)

    def confirm(self, talker, incoming, echo_id):
        key = self._key(talker, incoming)
        entry = {**self._entries[key], 'status': 'confirmed', 'echo_id': echo_id, 'before_ids': []}
        self._persist({**self._entries, key: entry})

    def unknown(self, talker, incoming):
        key = self._key(talker, incoming)
        self._persist({**self._entries, key: {**self._entries[key], 'status': 'unknown'}})


@dataclass
class _Generation:
    message: object
    steps: object
    future: object = None
    prompt_chars: int = 0
    request_started: float = 0
    owner_request: OwnerFactRequest | None = None
    owner_wait_started: float = 0
    prompt_version: str = ""


class ExperimentalPoller(PrivatePoller):
    """Bounded model concurrency, one active task per peer, one GUI sender."""

    _owner_queue_limit = 8
    _owner_queue_timeout = 60.0

    def __init__(self, *args, generation_workers=4, receipt_store=None, **kwargs):
        super().__init__(*args, **kwargs)
        if not isinstance(self._state, PipelineState):
            raise ValueError('ExperimentalPoller requires PipelineState')
        if receipt_store is not None and not hasattr(self._sender, 'before_commit'):
            raise ValueError('A final-action receipt hook is required')
        self._generation_workers = max(1, min(int(generation_workers), 8))
        self._pool = ThreadPoolExecutor(max_workers=self._generation_workers,
                                        thread_name_prefix='reply-model')
        self._owner_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='owner-fact')
        self._owner_active = None
        self._jobs = {}
        self._read_pool = ThreadPoolExecutor(max_workers=self._fetch_workers,
                                            thread_name_prefix='reply-read')
        self._read_jobs = {}
        self._read_waiting = {}
        self._receipts = receipt_store
        self._closed = False
        self._receipt_timeout = 30.0
        self._receipt_baseline = None

    @staticmethod
    def _message_meta(message):
        return {'message_timestamp': message.timestamp, 'chat_name': message.chat_name,
                'sender_name': message.sender_name, 'is_group': False}

    def _claim_batch(self, messages):
        for message in messages:
            self._state.generation_state.setdefault(message.talker, {})[message.message_id] = self._message_meta(message)
        super()._claim_batch(messages)

    def _remove_generation(self, message):
        entries = self._state.generation_state.get(message.talker, {})
        entries.pop(message.message_id, None)
        if not entries:
            self._state.generation_state.pop(message.talker, None)

    def _process_decision(self, message, decision, stats):
        # Persist the ready reply before handing control to a GUI operation.
        if not (decision and decision.get('retry_incoming')):
            if decision and decision.get('should_reply'):
                self._hold_reply(message, decision['text'], code='ready')
                learning = getattr(self._engine, '_learning', None)
                if learning is not None:
                    try:
                        # The policy can change while a different peer's model
                        # request is running. Attribute this result to the
                        # immutable request captured when its job was submitted.
                        learning.record_candidate(message, decision,
                            prompt_version=decision.get('_prompt_version') or 'runtime-fixed',
                            context=getattr(self._engine, 'review_context', {}).get(message.talker, ''))
                    except (OSError, ValueError, TypeError, RuntimeError):
                        pass
            self._remove_generation(message)
            self._state.save()
        super()._process_decision(message, decision, stats)

    def _hold_reply(self, message, text, *, code):
        key = (message.talker, message.message_id)
        self._state.schedule_deferred_retry(*key, time.time(), text, 1, **self._message_meta(message))
        meta = self._state.retry_state[key[0]][key[1]]
        meta['defer_code'] = code
        fingerprint = self._engine.pending.get(key)
        if fingerprint:
            meta['source_key'] = fingerprint
        self._state.save()

    def prepare(self):
        result = super().prepare()
        for talker, entries in list(self._state.generation_state.items()):
            if talker not in self._contacts:
                self._state.generation_state.pop(talker, None)
                continue
            for identifier, meta in entries.items():
                if self._state.has_retry(talker, identifier):
                    continue
                try:
                    _, original = self._engine._window(self._contacts[talker],
                        self._retry_message(talker, identifier, meta))
                except DraftDataError:
                    # Keep a durable needs-generation row; retry its read later.
                    self._state.retry_state.setdefault(talker, {})[identifier] = {
                        **meta, 'needs_generation': True, 'next_at': time.time() + 1}
                    continue
                self._incoming_retry.setdefault(talker, {})[identifier] = original
                self._observed_ids[talker].add(identifier)
        self._state.save()
        return result

    def _refresh_contacts(self):
        result = super()._refresh_contacts()
        # The superclass runs this during construction/prepare as well.
        jobs = getattr(self, '_jobs', {})
        def allowed(talker):
            contact = self._contacts.get(talker)
            return contact is not None and self._conversation_allowed(Conversation(talker, contact['name'], False))
        for talker, job in list(jobs.items()):
            if not allowed(talker):
                self._cancel_job(talker)
        for talker in list(self._state.generation_state):
            if not allowed(talker):
                self._state.generation_state.pop(talker, None)
        for talker, future in list(getattr(self, '_read_jobs', {}).items()):
            if not allowed(talker):
                future.cancel()
                self._read_jobs.pop(talker, None)
        for talker in list(getattr(self, '_read_waiting', {})):
            if not allowed(talker):
                self._read_waiting.pop(talker, None)
        return result

    def _read_progress(self, conversations, now, stats):
        """A slow read must not be a barrier for other peers or model results."""
        def consume():
            for talker, future in list(self._read_jobs.items()):
                if not future.done():
                    continue
                self._read_jobs.pop(talker, None)
                try:
                    result, duration = future.result()
                except Exception:
                    stats.errors += 1  # A pure read failure is isolated to this peer.
                    continue
                conversation, messages, error = result
                stats.conversations_scanned += 1
                self._scan_read_ms += duration
                metrics = getattr(self, '_metrics', None)
                if metrics is not None:
                    metrics.observe('read_request_ms', duration)
                self._scan_jobs_completed += 1
                if self._scan_jobs_completed == 1:
                    self._scan_first_result_ms = duration
                if error is not None:
                    stats.errors += 1
                    continue
                if not self._conversation_allowed(conversation):
                    continue
                observer = getattr(self, '_on_read_snapshot', None)
                if observer is not None:
                    observer(conversation, messages or [])
                self._state.ready_talkers.add(talker)
                by_id = {message.message_id: message for message in messages or []}
                by_id.update(self._incoming_retry.get(talker, {}))
                fresh = self._new_messages_for_conversation(list(by_id.values()), self._state.last_polled_at, stats)
                if fresh:
                    self._incoming_retry.setdefault(talker, {}).update({message.message_id: message for message in fresh})
                    self._claim_batch(fresh)
        self._scan_first_result_ms = self._scan_read_ms = self._scan_jobs_completed = 0
        consume()
        for conversation in conversations:
            if conversation.talker not in self._read_jobs:
                self._read_waiting.setdefault(conversation.talker, conversation)
        while self._read_waiting and len(self._read_jobs) < self._fetch_workers:
            talker = next(iter(self._read_waiting))
            conversation = self._read_waiting.pop(talker)
            def fetch(conversation=conversation):
                before = time.perf_counter()
                # Only the parent's read adapter runs in a worker. Merge retry
                # dictionaries on the poller thread after completion instead.
                result = Poller._fetch_conversation(self, (conversation, int(now - 86400), int(now)))
                return result, max(0, round((time.perf_counter() - before) * 1000))
            self._read_jobs[talker] = self._read_pool.submit(fetch)
        consume()

    def _cancel_job(self, talker):
        job = self._jobs.pop(talker, None)
        if job is not None:
            if job.future is not None:
                job.future.cancel()
            job.steps.close()
            self._engine._handled.pop((talker, job.message.message_id), None)

    def recover_read_contention(self):
        """Keep incoming work when a transient guard closes its generator.

        Live model futures, queued replies and attempted receipts are retained.
        Closed generators must rebuild from fresh context; they cannot resume.
        """
        for talker, job in list(self._jobs.items()):
            if hasattr(job.steps, 'gi_frame') and job.steps.gi_frame is None:
                key = (job.message.talker, job.message.message_id)
                self._cancel_job(talker)
                self._engine.forget(key)
                self._generation_retry_at[key] = time.time() + 0.5

    def _submit(self, job, prompt):
        runtime = self._engine._runtime_prompt
        fingerprint = (getattr(prompt, 'policy_fingerprint', '')
                       or getattr(runtime, 'policy_fingerprint', '') or _hash(str(prompt)))
        version = getattr(prompt, 'policy_version', None) or getattr(runtime, 'version', 'V30')
        job.prompt_version = version + '-' + fingerprint
        def post():
            started = time.perf_counter()
            return self._engine.post_reply(prompt), round((time.perf_counter() - started) * 1000)
        job.prompt_chars, job.request_started = len(prompt), time.perf_counter()
        job.owner_request = None
        job.future = self._pool.submit(post)

    def _model_jobs(self):
        return sum(job.owner_request is None for job in self._jobs.values())

    def _advance(self, job, stats, *, initial=False, response=None):
        try:
            request = next(job.steps) if initial else job.steps.send(response)
        except StopIteration as finished:
            self._jobs.pop(job.message.talker, None)
            decision = finished.value
            if isinstance(decision, dict) and decision.get('should_reply'):
                decision = {**decision, '_prompt_version': job.prompt_version}
            self._process_decision(job.message, decision, stats)
            return
        if isinstance(request, OwnerFactRequest):
            waiting = len(self._jobs) - self._model_jobs()
            if waiting >= self._owner_queue_limit:
                print('本机事实核实队列已满，本条没有发送。', flush=True)
                job.future = None
                self._advance(job, stats, response=None)
                return
            job.owner_request = request
            job.owner_wait_started = time.monotonic()
            job.future = None
            return
        self._submit(job, request)

    def _cancel_stale_owner_job(self, talker):
        self._cancel_job(talker)
        stale = getattr(self, '_stale_jobs', None)
        if stale is not None:
            stale.discard(talker)

    def _owner_request_current(self, job, stats):
        """Recheck the task before showing a question or using its answer."""
        self._account_guard()
        message = job.message
        talker = message.talker
        contact = self._contacts.get(talker)
        conversation = Conversation(talker, contact['name'], False) if contact else None
        if (conversation is None or not self._conversation_allowed(conversation)
                or not self._message_selected(message)):
            self._cancel_job(talker)
            return False
        outcome, outgoing = 'current', None
        try:
            window, _ = self._engine._window(contact, message)
            if window.latest_key != job.owner_request.source_key:
                raise DraftDataError('本机核实任务对应的来信已变化。')
            freshness = getattr(self, '_freshness', None)
            if freshness is not None:
                outcome, outgoing = freshness((talker, message.message_id))
        except DraftDataError:
            outcome = 'unverified'
        finally:
            self._account_guard()
        if not self._conversation_allowed(conversation) or not self._message_selected(message):
            self._cancel_job(talker)
            return False
        if outcome == 'manual':
            self._takeover(talker, outgoing)
        elif outcome == 'newer':
            self._cancel_stale_owner_job(talker)
        elif outcome == 'unverified':
            job.future = None
            self._advance(job, stats, response=None)
        return outcome == 'current'

    def _drain_owner_requests(self, stats):
        # Retain the actual worker future after cancelling its peer. A running
        # dialog cannot be cancelled by Future.cancel(), and must stay alone.
        if self._owner_active is not None and self._owner_active.done():
            self._owner_active = None
        stale = getattr(self, '_stale_jobs', ())
        for talker, job in list(self._jobs.items()):
            if job.owner_request is None:
                continue
            if talker in stale:
                self._cancel_stale_owner_job(talker)
                continue
            future = job.future
            if future is None:
                if time.monotonic() - job.owner_wait_started >= self._owner_queue_timeout:
                    self._advance(job, stats, response=None)
                elif self._owner_active is None and self._owner_request_current(job, stats):
                    job.future = self._owner_pool.submit(self._engine.request_owner_fact,
                                                         job.owner_request)
                    self._owner_active = job.future
                continue
            if not future.done():
                continue
            try:
                answer = future.result()
            except Exception:
                # A callback failure is local to this peer; never expose the
                # question, answer or error detail to the chat or diagnostics.
                stats.errors += 1
                answer = None
            if answer is not None and self._model_jobs() >= self._generation_workers:
                continue
            if self._owner_request_current(job, stats):
                # The inherited _advance records a model future's latency.
                # This future returned a local answer, not a timed model result.
                job.future = None
                self._advance(job, stats, response=answer)

    def _drain_generations(self, stats):
        for talker, job in list(self._jobs.items()):
            if job.owner_request is not None or job.future is None or not job.future.done():
                continue
            self._account_guard()
            if talker not in self._contacts or not self._message_selected(job.message):
                self._cancel_job(talker)
                continue
            self._engine._timings['model_calls'] += 1
            self._engine._timings['prompt_chars'] += job.prompt_chars
            try:
                response, elapsed = job.future.result()
            except LLMConfigError as error:
                self._cancel_job(talker)
                if error.status_code in {401, 402, 403, 404}:
                    raise
                self._generation_retry_at[(talker, job.message.message_id)] = time.time() + 2
                stats.errors += 1
                continue
            except Exception:
                # Only the pure network future is inside this handler. Account,
                # scope, state commits and generator checks must propagate.
                self._cancel_job(talker)
                self._generation_retry_at[(talker, job.message.message_id)] = time.time() + 2
                stats.errors += 1
                continue
            self._engine._timings['model_ms'] += max(0, elapsed)
            self._advance(job, stats, response=response)
        self._drain_owner_requests(stats)

    def tick(self):
        if self._closed:
            raise RuntimeError('Experimental poller is closed')
        started, now = time.perf_counter(), time.time()
        stats = TickStats()
        self._account_guard()
        self._refresh_contacts()
        self._account_guard()
        if self._skip_startup_history:
            self._trace_memo.establish_baseline()
            self._skip_startup_history = False
        try:
            self._drain_generations(stats)
            # Reconcile attempts without sleeping for the database to catch up.
            served = set()
            for talker in sorted(self._state.retry_state):
                if self._send_one_due_reply(talker, stats):
                    served.add(talker)
                if len(served) >= 4:
                    break
            conversations = [c for c in self._trace_memo.recent_conversations()
                             if self._conversation_allowed(c)]
            self._read_progress(conversations, now, stats)
            self._state.save(now)
            self._drain_generations(stats)
            peers = sorted(set(self._incoming_retry) | set(self._state.retry_state))
            if peers:
                offset = self._work_cursor % len(peers)
                peers = peers[offset:] + peers[:offset]
                self._work_cursor = (offset + 1) % len(peers)
            for talker in peers:
                if talker in served or talker in self._jobs or talker not in self._contacts:
                    continue
                self._account_guard()
                if self._state.retry_entries(talker):
                    self._send_one_due_reply(talker, stats)
                    continue
                if self._model_jobs() >= self._generation_workers:
                    continue
                messages = self._incoming_retry.get(talker, {})
                if not messages:
                    continue
                selector = getattr(self, '_next_generation_message', None)
                message = (selector(talker, messages) if selector is not None else
                           min(messages.values(), key=lambda item: (item.timestamp, item.message_id)))
                if message is None:
                    continue
                key = (talker, message.message_id)
                if time.time() < self._generation_retry_at.get(key, 0):
                    continue
                if not self._message_selected(message):
                    self._process_decision(message, self._engine._skip(), stats)
                    continue
                job = _Generation(message, self._engine.draft_steps(message))
                self._jobs[talker] = job
                self._advance(job, stats, initial=True)
            self._drain_generations(stats)
            stats.detected_peers = sum(bool(entries) for entries in self._incoming_retry.values())
            stats.monitor_total = self._trace_memo.monitor_total
            stats.monitor_scanned = self._trace_memo.monitor_scanned
            stats.baseline_errors = self._trace_memo.baseline_errors
            stats.scan_first_result_ms = self._scan_first_result_ms
            stats.scan_read_ms = self._scan_read_ms
            stats.scan_jobs_completed = self._scan_jobs_completed
            stats.generating = self._model_jobs()
            stats.waiting_owner = len(self._jobs) - stats.generating
            return stats
        finally:
            if self._active_fetch is not None:
                self._active_fetch.close()
                self._active_fetch = None
            self._state.save(now)
            self._account_guard()
            stats.tick_ms = max(0, round((time.perf_counter() - started) * 1000))

    def _outgoing_records(self, message, *, from_time=None, to_time=None, raw_reader=None):
        now = time.time()
        read = self._engine.client.raw_chatlog if raw_reader is None else raw_reader
        records = read(
            Conversation(message.talker, message.chat_name, False),
            int(now - 3600) if from_time is None else from_time,
            int(now + 2) if to_time is None else to_time)
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise DraftDataError('发送回执数据暂时无法核对。')
        allowed_ids = {None, '', message.talker, hashlib.md5(message.talker.encode()).hexdigest()}
        if any(not isinstance(row.get('sessionId'), (str, type(None)))
               or row.get('sessionId') not in allowed_ids for row in records):
            raise DraftDataError('发送回执的会话身份无法核对。')
        result = []
        for row in records:
            if row.get('isSender') is not True:
                continue
            if row.get('senderId') != self._receipts.account_id:
                raise DraftDataError('发送回执的本人身份无法核对。')
            if not _source_id(row):
                continue  # A content/time-only fingerprint cannot prove a new send.
            stamp = _timestamp(row)
            text = row.get('content') if row.get('type') in (1, '1') else None
            result.append((_record_key(message.talker, row, stamp), stamp, text))
        return result

    def _check_receipt(self, message, reply_text, stats):
        entry = self._receipts.get(message.talker, message.message_id)
        if entry is None:
            return False
        if entry['status'] == 'confirmed':
            self._state.clear_retry(message.talker, message.message_id)
            self._engine.forget((message.talker, message.message_id))
            return True
        try:
            records = self._outgoing_records(message)
        except (DraftDataError, OSError, TraceMemoError):
            records = []
        used, before = self._receipts.used_echoes(), set(entry['before_ids'])
        matches = {identifier for identifier, stamp, text in records
                   if identifier not in before and identifier not in used
                   and math.floor(entry['attempted_at']) <= stamp <= time.time() + 2
                   and isinstance(text, str) and _hash(text) == entry['reply_hash']}
        if len(matches) == 1:
            self._account_guard()
            self._receipts.confirm(message.talker, message.message_id, next(iter(matches)))
            self._state.clear_retry(message.talker, message.message_id)
            self._engine.forget((message.talker, message.message_id))
            stats.sent += 1
        elif entry['status'] == 'unknown' or time.time() - entry['attempted_at'] >= self._receipt_timeout:
            self._receipts.unknown(message.talker, message.message_id)
            self._state.clear_retry(message.talker, message.message_id)
            self._engine.forget((message.talker, message.message_id))
            stats.delivery_unknown = getattr(stats, 'delivery_unknown', 0) + 1
        else:
            self._hold_reply(message, reply_text, code='awaiting_receipt')
        self._state.save()
        return True

    def _send_one_due_reply(self, talker, stats):
        entries = sorted(self._state.retry_entries(talker),
                         key=lambda item: (item[1].get('message_timestamp', 0), item[0]))
        if entries and talker in self._contacts and self._receipts is not None:
            identifier, meta = entries[0]
            if self._receipts.get(talker, identifier) is not None:
                self._check_receipt(self._retry_message(talker, identifier, meta),
                                    self._state.retry_text(talker, identifier), stats)
                return True
        return super()._send_one_due_reply(talker, stats)

    def _send_guarded_reply(self, message, reply_text, stats, *, retry_attempt=0):
        if self._receipts is None:
            return super()._send_guarded_reply(message, reply_text, stats, retry_attempt=retry_attempt)
        if self._check_receipt(message, reply_text, stats):
            return
        old_hook, sent_before = self._sender.before_commit, stats.sent
        key = (message.talker, message.message_id)
        fingerprint = self._engine.pending.get(key)
        self._receipt_baseline = None
        def commit():
            # No network or context read may follow the sender's final title /
            # foreground proof. The baseline was read by before_send, earlier.
            if self._receipt_baseline is None or self._receipt_baseline[0] != key:
                raise SenderError('发送回执基线未核对，本次未发送。',
                                  defer_retry=True, code='context_check_pending', retry_after=1)
            self._receipts.attempt(*key, reply_text, self._receipt_baseline[1], time.time())
        self._sender.before_commit = commit
        try:
            super()._send_guarded_reply(message, reply_text, stats, retry_attempt=retry_attempt)
        finally:
            self._sender.before_commit = old_hook
            self._receipt_baseline = None
        entry = self._receipts.get(*key)
        if entry is not None:
            # A successful key press is not yet an observed outgoing DB row.
            stats.sent = sent_before
            if fingerprint:
                self._engine.pending[key] = fingerprint
                self._engine._pending_text[key] = reply_text
            self._hold_reply(message, reply_text, code='awaiting_receipt')
            self._check_receipt(message, reply_text, stats)

    def _before_delivery_prepare(self, message, reply_text):
        if self._receipts is None:
            return
        key = (message.talker, message.message_id)
        if self._receipts.get(*key) is not None:
            raise SenderError('本条已尝试发送，不再尝试第二次发送动作。',
                              send_attempted=True, code='receipt_already_attempted')
        try:
            before = [identifier for identifier, _, _ in self._outgoing_records(message)]
        except (DraftDataError, OSError, TraceMemoError):
            raise SenderError('发送回执基线暂时无法核对，保留待发。',
                              defer_retry=True, retry_after=1, code='context_check_pending') from None
        self._account_guard()
        self._receipt_baseline = (key, before)

    def clear_delivery_cache(self):
        for talker in list(self._jobs):
            self._cancel_job(talker)
        if self._receipts is not None:
            for talker, entries in self._state.retry_state.items():
                for identifier in entries:
                    entry = self._receipts.get(talker, identifier)
                    if entry is not None and entry['status'] == 'attempted':
                        self._receipts.unknown(talker, identifier)
        self._state.generation_state.clear()
        super().clear_delivery_cache()
        # Source timestamps have only second precision. Known pending IDs were
        # just marked seen; allow genuinely new IDs in the remainder of this
        # same second rather than losing them behind a fractional-time cutoff.
        self._discard_before = math.floor(self._discard_before) - .000001

    def pending_reason_summary(self):
        parts = [super().pending_reason_summary()]
        generating = self._model_jobs()
        if generating:
            parts.append(f'并行生成 {generating} 人')
        if len(self._jobs) > generating:
            parts.append(f'等待本人核实 {len(self._jobs) - generating} 人')
        waiting = sum(meta.get('defer_code') == 'awaiting_receipt'
                      for entries in self._state.retry_state.values() for meta in entries.values())
        if waiting:
            parts.append(f'已尝试发送，核对回执 {waiting} 条')
        return '；'.join(part for part in parts if part)

    def close(self):
        if self._closed:
            return
        self._closed = True
        for talker in list(self._jobs):
            self._cancel_job(talker)
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._owner_pool.shutdown(wait=False, cancel_futures=True)
        for future in self._read_jobs.values():
            future.cancel()
        self._read_jobs.clear()
        self._read_pool.shutdown(wait=False, cancel_futures=True)
        self._state.save()


from receipt_store import SQLiteReceiptLedger as ReceiptLedger
