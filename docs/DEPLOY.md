# 「智商雷达」部署清单

调研日期：2026-10-17；独立定时兜底补充于 2026-10-18。「已核实」= 有官方出处；「待实测」= 首次上线时必须验证。

## 1. 部署约定

- 当前使用 **Cloudflare Pages Git 集成**（见第 5 节）；第 2–4 节保留原 Vercel 方案的调研记录。
- 个人账号私有仓库，生产分支 `main`，输出目录 `public`，无构建步骤。
- 工作流以[开发文档第 6 章](DEVELOPMENT.md)为准，本文不提供 workflow。

## 2. 作者身份结论

**已核实（[Git 规则][vg]）**：官方总述排除个人账号协作者，Hobby 小节却要求作者为所有者，文字仍有冲突。
**已核实（[协作排查][va]）**：独立指南要求 Hobby 私有仓库提交作者匹配所有者的 Git 登录连接。
**待实测**：使用主人身份提交，不依赖机器人作者免检；首次验证真实 Actions 提交能触发生产部署。

## 3. Vercel Hobby：照此设置

1. **关联账号和仓库。** Vercel 所有者的 Account Settings → Authentication / Login Connections 连接仓库主人的 GitHub 账号；导入个人私有仓库，生产分支选 `main`。**已核实（[导入权限][vi]、[身份检查][va]）**。

2. **设置邮箱。** 主人从 GitHub Settings → Emails 复制实际 noreply 地址；仓库 Settings → Secrets and variables → Actions → Variables 添加 **`RADAR_GIT_EMAIL`**，不要猜邮箱中的 ID。**已核实（[邮箱参考][ge]）**。

   接口约定：`user.name` = `${{ github.repository_owner }}`，`user.email` 取 `RADAR_GIT_EMAIL`；为空回退 `github-actions[bot]`。**Vercel Hobby 必须填该变量**，无需另设姓名变量；身份关联**待实测**。

3. **配置静态目录。** 仓库根目录加入以下 `vercel.json`；Other 对应 `null`，空命令跳过安装和构建。**已核实（[构建][vb]、[配置][vc]）**。

   ```json
   {
     "$schema": "https://openapi.vercel.sh/vercel.json",
     "framework": null,
     "buildCommand": "",
     "installCommand": "",
     "outputDirectory": "public",
     "headers": [
       {
         "source": "/(.*)",
         "headers": [{ "key": "Cache-Control", "value": "no-store" }]
       }
     ]
   }
   ```

   界面核对：Framework Preset = **Other**；Root Directory = **仓库根目录**；Build Command、Install Command 开启 Override 后留空；Output Directory = **`public`**。**已核实（[目录设置][vb]）**。

   `no-store` 覆盖首页与 JSON，限制浏览器存储；平台仍有部署级缓存。**已核实（[缓存头][vk]、[静态缓存][vs]）**。新部署 Ready 后通过用户域名普通刷新获取新数据，效果**待实测**；响应头不会让已打开页面自动更新。

4. **关闭注入功能。** Settings → General → Vercel Toolbar，将 **Preview、Production 均设为 Off**；不能覆盖时在团队关闭。**已核实（[Toolbar][vt]）**。不启用 Web Analytics、Speed Insights，不接入其脚本；已有接入则关闭、移除并重新部署。**已核实（[统计][vn]、[性能统计][vp]）**。最终 HTML、DOM、Network 无第三方脚本**待实测**。

5. **绑定域名。** Settings → Domains 添加域名并关联 Production；按当前域名卡片在 DNS 填写 A（根域名）或 CNAME（子域名），需要时加 TXT。等待验证与 HTTPS 就绪。**已核实（[域名][vd]）**。匿名访问无登录保护页**待实测**；如有，检查 Deployment Protection。

6. **看用量。** Hobby 每天 100 次部署，每月含 100 GB 对外传输、100 万 CDN 请求。**已核实（[Hobby][vh]、[Limits][vl]）**。每天计划最多 4 次、低流量预计够用；实际账号余量**待实测**。

