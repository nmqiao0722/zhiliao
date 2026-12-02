"""Durable batch membership and explicit manual takeover, scoped by the runtime."""
import json
import math
from parallel_delivery import PipelineState, _atomic_json
from draft_data import DraftDataError


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 1e12


class R4State(PipelineState):
    def __init__(self, path):
        self.batch_state = {}
        self.manual_state = {}
        self._last_saved = None
        super().__init__(path)
        if not self._path.exists():
            return
        try:
            data = json.loads(self._path.read_text())
            batches, manual = data.get('batch_state', {}), data.get('manual_state', {})
            if not isinstance(batches, dict) or not isinstance(manual, dict):
                raise ValueError()
            for peer, groups in batches.items():
                if not isinstance(peer, str) or not isinstance(groups, dict) or len(groups) > 128:
                    raise ValueError()
                for anchor, item in groups.items():
                    if isinstance(item, dict):
                        item.setdefault('known_after', [])
                    if (not isinstance(anchor, str) or not isinstance(item, dict)
                            or set(item) != {'ids', 'known_after', 'created_at'} or not number(item['created_at'])
                            or not isinstance(item['ids'], list) or not 1 <= len(item['ids']) <= 32
                            or any(not isinstance(i, str) or not i or len(i) > 512 for i in item['ids'])
                            or len(set(item['ids'])) != len(item['ids']) or item['ids'][-1] != anchor):
                        raise ValueError()
                    if (not isinstance(item['known_after'], list) or len(item['known_after']) > 4096
                            or any(not isinstance(i, str) or not i or len(i) > 512 for i in item['known_after'])):
                        raise ValueError()
            for peer, item in manual.items():
                if (not isinstance(peer, str) or not isinstance(item, dict)
                        or set(item) != {'until', 'source_id', 'source_time'}
                        or not number(item['until']) or not number(item['source_time'])
                        or not isinstance(item['source_id'], str) or len(item['source_id']) > 512):
                    raise ValueError()
            self.batch_state, self.manual_state = batches, manual
        except (OSError, ValueError, KeyError, TypeError):
            raise DraftDataError('R4 对话任务记录无法核对，没有启动发送。') from None

    def save(self, now=None):
        if now is not None:
            self.last_polled_at = now
        payload = {
            'last_polled_at': self.last_polled_at, 'ready_talkers': sorted(self.ready_talkers),
            'seen_ids': self.seen_ids, 'retry_state': self.retry_state,
            'generation_state': self.generation_state, 'passive_receipts': self.passive_receipts,
            'batch_state': self.batch_state, 'manual_state': self.manual_state,
        }
        serialized = json.dumps(payload, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
        if serialized != self._last_saved:
            _atomic_json(self._path, payload, serialized=serialized)
            self._last_saved = serialized
