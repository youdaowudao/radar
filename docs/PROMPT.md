# 开发提示词（交给实施者）

> 把下面「---」之间的内容整段交给实施者（人或 AI 编程助手）。实施者需要能访问本仓库。

---

你要在本仓库中实现「智商雷达」：定时采集 https://codexradar.com/ 主站「雷达分」矩阵的分数，存为 JSON，并用一个静态页面按原站风格展示。

## 唯一依据

- `docs/DEVELOPMENT.md`：采集器、数据格式、定时任务、展示页面的完整规格。**这是定稿文档，已经过两位独立评审多轮审核，请逐条照做。**
- `docs/DEPLOY.md`：部署说明。你只需要按它第 3 节提供 `vercel.json`，**不要执行任何部署**。

文档里写了的照做；文档没写的、或你认为文档有错的，**先停下来提问**，不要自行发挥或「顺手优化」。

## 交付文件（只交这些）

| 文件 | 依据 |
|---|---|
| `scripts/collect.py` | DEVELOPMENT.md 第 5 章（仅 Python 标准库，兼容 3.10+） |
| `tests/test_collect.py` | 5.10 全部用例（离线；慢响应用例用本机回环服务） |
| `tests/fixtures/full.json`、`partial-null.json`、`unknown-model.json`、`empty.json` | 7.9 |
| `public/index.html` | 第 7 章（单文件，内联 CSS/JS） |
| `public/radar.json` | 第 4 章，初始内容 `{"updated_at": null, "scores": []}` |
| `.github/workflows/collect.yml` | 第 6 章 |
| `vercel.json` | DEPLOY.md 第 3 节 |
| `.gitignore` | 至少忽略 `research/` |

## 硬性规则

1. **不得增加功能**：不要费用、耗时、题次、题库信息、详情弹窗、历史曲线、统计脚本、第三方字体/CDN/框架、构建步骤、后端或数据库。
2. **不得出现宿主中转站的名称或任何相关标识**：代码、注释、请求头、User-Agent、文件名、页面标题、响应头、提交信息里都不行。页面和采集器不需要知道宿主是谁；不要自行给项目、UA 或请求头起任何带来源标识的名字。
3. **采集只访问文档第 2 章列出的两个地址**，使用文档规定的真实浏览器 User-Agent（`Python-urllib` 默认 UA 会被主站拒绝）；不要请求 `api.codexradar.com` 或页面里的其他接口；不要用 Playwright 或任何浏览器。
4. 合并与回退、`updated_at` 语义、空数据保护、退出码、写入顺序、子进程硬时限严格按 5.3–5.8 实现，这些是本项目的核心，不要简化。
5. 页面视觉以原站为准：第 7.4–7.6 节已给出颜色和尺寸数值；可打开 https://codexradar.com/ 的「雷达分」区域对照（原站列顺序是 Ultra→Low，**本项目是 Low→Ultra**，且所有宽度都保持 6 列；卡片内只有分数和进度条）。
6. 不要部署，不要创建或修改 GitHub、Vercel、Cloudflare 的任何设置或密钥。
7. 提交信息用简体中文，格式 `类型: 简短说明`，正文用编号列出主要改动、重要取舍和遗留问题；每个提交只包含一类相关改动。

## 自测（全部做完再汇报）

1. `python3 -m unittest discover tests` 全部通过。
2. 实网跑一次（最多 2 次，每次约 35 个请求，脚本自带 1.5 秒间隔）：
   `python3 -I scripts/collect.py --data /tmp/radar-check.json --summary /tmp/radar-summary.md`
   确认绝大多数格子成功，并抽 3 格与 https://codexradar.com/ 页面上显示的分数比对（一位小数一致）。**不要把这次输出提交进仓库**，`public/radar.json` 保持初始内容。
3. 本地预览：`python3 -m http.server 8000 -d public`，把各 fixtures 临时复制为 `public/radar.json`，按 7.9 验收清单逐条检查（检查完还原）。
4. 用 `actionlint` 或同等方式检查 `collect.yml` 语法（如可用）。

## 汇报内容

- 交付文件清单与提交列表。
- 单测输出、实网运行的摘要文件内容、抽查的 3 格对比。
- 7.9 验收清单逐条结果（可附截图：深色、浅色，宽 1280 / 800 / 390 / 280 px）。
- 任何与文档不一致之处、文档未覆盖而你做了决定的地方（应尽量为零，有则说明理由）。

---
