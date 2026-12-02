"""Read only aggregate R5 timings. No account, API, key or message access."""
import json
import math
from pathlib import Path


def main():
    path = Path.home() / 'Library/Application Support/WeChat-Persona-Bot-R5-V31/performance.json'
    if not path.exists():
        print('R5 运行后才会有耗时统计。')
        return 0
    labels = {'read_request_ms': '消息读取', 'model_request_ms': '模型生成',
              'send_attempt_ms': '微信定位与发送核对', 'tick_ms': '每轮处理',
              'window_locate_ms': '窗口定位', 'editor_prepare_ms': '输入与回读',
              'detected_to_ready_ms': '发现来信到生成完成',
              'ready_to_complete_ms': '生成完成到本机记录确认',
              'attempt_to_receipt_ms': '发送动作到本机记录确认',
              'detected_to_complete_ms': '发现来信到整轮确认',
              'final_snapshot_ms': '发送前读取核对',
              'detected_to_first_receipt_ms': '发现来信到首条确认',
              'between_parts_ms': '相邻两条的确认间隔'}
    try:
        if path.stat().st_size > 65536:
            raise ValueError()
        data = json.loads(path.read_text())
        for name, label in labels.items():
            values = data['stages'].get(name)
            if values is None:
                continue
            numbers = [values[key] for key in ['samples', 'p50_ms', 'p95_ms']]
            if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in numbers):
                raise ValueError()
            print(f"{label}  中位 {values['p50_ms'] / 1000:.2f} 秒，P95 {values['p95_ms'] / 1000:.2f} 秒，共 {values['samples']} 次")
        counters = data.get('counters', {})
        for name, label in {'messages_coalesced': '合并来信', 'stale_reply_cancelled': '取消过时草稿',
            'stale_generation_discarded': '丢弃过时生成', 'manual_takeover': '本人接管',
            'idle_window_closed': '回收窗口', 'receipt_unknown': '结果待核实'}.items():
            count = counters.get(name, 0)
            if type(count) is int and count > 0:
                print(f'{label}  {count} 次')
        print('各阶段最多统计最近 512 次，内容仅含耗时和次数。')
        return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        print('耗时统计暂时无法读取，不影响机器人收发。')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
