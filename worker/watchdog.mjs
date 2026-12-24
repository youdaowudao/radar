// 可直接粘贴到 Cloudflare Worker 编辑器；不需要 npm 依赖或构建。
const API = "https://api.github.com/repos/youdaowudao/radar";
const FIRST_CHECK = "57 0,6,12,18 * * *";
const SECOND_CHECK = "17 1,7,13,19 * * *";
const EFFORTS = new Set(["low", "medium", "high", "xhigh", "max", "ultra", "persistent"]);
const TIME_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;

export function roundForEvent(controller) {
  const delay = controller.cron === FIRST_CHECK ? 20 : controller.cron === SECOND_CHECK ? 40 : null;
  if (delay === null || !Number.isSafeInteger(controller.scheduledTime)) {
    throw new Error("不支持的定时事件，请核对两条 Cron 配置");
  }
  // 事件时间可以带秒、毫秒或有少量迟到，不能要求恰好是整分。
  // 以 Cron 的六小时周期向前定位最近检查点，再归一到原计划点的 00 秒。
  // 仍使用 scheduledTime，不使用处理函数实际开始时的 Date.now()。
  const period = 6 * 60 * 60_000;
  const minute = 37 * 60_000;
  const shifted = controller.scheduledTime - delay * 60_000;
  const start = new Date(Math.floor((shifted - minute) / period) * period + minute);
  if (!Number.isFinite(start.getTime())) throw new Error("无效的定时事件时间");
  return { start: start.getTime(), round_start: start.toISOString().replace(".000Z", "Z"), check: delay === 20 ? 1 : 2 };
}

export function isComplete(data, start, now) {
  if (!data || typeof data !== "object" || !Array.isArray(data.scores) || data.scores.length === 0 ||
      typeof data.updated_at !== "string" || !TIME_RE.test(data.updated_at)) return false;
  const updated = Date.parse(data.updated_at);
  if (!Number.isFinite(updated) || new Date(updated).toISOString().replace(".000Z", "Z") !== data.updated_at ||
      updated < start || updated > now) return false;
  const seen = new Set();
  for (const cell of data.scores) {
    if (!cell || typeof cell !== "object" || typeof cell.model !== "string" || !cell.model ||
        !EFFORTS.has(cell.effort) || !("score" in cell) ||
        (cell.score !== null && (typeof cell.score !== "number" || !Number.isFinite(cell.score) || cell.score < 0 || cell.score > 150))) return false;
    const key = JSON.stringify([cell.model, cell.effort]);
    if (seen.has(key)) return false;
    seen.add(key);
  }
  return true;
}

export async function checkRound(controller, env, options = {}) {
  const round = roundForEvent(controller);
  const now = options.now ?? Date.now();
  if (!Number.isFinite(now) || round.start > now) throw new Error("定时事件的计划点不能在未来");
  if (typeof env.RADAR_GITHUB_TOKEN !== "string" || !env.RADAR_GITHUB_TOKEN.trim()) {
    throw new Error("缺少 Worker Secret：RADAR_GITHUB_TOKEN");
  }
  const fetcher = options.fetch ?? globalThis.fetch;
  const logger = options.log ?? ((message) => console.log(message));
  const log = (action, extra = {}) => logger({
    round_start: round.round_start, check: round.check, action,
    scheduled_time: new Date(controller.scheduledTime).toISOString(),
    checked_at: new Date(now).toISOString(), ...extra,
  });
  const request = async (path, method, body) => {
    try {
      return await fetcher(API + path, {
        method,
        headers: {
          Accept: method === "GET" ? "application/vnd.github.raw+json" : "application/vnd.github+json",
          Authorization: "Bearer " + env.RADAR_GITHUB_TOKEN,
          "User-Agent": "radar-watchdog",
          "X-GitHub-Api-Version": "2026-03-10",
          ...(body ? { "Content-Type": "application/json" } : {}),
        },
        ...(body ? { body: JSON.stringify(body) } : {}),
        cache: "no-store",
        // Workers 不支持 redirect: "error"；manual 返回 3xx 后由调用方按失败处理。
        redirect: "manual",
        signal: AbortSignal.timeout(10_000),
      });
    } catch (error) {
      // 只保留白名单异常类别，不输出原始异常、请求或响应正文。
      const type = ["TypeError", "TimeoutError", "AbortError"].includes(error?.name) ? error.name : "Error";
      log("request-failed", { method, error_type: type });
      const reason = type === "TimeoutError" || type === "AbortError" ? "请求超时" :
        type === "TypeError" ? "请求参数或网络错误" : "网络请求失败";
      throw new Error("GitHub " + method + " " + reason + "（" + type + "）");
    }
  };

  let complete = false;
  try {
    const response = await request("/contents/public/radar.json?ref=main", "GET");
    if (!response.ok) {
      log("read-unavailable", { status: response.status });
    } else {
      complete = isComplete(await response.json(), round.start, now);
    }
  } catch {
    log("read-unavailable");
  }
  if (complete) {
    log("skip");
    return { action: "skip", ...round };
  }

  // 排队/运行不等于本轮成功。补跑交给 Actions 串行，并在真正开始时再次检查数据。
  // 每个检查事件最多发出一次 dispatch；第二次固定检查负责再次核对。
  const response = await request("/actions/workflows/collect.yml/dispatches", "POST", {
    ref: "main",
    inputs: { round_start: round.round_start },
  });
  if (!response.ok) {
    log("dispatch-failed", { status: response.status });
    throw new Error("GitHub 补触发失败（HTTP " + response.status + "），请检查仓库授权及 Actions 读写权限");
  }
  log("dispatch");
  return { action: "dispatch", ...round };
}

export default {
  async scheduled(controller, env) {
    await checkRound(controller, env);
  },
  fetch() {
    return new Response("Not Found", { status: 404 });
  },
};
