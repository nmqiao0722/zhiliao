#!/usr/bin/env python3
"""Assemble the Mac test runtime from public source and a trusted R15 runtime."""

from pathlib import Path
import os
import plistlib
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("Backend/Runtime/src")
FRAMEWORK = Path("Contents/Frameworks/Python.framework")
LIBRARY = Path("Contents/Resources/Runtime/native/libsqlcipher.dylib")
PRIVATE_NAMES = {".env", "account.json", "native-profile.json", "native-attestation.json",
                 "owner-profile.json", "pending-replies.jsonl", "profile-import.json", "api.key"}
PRIVATE_SUFFIXES = {".db", ".sqlite", ".sqlite3", ".key", ".log"}
PRIVATE_DIRECTORIES = {".venv", "authorizedruntime", "selected-contacts", "__pycache__"}


def private_file(path):
    return path.name.lower() in PRIVATE_NAMES or path.suffix.lower() in PRIVATE_SUFFIXES


def signed_resource(app, relative):
    path = app / relative
    if path.is_symlink() or not path.exists() or not path.resolve().is_relative_to(app):
        raise ValueError(f"Missing or unsafe runtime resource: {relative}")
    subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(path)], check=True)
    return path


def copy_public_source(runtime):
    files = subprocess.check_output(
        ["/usr/bin/git", "ls-files", "-z", "--", str(SOURCE)], cwd=ROOT
    ).split(b"\0")
    for entry in filter(None, files):
        relative = Path(os.fsdecode(entry)).relative_to(SOURCE)
        path = ROOT / SOURCE / relative
        if (private_file(relative) or relative.suffix.lower() == ".pem"
                or PRIVATE_DIRECTORIES.intersection(part.lower() for part in relative.parts)
                or path.is_symlink() or not path.is_file()
                or not path.resolve().is_relative_to(ROOT / SOURCE)):
            raise ValueError(f"Source file cannot enter the test runtime: {relative}")
        output = runtime / "src" / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, output)
    if not (runtime / "src/zhiliao_local.py").is_file():
        raise ValueError("This build needs a Git checkout with the local runtime source.")


def prepare_runtime(origin, app):
    with (origin / "Contents/Info.plist").open("rb") as stream:
        if plistlib.load(stream).get("CFBundleIdentifier") != "com.zhiliao.unified.r15":
            raise ValueError("RUNTIME_APP must point to the trusted R15 application.")
    framework, library = (signed_resource(origin, path) for path in (FRAMEWORK, LIBRARY))
    if not framework.is_dir() or not library.is_file():
        raise ValueError("The trusted R15 app does not contain the portable runtime.")
    for path in framework.rglob("*"):
        if private_file(path) or (
            path.is_symlink() and (path.readlink().is_absolute() or not path.exists()
                                   or not path.resolve().is_relative_to(framework))
        ):
            raise ValueError(f"Unexpected portable framework entry: {path.relative_to(framework)}")
    (app / FRAMEWORK.parent).mkdir()
    shutil.copytree(framework, app / FRAMEWORK, symlinks=True)
    (app / LIBRARY.parent).mkdir(parents=True)
    shutil.copy2(library, app / LIBRARY)

    runtime = app / "Contents/Resources/Runtime"
    copy_public_source(runtime)
    launchers = runtime / ".venv/bin"
    launchers.mkdir(parents=True)
    python = launchers / "python3"
    # Resolve the relocated framework within this app. Do not inherit an
    # authorized launcher, a system virtual environment or its configuration.
    python.write_text(
        '#!/bin/sh\nset -eu\n'
        'launcher_dir="$(dirname "$0")"\n'
        'python_dir="$(CDPATH= cd -P "$launcher_dir/../../../../Frameworks/Python.framework/Versions/3.13/bin" && pwd)"\n'
        'exec "$python_dir/python3.13" "$@"\n',
        encoding="utf-8",
    )
    python.chmod(0o755)
    for name in ("python", "python3.13"):
        (launchers / name).symlink_to(python.name)

    helper = app / "Contents/Helpers/detached-control"
    helper.parent.mkdir()
    subprocess.run(["/usr/bin/xcrun", "swiftc", "-O", "-target", "arm64-apple-macos14.0",
                    str(runtime / "src/native/detached_control.swift"), "-o", str(helper)], check=True)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(helper)], check=True)
    return python


def check_runtime(app, python):
    check = """
import ctypes, sqlite3, ssl, sys
from pathlib import Path
import certifi, keyring, requests, yaml

assert Path(sys.base_prefix).resolve().is_relative_to(Path(sys.argv[1]).resolve())
assert Path(certifi.where()).is_file()
with sqlite3.connect(':memory:') as database:
    assert database.execute('SELECT 1').fetchone() == (1,)
library = ctypes.CDLL(sys.argv[2])
assert library.sqlite3_libversion
print('Portable Python imports and SQLCipher load passed.')
"""
    with tempfile.TemporaryDirectory(prefix="zhiliao-runtime-check-") as empty_home:
        subprocess.run(
            [str(python), "-B", "-I", "-c", check, str(app / FRAMEWORK), str(app / LIBRARY)],
            env={"HOME": empty_home, "TMPDIR": empty_home, "PATH": "/usr/bin:/bin", "LANG": "en_US.UTF-8"},
            cwd=empty_home, check=True, timeout=30,
        )


def main():
    origin, app = (Path(argument).resolve(strict=True) for argument in sys.argv[1:])
    check_runtime(app, prepare_runtime(origin, app))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"Mac test runtime build failed: {error}")
