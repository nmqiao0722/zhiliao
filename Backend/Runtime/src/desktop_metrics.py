"""Read the local aggregate for the desktop performance page."""
import json
import math
import os
from pathlib import Path
import stat

from launch_experiment import experiment_data_dir


_LIMIT = 65536
_STAGES = {
    'detected_to_first_receipt_ms': '发现来信到首条确认',
    'detected_to_complete_ms': '发现来信到整轮确认',
    'between_parts_ms': '相邻两条的确认间隔',
    'read_request_ms': '读取聊天记录',
    'model_request_ms': '模型生成',
    'detected_to_ready_ms': '发现来信到生成完成',
    'window_locate_ms': '窗口定位',
    'editor_prepare_ms': '输入与回读',
    'final_snapshot_ms': '发送前读取核对',
    'send_attempt_ms': '微信定位与发送核对',
    'attempt_to_receipt_ms': '发送动作到本机记录确认',
    'ready_to_complete_ms': '生成完成到本机记录确认',
    'tick_ms': '每轮处理',
}
_COUNTERS = {
    'receipt_confirmed': '确认发出的消息',
    'receipt_unknown': '曾待核实',
    'receipt_late_confirmed': '迟到回执补记',
    'messages_coalesced': '合并来信',
    'stale_reply_cancelled': '取消过时草稿',
    'manual_takeover': '本人接管',
}


def _snapshot(state, *, updated_at=None, stages=None, counters=None):
    return {'state': state, 'updatedAt': updated_at, 'source': '最近一次本地统计',
            'stages': stages or [], 'counters': counters or []}


def read_snapshot(path: Path):
    try:
        if path.parent.is_symlink():
            return _snapshot('unavailable')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > _LIMIT:
                return _snapshot('unavailable')
            raw = stream.read(_LIMIT + 1)
        if len(raw) > _LIMIT:
            return _snapshot('unavailable')
        payload = json.loads(raw)
        if type(payload.get('version')) is not int or payload['version'] != 1:
            return _snapshot('unavailable')
        stage_values, counter_values = payload['stages'], payload['counters']
        if not isinstance(stage_values, dict) or not isinstance(counter_values, dict):
            return _snapshot('unavailable')

        stages = []
        for name, label in _STAGES.items():
            if name not in stage_values:
                continue
            record = stage_values[name]
            samples = record['samples']
            values = [record[field] for field in ('p50_ms', 'p95_ms', 'max_ms')]
            if (type(samples) is not int or not 1 <= samples <= 512
                    or any(type(value) not in (float, int) or not math.isfinite(value)
                           or value < 0 for value in values)
                    or not values[0] <= values[1] <= values[2]):
                return _snapshot('unavailable')
            stages.append({'id': name, 'label': label, 'samples': samples,
                           'medianMs': values[0], 'p95Ms': values[1], 'maxMs': values[2]})

        counters = []
        for name, label in _COUNTERS.items():
            count = counter_values.get(name, 0)
            if type(count) is not int or not 0 <= count < 2**63:
                return _snapshot('unavailable')
            if count:
                counters.append({'id': name, 'label': label, 'count': count})
        return _snapshot('ready' if stages or counters else 'empty', updated_at=info.st_mtime,
                         stages=stages, counters=counters)
    except FileNotFoundError:
        return _snapshot('missing')
    except (OSError, ValueError, TypeError, AttributeError, KeyError, OverflowError, RecursionError):
        return _snapshot('unavailable')


def main():
    path = experiment_data_dir(Path.home(), v31=True) / 'performance.json'
    print(json.dumps(read_snapshot(path), ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