## 4. 不采用的发布入口

- **Deploy Hook**：受作者检查约束，不采用。**已核实（[员工说明][vx]）**。
- **Vercel CLI + Token**：受作者检查约束且需 Token，不采用。**已核实（[员工说明][vx]）**。
- **Wrangler 上传**：需增加上传步骤和 Cloudflare Token，本项目用 Git 集成，因此不用。**已核实（[CI 上传][cu]）**。

## 5. Cloudflare Pages：当前部署步骤

1. Workers & Pages 创建 **Pages → Connect to Git**，授权个人私有仓库，Production branch 选 `main`。**已核实（[Git 集成][cg]）**。
2. Framework preset = **None**；Root directory = 仓库根目录；Build output directory = **`public`**；Build command = **`exit 0`**。**已核实（[静态 HTML][cs]）**。
3. 按约定，邮箱变量可留空回退机器人身份，无需部署 Token；该身份推送自动部署的结果**待实测**。
4. 添加 **`public/_headers`**，内容如下。**已核实（[响应头][ch]）**。

   ```text
   /*
     Cache-Control: no-store
   ```

   避免额外缓存规则覆盖，以免出现旧内容。**已核实（[缓存行为][cc]）**。部署就绪后普通刷新更新**待实测**。
5. Custom domains 先关联域名：子域名可在外部 DNS 用 CNAME 指向项目 `pages.dev`；根域名需要 Cloudflare zone 和 NS。**已核实（[域名][cd]）**。
6. 不启用 Pages Web Analytics；已启用则关闭并重新部署，它会自动插入脚本。**已核实（[统计][cn]）**。最终无外部脚本**待实测**。

Free 每月 500 次构建、同时 1 次；静态请求免费不限量，套餐列出不限带宽。**已核实（[限额][cl]、[计费][cp]、[套餐][cb]）**。每月最多 124 次计划更新预计够用，实际余量**待实测**。

## 6. 宿主中转站：必须使用 Markdown 页面模式

**已核实（宿主源码）**：据 `embedded-url.ts`、`CustomPageView.vue`、`page_handler.go` 的已提供核验结论，URL 链接模式会追加 `user_id`、`token`（登录凭证）、`theme`、`lang`、`ui_mode`、`src_host`、`src_url` 等参数且无法关闭；Markdown 模式不追加参数，DOMPurify 允许 iframe 及 `src`、`allowfullscreen`、`frameborder`。

**部署时提醒：必须用 Markdown 页面模式，不能改用 URL 链接模式。** Vercel 日志能记录查询参数，凭据可能留存。**已核实（[日志字段][vr]）**；具体静态请求留存范围**待实测**。

Markdown 文件只放一个 iframe，替换域名：

```html
<iframe
  src="https://用户域名/"
  width="100%"
  height="900"
  frameborder="0"
  allowfullscreen
  style="display:block;width:100%;height:calc(100vh - 96px);min-height:500px;border:0;"
></iframe>
```

- **待实测**：`style`、尺寸属性是否保留；按顶部栏调整 `96px`，`900` 为像素高度后备；属性均被删除时需宿主提供尺寸设置。
- **已核实（[浏览器参考][bi]）**：同源策略限制跨域读取高度，单个 iframe 不能按子页自动改高；使用视口/固定高度，超出时框内滚动。
- **已核实（[Pages 默认头][cc]）**：默认静态头清单无 `X-Frame-Options` 或 `frame-ancestors`；Vercel、实际域名响应及宿主 CSP 允许嵌入与否**待实测**。**只加缓存头，不新增含宿主域名的响应头或防嵌入头。**

## 7. 首次上线验收（全部待实测，仅列步骤）

