"""Select an exact built-in helper row, never the search query's own OCR.

This is a conservative OCR search footprint, not a macOS layout detector.
The current query and a visible function heading can establish a wider search
panel for WeChat's icon grid. Unsupported layouts return None. The caller must
still verify the full conversation title before input, and use its existing
account and send-attempt checks.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Protocol

_TARGET = "文件传输助手"
_CATEGORIES = frozenset(("功能", "联系人", "群聊", "聊天记录", "公众号", "小程序", "服务"))
_LEFT, _RIGHT = .08, .48
_RESULT_TOP, _RESULT_BOTTOM = .12, .82
_GRID_START_RIGHT = .55


class Observation(Protocol):
    text: str
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class FileHelperResult:
    text: str
    x: float
    y: float
    width: float
    height: float


def _compact(text: str) -> str:
    return "".join(text.split()).casefold()


def _box(item: Observation) -> FileHelperResult | None:
    try:
        text = item.text
        values = (item.x, item.y, item.width, item.height)
        if not isinstance(text, str) or any(
            isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) for value in values
        ):
            return None
        x, y, width, height = values
        if min(x, y) < 0 or min(width, height) <= 0 or x + width > 1 or y + height > 1:
            return None
        return FileHelperResult(text, x, y, width, height)
    except AttributeError:
        return None


def _duplicate(a: FileHelperResult, b: FileHelperResult) -> bool:
    if _compact(a.text) != _compact(b.text):
        return False
    intersection = max(0, min(a.x + a.width, b.x + b.width) - max(a.x, b.x)) * max(
        0, min(a.y + a.height, b.y + b.height) - max(a.y, b.y))
    return intersection >= .90 * max(a.width * a.height, b.width * b.height)


def _same_line(a: FileHelperResult, b: FileHelperResult) -> bool:
    overlap = min(a.y + a.height, b.y + b.height) - max(a.y, b.y)
    centers = abs((a.y + a.height / 2) - (b.y + b.height / 2))
    return (overlap >= .5 * min(a.height, b.height)
            and centers <= min(.018, .6 * max(a.height, b.height)))


def _lines(items: list[FileHelperResult]) -> list[list[FileHelperResult]]:
    lines: list[list[FileHelperResult]] = []
    for item in sorted(items, key=lambda box: (box.y, box.x)):
        if lines and _same_line(lines[-1][0], item):
            lines[-1].append(item)
        else:
            lines.append([item])
    for line in lines:
        line.sort(key=lambda box: box.x)
    return lines


def has_filehelper_title(observations: Iterable[Observation], *, x_min=.30) -> bool:
    """Exact contiguous header text; distant toolbar words are separate fields."""
    header = [box for item in observations if (box := _box(item)) is not None
              and x_min <= box.x and box.x + box.width <= .90
              and 0 <= box.y and box.y + box.height <= .20]
    for line in _lines(header):
        groups: list[list[FileHelperResult]] = []
        for box in line:
            if not groups or box.x - (groups[-1][-1].x + groups[-1][-1].width) > .025:
                groups.append([box])
            else:
                groups[-1].append(box)
        if any(_compact("".join(box.text for box in group)) == _TARGET for group in groups):
            return True
    return False


def _contains_query(line: list[FileHelperResult], query: str) -> bool:
    # Query recognition may ignore an adjacent search label; result recognition
    # below deliberately requires the entire name row to match.
    for start in range(len(line)):
        combined = ""
        for item in line[start:]:
            combined += _compact(item.text)
            if combined == query:
                return True
            if len(combined) >= len(query):
                break
    return False


def _groups(line: list[FileHelperResult]) -> list[list[FileHelperResult]]:
    """Keep adjacent name fragments together, leaving distant controls apart."""
    groups: list[list[FileHelperResult]] = []
    for box in line:
        if not groups or box.x - (groups[-1][-1].x + groups[-1][-1].width) > .035:
            groups.append([box])
        else:
            groups[-1].append(box)
    return groups


def _combined(items: list[FileHelperResult]) -> FileHelperResult:
    x, y = min(item.x for item in items), min(item.y for item in items)
    right = max(item.x + item.width for item in items)
    bottom = max(item.y + item.height for item in items)
    return FileHelperResult(_TARGET, x, y, right - x, bottom - y)


def choose_filehelper_result(
    observations: Iterable[Observation], query: str
) -> FileHelperResult | None:
    """Return a unique exact Chinese helper row in the supported search region.

    Only whitespace and Vision's same-line segmentation are normalized. A
    unique ``功能`` result can disambiguate an identically named contact; other
    explicit categories cannot establish the built-in helper. A current query
    plus ``功能`` also supports the wider icon grid. Without that evidence the
    original narrow footprint applies. No fuzzy names, punctuation trimming,
    title aliases, global-screen matches, or query-box clicks are permitted.
    """
    if not isinstance(query, str) or _compact(query) not in {_TARGET, "filehelper"}:
        return None
    query = _compact(query)
    boxes: list[FileHelperResult] = []
    for observation in observations:
        item = _box(observation)
        if item is None or not _compact(item.text):
            continue
        # Do not clip a valid OCR box at the old panel boundary: an icon label
        # may cross it, and a segmented label may have its last fragment there.
        # Full candidate rectangles are checked below before anything is used.
        if not (_LEFT <= item.x <= .80):
            continue
        boxes.append(item)
    unique: list[FileHelperResult] = []
    for item in sorted(boxes, key=lambda box: (box.y, box.x)):
        if not any(_duplicate(item, existing) for existing in unique):
            unique.append(item)

    query_box = None
    # The query is a top-left control; a right conversation title is never an
    # anchor. Query width itself may extend beyond the old narrow footprint.
    for line in _lines([item for item in unique if item.x < .30 and item.y <= _RESULT_TOP]):
        if _contains_query(line, query):
            box = _combined(line)
            if query_box is None or box.x < query_box.x:
                query_box = box

    result_top = (query_box.y + query_box.height + .015
                  if query_box is not None else _RESULT_TOP)
    category_top = (query_box.y + query_box.height - .01
                    if query_box is not None else .08)
    grid_right = (min(.80, max(.68, query_box.x + query_box.width + .24))
                  if query_box is not None else _RIGHT)

    def fits(box: FileHelperResult, section: str | None) -> bool:
        if not (result_top <= box.y and box.y + box.height <= _RESULT_BOTTOM):
            return False
        if _LEFT <= box.x and box.x + box.width <= _RIGHT:
            return True
        return (query_box is not None and section == "功能"
                and _LEFT <= box.x <= _GRID_START_RIGHT
                and box.x + box.width <= grid_right)

    def label_fits(box: FileHelperResult) -> bool:
        return (box.x <= (_GRID_START_RIGHT if query_box is not None else _RIGHT)
                and box.x + box.width <= grid_right)

    candidates: list[tuple[FileHelperResult, str | None]] = []
    category = None
    for line in _lines([item for item in unique
                        if category_top <= item.y and item.y + item.height <= _RESULT_BOTTOM]):
        labels = {_compact(item.text) for item in line
                  if _compact(item.text) in _CATEGORIES and label_fits(item)}
        merged = [item for item in line
                  if _compact(item.text) == "功能" + _TARGET
                  and "\n" not in item.text and "\r" not in item.text
                  and item.height <= .065 and item.width <= .40
                  and label_fits(item)
                  and not labels.difference({"功能"})
                  and (labels == {"功能"} or category in (None, "功能"))]
        if merged:
            labels.add("功能")
        if len(labels) > 1:
            return None
        if labels:
            category = next(iter(labels))
        for item in merged:
            if fits(item, "功能"):
                # Retain the actual validated OCR rectangle. Estimating a
                # character subrectangle would invent geometry Vision did not
                # supply. A multiline category/name block is not supported.
                candidates.append((FileHelperResult(_TARGET, item.x, item.y,
                                                   item.width, item.height), "功能"))
        name = [item for item in line
                if _compact(item.text) not in _CATEGORIES and item not in merged]
        groups = _groups(name)
        # In the function icon grid distant labels belong to other controls.
        # Without a function heading keep the original whole-line exactness.
        if category != "功能" and len(groups) != 1:
            continue
        for group in groups:
            if _compact("".join(item.text for item in group)) != _TARGET:
                continue
            candidate = _combined(group)
            if fits(candidate, category):
                candidates.append((candidate, category))

    functions = [item for item, section in candidates if section == "功能"]
    if functions:
        return functions[0] if len(functions) == 1 else None
    if len(candidates) == 1 and candidates[0][1] is None:
        return candidates[0][0]
    return None
