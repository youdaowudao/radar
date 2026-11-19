# 智商雷达 · 开发文档

- 版本：v1.3，跟进主站「降智雷达」四题总分
- 日期：2026-11-18
- 原始 v1 评审：两位独立评审人共 5 轮，最终版本双方均「通过」；本次扩展另有离线测试。
- 范围：**数据采集**与**展示页面**。部署方法见 `docs/DEPLOY.md`（单独文档）。

---

## 1. 目标与范围

把 https://codexradar.com/ 主站「降智雷达」（`#stationmaster-round`）总分矩阵定期采集下来，保存为本地 JSON，用自己的静态页面展示，嵌入宿主中转站的自定义菜单。访问者只访问我们的域名。

**要做：**

- 每天 4 个固定计划点采集主站分数，存为 `public/radar.json`；每轮由独立 Worker 在计划后 20、40 分钟各检查一次，未完整更新时补触发。
- 静态页面展示「模型 × 推理档位」矩阵：纵向模型，横向档位，顺序固定 `Low → Medium → High → XHigh → Max → Ultra`。
- 每格只显示分数（一位小数）和 0–150 的进度条。
- 深色（默认）与浅色两套主题，用户可切换。适配手机。
- 单格成绩无效时沿用该格上次的分数，页面只通过「更新时间」不再前进来体现。

**不做：** 费用、耗时、题次、样本量、题型分类、题库信息、社区评价、历史趋势、详情弹窗、后台、数据库、任何第三方资源或统计脚本。

**约束：**

- 只使用主站首页当前展示的「降智雷达」总分，不替换数据源。
- 项目内任何地方（代码、请求头、文件名、页面标题、响应头）都不出现宿主中转站的名称或相关标识。
- 采集不用浏览器，只用普通 HTTP GET。

---

## 2. 数据来源（2026-11-18 实测核实）

主站首页「降智雷达」区块由服务端直接渲染，数据来自一个公开静态文件。采集器每轮只请求这一个文件：

| 用途 | 请求 | 说明 |
|---|---|---|
| 全部格子 | `GET https://codexradar.com/data/codex-four-task-results.json` | 校验 `schema`、`protocol`、`task_weights` 和 `score_max`。每行读取 `model`、`effort`、`combined.score`、`pompeii.score100`、`pelican.score`、`candy.correct` |

实测行为：

- 当前 `schema` 为 `codex-four-task-results/1`，`protocol` 为 `codex-four-weighted-150-v2`。上游每轮参测清单可能不同。2026-11-19 的发布覆盖 4 个模型、24 个组合，各模型均有六档。
- 文件提供分项成绩。按首页公布的权重汇总，满分 150。秦始皇读取评审后的最终分 `combined.score`。
  `总分 = combined.score × 0.60 + (pompeii.score100 / 100) × 45 + pelican.score × 0.225 + (candy.correct ? 22.5 : 0)`
  2026-11-18 实测全部 58 格与首页总分数据逐格一致。
- 文件按上游评测轮次整体替换（`round_id` 带日期），两轮之间多次采集内容相同属正常。页面更新时间仍是本项目最近一次完整采集时间。
- **User-Agent 限制**：`Python-urllib/*` 会被 Cloudflare 以 `403 error 1010` 拒绝；真实浏览器 UA 正常。
- 原版「雷达分」曾读 `/api/radar-bench-score`。v1.2 切换到「降智雷达」的 `/data/codex-three-task-results.json`，该三题文件停在 2026-10-27。v1.3 跟随同一区块的四题成绩，切换时整表刷新为同一轮数据。

---

## 3. 总体架构与目录

```
GitHub Actions（UTC 00:37、06:37、12:37、18:37；实际触发可能延迟）
  └─ scripts/check_round.py        检查本轮是否已完整更新；已完成则跳过
  └─ python3 scripts/collect.py      读旧 radar.json → 请求主站 → 校验 → 合并 → 写新 radar.json
  └─ git commit + push（有变化才提交）
  └─ scripts/check_round.py        核验完整更新时间；部分成功也标记工作流失败
        └─ 静态托管平台自动部署（见 DEPLOY.md）
              └─ 用户访问 index.html → 读取同源 radar.json → 渲染矩阵

Cloudflare Worker（独立于 GitHub cron，每个计划点后 20、40 分钟各检查一次）
  └─ 读取 main 分支 radar.json → 本轮未完整成功或读取结果未知 → workflow_dispatch
        └─ 同一个 Actions 工作流串行执行，并再次检查最新数据，避免重复采集
```

仓库目录：