1. [ ] 开发文档第 6 章已接入身份接口；Vercel 邮箱变量、Git 登录连接正确。
2. [ ] 人工采集后核对作者/提交者归属、推送成功；生产部署采用同一 SHA 且 Ready，无作者拒绝或重复部署。
3. [ ] 输出仅来自 `public`；用户域名匿名访问首页与 JSON，HTTPS 正常、无登录页。
4. [ ] 检查首页、JSON 最终缓存头；JSON 可解析，不是 HTML 后备页。
5. [ ] 数据变化并部署 Ready 后，浏览器未勾选 Disable cache 时普通刷新，展示与 JSON 均更新。
6. [ ] 检查 HTML、DOM、Network，无 Toolbar、统计 beacon 或第三方脚本。
7. [ ] 确认 Markdown 模式，iframe 请求无凭据参数；响应头、重定向及宿主 CSP 不阻止嵌入。
8. [ ] 检查清洗后尺寸属性；桌面、手机宽高和滚动可用，调整顶部预留高度。
9. [ ] 等待一次定时采集与自动部署，核对数据时间、失败记录和用量余量。

## 8. Cloudflare Worker：独立定时兜底

先把本次代码提交并推送到 GitHub 的 `main`，让新的工作流及页面文案生效；然后设置 Worker。页面部署仍由原 Cloudflare Pages Git 集成负责，不要改变 Pages 的 `public` 输出目录。

### 8.1 固定时间与判断规则

GitHub 保留 `37 */6 * * *`。以下全部是新加坡时间（UTC+8），是计划时间，不是 GitHub 实际启动时间：

| GitHub 原计划点 | Worker 第一次检查 | Worker 第二次检查 |
|---|---|---|
| 02:37 | 02:57 | 03:17 |
| 08:37 | 08:57 | 09:17 |
| 14:37 | 14:57 | 15:17 |
| 20:37 | 20:57 | 21:17 |

Worker 每天 8 次检查，每个计划点后 20、40 分钟各检查一次。两次都以同一原计划点判断是否完成；不按上次实际成功时间重新计时。Worker 用 `controller.scheduledTime` 和对应 Cron 的六小时周期向前定位最近检查点，再归一到原计划点的 00 秒；事件时间带秒、毫秒或少量分钟级迟到也有效，不要求恰好在整分执行。

读取 GitHub `main` 的 `public/radar.json`，只有有效的 `updated_at >= 本轮原计划点` 且不在未来才跳过，否则通过 `workflow_dispatch` 补触发一次。读取结果未知时也交给 Actions 再次检查；正在运行不等于成功，备用任务串行开始后再次去重。部分成功不会让完整更新时间前进，第二次检查仍可补跑。

### 8.2 准备 Worker 专用 GitHub PAT

在 GitHub **Settings → Developer settings → Personal access tokens → Fine-grained tokens** 中准备一个仅授权 `youdaowudao/radar` 的专用 Token：

- Resource owner：`youdaowudao`。
- Repository access：**Only select repositories → radar**。
- Repository permissions → **Actions: Read and write**（触发工作流需要写权限）。
- Repository permissions → **Contents: Read-only**（读取私有仓库最新 JSON）。
- **Metadata: Read-only** 为默认权限。

把值直接录入下面的 Worker Secret，不写入源码、普通变量或聊天。此 PAT 只用于外部触发，Actions 内部仍使用原有的 `GITHUB_TOKEN` 提交数据。管理当前工作区 `gh` 的认证配置不需要改变。

