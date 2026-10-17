import base64
import gzip
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "collect.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import collect  # noqa: E402

NOW = "2026-10-17T12:00:00Z"
OLD_TIME = "2026-10-17T03:37:40Z"
COMBOS = [("gpt-6-astra", "low"), ("gpt-6-astra", "high"),
          ("gpt-6-luna", "low"), ("gpt-6-luna", "medium")]


def binding(combos=COMBOS, **over):
    obj = {"enabled": True, "production_read_verified": True,
           "model_efforts": [{"model": m, "effort": e} for m, e in combos]}
    obj.update(over)
    return obj


def cell(model, effort, score):
    return 200, {"model": model, "effort": effort, "score": score, "view": "summary"}, None


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def old_file(scores, updated_at=OLD_TIME):
    return {"updated_at": updated_at,
            "scores": [{"model": m, "effort": e, "score": s} for (m, e), s in scores.items()]}


class Env:
    """假网络、假时钟。cells: {(model, effort): 响应或响应列表}，列表按序消费，末项重复。"""

    def __init__(self, cells=None, bind=None, cost=0):
        self.bind = (200, binding(), None) if bind is None else bind
        self.cells = cells or {}
        self.cost = cost
        self.t = 0.0
        self.sleeps = []
        self.calls = []

    def sleep(self, s):
        self.sleeps.append(s)
        self.t += s

    def mono(self):
        return self.t

    def fetch(self, path, params, timeout):
        self.calls.append((path, params, timeout))
        self.t += self.cost
        if path == collect.BINDING_PATH:
            return self.bind
        resp = self.cells[(params["model"], params["effort"])]
        if isinstance(resp, list):
            resp = resp.pop(0) if len(resp) > 1 else resp[0]
        return resp


class RunBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.data = os.path.join(self.dir.name, "radar.json")
        self.summary = os.path.join(self.dir.name, "summary.md")

    def write_old(self, obj):
        with open(self.data, "wb") as f:
            f.write(collect.dump_bytes(obj))

    def read_data(self):
        with open(self.data, encoding="utf-8") as f:
            return json.load(f)

    def raw(self):
        with open(self.data, "rb") as f:
            return f.read()

    def run_collect(self, env, summary=True):
        with mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            return collect.run(self.data, self.summary if summary else None, fetch=env.fetch,
                               sleep=env.sleep, now=lambda: NOW, monotonic=env.mono)

    def scores(self):
        return {(s["model"], s["effort"]): s["score"] for s in self.read_data()["scores"]}

    def all_ok(self, base=10.0):
        return {c: cell(*c, base + i) for i, c in enumerate(COMBOS)}