```
public/
  index.html            展示页（单文件，内联 CSS/JS）
  radar.json            数据文件（采集器生成并提交）
scripts/
  collect.py            采集器（仅 Python 标准库，兼容 3.10+）
  check_round.py        固定轮次判断、采集前去重与采集后核验
worker/
  watchdog.mjs         独立定时兜底，无第三方依赖
  wrangler.jsonc       两条 UTC Cron 与 Worker 配置
tests/
  test_collect.py       采集器离线单测（unittest）
  test_check_round.py   轮次与核验离线单测（unittest）
  test_watchdog.mjs     Worker 离线单测（Node.js 内置测试）
  test_watchdog_workerd.mjs 真实 Workers fetch 的请求兼容性与补跑回归
  fixtures/             单测与本地预览用的样例 JSON
.github/workflows/
  collect.yml           定时采集
docs/
  DEVELOPMENT.md        本文档
  DEPLOY.md             部署文档
vercel.json             静态托管配置（内容见 DEPLOY.md）
.gitignore              至少忽略 research/
```

改用 Cloudflare Pages 时，按 `DEPLOY.md` 另加 `public/_headers`。

`research/`（探索与讨论记录）不入库。

---

## 4. 数据文件 `public/radar.json`

```json
{
  "updated_at": "2026-10-17T09:30:12Z",
  "scores": [
    { "model": "gpt-6.1-sol", "effort": "low", "score": 81.75471971832992 },
    { "model": "gpt-6-astra", "effort": "xhigh", "score": 116.20722598973606 },
    { "model": "gpt-6-sol", "effort": "ultra", "score": null }
  ]
}
```

| 字段 | 类型 | 含义 |
|---|---|---|
| `updated_at` | 字符串（UTC，ISO 8601，秒级，`Z` 结尾）或 `null` | **本项目最近一次「全部格子都读取成功」的采集完成时间**，不是主站数据的生成时间。只要有一格失败，本轮就不更新它 |
| `scores[]` | 数组 | 当前清单中的每个组合一条，顺序与成绩文件 `rows` 一致 |
| `protocol`、`round_id` | 可选字符串 | 当前评分协议和上游评测轮次。采集读取到有效的轮次编号时记录 |
| `retained_scores[]` | 可选数组 | 本轮缺少分数的组合各保留一条最近的历史数值，同时记录原评分协议及当时完整采集时间 |
| `model` | 字符串 | 原始模型 id，原样保存、原样显示（如 `gpt-6-astra`） |
| `effort` | 字符串 | 只会是 `low`/`medium`/`high`/`xhigh`/`max`/`ultra` 之一 |
| `score` | 数字或 `null` | 按第 2 节公式合成的总分，不做四舍五入；`null` 表示暂无数据（页面显示 `—`，绝不显示 0） |

- `(model, effort)` 不重复。
- 首次入库内容：`{"updated_at": null, "scores": []}`。
- 写文件格式：UTF-8，`json.dumps(obj, ensure_ascii=False, indent=2)` + 末尾换行，保证同样内容得到同样字节（内容不变就不提交）。

---

## 5. 采集器 `scripts/collect.py`

### 5.1 命令行

```
python3 -I scripts/collect.py --data public/radar.json [--summary PATH]
```

- `--data`：读取旧数据并写回新数据的路径。
- `--summary`：可选，写出本轮摘要（同时作为提交信息，见 6.2）。若与 `--data` 指向同一文件（`os.path.realpath` 相同，或文件已存在时 `os.path.samefile` 为真）→ 参数错误，退出码 2，不发任何请求。
- `--fetch-one URL`：内部用途，仅供父进程以子进程方式调用（见 5.5「时限」），不要手动使用。

### 5.2 请求规范

| 项 | 值 |
|---|---|
| 主机 | 固定 `https://codexradar.com`（代码常量，不从响应中读取任何地址） |
| User-Agent | 真实桌面 Chrome UA，模块常量 `USER_AGENT`，例：`Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36` |
| 其他请求头 | `Accept: application/json, text/plain, */*`、`Accept-Language: zh-CN,zh;q=0.9`、`Accept-Encoding: gzip`（不声明 br，标准库无法解 br） |
| 成绩文件 | `/data/codex-four-task-results.json`，无查询参数 |
| 节奏 | 串行；相邻两次请求（含重试）至少间隔 1.5 秒 |
| 超时 | 单次请求（DNS、连接、响应头、响应体全过程）硬上限 30 秒，由子进程超时强制保证；整轮上限 10 分钟。见 5.5「时限」 |
| 响应体 | 接收的原始字节与解压后的字节各自上限 1 MiB，超出即失败；`Content-Encoding: gzip` 时解压，其他非 identity 编码按失败处理；必须是 JSON 对象 |
| 重定向 | 不自动跟随（自定义 `HTTPRedirectHandler` 返回 `None`），任何 3xx 都按失败处理、不重试 |
| JSON 解析 | `json.loads(..., parse_constant=拒绝)`，不接受 `NaN`/`Infinity` 字面量 |

### 5.3 主流程

