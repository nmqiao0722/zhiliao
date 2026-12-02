"""Explicit R8 launcher; never stops or changes an older bot."""
from __future__ import annotations
import argparse
import fcntl
import os
from pathlib import Path
import stat
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))


class StartupBusy(RuntimeError):
    pass


class OriginalRuntimeLease:
    """Lock the existing shared control lease using a read-only descriptor."""
    def __init__(self, home):
        self.path = Path(home) / 'Library/Application Support/WeChat-Persona-Bot/runtime.lock'
        self.fd = None

    def __enter__(self):
        try:
            self.fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            info = os.fstat(self.fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise OSError()
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.__exit__()
            raise StartupBusy('旧版机器人仍在运行。独立实验版没有启动，也没有停止旧版。') from None
        except OSError:
            self.__exit__()
            raise StartupBusy('无法只读核对现有机器人运行锁，独立实验版没有启动。') from None
        return self

    def __exit__(self, *_):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def experiment_data_dir(home, *, v31=False):
    from zhiliao_local_paths import data_dir
    return data_dir(home)


def main(*, v31=False, desktop=False, native_selftest_only=False, native_startup_check_only=False):
    if not v31:
        print('请从“智了·独立实验版”启动。')
        return 1
    try:
        with OriginalRuntimeLease(Path.home()):
            data = experiment_data_dir(Path.home(), v31=True)
            if data.is_symlink():
                print('独立实验版数据目录必须是独立目录，请检查本机配置。')
                return 1
            # A manual click of Start resumes this build after its own Stop.
            (data / 'STOP').unlink(missing_ok=True)
            from start_draft import main as run
            if native_startup_check_only:
                return run(_live_experiment=True, _v31=True, _desktop=True,
                           _native_startup_check_only=True)
            if native_selftest_only:
                return run(_live_experiment=True, _v31=True, _desktop=True,
                           _native_selftest_only=True)
            if desktop:
                return run(_live_experiment=True, _v31=True, _desktop=True)
            return run(_live_experiment=True, _v31=True)
    except StartupBusy as exc:
        print(str(exc))
        print('原版没有被停止，也没有切换到实验版。')
        return 1
    except KeyboardInterrupt:
        print('实验版已停止。')
        return 0
    except Exception:
        print('实验版启动未完成，请保留诊断提示；原版源文件未改动。')
        return 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='启动智了·独立实验版（独立读取与独立配置）')
    parser.add_argument('--v31', action='store_true', required=True, help='使用独立 R8 配置与现有 V31 提示词界面')
    parser.add_argument('--desktop', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--native-selftest-only', action='store_true',
                        help='仅核对原生读取与文件助手启动回执，完成后退出；不启动自动回复')
    parser.add_argument('--native-startup-check-only', action='store_true',
                        help='检测完整启动链路，核对联系人和模型配置后退出；仅向文件助手发校验码')
    args = parser.parse_args()
    raise SystemExit(main(v31=args.v31, desktop=args.desktop,
                         native_selftest_only=args.native_selftest_only,
                         native_startup_check_only=args.native_startup_check_only))