class MergeTests(RunBase):
    def test_01_all_success(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        self.assertEqual(self.run_collect(Env(self.all_ok())), 0)
        d = self.read_data()
        self.assertEqual(d["updated_at"], NOW)
        self.assertEqual([s["score"] for s in d["scores"]], [10.0, 11.0, 12.0, 13.0])
        self.assertEqual([(s["model"], s["effort"]) for s in d["scores"]], COMBOS)

    def test_02_one_failure_keeps_old(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        cells = self.all_ok()
        cells[COMBOS[1]] = (400, None, None)
        self.assertEqual(self.run_collect(Env(cells)), 0)
        d = self.read_data()
        self.assertEqual(d["updated_at"], OLD_TIME)
        self.assertEqual(self.scores(), {COMBOS[0]: 10.0, COMBOS[1]: 1.0, COMBOS[2]: 12.0, COMBOS[3]: 13.0})
        text = read_text(self.summary)
        self.assertTrue(text.startswith("数据: 更新智商雷达分数\n\n1. 本轮读取成功 3/4 格。\n"))
        self.assertIn("2. 沿用旧值 1 格：gpt-6-astra/high（HTTP 400）。", text)
        self.assertIn("3. updated_at 未更新，仍为 " + OLD_TIME + "。", text)

    def test_03_new_combo_first_failure_is_null(self):
        self.write_old(old_file({COMBOS[0]: 1.0}))
        cells = self.all_ok()
        cells[COMBOS[3]] = (500, None, None)
        self.assertEqual(self.run_collect(Env(cells)), 0)
        self.assertIsNone(self.scores()[COMBOS[3]])
        self.assertIn("首次失败留空 1 格", read_text(self.summary))

    def test_05_removed_combo_disappears(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        env = Env({c: cell(*c, 5.0) for c in COMBOS[:3]}, bind=(200, binding(COMBOS[:3]), None))
        self.assertEqual(self.run_collect(env), 0)
        self.assertEqual(set(self.scores()), set(COMBOS[:3]))

    def test_06_unknown_effort_ignored(self):
        combos = COMBOS + [("gpt-6-astra", "turbo")]
        env = Env(self.all_ok(), bind=(200, binding(combos), None))
        self.assertEqual(self.run_collect(env), 0)
        self.assertEqual(set(self.scores()), set(COMBOS))
        self.assertEqual(len(env.calls), 1 + len(COMBOS))

    def test_07_403_aborts_round(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        cells = self.all_ok()
        cells[COMBOS[2]] = (403, None, None)
        env = Env(cells)
        self.assertEqual(self.run_collect(env), 0)
        self.assertEqual(len(env.calls), 1 + 3)
        self.assertEqual(self.scores(), {COMBOS[0]: 10.0, COMBOS[1]: 11.0, COMBOS[2]: 1.0, COMBOS[3]: 1.0})
        self.assertEqual(self.read_data()["updated_at"], OLD_TIME)

    def test_11_empty_round(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        before = self.raw()
        env = Env({c: cell(*c, None) for c in COMBOS})
        self.assertEqual(self.run_collect(env), 1)
        self.assertEqual(self.raw(), before)
        self.assertFalse(os.path.exists(self.summary))

    def test_11b_empty_round_without_old_numbers_writes(self):
        self.assertEqual(self.run_collect(Env({c: cell(*c, None) for c in COMBOS})), 0)
        self.assertEqual(set(self.scores().values()), {None})

    def test_11c_single_null_does_not_trigger_protection(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        cells = {c: (502, None, None) for c in COMBOS}
        cells[COMBOS[0]] = cell(*COMBOS[0], None)
        self.assertEqual(self.run_collect(Env(cells)), 0)
        self.assertEqual(self.scores(), {COMBOS[0]: None, COMBOS[1]: 1.0, COMBOS[2]: 1.0, COMBOS[3]: 1.0})
        self.assertEqual(self.read_data()["updated_at"], OLD_TIME)

    def test_15_all_fail_leaves_file(self):
        env = Env({c: (400, None, None) for c in COMBOS})
        self.assertEqual(self.run_collect(env), 1)
        self.assertFalse(os.path.exists(self.data))
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        before = self.raw()
        self.assertEqual(self.run_collect(env), 1)
        self.assertEqual(self.raw(), before)

    def test_12_unchanged_content_not_rewritten(self):
        self.assertEqual(self.run_collect(Env(self.all_ok())), 0)
        ino = os.stat(self.data).st_ino
        before = self.raw()
        self.assertEqual(self.run_collect(Env(self.all_ok())), 0)
        self.assertEqual(os.stat(self.data).st_ino, ino)
        self.assertEqual(self.raw(), before)

    def test_14_stable_bytes(self):
        obj = old_file({c: 1.5 for c in COMBOS})
        self.assertEqual(collect.dump_bytes(obj), collect.dump_bytes(json.loads(json.dumps(obj))))
        self.assertTrue(collect.dump_bytes(obj).endswith(b"}\n"))
        self.assertIn("智商".encode("utf-8"), collect.dump_bytes({"k": "智商"}))

    def test_summary_write_failure_exits_2_and_keeps_data(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        before = self.raw()
        self.summary = os.path.join(self.dir.name, "no-such-dir", "summary.md")
        self.assertEqual(self.run_collect(Env(self.all_ok())), 2)
        self.assertEqual(self.raw(), before)

    def test_20_summary_same_as_data(self):
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        before = self.raw()
        link = os.path.join(self.dir.name, "link.md")
        os.symlink(self.data, link)

        def boom(*a):
            raise AssertionError("不应发请求")

        for summary in (self.data, link):
            with mock.patch("sys.stderr"):
                self.assertEqual(collect.run(self.data, summary, fetch=boom), 2)
            self.assertEqual(self.raw(), before)


class BindingTests(RunBase):
    def test_04_bad_binding(self):
        good = binding()
        cases = {
            "请求失败": (500, None, None),
            "非对象": (200, None, None),
            "空数组": (200, binding([]), None),
            "不是数组": (200, binding(model_efforts="x"), None),
            "缺 model": (200, binding(model_efforts=[{"effort": "low"}]), None),
            "空 model": (200, binding(model_efforts=[{"model": "", "effort": "low"}]), None),
            "空 effort": (200, binding(model_efforts=[{"model": "a", "effort": ""}]), None),
            "元素非对象": (200, binding(model_efforts=["a"]), None),
            "缺 enabled": (200, {k: v for k, v in good.items() if k != "enabled"}, None),
            "enabled 为假": (200, binding(enabled=False), None),
            "enabled 为字符串": (200, binding(enabled="true"), None),
            "缺 verified": (200, {k: v for k, v in good.items() if k != "production_read_verified"}, None),
            "verified 为 1": (200, binding(production_read_verified=1), None),
            "全是六档外": (200, binding([("a", "turbo")]), None),
        }
        self.write_old(old_file({c: 1.0 for c in COMBOS}))
        before = self.raw()
        for name, resp in cases.items():
            with self.subTest(name):
                env = Env(self.all_ok(), bind=resp)
                self.assertEqual(self.run_collect(env), 1)
                self.assertEqual(self.raw(), before)
                self.assertEqual(len(env.calls), 1 if resp[0] != 500 else 3)

    def test_binding_dedup(self):
        env = Env(self.all_ok(), bind=(200, binding(COMBOS + COMBOS[:2]), None))
        self.assertEqual(self.run_collect(env), 0)
        self.assertEqual(len(self.read_data()["scores"]), len(COMBOS))


class ValidateTests(unittest.TestCase):
    def test_08_scores(self):
        for bad in (True, False, "116.2", -1, 150.01, float("nan"), float("inf"), [], {}):
            with self.subTest(bad=bad):
                self.assertFalse(collect.validate_cell({"model": "m", "effort": "low", "score": bad}, "m", "low")[0])
        self.assertFalse(collect.validate_cell({"model": "m", "effort": "low"}, "m", "low")[0])
        for good in (0, 0.0, 150, 116.2, None):
            with self.subTest(good=good):
                ok, score, _ = collect.validate_cell({"model": "m", "effort": "low", "score": good}, "m", "low")
                self.assertTrue(ok)
                self.assertEqual(score, good)

    def test_10_echo_mismatch(self):
        self.assertFalse(collect.validate_cell({"model": "x", "effort": "low", "score": 1}, "m", "low")[0])
        self.assertFalse(collect.validate_cell({"model": "m", "effort": "high", "score": 1}, "m", "low")[0])
        self.assertFalse(collect.validate_cell({"effort": "low", "score": 1}, "m", "low")[0])
        self.assertFalse(collect.validate_cell(None, "m", "low")[0])

    def test_09_nan_literal(self):
        body = b'{"model":"m","effort":"low","score":NaN}'
        line = json.dumps({"status": 200, "retry_after": None,
                           "body_b64": base64.b64encode(body).decode()})
        proc = subprocess.CompletedProcess([], 0, stdout=(line + "\n").encode(), stderr=b"")
        with mock.patch.object(collect.subprocess, "run", return_value=proc):
            status, obj, _ = collect.fetch_json("/x", None, 5)
        self.assertEqual((status, obj), (200, None))
        self.assertFalse(collect.validate_cell(obj, "m", "low")[0])
        with self.assertRaises(ValueError):
            collect.loads_strict('{"a": Infinity}')


class OldFileTests(RunBase):
    def load(self, text):
        with open(self.data, "w", encoding="utf-8") as f:
            f.write(text)
        with mock.patch("sys.stderr"):
            return collect.load_old(self.data)

    def test_16_old_file(self):
        empty = {"updated_at": None, "scores": {}}
        with mock.patch("sys.stderr"):
            self.assertEqual(collect.load_old(os.path.join(self.dir.name, "none.json")), empty)
        self.assertEqual(self.load("{坏"), empty)
        self.assertEqual(self.load("[]"), empty)
        self.assertEqual(self.load('{"updated_at": null, "scores": {}}'), empty)
        self.assertEqual(self.load('{"updated_at": null, "scores": [{"model":"a","effort":"low","score":NaN}]}'), empty)
        got = self.load(json.dumps({"updated_at": "2026-10-17T01:02:03Z", "scores": [
            {"model": "a", "effort": "low", "score": 1.5},
            {"model": "a", "effort": "low", "score": 9.9},
            {"model": "a", "effort": "high", "score": None},
            {"model": "", "effort": "low", "score": 1},
            {"model": "a", "effort": "turbo", "score": 1},
            {"model": "a", "effort": "max", "score": 151},
            {"model": "a", "effort": "ultra", "score": True},
            {"model": "a", "effort": "medium"},
            "x", 3, None]}))
        self.assertEqual(got["scores"], {("a", "low"): 1.5, ("a", "high"): None})
        self.assertEqual(got["updated_at"], "2026-10-17T01:02:03Z")
        for bad in ("2026-10-17 01:02:03", "2026-10-17T01:02:03+00:00", "2026-13-17T01:02:03Z", 5, "x"):
            self.assertIsNone(self.load(json.dumps({"updated_at": bad, "scores": []}))["updated_at"])

    def test_16b_run_survives_bad_old_file(self):
        for text in ("{坏", "[]", '{"scores": 5}'):
            with open(self.data, "w", encoding="utf-8") as f:
                f.write(text)
            self.assertEqual(self.run_collect(Env(self.all_ok())), 0)
            self.assertEqual(self.read_data()["updated_at"], NOW)


class ClientTests(unittest.TestCase):
    def client(self, env):
        c = collect.Client(env.fetch, env.sleep, env.mono)
        c.start()
        return c

    def test_13_retry_after_429(self):
        env = Env({("m", "low"): [(429, None, "7"), cell("m", "low", 1.0)]})
        status, obj, _ = self.client(env).get(collect.CELL_PATH, {"model": "m", "effort": "low"})
        self.assertEqual(status, 200)
        self.assertIn(7, env.sleeps)
        self.assertEqual(len(env.calls), 2)

    def test_429_bad_retry_after(self):
        for value in (None, "Wed, 21 Oct 2026 07:28:00 GMT", "-5", "abc", ""):
            with self.subTest(value=value):
                env = Env({("m", "low"): [(429, None, value), cell("m", "low", 1.0)]})
                self.client(env).get(collect.CELL_PATH, {"model": "m", "effort": "low"})
                self.assertIn(30, env.sleeps)
        env = Env({("m", "low"): [(429, None, "9999"), cell("m", "low", 1.0)]})
        self.client(env).get(collect.CELL_PATH, {"model": "m", "effort": "low"})
        self.assertIn(120, env.sleeps)

    def test_retry_schedule(self):
        for status in (500, 502, 503, 504, 520, 527, collect.STATUS_NETWORK, collect.STATUS_TIMEOUT):
            with self.subTest(status=status):
                env = Env({("m", "low"): (status, None, None)})
                s, _, reason = self.client(env).get(collect.CELL_PATH, {"model": "m", "effort": "low"})
                self.assertEqual(len(env.calls), 3)
                self.assertEqual([x for x in env.sleeps if x >= 5], [5, 15])
                self.assertNotEqual(s, 200)

    def test_no_retry(self):
        for status in (302, 301, 400, 404, 405, 410, 422, 428, 501, collect.STATUS_CHILD):
            with self.subTest(status=status):
                env = Env({("m", "low"): (status, None, None)})
                self.client(env).get(collect.CELL_PATH, {"model": "m", "effort": "low"})
                self.assertEqual(len(env.calls), 1)

    def test_throttle_between_requests(self):
        env = Env({("m", "low"): cell("m", "low", 1)})
        c = self.client(env)
        c.get(collect.CELL_PATH, {"model": "m", "effort": "low"})
        self.assertEqual(env.sleeps, [])
        c.get(collect.CELL_PATH, {"model": "m", "effort": "low"})
        self.assertEqual(env.sleeps, [1.5])

    def test_17_round_deadline_clips_wait(self):
        env = Env({("m", "low"): (503, None, None)})
        c = self.client(env)
        env.t = 597
        status, _, reason = c.get(collect.CELL_PATH, {"model": "m", "effort": "low"})
        self.assertEqual(env.sleeps, [3])
        self.assertEqual((status, reason), (None, "整轮超时"))
        self.assertEqual(len(env.calls), 1)

    def test_17b_remaining_cells_marked_timeout(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = os.path.join(tmp.name, "radar.json")
        summary = os.path.join(tmp.name, "s.md")
        env = Env({c: cell(*c, 5.0) for c in COMBOS}, cost=200)
        with mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            code = collect.run(data, summary, fetch=env.fetch, sleep=env.sleep,
                               now=lambda: NOW, monotonic=env.mono)
        self.assertEqual(code, 0)
        text = read_text(summary)
        self.assertIn("整轮超时", text)
        self.assertLess(len(env.calls), 1 + len(COMBOS))
        self.assertTrue(all(timeout <= 30 for _, _, timeout in env.calls))

    def test_18_redirect_fails_without_retry(self):
        env = Env({c: (302, None, None) for c in COMBOS})
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        with mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            code = collect.run(os.path.join(tmp.name, "r.json"), fetch=env.fetch, sleep=env.sleep,
                               now=lambda: NOW, monotonic=env.mono)
        self.assertEqual(code, 1)
        self.assertEqual(len(env.calls), 1 + len(COMBOS))

    def test_21_bad_child_output(self):
        good = json.dumps({"status": 200, "retry_after": None, "body_b64": ""})
        cases = [(b"", 0), (b"not json\n", 0), (good.encode() + b"\n" + good.encode() + b"\n", 0),
                 (good.encode() + b"\n", 1), (b"[1]\n", 0), (b'{"status": "200"}\n', 0),
                 (b'{"status": true}\n', 0), (b'{"status": 200, "body_b64": "!!"}\n', 0)]
        for stdout, code in cases:
            with self.subTest(stdout=stdout, code=code):
                proc = subprocess.CompletedProcess([], code, stdout=stdout, stderr=b"")
                with mock.patch.object(collect.subprocess, "run", return_value=proc) as m:
                    c = collect.Client(collect.fetch_json, lambda s: None, time.monotonic)
                    c.start()
                    status, _, reason = c.get("/x", None)
                self.assertEqual((status, reason), (collect.STATUS_CHILD, "子进程异常"))
                self.assertEqual(m.call_count, 1)


# ---------------------------------------------------------------- 本机回环服务

class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            while True:
                line = self.rfile.readline()
                if line in (b"\r\n", b"\n", b""):
                    break
            self.server.hits += 1
            script = self.server.scripts[min(self.server.hits, len(self.server.scripts)) - 1]
            script(self.wfile)
        except (BrokenPipeError, ConnectionError, OSError):
            pass


class _Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def raw_response(status_line, headers, body=b""):
    head = status_line + "\r\n" + "".join("%s: %s\r\n" % h for h in headers) + "\r\n"
    data = head.encode() + body

    def script(w):
        w.write(data)
        w.flush()
    return script


def json_response(obj, extra=()):
    body = json.dumps(obj).encode()
    return raw_response("HTTP/1.1 200 OK", [("Content-Type", "application/json"),
                                           ("Content-Length", len(body)), *extra], body)


def drip(prefix, filler, count=100, delay=0.2):
    def script(w):
        w.write(prefix)
        w.flush()
        for _ in range(count):
            time.sleep(delay)
            w.write(filler)
            w.flush()
    return script


class LoopbackBase(unittest.TestCase):
    def serve(self, *scripts):
        server = _Server(("127.0.0.1", 0), _Handler)
        server.scripts = list(scripts)
        server.hits = 0
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        patcher = mock.patch.object(collect, "BASE", "http://127.0.0.1:%d" % server.server_address[1])
        patcher.start()
        self.addCleanup(patcher.stop)
        return server

    def child(self, path="/x"):
        proc = subprocess.run([sys.executable, "-I", SCRIPT, "--fetch-one", collect.BASE + path],
                              capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.decode())


class SlowResponseTests(LoopbackBase):
    def assert_times_out(self, script):
        server = self.serve(script)
        start = time.monotonic()
        result = collect.fetch_json("/x", None, 1)
        self.assertLess(time.monotonic() - start, 2)
        self.assertEqual(result, (collect.STATUS_TIMEOUT, None, None))
        needle = ("127.0.0.1:%d" % server.server_address[1]).encode()
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open("/proc/%s/cmdline" % pid, "rb") as f:
                    self.assertNotIn(needle, f.read(), "子进程仍在运行")
            except OSError:
                pass

    def test_19_slow_headers(self):
        self.assert_times_out(drip(b"HTTP/1.1 200 OK\r\n", b"X"))

    def test_19_slow_chunk_header(self):
        self.assert_times_out(drip(b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n", b"a"))

    def test_19_slow_body(self):
        self.assert_times_out(drip(b"HTTP/1.1 200 OK\r\nContent-Length: 1000\r\n\r\n", b"x"))


class ChildTests(LoopbackBase):
    def test_22_status_passthrough(self):
        self.serve(raw_response("HTTP/1.1 403 Forbidden", [("Content-Length", 0)]))
        self.assertEqual(self.child()["status"], 403)
        self.serve(raw_response("HTTP/1.1 429 Too Many Requests", [("Retry-After", "3"), ("Content-Length", 0)]))
        out = self.child()
        self.assertEqual((out["status"], out["retry_after"]), (429, "3"))
        self.serve(raw_response("HTTP/1.1 503 Service Unavailable", [("Content-Length", 0)]))
        self.assertEqual(self.child()["status"], 503)
        self.serve(raw_response("HTTP/1.1 302 Found", [("Location", "http://127.0.0.1:1/"), ("Content-Length", 0)]))
        self.assertEqual(self.child()["status"], 302)

    def test_22_ok_and_gzip(self):
        obj = {"model": "m", "effort": "low", "score": 1.5}
        self.serve(json_response(obj))
        out = self.child()
        self.assertEqual(json.loads(base64.b64decode(out["body_b64"])), obj)
        body = gzip.compress(json.dumps(obj).encode())
        self.serve(raw_response("HTTP/1.1 200 OK", [("Content-Encoding", "gzip"), ("Content-Length", len(body))], body))
        self.assertEqual(json.loads(base64.b64decode(self.child()["body_b64"])), obj)
        self.assertEqual(collect.fetch_json("/x", None, 10), (200, obj, None))

    def test_18_oversize_bodies(self):
        big = b"x" * (collect.MAX_BODY + 1)
        self.serve(raw_response("HTTP/1.1 200 OK", [("Content-Length", len(big))], big))
        self.assertIn("invalid", self.child())
        bomb = gzip.compress(b" " * (collect.MAX_BODY + 1))
        self.assertLess(len(bomb), collect.MAX_BODY)
        self.serve(raw_response("HTTP/1.1 200 OK", [("Content-Encoding", "gzip"), ("Content-Length", len(bomb))], bomb))
        self.assertIn("invalid", self.child())
        self.serve(raw_response("HTTP/1.1 200 OK", [("Content-Encoding", "br"), ("Content-Length", 2)], b"{}"))
        self.assertIn("invalid", self.child())
        self.assertEqual(collect.fetch_json("/x", None, 10)[0], collect.STATUS_INVALID)

    def test_invalid_response_not_retried(self):
        server = self.serve(raw_response("HTTP/1.1 200 OK", [("Content-Encoding", "br"), ("Content-Length", 2)], b"{}"))
        c = collect.Client(collect.fetch_json, lambda s: None, time.monotonic)
        c.start()
        self.assertEqual(c.get("/x", None)[0], collect.STATUS_INVALID)
        self.assertEqual(server.hits, 1)

    def test_multi_member_gzip(self):
        obj = {"model": "m", "effort": "low", "score": 42}
        text = json.dumps(obj).encode()
        body = gzip.compress(text[:10]) + gzip.compress(text[10:])
        self.serve(raw_response("HTTP/1.1 200 OK", [("Content-Encoding", "gzip"), ("Content-Length", len(body))], body))
        self.assertEqual(json.loads(base64.b64decode(self.child()["body_b64"])), obj)
        half = b" " * (collect.MAX_BODY // 2 + 1)
        body = gzip.compress(half) + gzip.compress(half)
        self.serve(raw_response("HTTP/1.1 200 OK", [("Content-Encoding", "gzip"), ("Content-Length", len(body))], body))
        self.assertIn("invalid", self.child())

    def test_403_with_slow_body_keeps_status(self):
        self.serve(drip(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 1000\r\n\r\n", b"x"))
        start = time.monotonic()
        self.assertEqual(self.child()["status"], 403)
        self.assertLess(time.monotonic() - start, 5)

    def test_403_with_truncated_chunked_body_keeps_status(self):
        self.serve(raw_response("HTTP/1.1 403 Forbidden", [("Transfer-Encoding", "chunked")], b"ff\r\nabc"))
        self.assertEqual(self.child()["status"], 403)

    def test_huge_retry_after(self):
        self.assertEqual(collect._retry_after_seconds("9" * 5000), 120)
        self.assertEqual(collect._retry_after_seconds("0007"), 7)
        self.assertEqual(collect._retry_after_seconds("0000"), 0)
        self.assertEqual(collect._retry_after_seconds("000121"), 120)

    def test_stdout_failure_after_write_is_ignored(self):
        saved = sys.stdout
        try:
            with mock.patch("builtins.print", side_effect=BrokenPipeError):
                collect._say("x")
            sys.stdout.close()
        finally:
            sys.stdout = saved

    def test_child_rejects_foreign_host(self):
        proc = subprocess.run([sys.executable, "-I", SCRIPT, "--fetch-one", "http://example.com/"],
                              capture_output=True, timeout=20)
        self.assertIn("error", json.loads(proc.stdout.decode()))

    def test_22_parent_behaviour(self):
        def client():
            return collect.Client(collect.fetch_json, lambda s: sleeps.append(s), time.monotonic)

        sleeps = []
        server = self.serve(raw_response("HTTP/1.1 403 Forbidden", [("Content-Length", 0)]))
        c = client()
        c.start()
        self.assertEqual(c.get("/x", None)[0], 403)
        self.assertTrue(c.denied)
        self.assertEqual(server.hits, 1)

        sleeps.clear()
        server = self.serve(raw_response("HTTP/1.1 429 Too Many Requests", [("Retry-After", "3"), ("Content-Length", 0)]),
                            json_response({"a": 1}))
        c = client()
        c.start()
        self.assertEqual(c.get("/x", None)[:2], (200, {"a": 1}))
        self.assertIn(3, sleeps)
        self.assertEqual(server.hits, 2)

        sleeps.clear()
        server = self.serve(raw_response("HTTP/1.1 503 Service Unavailable", [("Content-Length", 0)]))
        c = client()
        c.start()
        self.assertEqual(c.get("/x", None)[0], 503)
        self.assertEqual(server.hits, 3)
        self.assertIn(5, sleeps)
        self.assertIn(15, sleeps)

        sleeps.clear()
        server = self.serve(raw_response("HTTP/1.1 302 Found", [("Location", "http://127.0.0.1:1/"), ("Content-Length", 0)]))
        c = client()
        c.start()
        self.assertEqual(c.get("/x", None)[0], 302)
        self.assertEqual(server.hits, 1)


class StdoutTests(RunBase):
    def test_closed_stdout_pipe_keeps_exit_zero(self):
        code = (
            "import sys, time\n"
            "sys.path.insert(0, %r)\n"
            "import collect\n"
            "def fetch(path, params, timeout):\n"
            "    if path == collect.BINDING_PATH:\n"
            "        return 200, {'enabled': True, 'production_read_verified': True, 'model_efforts': [{'model': 'm', 'effort': 'low'}]}, None\n"
            "    return 200, {'model': 'm', 'effort': 'low', 'score': 42.0}, None\n"
            "sys.exit(collect.run(%r, None, fetch=fetch, sleep=lambda s: None, now=lambda: 'T', monotonic=time.monotonic))\n"
        ) % (os.path.join(ROOT, "scripts"), self.data)
        r, w = os.pipe()
        os.close(r)
        try:
            proc = subprocess.run([sys.executable, "-I", "-c", code], stdout=w, stderr=subprocess.PIPE, timeout=30)
        finally:
            os.close(w)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(self.scores(), {("m", "low"): 42.0})


class CliTests(unittest.TestCase):
    def test_missing_data_arg(self):
        proc = subprocess.run([sys.executable, "-I", SCRIPT], capture_output=True)
        self.assertEqual(proc.returncode, 2)


if __name__ == "__main__":
    unittest.main()