```
1. 读取旧 radar.json → old（规则见下方「旧文件读取」）
2. 请求成绩文件：
   - 失败 / 非对象 / schema、protocol、task_weights 或 score_max 不符合第 2 节 / rows 不是非空数组
     / 有元素不是对象，或 model、effort 不是非空字符串
     → 不写文件，退出码 1
   - 取 rows，按 (model, effort) 去重（保留第一条）；effort 不在六档内的组合丢弃并警告 → 本轮清单 combos
   - combos 为空 → 同上，退出码 1
3. 对 combos 每一行按 5.4 合成总分，得到每格结果：成功(score) 或 失败(原因)
4. 整轮判定（先于合并）：
   - 成功格数为 0 → 不写文件，退出码 1
   - 触发空数据保护（5.7）→ 不写文件，退出码 1
5. 合并（5.6）→ new
6. 先写摘要文件（若指定 --summary；写失败 → 退出码 2，数据文件未动）
7. new 与旧文件字节相同 → 不写；否则原子写入（同目录临时文件 + os.replace；失败 → 退出码 2，数据文件仍是旧的）
8. 按 5.8 返回退出码
```

顺序保证：**任何非 0 退出码，数据文件都没有被改动**；数据文件被替换之后不再有可能失败的步骤。

**旧文件读取**：文件不存在、不是合法 JSON、顶层不是对象或 `scores` 不是数组 → 视为无旧数据（old 为空，`updated_at` 视为 `null`），打印警告。`scores` 中单条记录若 `model` 不是非空字符串、`effort` 不在六档内、`score` 不是 `null` 或 0–150 的有限数字，或 `(model, effort)` 重复（保留第一条），该条视为不存在。旧 `updated_at` 不是 `…Z` 格式的有效时间则视为 `null`。

### 5.4 单格合成（全部满足才算成功）

1. 行内 `combined`、`pompeii`、`pelican`、`candy` 都是对象，且分别含 `score`、`score100`、`score`、`correct` 键；缺任一 → 失败（原因「缺少 xxx.yyy」）。
2. 四者有任一为 `null` → 成功，`score` 为 `null`（该档有题目尚未出结果）。
3. 否则三个数字分项必须是 0–100 的有限数（排除布尔值），`correct` 必须是布尔值。校验失败时返回「分项分数无效」或「糖果结果无效」。
4. 成功时按第 2 节公式得到 0–150 的总分。

成绩文件的 `schema`、`protocol`、`task_weights`、`score_max` 需符合第 2 节。任一不符时整轮失败、保留旧数据，待核对上游规则后更新。

### 5.5 重试与中止

| 情况 | 处理 |
|---|---|
| 网络错误、超时、`500`/`502`/`503`/`504`、`520`–`527` | 最多重试 2 次，等待 5 秒、15 秒 |
| `429` | `Retry-After` 为非负整数秒则按其等待（上限 120 秒）；缺失、日期格式或非法值一律等 30 秒；最多重试 2 次 |
| 3xx（不跟随） | 不重试，本轮失败 |
| `401`/`403`（含 Cloudflare 1xxx 拒绝页）及其他 4xx | 不重试，本轮失败 |
| 校验不通过 | 不重试 |

**时限**（用单调时钟 `time.monotonic()`）：

- 整轮截止 = 网络阶段开始 + 10 分钟。
- 每次等待前：等待时长取 `min(原值, 整轮剩余)`。
- 每次请求前：整轮剩余不足 1 秒就不再发请求，本轮失败（原因「整轮超时」）。
- **每次 HTTP 请求都在子进程中执行**：父进程调用
  `subprocess.run([sys.executable, "-I", <collect.py 路径>, "--fetch-one", <完整 URL>], capture_output=True, timeout=min(30, 整轮剩余))`。
  - 子进程只做一件事：按 5.2 发出请求（`urlopen` 的 `timeout=10`、不跟随重定向、读取时检查 1 MiB 上限、gzip 解压及解压后上限），然后向 stdout 输出**一行 JSON**：`{"status": 状态码, "retry_after": 原始头或 null, "body_b64": 响应体 base64}`；网络层异常则输出 `{"error": "描述"}`。
  - **异常捕获顺序**：先 `except urllib.error.HTTPError as e`（它是 `URLError` 的子类，携带真实状态）——照常输出 `{"status": e.code, "retry_after": e.headers.get("Retry-After"), "body_b64": …}`（正文按同样上限读取，可为空）。不跟随重定向时 3xx 也以 `HTTPError` 出现，同样按此输出。之后才 `except (urllib.error.URLError, OSError)` 输出 `{"error": …}`。这样 401/403/429/5xx 的状态码不会丢失。
  - 父进程负责：解析这一行；**先按 `status` 分流**（5.5 表：401/403 中止、429 按 `retry_after`、5xx 重试、3xx 与其他 4xx 失败），只有 200 才 base64 解码、JSON 解析并做 5.4 校验；`{"error"}` 按「网络错误」处理。
  - 子进程超时 → `subprocess.run` 杀掉子进程并抛 `TimeoutExpired` → 请求失败（原因「响应超时」），按 5.5 表中「超时」一行处理（可重试则在剩余时间内重试）。
  - 子进程非 0 退出、无输出或输出不是一行合法 JSON → 请求失败（原因「子进程异常」），不重试。
- 由此，DNS、连接、响应头、chunked 分块头、响应体任何一处缓慢都无法超过单次 30 秒，整轮网络阶段严格不超过 10 分钟（外加一次子进程收尾，约 1 秒），低于 job 的 15 分钟上限，已成功的格子一定能走到合并。

