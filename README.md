# 智能问卷助手

基于 Flask + Selenium + AI 的问卷自动分析与填写工具。支持问卷星和腾讯问卷，通过 AI 分析问卷结构并生成填写策略，实现半自动批量填写。

## 功能特性

- AI 分析问卷结构，自动生成填写策略
- 支持问卷星、腾讯问卷两大平台
- 支持单选、多选、填空、量表、矩阵、下拉、滑块、排序等题型
- 选择题概率可编辑，精确控制选项分布
- 多线程并发填写
- 代理 IP 支持
- 匿名任务归属隔离（无需注册登录）
- 任务取消与删除
- 请求链路追踪（request_id）

## 支持的平台

| 平台 | URL 形式 | 说明 |
|------|----------|------|
| 问卷星 | `wjx.cn` / `wjx.com` | 主链路最完整 |
| 腾讯问卷 | `wj.qq.com` | 遇到微信登录墙会直接报错 |

## 支持的题型

| 题型 | 说明 |
|------|------|
| `single` | 单选题 |
| `multiple` | 多选题 |
| `fill_blank` | 填空题 |
| `scale` | 量表题（含 NPS） |
| `matrix` | 矩阵题（matrix_star / matrix_radio） |
| `droplist` | 下拉题 |
| `slider` | 滑块题 |
| `reorder` | 排序题 |

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

需要 Python 3.10+，以及本地安装的 Chrome 浏览器。

### 2. 配置环境变量

复制 `.env.example` 为 `.env`，填入你的 AI API 配置：

```bash
cp .env.example .env
```

编辑 `.env`：

```env
AI_BASE_URL=https://api.openai.com/v1
AI_API_KEY=sk-your-api-key-here
AI_MODEL=gpt-4o-mini
```

支持所有 OpenAI-compatible API（OpenAI、DeepSeek、硅基流动、小米 MiMo 等），只需修改 `AI_BASE_URL` 和 `AI_MODEL`。

### 3. 启动 Web 服务

```bash
python app.py
```

浏览器打开 `http://127.0.0.1:8088`，输入问卷链接即可开始。

### 4. 或使用 CLI

```bash
# 基本用法
python wenjuan.py --url "https://v.wjx.cn/vm/xxxxx.aspx" --target 5 --threads 1

# 无头模式
python wenjuan.py --url "https://v.wjx.cn/vm/xxxxx.aspx" --headless --target 10
```

## 工作流

```
输入问卷链接
  → AI 分析问卷结构
  → 生成填写策略（前端可编辑概率）
  → 确认后创建任务
  → 本地浏览器自动填写
  → 轮询任务状态
  → 可选取消 / 删除任务
```

## API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/surveys/analyze` | 解析问卷并生成 AI 分析 |
| `POST` | `/api/tasks` | 将已分析任务转为待执行 |
| `GET` | `/api/tasks/<task_id>` | 查询任务状态 |
| `POST` | `/api/tasks/<task_id>/run` | 启动任务执行 |
| `POST` | `/api/tasks/<task_id>/cancel` | 取消运行中的任务 |
| `DELETE` | `/api/tasks/<task_id>` | 删除终态任务 |
| `GET` | `/api/platforms` | 查看支持的平台 |

兼容旧接口：`POST /api/analyze`、`POST /api/start`、`GET /api/status/<task_id>`

## 项目结构

```
app.py                  # Flask 应用入口
config.py               # 配置项
stealth.py              # 浏览器反检测
wenjuan.py              # CLI 入口

ai/                     # AI Provider（OpenAI-compatible）
platforms/              # 平台适配器（wjx / tencent）
services/               # 业务逻辑层
storage/                # 任务存储与状态机
execution/              # 执行器层
web/                    # Flask 路由
utils/                  # 工具（request_id 链路追踪）
templates/              # 前端页面
tests/                  # 测试（90 个）
```

## 技术栈

- **后端**：Flask
- **浏览器自动化**：Selenium + undetected-chromedriver
- **AI**：OpenAI-compatible API
- **前端**：原生 HTML/CSS/JS

## 配置项

### AI 相关

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `AI_BASE_URL` | `https://api.openai.com/v1` | API 地址 |
| `AI_API_KEY` | — | 必填 |
| `AI_MODEL` | `gpt-4o-mini` | 模型名 |

### 执行相关

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `SCRAPE_HEADLESS` | `true` | 抓取阶段是否无头 |
| `FILL_HEADLESS` | `false` | 填写阶段是否无头 |
| `DEFAULT_THREAD_COUNT` | `1` | 默认线程数 |
| `DELAY_MIN` / `DELAY_MAX` | `0.5` / `2.0` | 随机延迟范围（秒） |
| `RETRY_MAX` | `3` | 最大重试次数 |
| `USE_PROXY` | `false` | 是否启用代理 |
| `PROXY_API_URL` | — | 代理 API 地址 |

## 已知限制

- 浏览器执行依赖本地环境，不是云端 worker
- 腾讯问卷遇到微信登录墙时不会自动绕过
- 没有账号系统，使用匿名任务归属隔离

## 测试

```bash
python -m pytest -q
# 90 passed
```

## License

MIT