官方依据：[触发工作流权限](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)、[读取仓库内容权限](https://docs.github.com/en/rest/repos/contents#get-repository-content)。

### 8.3 用 Cloudflare 网页设置（无需安装工具）

1. 打开 **Workers & Pages**，创建一个独立的 **Worker**，名称建议 `radar-watchdog`。这是新的定时 Worker，不是现有 Pages 项目。
2. 进入 Worker 的代码编辑器，将默认示例完整替换为仓库 [worker/watchdog.mjs](../worker/watchdog.mjs) 的内容并部署。它是单文件 ES Module，无依赖；仓库、工作流和分支已固定为 `youdaowudao/radar`、`collect.yml`、`main`，不需要填写其他变量。
3. 进入 Worker **Settings → Variables and Secrets → Add**，选择类型 **Secret**，名称填 **`RADAR_GITHUB_TOKEN`**，值填上一步的专用 PAT，保存并部署。
4. 最后进入 Worker 的 **Settings → Triggers → Cron Triggers → Add Cron Trigger**，使用自定义表达式，分别添加以下两条。Cloudflare 此处使用 **UTC**，不要改成上表的新加坡小时：

   ```text
   57 0,6,12,18 * * *
   17 1,7,13,19 * * *
   ```

   第二条比原计划点晚 40 分钟，已跨小时，所以 UTC 小时为 **1、7、13、19**。

5. 启用该 Worker 的 Observability / Workers Logs，以便查看检查结果。定时变更最多可能需要约 15 分钟传播。HTTP 访问只返回 404，不会触发采集；不要通过访问 Worker URL 测试定时任务。

通过网页粘贴创建的 Worker 不会自动跟随 GitHub 源码更新。后续修复升级时，重复第 2 步，完整粘贴最新 `watchdog.mjs` 并部署即可；已有 Secret 和两条 Cron 会保留。

官方依据：[Cron 设置与传播时间](https://developers.cloudflare.com/workers/configuration/cron-triggers/)、[Secret 设置](https://developers.cloudflare.com/workers/configuration/secrets/)、[scheduledTime 含义](https://developers.cloudflare.com/workers/runtime-apis/handlers/scheduled/#properties)。

### 8.4 使用 Wrangler 的替代方式

已有本地 Node.js / Wrangler 环境时，可在仓库根目录运行：

```bash
npx wrangler login
npx wrangler deploy --config worker/wrangler.jsonc
npx wrangler secret put RADAR_GITHUB_TOKEN --config worker/wrangler.jsonc
```

最后一条在交互输入中填写专用 PAT。配置文件已经包含两条 Cron 和日志开关。Wrangler 方式第一次部署后立即设置 Secret，并在下个检查点前完成；若错过，首次检查会明确报告缺少 Secret，后续检查在设置完成后恢复。网页方式按 8.3 先配 Secret、后加 Cron。

### 8.5 验收与排查

- Worker 日志为结构化记录：`round_start` 是原 UTC 计划点，`check` 为 1 或 2，`scheduled_time` 是事件原始时间，`checked_at` 是检查开始时间；`action: skip` 表示本轮已完整成功，`action: dispatch` 表示已补触发。第一次补跑成功后，第二次应为 `skip`。
- `read-unavailable` 表示 JSON 无法核实，Worker 仍交给 Actions 再次检查。HTTP 401/403/404 应核对 Token、仓库选择及 Contents 权限；`request-failed` 带 `method`、`error_type`，区分参数/网络错误（`TypeError`）与超时（`TimeoutError`/`AbortError`），不记录原始异常或凭据。`dispatch-failed` 带 HTTP 状态，表示 GitHub 已响应但未接受补跑。
- Worker 的请求必须使用 `redirect: "manual"`，任何 3xx 均按失败处理，不跟随到其他地址。Cloudflare 不支持 `redirect: "error"`，它会在发送请求前直接抛出 `TypeError`；Node.js 单测使用的 fetch 替身发现不了该运行时差异。官方依据：[Workers Request 重定向参数](https://developers.cloudflare.com/workers/runtime-apis/request/#parameters)。
- GitHub Actions 中，外部补跑的运行名称会包含原 UTC 计划点。任务开始后若本轮已完成，只执行检查并跳过采集；部分成功则先推送有效数据，再在完整更新核验步骤显示失败。**绿色成功也可能是正常跳过**，应展开任务检查「采集」「提交并推送」两步是否执行；例如新加坡 19:38 启动时按最近的 14:37 计划点检查，已有 15:44 的完整数据就会跳过，不能据此判断 20:37 这轮已完成。
- 在仓库 **Actions → 采集智商雷达 → Run workflow** 中手动测试时选择 `main`。`round_start` 留空表示当前最近计划点；也可填有效 UTC 计划点，例如 `2026-10-18T00:37:00Z`。已完整更新时跳过是正常结果，不需要改坏数据来测试。
- 这里核验的是采集入库。若 GitHub JSON 已新而线上仍旧，检查现有 Pages 自动部署；不要增加采集频率来解决部署问题。
- 正常最多 4 次采集/天；每轮两次补跑，最坏最多 12 次采集/天。以每次都产生部署计算，31 天最多 372 次，另需加上日常代码部署。Pages Free 的 500 次/月额度见第 5 节。
- 本地离线测试：`python3 -m unittest discover -s tests -p 'test_*.py'`、`node --test tests/test_watchdog.mjs`（Node.js 22+）。测试不使用真实 Token、不请求源站、不发送真实补触发。
- Worker 网络选项变更还需运行真实 workerd 测试：`MINIFLARE_MODULE=./research/worker-validation/node_modules/miniflare/dist/src/index.js node --test tests/test_watchdog_workerd.mjs`。路径指向本地已有 Wrangler 附带的 Miniflare；也可在本地安装 Miniflare 后省略该环境变量。此测试运行生产请求代码和真实 Workers fetch，只拦截出网后的上游响应，覆盖旧配置复现、旧数据补跑、新数据跳过与拒绝重定向；使用占位凭据，临时文件仅写入 `research/`。这证明运行时兼容性，不替代生产 Worker 的 Secret、权限与定时触发验收。

这是两次固定兜底，不是高频轮询。Worker 或 GitHub 服务持续故障、两次补跑均失败时仍可能没有完整更新；失败会留下明确记录，不额外启动第三次检查。

[vg]: https://vercel.com/docs/git#deploying-private-git-repositories
[va]: https://vercel.com/docs/deployments/troubleshoot-project-collaboration
[vi]: https://vercel.com/docs/git/vercel-for-github
[ge]: https://docs.github.com/en/account-and-profile/reference/email-addresses-reference#your-noreply-email-address
[vb]: https://vercel.com/docs/builds/configure-a-build#skip-build-step
[vc]: https://vercel.com/docs/project-configuration/vercel-json
[vk]: https://vercel.com/docs/caching/cache-control-headers
[vs]: https://vercel.com/docs/caching/cdn-cache#static-files-caching
[vt]: https://vercel.com/docs/vercel-toolbar/managing-toolbar
[vn]: https://vercel.com/docs/analytics/quickstart
[vp]: https://vercel.com/docs/speed-insights/quickstart
[vd]: https://vercel.com/docs/domains/working-with-domains/add-a-domain
[vh]: https://vercel.com/docs/plans/hobby
[vl]: https://vercel.com/docs/limits
[vx]: https://community.vercel.com/t/deploy-hooks-now-blocked-if-commit-author-not-in-vercel-team/41348/2
[cu]: https://developers.cloudflare.com/pages/how-to/use-direct-upload-with-continuous-integration/
[cg]: https://developers.cloudflare.com/pages/get-started/git-integration/
[cs]: https://developers.cloudflare.com/pages/framework-guides/deploy-anything/
[ch]: https://developers.cloudflare.com/pages/configuration/headers/
[cc]: https://developers.cloudflare.com/pages/configuration/serving-pages/
[cd]: https://developers.cloudflare.com/pages/configuration/custom-domains/
[cn]: https://developers.cloudflare.com/pages/how-to/web-analytics/
[cl]: https://developers.cloudflare.com/pages/platform/limits/
[cp]: https://developers.cloudflare.com/pages/functions/pricing/
[cb]: https://www.cloudflare.com/products/pages/
[vr]: https://vercel.com/docs/logs/runtime#log-details
[bi]: https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/iframe