合并与写文件不计入此时限。

### 5.6 合并规则（核心）

对本轮清单 combos 中的每个组合：

| 本轮结果 | 旧文件中有该组合 | 写入的 `score` |
|---|---|---|
| 成功 | 任意 | 本轮返回值（数字或 `null`） |
| 失败 | 有 | **沿用旧值**（旧值是 `null` 就仍为 `null`） |
| 失败 | 无（新组合首次失败） | `null` |

- 旧文件里有分数、但本轮缺席或返回空分的组合：在 `retained_scores` 保留最近的历史数值；重新取得数值后用新分数并移除历史标记。
- 如果上游轮次或评分协议变更且有格子校验失败，保留上一份文件，等新一轮通过整轮校验再发布。
- `updated_at`：combos 中每一格都成功 → 设为当前 UTC 时间；否则保持旧值（首次为 `null`）。（成绩文件失败、零成功、空数据保护三种情况在第 2、4 步已退出，不会走到合并。）

由此：

- 全部成功 → 分数与时间都更新。
- 部分失败 → 成功的格子更新，失败的格子沿用旧分数，时间停在上一次全部成功的时刻。时间长期不动即说明有问题，用户页面不显示任何失败信息。
- 成绩文件请求失败或不合格、零成功 → 文件不变。

### 5.7 空数据保护

**条件**：combos 中**每一格都成功**，且**全部**返回 `null`，且旧文件中至少有一个数字分数。
**处理**：整个文件保持不变，退出码 1。

对应需求「空数据时保留上次成功结果」：整张表一个分数都没有，说明主站整体异常。只要有任何一格失败或任何一格是数字，都**不触发**本保护，按 5.6 逐格合并（绝不整轮作废）；个别格子返回 `null` 照常写入、显示 `—`。

### 5.8 摘要与退出码

- 摘要内容：成功格数 / 总格数、沿用旧值的格子列表（含失败原因）、首次失败留空的格子、`updated_at` 是否更新。
- 在 GitHub Actions 中（环境变量 `GITHUB_ACTIONS=true`）对每个失败格输出一行 `::warning::`。
- `--summary` 写出的文件格式即提交信息（简体中文）：

  ```
  数据: 更新智商雷达分数

  1. 本轮读取成功 39/40 格。
  2. 沿用旧值 1 格：gpt-6-sol/ultra（分项分数无效）。
  3. updated_at 未更新，仍为 2026-10-17T03:37:40Z。
  ```

- 退出码：
  - `0`：至少一个格子成功且未触发 5.7，文件已按规则写入或内容无变化。
  - `1`：成绩文件请求失败或不合格、成功格数为 0、或触发 5.7（三种情况文件都未改动）。
  - `2`：参数错误、摘要文件或数据文件写入失败（按 5.3 的顺序，数据文件未改动）。

### 5.9 代码结构建议

纯函数便于测试，网络与时间通过参数注入：

```python
USER_AGENT = "..."
EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra")
SCORE_MAX = 150

def fetch_one_child(url) -> int: ...                                       # --fetch-one 模式：子进程内发请求，打印一行 JSON
def fetch_json(path, params, timeout) -> tuple[int, dict | None, str | None]: ...  # 父进程：起子进程并解析；返回 状态码, JSON, Retry-After
def load_old(path) -> dict: ...                                            # 5.3「旧文件读取」
def parse_results(obj) -> tuple[list[tuple[str, str]], dict]: ...          # 校验 + 去重 + 过滤六档 + 逐行合成
def total_score(row) -> tuple[bool, float | None, str]: ...                # 5.4
def is_empty_round(old: dict, combos, results) -> bool: ...                # 5.7
def merge(old: dict, combos, results, now_iso, round_id=None) -> dict: ...   # 5.6
def run(data_path, fetch=fetch_json, sleep=time.sleep, now=utc_now, monotonic=time.monotonic) -> int: ...
```

### 5.10 单测 `tests/test_collect.py`（离线，注入假 fetch/sleep/now）

