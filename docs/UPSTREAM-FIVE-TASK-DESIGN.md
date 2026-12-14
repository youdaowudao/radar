# 智商雷达跟进上游五题榜

2026-12-14，用户确认直接跟进并推送 `main`。

目标是让智商雷达显示上游当前正式榜的总分，补齐 GPT‑6.3 Astra 的 Persistent 档，让后续新进入榜单的模型自动排在最上方，并隐藏当前榜单没有的模型。

## 已核实的现状

- 上游 12 月 13 日的五题正式榜覆盖 9 个模型、53 个模型与档位组合。GPT‑6.3 Astra 有 7 档，Persistent 为 138.93 / 150。首页内嵌的 `codex-five-task-trend` JSON 含全部 53 个组合的 `score150`，权重为奶龙 90、秦始皇 24、庞贝 18、鹈鹕 9、糖果 9。常用档位的四题分与五题分不同，例如 Astra Ultra 的四题分为 132.0，五题分为 142.35。[上游正式榜](https://codexradar.com/#stationmaster-round) · [四题数据](https://codexradar.com/data/codex-four-task-results.json)
- GitHub `main` 已采集 Astra 原有六档。12 月 14 日北京时间 14:57 的任务成功推送，仍使用四题接口。采集和页面都限定六档，页面把 Sol 和 Terra 的同协议历史成绩也渲染成整行。公开站点实际部署版本未核实。[最新采集记录](https://github.com/youdaowudao/radar/actions/runs/49231212119)
- GPT‑5.6 Sol 和 Terra 自 12 月 2 日起已从大多数 Codex 用户的模型选择器移除。官方目标是 12 月 23 日在 Work 和 Codex 退役，另有特定套餐和数据驻留例外。GPT‑5.6 Luna 仍可使用，并且在上游本轮正式榜内。GPT‑5.5 已从使用 ChatGPT 登录的 Codex 退役，目前远端数据中已经没有这一行。[Codex 模型状态](https://learn.chatgpt.com/docs/models?surface=cli) · [OpenAI 发布说明](https://help.openai.com/en/articles/9624314-model-release-notes)

## 实施范围

| 部分 | 拟修改 | 复用 |
| --- | --- | --- |
| 采集 | 将每轮的一次请求改为获取上游首页，从 `codex-five-task-trend` 读取轮次、协议和各档总分。校验计分协议、权重及模型与档位组合。首页当前解压后约 2.3–2.8 MB，超过现有 1 MiB 上限。只为首页响应设置 4 MiB 上限，保留超时和压缩体积校验。 | 现有定时工作流、单次 HTTP 读取、失败时保留上次有效文件、原子写入和发布流程。 |
| 前端 | 按数据顺序显示模型，GPT‑6.3 Astra 在首行。Ultra 后增加 Persistent 列并适配手机。页面的模型与档位组合来自本轮列表。 | 现有静态矩阵、分数精度、配色规则、进度条、主题和同口径历史成绩提示。 |
| 数据 | 复用 `radar.json` 的 `scores`、`protocol` 和 `round_id`。每轮将上一轮没有的模型放在前面，已在榜模型保持相对顺序。同一协议内，仍可为本轮有效模型保留缺失成绩。旧四题成绩留在已有 Git 历史中。 | 现有 JSON 结构和页面读取路径。 |
| 配置 | 发布沿用 `main` 和现有 Cloudflare Pages 流程。 | 现有定时任务、Worker 和 Pages 配置。上线无额外配置或手动迁移步骤。 |

当前名单以上游正式榜为准。确认下架的 GPT‑5.6 Sol 和 Terra 已从上游本轮榜单移除，GPT‑5.6 Luna 仍在榜。某模型临时缺席评测时，其行也会从本轮榜单隐藏。

## 验收

- 用 12 月 13 日正式榜验证 53 个唯一组合和 9 个模型。Astra 显示完整七档。核对 Persistent 和 Ultra 的原始总分分别为 138.93 和 142.35，页面沿用一位小数。
- 用远端当前 JSON 验证两款 GPT‑5.6 的历史行被隐藏，GPT‑5.6 Luna 继续显示。验证五题榜不会显示四题历史分数。
- 模拟上游把新模型放在数据末尾，验证本站连续更新后仍然把它排在首行。
- 验证上游缺少正式榜数据或校验失败时，继续提供最近一次完整的数据。发布后核对一次定时采集和公开页面。
