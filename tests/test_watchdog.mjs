import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import worker, { checkRound, isComplete, roundForEvent } from "../worker/watchdog.mjs";

const FIRST = "57 0,6,12,18 * * *";
const SECOND = "17 1,7,13,19 * * *";
const ENV = { RADAR_GITHUB_TOKEN: "test-only-placeholder" };
const NOW = Date.parse("2026-10-18T01:17:00Z");
const START = Date.parse("2026-10-18T00:37:00Z");
const event = (cron = FIRST, time = "2026-10-18T00:57:00Z") => ({ cron, scheduledTime: Date.parse(time) });
const data = (updated_at = "2026-10-18T00:38:00Z") => ({ updated_at, scores: [{ model: "gpt-6-astra", effort: "high", score: 100.5 }] });

function harness(response, postStatus = 204) {
  const calls = [], logs = [];
  return {
    calls, logs,
    options: {
      now: NOW,
      log: (message) => logs.push(message),
      fetch: async (url, init) => {
        calls.push({ url, ...init });
        if (init.method === "POST") return new Response(null, { status: postStatus });
        if (response instanceof Error) throw response;
        return response instanceof Response ? response : Response.json(response);
      },
    },
  };
}

test("两条 Cron 在四个 UTC 计划点均映射到同一轮，第二次跨小时", () => {
  for (const hour of [0, 6, 12, 18]) {
    const start = Date.UTC(2026, 9, 18, hour, 37);
    for (const [cron, minutes, check] of [[FIRST, 20, 1], [SECOND, 40, 2]]) {
      assert.deepEqual(roundForEvent({ cron, scheduledTime: start + minutes * 60_000 }), {
        start, round_start: new Date(start).toISOString().replace(".000Z", "Z"), check,
      });
    }
  }
});

test("配置文件的定时表达式与处理器一致，每天只有八次检查", () => {
  const config = JSON.parse(readFileSync(new URL("../worker/wrangler.jsonc", import.meta.url), "utf8"));
  assert.deepEqual(config.triggers.crons, [FIRST, SECOND]);
  assert.equal(config.workers_dev, false);
});

test("错误的 Cron 或无效事件时间在发请求前被拒绝", () => {
  for (const controller of [event("17 0,6,12,18 * * *", "2026-10-18T00:17:00Z"),
    { cron: FIRST, scheduledTime: NaN }, { cron: FIRST, scheduledTime: Infinity },
    { cron: FIRST, scheduledTime: 0.5 }, { cron: FIRST, scheduledTime: "2026-10-18T00:57:00Z" },
    { cron: FIRST, scheduledTime: 9_000_000_000_000_000 }]) {
    assert.throws(() => roundForEvent(controller));
  }
});

test("复现 Cloudflare 生产日志的秒与毫秒，两次检查均归属 14:37 新加坡这轮", () => {
  for (const [cron, time, check] of [
    [FIRST, "2026-10-18T06:57:45.676Z", 1],
    [SECOND, "2026-10-18T07:17:46.282Z", 2],
  ]) {
    assert.deepEqual(roundForEvent(event(cron, time)), {
      start: Date.parse("2026-10-18T06:37:00Z"),
      round_start: "2026-10-18T06:37:00Z", check,
    });
  }
});

test("秒级和分钟级延迟均按对应 Cron 的最近检查点定位，原计划点始终归零秒", () => {
  for (const hour of [0, 6, 12, 18]) {
    const start = Date.UTC(2026, 9, 18, hour, 37);
    for (const [cron, minutes, check] of [[FIRST, 20, 1], [SECOND, 40, 2]]) {
      for (const jitter of [1, 999, 45_676, 59_999, 60_000, 5 * 60_000 + 282, 2 * 60 * 60_000]) {
        const result = roundForEvent({ cron, scheduledTime: start + minutes * 60_000 + jitter });
        assert.equal(result.start, start);
        assert.equal(result.round_start, new Date(start).toISOString().replace(".000Z", "Z"));
        assert.equal(result.check, check);
      }
    }
  }
});

test("第一次与第二次检查的边界各自固定，检查点前一毫秒仍属于前一轮", () => {
  const start = Date.parse("2026-10-18T06:37:00Z");
  for (const [cron, minutes] of [[FIRST, 20], [SECOND, 40]]) {
    const scheduledTime = start + minutes * 60_000;
    assert.equal(roundForEvent({ cron, scheduledTime: scheduledTime - 1 }).start, start - 6 * 60 * 60_000);
    assert.equal(roundForEvent({ cron, scheduledTime }).start, start);
  }
  assert.equal(roundForEvent(event(SECOND, "2026-01-01T00:00:45.676Z")).round_start, "2025-12-31T18:37:00Z");
});

test("生产时间格式的旧数据会补触发，第二次检查遇到完整新数据则跳过", async () => {
  const first = harness(data("2026-10-18T04:15:26Z"));
  first.options.now = Date.parse("2026-10-18T06:57:45.676Z");
  const result = await checkRound(event(FIRST, "2026-10-18T06:57:45.676Z"), ENV, first.options);
  assert.equal(result.action, "dispatch");
  assert.deepEqual(JSON.parse(first.calls[1].body), { ref: "main", inputs: { round_start: "2026-10-18T06:37:00Z" } });
  assert.equal(first.logs.at(-1).scheduled_time, "2026-10-18T06:57:45.676Z");
  const second = harness(data("2026-10-18T06:58:55Z"));
  second.options.now = Date.parse("2026-10-18T07:17:46.282Z");
  assert.equal((await checkRound(event(SECOND, "2026-10-18T07:17:46.282Z"), ENV, second.options)).action, "skip");
  assert.equal(second.calls.length, 1);
});