1. 全部成功 → 分数替换，`updated_at` 更新；每轮只请求一次成绩文件。
2. 一行分项无效 → 该格沿用旧值，其余更新，`updated_at` 不变。
3. 新组合首次失败 → `null`。
4. 成绩文件请求失败 / 被拒 / 重定向 / 非对象 / schema、protocol、权重或满分不符 / rows 为空或非数组 / 元素非对象或缺 model、effort → 文件不变，退出码 1。
5. 清单移除某组合或暂缺分数 → 保留最近一次数字成绩；重新取得新分数后撤下保留记录。
6. 含六档以外的 effort → 被忽略；重复组合保留第一条。
8. 总分合成：公式与边界（0、150）；任一分项为 `null` → 成功且为 `null`；分项为 `true`、字符串、负数、大于 100、NaN/Inf，或糖果结果非布尔，或缺字段 → 失败。
9. 响应 JSON 含 `NaN` 字面量 → 失败。
11. 全部格子成功且全为 `null`、旧文件有数字 → 文件不变，退出码 1；一格成功为 `null`、其余失败 → 不触发保护，逐格合并（该格写 `null`，其余沿用旧值），退出码 0。
15. 所有格子都失败（含首次运行、旧文件为空）→ 文件不变，退出码 1。
16. 旧文件为非法 JSON、`scores` 非数组、含重复组合或非法分数 → 按「旧文件读取」规则处理，不崩溃。
17. 整轮时限：注入假时钟，临近截止时等待被截短，返回「整轮超时」，文件不变。
18. 返回 3xx → 失败，不跟随、不重试；响应体超过 1 MiB（压缩前或解压后）→ 失败。
19. 慢响应（测试内起本机回环 HTTP 服务：`socketserver` + 线程，手写原始响应字节）。以 `timeout=1` 调用 `fetch_json`，三种情况都断言**在 2 秒内**返回失败（「响应超时」）且子进程已结束：
    - 慢响应头：状态行之后每 0.2 秒发 1 字节头部；
    - 慢 chunked 分块头：`Transfer-Encoding: chunked`，分块长度行每 0.2 秒发 1 字节；
    - 慢响应体：`Content-Length` 正常，正文每 0.2 秒发 1 字节。
20. `--summary` 与 `--data` 为同一路径（含经符号链接指向同一文件）→ 退出码 2，数据文件不变，未调用 fetch。
21. 子进程输出非法（非 JSON、多行、空输出、非 0 退出）→ 失败「子进程异常」，不重试。
22. 子进程状态透传（本机回环服务分别返回 `403`、`429` + `Retry-After: 3`、`503`、`302`）：子进程输出对应 `status` 与 `retry_after`；父进程分别执行不重试、等待 3 秒重试、按 5xx 重试、不重试。
12. 内容与旧文件相同 → 不写文件。
13. `429` + `Retry-After: 7` → sleep 被调用 7 秒后重试。
14. 输出字节稳定（同样输入两次序列化结果相同）。

---

## 6. 定时任务 `.github/workflows/collect.yml`

### 6.1 要点

