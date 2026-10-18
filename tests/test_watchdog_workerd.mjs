// 使用 Miniflare 的真实 workerd fetch，拦截上游响应而不替换 Worker 内部 fetch。
// MINIFLARE_MODULE 可指向已有 Wrangler 安装附带的 miniflare/dist/src/index.js。
import test from "node:test";
import assert from "node:assert/strict";
import { mkdirSync, readFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const scratch = resolve("research/watchdog-workerd");
mkdirSync(scratch, { recursive: true });
process.env.TMPDIR = scratch;
const library = await import(process.env.MINIFLARE_MODULE
  ? pathToFileURL(resolve(process.env.MINIFLARE_MODULE)).href : "miniflare");
const { Miniflare, convertV4MiniflareOptions } = library;
const ResponseClass = library.Response ?? Response;
const source = readFileSync(new URL("../worker/watchdog.mjs", import.meta.url), "utf8");
const token = "test-only-placeholder";
const first = "57 0,6,12,18 * * *";
const second = "17 1,7,13,19 * * *";
const entry = `
import { checkRound } from "../worker/watchdog.mjs";
export default {
  async fetch(request) {
    const logs = [];
    const second = new URL(request.url).pathname === "/second";
    try {
      const result = await checkRound({
        cron: second ? ${JSON.stringify(second)} : ${JSON.stringify(first)},
        scheduledTime: Date.parse(second ? "2026-10-18T13:17:46.420Z" : "2026-10-18T12:57:47.185Z"),
      }, { RADAR_GITHUB_TOKEN: ${JSON.stringify(token)} }, {
        now: Date.parse("2026-10-18T14:00:00Z"), log: value => logs.push(value),
      });
      return Response.json({result, logs});
    } catch (error) {
      return Response.json({error: error.message, logs}, {status:500});
    }
  }
};`;

async function runtime(workerSource = source) {
  const calls = [];
  const state = { updated: "2026-10-18T07:44:35Z", getStatus: 200, postStatus: 204 };
  const options = {
    modules: [
      { type: "ESModule", path: resolve("tests/workerd-entry.mjs"), contents: entry },
      { type: "ESModule", path: resolve("worker/watchdog.mjs"), contents: workerSource },
    ],
    modulesRoot: resolve("."), compatibilityDate: "2026-10-18", cf: false,
    outboundService: async request => {
      const url = new URL(request.url);
      assert.equal(url.origin, "https://api.github.com");
      assert.equal(request.headers.get("Authorization"), "Bearer " + token);
      assert.equal(request.headers.get("User-Agent"), "radar-watchdog");
      calls.push({ method: request.method, path: url.pathname, body: request.method === "POST" ? await request.json() : null });
      if (request.method === "GET") {
        assert.equal(url.pathname, "/repos/youdaowudao/radar/contents/public/radar.json");
        assert.equal(url.search, "?ref=main");
        return state.getStatus === 200 ? ResponseClass.json({
          updated_at: state.updated, scores: [{model: "m", effort: "high", score: 100}],
        }) : new ResponseClass(null, {status: state.getStatus, headers: {Location: "https://example.invalid/"}});
      }
      assert.equal(url.pathname, "/repos/youdaowudao/radar/actions/workflows/collect.yml/dispatches");
      return new ResponseClass(null, {status: state.postStatus, headers: {Location: "https://example.invalid/"}});
    },
  };
  const mf = new Miniflare(convertV4MiniflareOptions ? convertV4MiniflareOptions(options) : options);
  return { mf, calls, state };
}

test("真实 Workers fetch 复现旧配置：GET/POST 均在出网前 TypeError", async () => {
  const {mf, calls} = await runtime(source.replace('redirect: "manual"', 'redirect: "error"'));
  try {
    const response = await mf.dispatchFetch("http://localhost/first");
    assert.equal(response.status, 500);
    const result = await response.json();
    assert.match(result.error, /POST.*TypeError/);
    assert.deepEqual(result.logs.filter(log => log.action === "request-failed").map(log => [log.method, log.error_type]),
      [["GET", "TypeError"], ["POST", "TypeError"]]);
    assert.equal(calls.length, 0);
  } finally { await mf.dispose(); }
});

test("真实 Workers fetch 读取旧数据、补触发固定轮次，第二次读取新数据跳过", async () => {
  const {mf, calls, state} = await runtime();
  try {
    const firstResponse = await mf.dispatchFetch("http://localhost/first");
    assert.equal(firstResponse.status, 200);
    assert.equal((await firstResponse.json()).result.action, "dispatch");
    assert.deepEqual(calls.map(call => call.method), ["GET", "POST"]);
    assert.deepEqual(calls[1].body, {ref: "main", inputs: {round_start: "2026-10-18T12:37:00Z"}});
    state.updated = "2026-10-18T12:59:00Z";
    const next = await (await mf.dispatchFetch("http://localhost/second")).json();
    assert.equal(next.result.action, "skip");
    assert.equal(next.result.check, 2);
    assert.deepEqual(calls.map(call => call.method), ["GET", "POST", "GET"]);
    assert.equal(JSON.stringify(next).includes(token), false);
  } finally { await mf.dispose(); }
});

test("真实 Workers fetch 不跟随 GET/POST 重定向，也不把重定向算补跑成功", async () => {
  const {mf, calls, state} = await runtime();
  try {
    state.getStatus = 302;
    state.postStatus = 307;
    const response = await mf.dispatchFetch("http://localhost/first");
    const result = await response.json();
    assert.equal(response.status, 500);
    assert.match(result.error, /HTTP 307/);
    assert.equal(result.logs[0].status, 302);
    assert.equal(result.logs.at(-1).status, 307);
    assert.deepEqual(calls.map(call => call.method), ["GET", "POST"]);
  } finally { await mf.dispose(); }
});
