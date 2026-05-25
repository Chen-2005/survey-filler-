# Progress

## Current status

The project has completed the main refactor from a single-file local tool into a layered structure:

- `app.py` is now only responsible for app assembly
- API routes are in `web/routes.py`
- survey analysis is in `services/survey_service.py`
- task lifecycle management is in `services/task_service.py`
- task storage/state machine is in `storage/task_repository.py`
- local execution is in `execution/local_executor.py`
- AI providers are under `ai/`
- platform adapters remain under `platforms/`

## Completed phases

### Phase 0: correctness fixes

- Fixed core WJX filling logic bugs
- Added scraper fixture coverage
- Added base tests for question extraction and type mapping

### Phase 1: WJX main flow stabilization

- Replaced raw driver setup with `undetected-chromedriver`
- Added Chrome version auto-detection support
- Improved scrape/fill waits and retry behavior
- Improved AI/Dify error classification

### Phase 2: platform abstraction

- Introduced `PlatformAdapter`
- Moved WJX logic into `platforms/wjx.py`
- Reduced old wrapper modules to thin delegators / later removed
- Kept Flask and CLI on top of the unified adapter layer

### Phase 3: multi-platform expansion

- Added `TencentAdapter`
- Kept a unified platform router

### Phase 5: architecture refactor

- Introduced service layer
- Introduced task repository and explicit task state machine
- Introduced AI provider abstraction with OpenAI-compatible provider and Dify compatibility provider
- Introduced execution layer for local browser execution
- Kept legacy API compatibility paths for `/api/analyze`, `/api/start`, `/api/status/<task_id>`

## Latest update (2026-05-25)

### 腾讯问卷适配器重写

- 重写抓取逻辑：`section.question` 容器、`question-type-XXX` 题型识别
- 支持题型：radio、checkbox、select、text、textarea、matrix_star、matrix_radio、nps
- 重写下拉题：适配 TDesign 自定义下拉组件（`t-select`）
- 修复量表题：`label.checkbtn-label` 选择器，支持多行（matrix_star）
- 修复矩阵题：支持 `matrix_star`（.question-item 行）和 `matrix_radio`（tbody tr 行）
- 修复 matrix_radio 填写不生效：选择器从 `div.matrix-option label` 改为 `label.clickBlock`，避免匹配内层嵌套 label
- 填写参数不匹配时 fallback 到随机选择（不崩溃）

### 前端配置增强

- 新增代理 API 地址输入框（勾选"使用代理 IP"后显示）
- 新增最小/最大延迟配置
- 新增并发线程提示（建议 1-2 线程）
- 所有配置项传递到后端执行

### AI 超时调整

- API 超时从 120 秒增加到 300 秒

### 填空题 fallback

- WJX 适配器：没有 AI 生成的填空答案时自动填入默认值
- 与金数据、腾讯适配器行为一致

### 选择题 robustness

- 所有选择题填写方法（single/multiple/scale/droplist/matrix）参数不匹配时 fallback 到随机
- 移除 assert 校验，避免崩溃

### 腾讯问卷矩阵题修复

- 修复 `matrix_radio` 题型填写不生效的问题
- 根因：`div.matrix-option label` 选择器匹配到外层 `label.clickBlock` + 内层 `span.ui-radio` 里的 `label`，每行 8 个而非 4 个，随机选择时 50% 概率选到无效 label
- 修复：选择器改为 `label.clickBlock`，只匹配外层可点击 label
- 调整匹配顺序：先 `tbody tr`（matrix_radio）再 `.question-item`（matrix_star），避免 matrix_radio 被错误走 matrix_star 分支

### 金数据移除

- 删除 `platforms/jinshuju.py`
- 从 `platforms/__init__.py` 移除注册
- 更新测试：移除金数据相关用例，剩余 90 个测试
- 更新 `README.md`、`PROGRESS.md`

### Dify 移除

- 删除 `ai/dify_provider.py`
- 简化 `ai/__init__.py` 工厂函数，只保留 OpenAI-compatible provider
- 移除 `config.py` 中的 `AI_PROVIDER`、`DIFY_BASE_URL`、`DIFY_API_KEY` 配置
- 更新 `.env.example`、`README.md` 清除 Dify 相关内容

### Request ID tracing

- Added `utils/request_context.py` with `contextvars`-based request_id storage
- Added `RequestIdFilter` logging filter that auto-injects request_id into all log records
- Flask: `before_request` hook generates a new request_id per HTTP request
- CLI: generates a single request_id for the entire run
- Log format: `2026-05-25 14:03:50 INFO [e9be14b23369] module - message`
- No function signature changes needed — request_id flows through contextvars automatically

### Task deletion

- Added `DELETE /api/tasks/<task_id>` endpoint
- Only terminal-state tasks (succeeded / failed / canceled) can be deleted
- Restricted deletion to the same anonymous owner
- Added frontend "删除任务" button that appears after task reaches terminal state
- Deleting a task resets the UI for a fresh start

### Anonymous task ownership

This iteration added the minimum ownership layer needed for a public-facing questionnaire assistant without turning it into a full account/session system.

- Added anonymous task ownership checks to task read / prepare / run APIs
- Legacy `/api/start` now also validates platform before execution
- Frontend wording now consistently describes this as anonymous task ownership
- No login/registration was added

### Headless execution fix

- CLI `--headless` now actually affects both analyze and execute steps
- `headless` now flows through:
  - `wenjuan.py`
  - `execution/local_executor.py`
  - `platforms/base.py`
  - platform adapters

### Task cancellation

- Added `POST /api/tasks/<task_id>/cancel`
- Added frontend cancel button while a task is running
- Added cooperative stop checks to the execution path
- Prevented canceled tasks from being overwritten as failed/succeeded after cancellation
- Restricted cancellation to the same anonymous owner

### Tests added/updated

- Added route coverage for anonymous ownership isolation
- Added CLI coverage for `--headless` propagation
- Added service coverage for ownership-based task lookup
- Added cancellation coverage for:
  - same-owner cancel
  - completed task cannot be canceled
  - running task can transition to canceled
- Added deletion coverage for:
  - owner can delete terminal task (succeeded/failed/canceled)
  - other owner cannot delete
  - running task cannot be deleted
  - analyzed task cannot be deleted
  - nonexistent task raises KeyError

## Verification

- `pytest tests/` passed: `90 passed`
- Updated backend Python files passed syntax checks

## Product wording decision

- Keep only **anonymous task ownership**
- Do **not** present it as a full session system
- Do **not** require login/registration at this stage

## Next recommended step

### GitHub 开源准备

- 创建 .gitignore
- 清理缓存文件（__pycache__、.pytest_cache、hs_err_pid*.log）
- 初始化 Git 仓库

## Later steps

- 任务自动清理策略（过期任务定期清理）
- Redis/background queue for higher concurrency
- remote/cloud worker execution
- optional account system only when product stage actually needs it