- 触发：`schedule: 37 */6 * * *`（UTC）；外加 `workflow_dispatch`，可选输入 `round_start` 为原计划点的秒级 UTC 时间。手动留空时按实际开始检查的时间计算最近计划点。
- GitHub cron 是计划时间，实际启动可能延迟；不使用上次实际成功时间加 6 小时来推算下一轮。独立 Worker 每轮在计划后 20、40 分钟各检查一次，配置见 [部署文档第 8 节](DEPLOY.md#8-cloudflare-worker独立定时兜底)。
- 成功依据：仓库 `radar.json` 结构有效，且 `本轮计划点 <= updated_at <= 当前时间`。仅有运行记录、运行中状态或 Actions 绿勾，都不能代替完整更新时间。
- 采集前：检出最新 main 后检查完整更新时间；已完成则跳过采集与提交。Worker 传入的计划点固定不变，即使补跑排队跨到下一轮也不重新归属轮次。
- `permissions: contents: write`，使用自带 `GITHUB_TOKEN` 推送。
- `concurrency: { group: radar-collect, cancel-in-progress: false }`，定时与手动不会同时运行。
- `timeout-minutes: 15`。
- 提交作者身份：`user.name` = 仓库主人用户名（`${{ github.repository_owner }}`），`user.email` = 仓库变量 `RADAR_GIT_EMAIL`（主人从 GitHub Settings → Emails 复制的 noreply 地址）。Vercel 免费版只自动部署「作者是账号本人」的提交，所以用 Vercel 时**必须**设置该变量；变量为空时回退为 `github-actions[bot]` 身份（仅适合 Cloudflare Pages 备选方案）。详见 `DEPLOY.md`。
- 推送被拒（期间有人推了代码）→ `git pull --rebase` 后重推，最多 3 次；rebase 冲突则放弃本轮（下轮重来）。**禁止强推。**
- **只在 main 上运行**：job 条件 `github.ref == 'refs/heads/main'`，checkout 显式 `ref: main`，pull/push 都指向 main。从其他分支手动触发时整个 job 跳过，避免把其他分支的提交推进 main。

### 6.2 执行顺序与验证

唯一可执行配置以 [collect.yml](../.github/workflows/collect.yml) 为准：检出 main → 检查本轮 → 按需采集 → 提交并推送 → 核验完整更新。

- 采集器本身的退出码、部分成功时写入可用分数及沿用旧值的规则不变。采集器退出非 0 时，数据文件未改动，后续步骤不执行。
- 部分成功时先保存、推送可用数据，再由 `check_round.py --require-complete` 返回 1，将工作流标为失败。下一次兜底仍会根据未前进的 `updated_at` 补跑。
- Worker 仅读取 GitHub 仓库最新数据，不读取线上 Pages JSON；部署缓存或部署失败不应导致重复采集。
- Worker 读取数据失败时，不将未知状态视为成功，仍补触发一次，由 Actions 检查本地最新数据。GitHub POST 失败或超时会明确报错，不在同一检查中连续派发。
- 每轮最多两次独立检查，每次最多一个补触发请求；已有任务运行时也可提交备用运行，串行开始后再次检查。迟到的原定时运行同样去重。
- 第二次检查结束后不再自动增加检查。服务故障导致两次补跑均失败时，工作流或 Worker 的失败记录可见，但不能保证当轮一定成功。

离线验证：`python3 -m unittest discover -s tests -p 'test_*.py'`；Worker 使用 Node.js 22+ 执行 `node --test tests/test_watchdog.mjs`。无需真实请求数据源或触发 GitHub 写操作。

---

## 7. 展示页 `public/index.html`

单个 HTML 文件，内联 CSS 与 JS，无框架、无构建、无任何外部请求（字体用系统等宽字体）。视觉沿用原站旧版雷达分卡片样式 `/assets/radar-bench-cards.css`，只保留分数相关部分。

### 7.1 页面结构

```
<body>
  <header class="intro">                       标题区（面板上方，顶部留白避开宿主叠加的按钮）
    <h1>智商雷达</h1>
    <p>说明 1：展示内容与六档顺序</p>
    <p>说明 2：数据来自社区、仅供参考、每天都会刷新、「更新于」含义</p>
  </header>
  <main class="panel">                         面板（原站同款渐变背景、圆角边框）
    <div class="bar">                          右对齐：更新时间 + 主题按钮
      <span class="updated" title="北京时间（UTC+8）">更新于 2026-10-17 17:30</span>
      <button class="theme-toggle" aria-label="切换深色/浅色主题">☀ / ☾</button>
    </div>
    <div class="board" role="table">           矩阵（container-type: inline-size）
      <div class="effort-head" role="row">     空白 + LOW MEDIUM HIGH XHIGH MAX ULTRA
      <div class="row" role="row">             每个模型一行
        <div class="row-head" role="rowheader">■ gpt-6-astra</div>
        6 个格位：有组合 → .card；无组合 → 空占位（保持对齐）
      </div>
    </div>
  </main>
</body>
```

- `<title>智商雷达</title>`，`<html lang="zh-CN">`，`<meta name="viewport" content="width=device-width, initial-scale=1">`。
- 页面只有一个 `h1`（标题区内）。说明文字不写数据来源的名称，只说明「来自社区、有一定参考价值但存在波动、每天都会刷新」。标题区顶部留白约 44px（手机 40px），使右上方不被宿主叠加的悬浮按钮遮挡。
- 时间：`updated_at` 转北京时间，格式 `YYYY-MM-DD HH:mm`；为 `null` 显示 `更新于 —`。
- 不显示任何采集失败、加载失败信息。

### 7.2 数据加载与刷新

- 首次：`fetch("radar.json", {cache: "no-cache"})`（相对路径，同源）。
- 自动刷新只有一种：每 30 分钟重新读取一次，页面处于隐藏状态（`document.hidden`）时跳过该次。
- 读取或解析失败：保留当前已渲染内容；首次就失败则显示空矩阵和 `更新于 —`。
- 客户端校验：顶层是对象，`scores` 是数组；逐条检查 `model` 为非空字符串、`effort` 在六档内、`score` 为 `null` 或 0–150 有限数字，不合格的条目跳过；`updated_at` 不是可解析的时间串则当 `null`。
- 页面**不读取 URL 查询参数**。

### 7.3 矩阵渲染规则

- **列**：固定 `low, medium, high, xhigh, max, ultra`（从左到右）。表头显示大写 `LOW … ULTRA`。
- **行（模型）**：显示本轮模型及有同一评分协议历史成绩的模型。先显示 `gpt-6.2-astra, gpt-6.2-sol`，接着依次是 `gpt-6-astra, gpt-6.1-sol, gpt-6.1-terra, gpt-6-sol, gpt-5.6-sol, gpt-6-luna, gpt-5.6-luna, gpt-5.6-terra, gpt-5.5`。其余模型按在数据中首次出现的顺序排在最后。
- 本轮数值优先。保留的历史格使用虚线边框，提示中显示历史采集时间。评分协议缺失或不同的历史格不进入这张表。
- **行头**：模型色小方块 + 原始 model id（`textContent` 渲染）。
- **格子**：
  - 数据中有该组合且 `score` 为数字 → 卡片只含两样：大号分数 `score.toFixed(1)`，下方进度条，填充宽度 = `min(max(score,0),150)/150`。`0` 显示 `0.0`，进度条为空轨道。档位由表头标明，卡片内不再显示档位文字（原站卡片里的档位标签、题次角标、费用、耗时都不保留）。
  - 有该组合但 `score` 为 `null` → 卡片显示 `—`，进度条为虚线空轨道（原站 `is-missing` 样式）。
  - 数据中没有该组合（如 Luna 无 Ultra）→ 不画卡片，留空占位，列保持对齐。
- 卡片 `aria-label`：`<model> <effort> <分数或 暂无数据>`。卡片不可点击。

### 7.4 模型颜色

| model | 颜色 |
|---|---|
| gpt-6.2-astra | `#fb5c99`（本站） |
| gpt-6.2-sol | `#4ade80`（本站） |
| gpt-6-astra | `#f97316` |
| gpt-6.1-sol | `#fde047` |
| gpt-6.1-terra | `#5eead4`（取自原站社区体感区） |
| gpt-6-sol | `#facc15` |
| gpt-5.6-sol | `#eab308` |
| gpt-6-luna | `#a5b4fc` |
| gpt-5.6-luna | `#c7d2e0` |
| gpt-5.6-terra | `#60a5fa` |
| gpt-5.5 | `#00e5ff` |
| 未知模型 | 依次取 `#f472b6`、`#34d399`、`#c084fc`、`#fb7185`、`#2dd4bf`、`#a3e635`，循环使用 |

### 7.5 视觉规范（取自原站 `radar-bench-cards.css`）

**主题变量：**

| 变量 | 深色（默认） | 浅色 |
|---|---|---|
| 页面背景 `--bg` | `#0d1420` | `#edf4ff` |
| `--ink`（主文字） | `#e8f1fb` | `#13283a` |
| `--muted` | `#9fb0c4` | `#4b6072` |
| `--soft` | `#73879c` | `#5f7486` |
| `--line` | `rgba(140,180,225,.16)` | `#d3e0e9` |
| `--line-strong` | `rgba(140,190,235,.3)` | `#b9cbd8` |
| `--tile`（卡片底） | `rgba(12,22,38,.78)` | `#ffffff` |
| `--track`（进度条轨道） | `rgba(140,180,225,.16)` | `#e2eaf0` |
| 面板边框 | `#42596f` | `#c3d4df` |
| 面板背景 | `radial-gradient(ellipse at 0 0, rgba(94,242,207,.09), transparent 44%), linear-gradient(140deg, #14243a, #0b1624 70%)` | `radial-gradient(ellipse at 0 0, rgba(11,122,100,.07), transparent 44%), linear-gradient(140deg, #fbfdfe, #eef4f8 70%)` |
| 面板阴影 | `0 16px 42px rgba(0,0,0,.18)` | `0 14px 34px rgba(40,72,122,.10)` |

**面板**：`padding: 22px 24px; border-radius: 18px; border: 1px solid <面板边框>`；视口 ≤600px 时 `padding: 16px 14px; border-radius: 14px`。`body` 无外边距、四周 16px 留白、背景 `--bg`。

**卡片**（每格单独设置 `--c` 为模型颜色）：

- `border: 1px solid color-mix(in srgb, var(--c) 26%, var(--line)); border-radius: 12px; padding: 10px 12px 11px;`
- `background: linear-gradient(180deg, color-mix(in srgb, var(--c) 9%, transparent), transparent 70%), var(--tile);`
- `box-shadow: inset 0 2px 0 color-mix(in srgb, var(--c) 80%, transparent);`
- 悬停仅边框加深：`border-color: color-mix(in srgb, var(--c) 70%, var(--line))`（不位移，卡片不可点击）。
- 卡片内纵向排列：分数在上，进度条在下，间距 6px。
- 分数：`font: 850 clamp(24px, 2.1vw, 30px)/1.05 ui-monospace, SFMono-Regular, Menlo, monospace; letter-spacing: -.03em; font-variant-numeric: tabular-nums; color: var(--c)`。

**进度条**（SVG，原站同款）：

```html
<svg viewBox="0 0 150 6" preserveAspectRatio="none" aria-hidden="true">
  <rect class="track" width="150" height="6" rx="3"/>
  <rect class="fill"  width="<score>" height="6" rx="3"/>
  <path class="ticks" d="M50 0V6M100 0V6"/>
</svg>
```

`svg{display:block;width:100%;height:6px}`；`.track{fill:var(--track)}`；`.fill{fill:var(--c)}`；`.ticks{stroke:var(--tile);stroke-width:1.5;vector-effect:non-scaling-stroke}`；无数据时去掉 `.fill`，`.track{fill:none;stroke:var(--line-strong);stroke-dasharray:3 3;vector-effect:non-scaling-stroke}`。

**表头**：`font: 700 13px/1.2 ui-monospace, …; letter-spacing: .12em; text-transform: uppercase; color: var(--soft); text-align: center`。

**行头**：9×9px 圆角 2px 色块，`background: var(--c); box-shadow: 0 0 12px color-mix(in srgb, var(--c) 60%, transparent)`；名称 `16px / 780 / var(--ink)`（容器宽度 ≤959px 时行头独占一行，改为 15px）。

**浅色主题加深**（与原站一致，避免浅黄、浅灰在白底上看不清）：分数 `color: color-mix(in srgb, var(--c) 52%, #0f172a)`；进度条填充 `fill: color-mix(in srgb, var(--c) 75%, #0f172a)`；行头色块 `color-mix(in srgb, var(--c) 75%, #0f172a)` 且无发光。

### 7.6 响应式（按矩阵容器宽度，`container-type: inline-size`）

与原站的差异：原站在 521–959px 宽度下改成每行 3 张卡片，会把横向六档拆成两行。**本项目在所有宽度下都保持 6 列**。

| 容器宽度 | 布局 |
|---|---|
| ≥ 960px | `grid-template-columns: minmax(150px,180px) repeat(6, minmax(0,1fr))`；行头在第一列；表头首列留空；卡片为分数 + 进度条；间距 8px |
| 521–959px | 行头独占一行（`grid-column: 1 / -1`），下方 6 列卡片；表头 6 列（无首列空白）；分数 20px，内边距 8px 6px；间距 6px |
| 300–520px | 同上，紧凑：分数 15px，内边距 6px 3px 5px，圆角 8px，间距 4px，表头 10px（原站手机布局） |
| < 300px | 矩阵最小宽度 300px，外层横向滚动 |

### 7.7 主题切换

- `<head>` 内最先执行的小脚本：读取 `localStorage["radar-theme"]`（`try/catch`），值为 `light` 则 `data-theme="light"`，否则 `dark`。在首次绘制前设置，避免闪烁。
- 同时设置 `color-scheme`（深色 `dark`、浅色 `light`）。
- 按钮点击：切换 `data-theme`，写入 `localStorage`（失败忽略，本次页面仍切换）。深色时按钮显示 `☀`（切到浅色），浅色时显示 `☾`。
- 不跟随系统主题，不读 URL 参数；默认深色。

### 7.8 安全

- 所有数据用 `textContent` 或属性赋值写入，不拼接 HTML。
- `<meta name="referrer" content="no-referrer">`。
- `<link rel="icon" href="data:,">`，避免浏览器额外请求 `/favicon.ico`。
- `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'">`，确保不会加载任何外部资源。
- 无统计、无错误上报、无外部字体。

### 7.9 本地预览与验收

- 预览：`python3 -m http.server 8000 -d public`，浏览器打开 `http://localhost:8000/`。
- 状态样例放在 `tests/fixtures/`，预览时临时复制为 `public/radar.json`（不要提交）：
  - `full.json`：34 格完整数据（取 2026-10-17 旧数据源实测，仅用于页面预览）。
  - `partial-null.json`：含 `null` 分数、含 `0`。
  - `unknown-model.json`：含未知模型、缺若干组合。
  - `empty.json`：`{"updated_at": null, "scores": []}`。
- 验收要点：
  1. 深色下与原站截图对照：行顺序、颜色、卡片、进度条、刻度线一致；列顺序为 Low→Ultra。
  2. Luna 两行 Ultra 位置空白且其他列对齐。
  3. `null` 显示 `—` 与虚线轨道；`0` 显示 `0.0`。
  4. 浅色主题下黄色、灰色模型分数清晰可读。
  5. 宽度 1280、800、390、280px 下均为 6 列（280px 横向滚动）。
  6. 刷新后主题保持；禁用 localStorage 时仍可切换。
  7. 开发者工具 Network 中只有 `index.html` 与 `radar.json` 两个请求。

---

## 8. 部署

见 `docs/DEPLOY.md`：托管平台配置、自动部署触发（提交作者身份）、缓存头、域名绑定、嵌入宿主中转站的方式与注意事项。

---

## 9. 风险与维护

| 风险 | 表现 | 处理 |
|---|---|---|
| 主站改接口或字段 | 校验失败，时间停止更新，必要时 Actions 显示失败 | 重新查看主站前端 JS，更新请求路径或字段 |
| UA 被拒（403） | 整轮中止，时间停止更新 | 更新 `USER_AGENT` 常量为当前真实浏览器 UA |
| GitHub 定时延迟或丢失 | 时间比预期旧 | 在 Actions 页面手动运行 |
| 托管平台未部署新提交 | 仓库已更新但线上 JSON 旧 | 按 `DEPLOY.md` 排查 |

---

## 10. 交付验收清单

- [ ] `python3 -m unittest discover tests` 全部通过（离线）。
- [ ] 本机实跑一次 `collect.py`，读取成功格数与主站当前矩阵一致，并将 `radar.json` 与主站「降智雷达」总分数据逐格核对。
- [ ] Actions 手动运行一次：成功并产生中文提交；无变化时不提交。
- [ ] 线上页面读取到最新 `radar.json`，时间正确显示为北京时间。
- [ ] 7.9 的视觉与交互验收全部通过。
- [ ] 全仓库检索不到宿主中转站名称或相关标识。

---

## 附录 A：原站参考位置

| 内容 | 位置 |
|---|---|
| 数据文件 | `/data/codex-four-task-results.json` |
| 总分显示 | 首页 `#stationmaster-round` 的 `#cir-panel-total`（服务端渲染）；交互脚本 `/assets/codex-intelligence-ui.mjs` |
| 旧版矩阵渲染、模型颜色（已不在首页） | `/assets/radar-bench-ui.mjs`（`modelInfo`） |
| 卡片与主题样式 | `/assets/radar-bench-cards.css` |
