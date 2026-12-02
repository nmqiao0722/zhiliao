"""Bounded local timings/counters; schema cannot hold names or message text."""
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import time

_STAGES = {'read_request_ms', 'model_request_ms', 'send_attempt_ms', 'tick_ms',
           'detected_to_ready_ms', 'ready_to_complete_ms', 'detected_to_complete_ms',
           'attempt_to_receipt_ms', 'window_locate_ms', 'editor_prepare_ms', 'final_snapshot_ms',
           'detected_to_first_receipt_ms', 'between_parts_ms'}
_COUNTERS = {'sidebar_fast_hit', 'sidebar_fast_rejected', 'sidebar_fallback',
             'receipt_confirmed', 'receipt_late_confirmed', 'receipt_unknown', 'send_attempt',
             'messages_coalesced', 'stale_reply_cancelled', 'stale_generation_discarded',
             'manual_takeover', 'idle_window_closed', 'idle_window_preserved'}


class PerformanceMetrics:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else None
        self.samples = defaultdict(lambda: deque(maxlen=512))
        self.counters = defaultdict(int)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='metrics-save')
        self._future = None
        self._next_save = 0

    def observe(self, stage, value):
        if stage not in _STAGES or type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError('Unsupported metric')
        self.samples[stage].append(round(value, 3))

    def increment(self, name, amount=1):
        if name not in _COUNTERS or type(amount) is not int or not 1 <= amount <= 10000:
            raise ValueError('Unsupported counter')
        self.counters[name] += amount

    def snapshot(self):
        result = {}
        for stage, values in self.samples.items():
            values = sorted(values)
            if values:
                result[stage] = {'samples': len(values), 'p50_ms': values[math.ceil(len(values) * .5) - 1],
                                 'p95_ms': values[math.ceil(len(values) * .95) - 1], 'max_ms': values[-1]}
        return {'version': 1, 'stages': result, 'counters': dict(self.counters)}

    def save_if_due(self, *, force=False):
        if self.path is None or (not force and time.monotonic() < self._next_save):
            return
        if self._future is not None and not self._future.done():
            return
        self._next_save = time.monotonic() + 5
        payload, path = self.snapshot(), self.path
        def write():
            path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            temporary = path.with_suffix('.tmp')
            with temporary.open('w', encoding='utf-8') as stream:
                temporary.chmod(0o600)
                json.dump(payload, stream, ensure_ascii=False, allow_nan=False)
            temporary.replace(path)
        self._future = self._pool.submit(write)

    def close(self):
        # Metrics are optional; a failed/slow writer never blocks sending.
        self.save_if_due(force=True)
        self._pool.shutdown(wait=False)