test("实际启动延迟跨到下一轮，仍使用 scheduledTime 对应的原计划点", async () => {
  const h = harness(data("2026-10-17T20:54:59Z"));
  h.options.now = Date.parse("2026-10-18T08:00:00Z");
  const result = await checkRound(event(), ENV, h.options);
  assert.equal(result.round_start, "2026-10-18T00:37:00Z");
  assert.equal(result.action, "dispatch");
});

test("04:54 新加坡的上一轮数据不能覆盖 08:37 本轮", async () => {
  const h = harness(data("2026-10-17T20:54:59Z"));
  const result = await checkRound(event(), ENV, h.options);
  assert.equal(result.action, "dispatch");
  assert.equal(h.calls.length, 2);
  assert.match(h.calls[0].url, /\/contents\/public\/radar.json\?ref=main$/);
  assert.equal(h.calls[0].cache, "no-store");
  const dispatch = h.calls[1];
  assert.match(dispatch.url, /\/actions\/workflows\/collect.yml\/dispatches$/);
  assert.deepEqual(JSON.parse(dispatch.body), { ref: "main", inputs: { round_start: "2026-10-18T00:37:00Z" } });
  assert.equal(JSON.stringify(h.logs).includes(ENV.RADAR_GITHUB_TOKEN), false);
});

test("本轮已完整成功，两个检查都不派发任务", async () => {
  for (const controller of [event(), event(SECOND, "2026-10-18T01:17:00Z")]) {
    const h = harness(data());
    assert.equal((await checkRound(controller, ENV, h.options)).action, "skip");
    assert.equal(h.calls.length, 1);
  }
});

test("第一轮补跑成功，第二次检查跳过", async () => {
  const first = harness(data("2026-10-17T20:54:59Z"));
  assert.equal((await checkRound(event(), ENV, first.options)).action, "dispatch");
  const second = harness(data("2026-10-18T00:58:00Z"));
  assert.equal((await checkRound(event(SECOND, "2026-10-18T01:17:00Z"), ENV, second.options)).action, "skip");
});

test("第一次失败或仅部分成功，第二次仍仅派发一个补跑", async () => {
  for (const controller of [event(), event(SECOND, "2026-10-18T01:17:00Z")]) {
    const h = harness(data("2026-10-17T20:54:59Z"));
    assert.equal((await checkRound(controller, ENV, h.options)).action, "dispatch");
    assert.equal(h.calls.filter((call) => call.method === "POST").length, 1);
  }
});

test("不把未知读取结果当成功，403、丢文件、坏 JSON 或网络异常均交给 Actions 复查", async () => {
  for (const response of [new Response(null, { status: 403 }), new Response(null, { status: 404 }),
    new Response("invalid json"), new Error("request details must not be logged")]) {
    const h = harness(response);
    assert.equal((await checkRound(event(), ENV, h.options)).action, "dispatch");
    assert.equal(h.logs[0].action, "read-unavailable");
    assert.equal(JSON.stringify(h.logs).includes("request details"), false);
  }
});

test("兼容返回运行详情的 200 和无正文的 204", async () => {
  for (const status of [200, 204]) {
    const h = harness(data(null), status);
    assert.equal((await checkRound(event(), ENV, h.options)).action, "dispatch");
  }
});

test("补触发被拒后明确失败，不自动连续派发", async () => {
  const h = harness(data(null), 403);
  await assert.rejects(checkRound(event(), ENV, h.options), /HTTP 403/);
  assert.equal(h.calls.filter((call) => call.method === "POST").length, 1);
  assert.equal(h.logs.at(-1).action, "dispatch-failed");
});

test("补触发超时不泄露原始异常内容", async () => {
  const h = harness(data(null));
  const fetcher = h.options.fetch;
  h.options.fetch = (url, init) => {
    if (init.method === "POST") throw new Error(ENV.RADAR_GITHUB_TOKEN);
    return fetcher(url, init);
  };
  await assert.rejects(checkRound(event(), ENV, h.options), (error) => {
    assert.match(error.message, /POST 请求失败或超时/);
    assert.equal(error.message.includes(ENV.RADAR_GITHUB_TOKEN), false);
    return true;
  });
});

test("缺少凭据或未来事件在发请求前失败", async () => {
  const h = harness(data());
  await assert.rejects(checkRound(event(), {}, h.options), /RADAR_GITHUB_TOKEN/);
  await assert.rejects(checkRound(event(), ENV, { ...h.options, now: START - 1 }), /未来/);
  assert.equal(h.calls.length, 0);
});

test("未来时间、无效日期、空分数数组及非法格子不算完整更新", () => {
  for (const obj of [null, {}, data(null), data("2026-10-18T01:17:01Z"), data("2026-02-30T00:38:00Z"),
    { ...data(), scores: [] }, { ...data(), scores: [null] },
    { ...data(), scores: [{ model: "m", effort: "high", score: true }] },
    { ...data(), scores: [{ model: "m", effort: "high", score: NaN }] },
    { ...data(), scores: [data().scores[0], data().scores[0]] }]) {
    assert.equal(isComplete(obj, START, NOW), false);
  }
  const obj = data();
  obj.scores[0].score = null;
  assert.equal(isComplete(obj, START, NOW), true);
});

test("公开 HTTP 访问不会触发采集", async () => {
  assert.equal((await worker.fetch()).status, 404);
});
