#!/usr/bin/env python3
"""按 UTC 固定计划点检查完整更新；stdout 可直接追加到 GITHUB_OUTPUT。"""
import argparse
import datetime
import json
import math
import re
import sys

UTC = datetime.timezone.utc
EFFORTS = frozenset(("low", "medium", "high", "xhigh", "max", "ultra", "persistent"))
TIME_RE = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z\Z")


def parse_time(value):
    if not isinstance(value, str) or not TIME_RE.fullmatch(value):
        raise ValueError("时间必须是秒级 UTC 时间，格式 YYYY-MM-DDTHH:mm:ssZ")
    return datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)


def latest_round(now):
    now = now.astimezone(UTC)
    start = now.replace(hour=now.hour // 6 * 6, minute=37, second=0, microsecond=0)
    if start > now:
        start -= datetime.timedelta(hours=6)
    return start


def resolve_round(requested, now):
    if not requested:
        return latest_round(now)
    start = parse_time(requested)
    if start.hour % 6 or start.minute != 37 or start.second:
        raise ValueError("计划点必须为 UTC 00:37、06:37、12:37 或 18:37")
    if start > now:
        raise ValueError("计划点不能在未来")
    return start


def is_complete(data, start, now):
    if not isinstance(data, dict) or not isinstance(data.get("scores"), list) or not data["scores"]:
        return False
    try:
        updated = parse_time(data.get("updated_at"))
    except ValueError:
        return False
    if not start <= updated <= now:
        return False
    seen = set()
    for cell in data["scores"]:
        if not isinstance(cell, dict):
            return False
        model, effort, score = cell.get("model"), cell.get("effort"), cell.get("score")
        if not isinstance(model, str) or not model or not isinstance(effort, str) or effort not in EFFORTS:
            return False
        if "score" not in cell or (score is not None and (
                isinstance(score, bool) or not isinstance(score, (int, float)) or
                not 0 <= score <= 150 or not math.isfinite(score))):
            return False
        if (model, effort) in seen:
            return False
        seen.add((model, effort))
    return True


def main(argv=None, now=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", required=True)
    parser.add_argument("--round-start", default="", help="Worker 传入的原计划点；留空取当前最近计划点")
    parser.add_argument("--require-complete", action="store_true", help="采集、推送后核验；未完整更新时退出 1")
    args = parser.parse_args(argv)
    now = now or datetime.datetime.now(UTC)
    try:
        start = resolve_round(args.round_start, now)
    except ValueError as exc:
        print("错误: %s" % exc, file=sys.stderr)
        return 2
    try:
        with open(args.data, encoding="utf-8") as source:
            data = json.load(source)
    except (OSError, ValueError, RecursionError):
        data = None
    complete = is_complete(data, start, now)
    stamp = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    print("round_start=" + stamp)
    print("collect=" + ("false" if complete else "true"))
    print("本轮 UTC 计划点 %s：%s" % (stamp, "已完整更新" if complete else "尚未完整更新"), file=sys.stderr)
    if args.require_complete and not complete:
        print("错误: 本轮未完整更新，后续兜底检查仍会补跑", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
