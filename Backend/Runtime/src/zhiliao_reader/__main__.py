"""Explicit lab-only commands. No bot startup or real message sending exists."""

import argparse
import json
from pathlib import Path

from .errors import ReaderError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="智了独立读取研发工具（不会启动自动回复）")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="运行纯合成数据的完整读取实验")
    preflight = commands.add_parser("preflight", help="只检查明确指定文件的格式和运行环境")
    preflight.add_argument("--db", action="append", type=Path, default=[])
    preflight.add_argument("--wechat-app", type=Path)
    preflight.add_argument("--native-library", type=Path)
    preflight.add_argument("--native-manifest", type=Path)
    preflight.add_argument("--lab-root", type=Path)
    verify = commands.add_parser("verify-release", help="核对现用版本的文件校验值")
    verify.add_argument("--baseline", required=True, type=Path)
    copy = commands.add_parser("snapshot", help="将一个明确指定的数据库只读复制到独立研发目录")
    copy.add_argument("--source", required=True, type=Path)
    copy.add_argument("--lab-root", required=True, type=Path)
    copy.add_argument("--max-bytes", type=int, default=64 * 1024 * 1024)
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            from .demo import run_demo
            result = run_demo()
        elif args.command == "preflight":
            from .preflight import build_preflight
            result = build_preflight(args.db, wechat_app=args.wechat_app,
                                     native_library=args.native_library, native_manifest=args.native_manifest,
                                     lab_root=args.lab_root)
        elif args.command == "verify-release":
            from .verification import verify_release
            result = verify_release(args.baseline)
        else:
            from .snapshot import create_candidate_snapshot
            candidate = create_candidate_snapshot(args.source, lab_root=args.lab_root, max_bytes=args.max_bytes)
            result = {"status": "copied", "native_ready": False,
                      "metadata_stable": True, "transactional_integrity": "unverified",
                      "wal_copied": candidate.wal is not None}
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 1 if result.get("status") in {"different", "failed"} else 0
    except ReaderError as exc:
        print(json.dumps({"status": "failed", "code": exc.code}))
        return 1
    except Exception:
        # Drivers / filesystem exceptions may contain source data or paths.
        print(json.dumps({"status": "failed", "code": "lab_operation_failed"}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
