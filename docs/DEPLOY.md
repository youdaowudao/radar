# 「智商雷达」部署清单

调研日期：2026-10-17。「已核实」= 有官方出处；「待实测」= 首次上线时必须验证。

## 1. 部署约定

- 首选 **Vercel Hobby + Git 集成 + 仓库主人身份提交**；备选 **Cloudflare Pages Git 集成**。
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

## 5. Cloudflare Pages：备选步骤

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
