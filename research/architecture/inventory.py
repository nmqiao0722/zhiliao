"""Read every Git blob at the pinned baseline. No checkout of private runtime files."""
import ast
import collections
import hashlib
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
BASE = 'fe303033a12234b532df9f3c8b82728994173d4f'
TREE = '79c1616f497b371cb78457dd45d60f14df01cf91'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def describe(path, data):
    if path.endswith(('.png', '.icns')):
        return '资源', str(len(data)) + ' B', '仅字节校验'
    text = data.decode('utf8')
    n = str(len(text.splitlines()))
    if path.endswith('.py'):
        tree = ast.parse(text)
        functions = [x.name for x in ast.walk(tree) if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))]
        return 'Python', n, f'{len(functions)} 函数 / {sum(f.startswith("test_") for f in functions)} 测试定义'
    if path.endswith('.swift'):
        functions = re.findall(r'\bfunc\s+(\w+)', text)
        return 'Swift', n, f'{len(functions)} 函数 / {sum(f.startswith("test") for f in functions)} 测试定义'
    if path.endswith('.md'):
        return 'Markdown', n, str(sum(line.startswith('#') for line in text.splitlines())) + ' 标题行'
    return '其他文本', n, '配置、许可或工具'


def render():
    if git('rev-parse', BASE + '^{tree}').decode().strip() != TREE:
        raise ValueError('baseline mismatch')
    rows = []
    counts = collections.Counter()
    for item in git('ls-tree', '-rz', BASE).split(b'\0'):
        if not item:
            continue
        meta, raw = item.split(b'\t', 1)
        _, kind, oid = meta.decode().split()
        path = raw.decode()
        data = git('cat-file', 'blob', oid)
        if kind != 'blob' or hashlib.sha1(b'blob %d\0' % len(data) + data).hexdigest() != oid:
            raise ValueError(path)
        cat, size, detail = describe(path, data)
        counts[cat] += 1
        rows.append(f'| [{path}](https://github.com/nmqiao0722/zhiliao/blob/{BASE}/{path}) | {oid[:12]} | {cat} | {size} | {detail} |')
    summary = '、'.join(f'{key} {counts[key]}' for key in sorted(counts))
    return f"""# v0.10 基线逐文件索引

共 {len(rows)} 个 Git 对象。{summary}。树 `{TREE}`。

每个对象按 Git blob 规则重算摘要。Python 用 AST，Swift 用函数声明正则，文本按行统计。统计可能包括嵌套声明或字符串，不能代替测试发现或人工逐行复核。资源未逐像素检查。重建需本地具备基线提交。

| 固定版本源码 | blob 前缀 | 类型 | 行数或字节 | 静态检查 |
|---|---|---|---:|---|
""" + '\n'.join(rows) + '\n'


if __name__ == '__main__':
    report = render()
    if '--check' in sys.argv:
        if report != Path(__file__).with_name('inventory.md').read_text():
            raise SystemExit('inventory drift')
        print('Inventory OK')
    else:
        print(report, end='')
