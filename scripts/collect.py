#!/usr/bin/env python3
"""采集 codexradar.com 主站「降智雷达」五题总分矩阵，合并写入 JSON。仅用标准库。

用法: python3 -I scripts/collect.py --data public/radar.json [--summary PATH]
"""
import argparse
import base64
import datetime
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from html.parser import HTMLParser

BASE = "https://codexradar.com"
RESULTS_PATH = "/"
RESULTS_PROTOCOL = "five-nailong-weighted-150-20261212"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36"
)
HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html, application/json, */*",
    "Accept-Language": "zh-CN,zh;q=0.9",
    "Accept-Encoding": "gzip",
}
EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")
SCORE_MAX = 150
TASK_WEIGHTS = {"nailong": 90, "combined": 24, "pompeii": 18, "pelican": 9, "candy": 9}
MAX_BODY = 1 << 20
MAX_PAGE_BODY = 4 << 20
MIN_INTERVAL = 1.5
REQUEST_LIMIT = 30
ROUND_LIMIT = 600
RETRY_WAITS = (5, 15)
RETRY_STATUS = frozenset([500, 502, 503, 504, *range(520, 528)])
# 子进程不可达路径的伪状态码（fetch_json 的第一个返回值）
STATUS_NETWORK = 0
STATUS_TIMEOUT = -1
STATUS_CHILD = -2
STATUS_INVALID = -3
# 子进程只允许请求主站；回环地址仅供离线测试
_ALLOWED_HOSTS = ("codexradar.com", "127.0.0.1")
_TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


def utc_now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _reject_constant(name):
    raise ValueError("不接受 " + name)


def loads_strict(text):
    return json.loads(text, parse_constant=_reject_constant)


def valid_score(v):
    if v is None:
        return True
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return 0 <= v <= SCORE_MAX


def dump_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def _oneline(s):
    return re.sub(r"[\r\n]+", " ", str(s))


# ---------------------------------------------------------------- 子进程

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _read_limited(resp, max_body):
    data = resp.read(max_body + 1)
    if len(data) > max_body:
        raise ValueError("响应体过大")
    return data


def _gunzip_limited(data, max_body):
    """逐个 gzip member 解压，限制累计解压后的大小。"""
    out = b""
    rest = data
    while True:
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out += d.decompress(rest, max_body + 1 - len(out))
        if len(out) > max_body or d.unconsumed_tail:
            raise ValueError("解压后响应体过大")
        if not d.eof:
            raise ValueError("gzip 数据不完整")
        rest = d.unused_data
        if not rest:
            return out


def fetch_one_child(url):
    """--fetch-one 模式：发一次请求，向 stdout 打印一行 JSON。"""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in _ALLOWED_HOSTS:
        print(json.dumps({"error": "地址不允许"}))
        return 0
    max_body = MAX_PAGE_BODY if parts.path == RESULTS_PATH else MAX_BODY
    opener = urllib.request.build_opener(_NoRedirect)
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        try:
            with opener.open(req, timeout=10) as resp:
                status = resp.status
                retry_after = resp.headers.get("Retry-After")
                body = _read_limited(resp, max_body)
                encoding = (resp.headers.get("Content-Encoding") or "identity").strip().lower()
            if status == 200:
                if encoding == "gzip":
                    body = _gunzip_limited(body, max_body)
                elif encoding != "identity":
                    raise ValueError("不支持的编码 " + encoding)
        except urllib.error.HTTPError as e:
            status = e.code
            retry_after = e.headers.get("Retry-After")
            # 非 200 的正文父进程不用；不读取，避免慢速正文拖到硬超时而丢掉状态码
            body = b""
    except (ValueError, zlib.error) as e:
        # 响应本身不合格（超限、编码不支持、gzip 损坏）：不是网络问题，父进程不重试
        print(json.dumps({"invalid": _oneline(e)}, ensure_ascii=False))
        return 0
    except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
        print(json.dumps({"error": _oneline(e)}, ensure_ascii=False))
        return 0
    print(json.dumps({
        "status": status,
        "retry_after": retry_after,
        "body_b64": base64.b64encode(body).decode("ascii"),
    }))
    return 0


# ---------------------------------------------------------------- 请求

class ResultsPageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_results = False
        self.data = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            attrs = dict(attrs)
            self.in_results = (attrs.get("id") == "codex-five-task-trend"
                               and attrs.get("type") == "application/json")

    def handle_data(self, data):
        if self.in_results:
            self.data.append(data)

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_results = False


def fetch_json(path, params, timeout):
    """父进程：起子进程发请求。返回 (状态码, JSON 对象或 None, Retry-After 原文或 None)。

    网络错误、超时、子进程异常分别用 STATUS_NETWORK / STATUS_TIMEOUT / STATUS_CHILD 表示。
    """
    url = BASE + path + ("?" + urllib.parse.urlencode(params) if params else "")
    cmd = [sys.executable, "-I", os.path.abspath(__file__), "--fetch-one", url]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return STATUS_TIMEOUT, None, None
    except OSError:
        return STATUS_CHILD, None, None
    try:
        text = proc.stdout.decode("utf-8").strip()
        if proc.returncode != 0 or not text or "\n" in text:
            raise ValueError
        msg = json.loads(text)
        if not isinstance(msg, dict):
            raise ValueError
        if "invalid" in msg:
            return STATUS_INVALID, None, None
        if "error" in msg:
            return STATUS_NETWORK, None, None
        status = msg["status"]
        if isinstance(status, bool) or not isinstance(status, int):
            raise ValueError
        retry_after = msg.get("retry_after")
        if retry_after is not None and not isinstance(retry_after, str):
            raise ValueError
        if status != 200:
            return status, None, retry_after
        raw = base64.b64decode(msg["body_b64"], validate=True)
    except (ValueError, KeyError, TypeError):
        return STATUS_CHILD, None, None
    try:
        text = raw.decode("utf-8")
        if path == RESULTS_PATH:
            parser = ResultsPageParser()
            parser.feed(text)
            parser.close()
            text = "".join(parser.data)
        obj = loads_strict(text)
    except (ValueError, RecursionError):
        return 200, None, None
    return 200, (obj if isinstance(obj, dict) else None), None


def _retry_after_seconds(value):
    if isinstance(value, str) and re.fullmatch(r"[0-9]+", value.strip()):
        digits = value.strip().lstrip("0")
        return 120 if len(digits) > 3 else min(int(digits or "0"), 120)
    return 30


class Client:
    """带节奏、重试、整轮时限的请求器。"""

    def __init__(self, fetch, sleep, monotonic):
        self.fetch = fetch
        self.sleep = sleep
        self.monotonic = monotonic
        self.deadline = None
        self.last_end = None

    def start(self):
        self.deadline = self.monotonic() + ROUND_LIMIT

    def remaining(self):
        return self.deadline - self.monotonic()

    def _wait(self, seconds):
        self.sleep(max(0, min(seconds, self.remaining())))

    def get(self, path, params):
        """返回 (状态码, JSON 对象或 None, 失败原因或 None)；状态码 200 才算拿到响应。"""
        retries = 0
        while True:
            if self.remaining() < 1:
                return None, None, "整轮超时"
            if self.last_end is not None:
                gap = MIN_INTERVAL - (self.monotonic() - self.last_end)
                if gap > 0:
                    self._wait(gap)
                    if self.remaining() < 1:
                        return None, None, "整轮超时"
            status, obj, retry_after = self.fetch(path, params, min(REQUEST_LIMIT, self.remaining()))
            self.last_end = self.monotonic()
            if status == 200:
                return 200, obj, None
            if status == 429:
                wait, reason = _retry_after_seconds(retry_after), "HTTP 429"
            elif status in RETRY_STATUS:
                wait, reason = None, "HTTP %d" % status
            elif status == STATUS_NETWORK:
                wait, reason = None, "网络错误"
            elif status == STATUS_TIMEOUT:
                wait, reason = None, "响应超时"
            elif status == STATUS_CHILD:
                return status, None, "子进程异常"
            elif status == STATUS_INVALID:
                return status, None, "响应无效"
            else:
                return status, None, "HTTP %d" % status
            if retries >= len(RETRY_WAITS):
                return status, None, reason
            self._wait(RETRY_WAITS[retries] if wait is None else wait)
            retries += 1


# ---------------------------------------------------------------- 解析与校验

def load_old(path):
    """5.3「旧文件读取」。分数按 (model, effort) 索引，并保留未更新格子的旧成绩。"""
    empty = {"updated_at": None, "scores": {}}
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = loads_strict(f.read())
    except FileNotFoundError:
        print("警告: 旧数据文件不存在，视为无旧数据", file=sys.stderr)
        return empty
    except (OSError, ValueError, RecursionError):
        print("警告: 旧数据文件无法读取或不是合法 JSON，视为无旧数据", file=sys.stderr)
        return empty
    if not isinstance(obj, dict) or not isinstance(obj.get("scores"), list):
        print("警告: 旧数据文件结构不符，视为无旧数据", file=sys.stderr)
        return empty
    scores = {}
    for item in obj["scores"]:
        if not isinstance(item, dict):
            continue
        model, effort = item.get("model"), item.get("effort")
        if not isinstance(model, str) or not model or effort not in EFFORTS:
            continue
        if "score" not in item or not valid_score(item["score"]):
            continue
        scores.setdefault((model, effort), item["score"])
    updated_at = obj.get("updated_at")
    ok = isinstance(updated_at, str) and _TIME_RE.match(updated_at)
    if ok:
        try:
            datetime.datetime.strptime(updated_at, "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            ok = False
    old = {"updated_at": updated_at if ok else None, "scores": scores}
    if isinstance(obj.get("protocol"), str) and obj["protocol"]:
        old["protocol"] = obj["protocol"]
    if isinstance(obj.get("round_id"), str) and obj["round_id"]:
        old["round_id"] = obj["round_id"]
    if isinstance(obj.get("retained_scores"), list):
        retained = {}
        for item in obj["retained_scores"]:
            if not isinstance(item, dict):
                continue
            model, effort, score = item.get("model"), item.get("effort"), item.get("score")
            if isinstance(model, str) and model and effort in EFFORTS and score is not None and valid_score(score):
                retained.setdefault((model, effort), item)
        old["retained_scores"] = retained
    return old


def parse_results(obj):
    """校验首页发布的成绩，返回 (combos, results)。"""
    if not isinstance(obj, dict):
        raise ValueError("首页缺少五题成绩对象")
    if obj.get("protocol") != RESULTS_PROTOCOL:
        raise ValueError("protocol 不是 " + RESULTS_PROTOCOL)
    if obj.get("weights") != TASK_WEIGHTS:
        raise ValueError("分项权重与预期不符")
    if not isinstance(obj.get("round_id"), str) or not obj["round_id"].strip():
        raise ValueError("缺少评测轮次")
    rows = obj.get("points")
    if not isinstance(rows, list) or not rows:
        raise ValueError("points 不是非空数组")
    combos, results = [], {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("points 元素不是对象")
        model, effort = row.get("model"), row.get("effort")
        if not isinstance(model, str) or not model or not isinstance(effort, str) or not effort:
            raise ValueError("points 元素缺少 model 或 effort")
        if effort not in EFFORTS:
            print("警告: 丢弃不支持的档位 %s/%s" % (_oneline(model), _oneline(effort)), file=sys.stderr)
            continue
        combo = (model, effort)
        if combo in results:
            continue
        combos.append(combo)
        if "score150" not in row:
            results[combo] = False, None, "缺少 score150"
        elif not valid_score(row["score150"]):
            results[combo] = False, None, "总分无效"
        else:
            results[combo] = True, row["score150"], ""
    if not combos:
        raise ValueError("清单为空")
    return combos, results


def is_empty_round(old, combos, results):
    """5.7：全部成功且全为 null，而旧文件有数字分数。"""
    if not all(results[c][0] and results[c][1] is None for c in combos):
        return False
    return any(v is not None for v in old["scores"].values())


def merge(old, combos, results, now_iso, round_id):
    """5.6。返回可直接序列化的新数据对象。"""
    same_protocol = old.get("protocol") == RESULTS_PROTOCOL
    old_scores = old["scores"] if same_protocol else {}
    previous_models = dict.fromkeys(model for model, _ in old["scores"])
    active_models = dict.fromkeys(model for model, _ in combos)
    new_models = [model for model in active_models if model not in previous_models]
    model_order = new_models + [model for model in previous_models if model in active_models]
    position = {model: index for index, model in enumerate(model_order)}
    scores = []
    for combo in sorted(combos, key=lambda combo: position[combo[0]]):
        ok, score, _ = results[combo]
        if not ok:
            score = old_scores.get(combo)
        scores.append({"model": combo[0], "effort": combo[1], "score": score})
    all_ok = all(results[c][0] for c in combos)
    new = {"updated_at": now_iso if all_ok else old["updated_at"], "scores": scores,
           "protocol": RESULTS_PROTOCOL, "round_id": round_id}
    retained = {combo: item for combo, item in old.get("retained_scores", {}).items()
                if combo[0] in active_models and item.get("protocol") == RESULTS_PROTOCOL}
    current = {(item["model"], item["effort"]) for item in scores if item["score"] is not None}
    for (model, effort), score in old_scores.items():
        if model in active_models and score is not None and (model, effort) not in current:
            retained[model, effort] = {
                "model": model, "effort": effort, "score": score, "updated_at": old["updated_at"],
                "protocol": old.get("protocol"),
            }
    for combo in current:
        retained.pop(combo, None)
    if retained:
        new["retained_scores"] = list(retained.values())
    return new


def build_summary(old, combos, results, new):
    kept, blank = [], []
    for combo in combos:
        ok, _, reason = results[combo]
        if ok:
            continue
        label = _oneline("%s/%s（%s）" % (combo[0], combo[1], reason))
        (kept if combo in old["scores"] else blank).append(label)
    total = len(combos)
    n_ok = sum(1 for c in combos if results[c][0])
    lines = ["本轮读取成功 %d/%d 格。" % (n_ok, total)]
    if kept:
        lines.append("沿用旧值 %d 格：%s。" % (len(kept), "、".join(kept)))
    if blank:
        lines.append("首次失败留空 %d 格：%s。" % (len(blank), "、".join(blank)))
    if new["updated_at"] != old["updated_at"]:
        lines.append("updated_at 已更新为 %s。" % new["updated_at"])
    else:
        lines.append("updated_at 未更新，仍为 %s。" % (old["updated_at"] or "空"))
    body = "\n".join("%d. %s" % (i, s) for i, s in enumerate(lines, 1))
    return "数据: 更新智商雷达分数\n\n" + body + "\n"


def atomic_write(path, data):
    directory = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".radar-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


# ---------------------------------------------------------------- 主流程

def _say(msg):
    # 数据文件替换之后不能再有失败步骤，输出失败也忽略
    try:
        print(msg)
        sys.stdout.flush()
    except (OSError, ValueError):
        # 缓冲区里残留的内容会在解释器退出时再次刷新失败，改接到空设备
        sys.stdout = open(os.devnull, "w")


def _same_file(a, b):
    if os.path.realpath(a) == os.path.realpath(b):
        return True
    try:
        return os.path.exists(a) and os.path.exists(b) and os.path.samefile(a, b)
    except OSError:
        return False


def run(data_path, summary_path=None, fetch=fetch_json, sleep=time.sleep,
        now=utc_now, monotonic=time.monotonic):
    if summary_path and _same_file(summary_path, data_path):
        print("错误: --summary 与 --data 指向同一文件", file=sys.stderr)
        return 2
    old = load_old(data_path)

    client = Client(fetch, sleep, monotonic)
    client.start()
    status, obj, reason = client.get(RESULTS_PATH, None)
    if status != 200:
        print("错误: 读取成绩文件失败（%s）" % reason, file=sys.stderr)
        return 1
    try:
        combos, results = parse_results(obj)
    except ValueError as e:
        print("错误: 成绩文件不合格（%s）" % e, file=sys.stderr)
        return 1

    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for combo in combos:
        ok, _, reason = results[combo]
        if not ok:
            msg = "%s/%s 成绩无效：%s" % (combo[0], combo[1], reason)
            print(("::warning::" if in_actions else "警告: ") + _oneline(msg), file=sys.stderr)

    n_ok = sum(1 for c in combos if results[c][0])
    if n_ok == 0:
        print("错误: 没有任何格子成绩有效，文件未改动", file=sys.stderr)
        return 1
    if is_empty_round(old, combos, results):
        print("错误: 全部格子返回空分数而旧数据有分数，疑似主站异常，文件未改动", file=sys.stderr)
        return 1

    round_id = obj["round_id"]
    old_round_id = old.get("round_id")
    round_changed = old_round_id and round_id and old_round_id != round_id
    protocol_changed = old["scores"] and old.get("protocol") != RESULTS_PROTOCOL
    if (round_changed or protocol_changed) and n_ok < len(combos):
        print("错误: 新一轮成绩尚未完整，继续展示上一轮，文件未改动", file=sys.stderr)
        return 1

    new = merge(old, combos, results, now(), round_id)
    if summary_path:
        try:
            with open(summary_path, "w", encoding="utf-8") as f:
                f.write(build_summary(old, combos, results, new))
        except OSError as e:
            print("错误: 写摘要失败（%s）" % e, file=sys.stderr)
            return 2

    data = dump_bytes(new)
    try:
        with open(data_path, "rb") as f:
            same = f.read() == data
    except OSError:
        same = False
    if same:
        _say("数据无变化 %d/%d" % (n_ok, len(combos)))
        return 0
    try:
        atomic_write(data_path, data)
    except OSError as e:
        print("错误: 写数据文件失败（%s）" % e, file=sys.stderr)
        return 2
    _say("已写入 %s，成功 %d/%d" % (data_path, n_ok, len(combos)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="采集智商雷达分数")
    parser.add_argument("--data", help="读取旧数据并写回新数据的路径")
    parser.add_argument("--summary", help="写出本轮摘要（同时作为提交信息）")
    parser.add_argument("--fetch-one", metavar="URL", help="内部用途，勿手动使用")
    args = parser.parse_args(argv)
    if args.fetch_one:
        return fetch_one_child(args.fetch_one)
    if not args.data:
        parser.error("需要 --data")
    return run(args.data, args.summary)


if __name__ == "__main__":
    sys.exit(main())
