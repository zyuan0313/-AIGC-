# 灵感工坊 · AIGC 接单助手

面向第一次接触 AI、需要把客户需求转成图片或视频成品的新手。工作流强调“理解需求 → 人工确认 → 生成 → 逐条审核 → 复盘”，不把生成结果自动当成客户验收。

## 目前包含

- 需求理解：选择生图或生视频、说明是否有参考文件；可上传图片、视频、音频，模型会把可理解的视觉素材纳入分析。当前 DeepSeek 模型不处理音频内容，会明确提示。
- 生图：Seedream 5.0 Flash，支持参考图、画面比例、分辨率、生成数量和风格跟随度。
- 生视频正片：Seedance 2.0，支持 480p / 720p / 1080p。生视频样片固定使用 Seedance 2.5 Draft，强制 480p；方舟官方 Draft 参数仅由 Seedance 2.5 支持，因此样片使用单独模型配置 `ARK_VIDEO_DRAFT_MODEL`，默认 `doubao-seedance-2-5-260628`。两种模式都支持图、视频、音频参考和顺序化引用。
- 效果优化：用 request ID 找回原提示词、参数和每次上游请求的响应，再描述问题生成修订建议。参数保持只读。
- 案例库：人工选“合格”后自动进入优秀 case；选“不合格”后自动进入 Badcase。单条案例保留前端提示词、实际模型提示词、参数、request ID / task ID 和审核备注。
- 调用留痕：保存每次上游请求体、`response.headers`、原始 `response.text`、HTTP 状态、请求/返回时间和耗时；按任务 UUID 关联多次轮询。
- TOS：参考素材直接上传私有桶；Ark 生成结果由后端流式转存到私有桶。MySQL 只保存素材元数据和 TOS 对象键，读取时临时签发私有 URL；没有 TOS 凭据时，本机开发回退到 `backend/media/`。
- 数据保留：TOS 中 `uploads/` 和 `outputs/` 前缀下的项目文件按对象创建时间保留 7 天；数据库里的任务日志和上游 API 调用日志保留 15 天。已人工审核的优秀 case / Badcase 会脱离任务日志继续保留提示词、参数、request ID 和审核信息；对应媒体文件仍在 7 天后删除。
- Skill 草案：七个可独立编辑的项目 Skill 位于 `skills/`。需求理解会加载对应的 Seedream 或 Seedance 指令；视频方案会读取 2.0/2.5 FAQ；效果优化会读取对应的 Badcase 优化 Skill 和 FAQ。当前内容是待人工调整的初稿，官方建议与项目经验已分开标注。
- MCP 接入配置槽也已预留，当前通过 `MCP_SERVERS_JSON` 返回配置清单，不会在没有配置前擅自连接外部 MCP 服务。

## 一次性准备

本机开发环境需要 Python 3.12+、Node.js 20.19+ 和 MySQL 8+。本项目的 MySQL 数据库为 `seedance_aigc`，应用账号只获得该库的访问权限；数据库密钥保存在项目根目录的 `.env`，已加入 Git 忽略。

1. 在项目文件夹运行 `setup.ps1`，安装后端和前端依赖并初始化数据库表。
2. 在 `.env` 中填入火山方舟 API Key：`ARK_API_KEY`。
3. 为私有桶 `pdy-test` 配置 `TOS_ENDPOINT=https://tos-cn-beijing.volces.com`、`TOS_REGION=cn-beijing`，并在 `.env` 填入专用 RAM 用户的 `TOS_ACCESS_KEY` 和 `TOS_SECRET_KEY`。SDK 使用标准 TOS endpoint，不使用 S3 兼容 endpoint。密钥只放在后端环境变量中。
4. 在 `.env` 配置方舟素材资产库的 `ARK_ACCESS_KEY`、`ARK_SECRET_KEY` 与 `ARK_ASSET_PROJECT_NAME`。该 AK/SK 用于 Ark OpenAPI 签名，与模型调用使用的 `ARK_API_KEY`、TOS 密钥分别保存；ProjectName 要与调用 Seedance 的方舟项目一致。程序会自动创建一个 `AIGC` 类型素材组，并把每分钟的 `CreateAsset` 调用限制在 3 次以内。
5. 运行 `start.ps1`；首次启动会为当前 Windows 用户安排每天 03:00 执行数据清理；打开 `http://127.0.0.1:5173`。

### 方舟素材资产库

- 每次上传图片、视频或音频，后端都会把文件存入私有 TOS，再自动调用 `CreateAsset` 入库；接口异步处理状态会轮询 `GetAsset`。每分钟最多调用 3 次 `CreateAsset`。
- 只有方舟处理状态为 `Active` 的素材可以用于 Seedance；所有 Seedance 图片、视频和音频参考统一使用 `asset://<asset_ID>`，不再传 TOS URL。提示词仍用“图片 1 / 视频 1 / 音频 1”按类型编号引用，不直接写 Asset ID。
- 被视频任务使用的素材在该任务全部输出完成人工审核后会从 Ark 素材库删除；任务仍运行或结果待审核期间，页面会阻止删除。用户在参考素材列表点“×”会同步删除 Ark 资产及源文件；若上游删除暂时失败，过期清理会保留重试记录。
- 上传自定义素材前需确认拥有相应使用权；方舟会进行素材预处理与审核，Seedance 也会执行模型侧审核。
- 为运行该功能，方舟 AK/SK 需要具备素材组与素材的创建、查询、删除权限；TOS 凭据需要允许生成限时读取链接和删除 `uploads/` 对象。不要把这些密钥发在聊天或写进前端代码。
5. 结束时运行 `stop.ps1`。

清理任务也可手动执行：`run-retention-cleanup.ps1`。先查看将清理的数量可运行 `..\.venv\Scripts\python.exe manage.py cleanup_retention --dry-run`（在 `backend` 目录执行）。TOS 清理使用应用自己的 `uploads/`、`outputs/` 前缀；RAM 用户需具备列举对象和删除对象权限。清理摘要写入 `backend/logs/application.log`。

若需要手动运行：一个终端在 `backend` 目录运行 `..\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000`；另一个终端在 `frontend` 目录运行 `npm run dev -- --host 127.0.0.1`。

## 配置说明

`ARK_RESPONSES_MODEL` 默认是 `deepseek-v4-1-flash-261017`；生图和视频模型默认分别是 `doubao-seedream-5-0-flash-260915` 与 `doubao-seedance-2-0-260128`。如果账号的模型接入点 ID 不同，可在 `.env` 调整。

Responses API 请求带稳定的 `prompt_cache_key`，以使用平台可用的隐式提示词缓存。该字段用于缓存路由/归组，不能保证每次请求命中；本项目不复制输入内容到独立显式缓存，也不会为了缓存复用未经确认的客户资料。

默认使用本地内存缓存和后台线程，Redis 不运行也可开发。需要启用 Redis/Celery 时：

```powershell
docker compose up -d redis
```

然后在 `.env` 设 `REDIS_CACHE_ENABLED=true` 和 `CELERY_ENABLED=true`，在 `backend` 目录另开终端运行：

```powershell
..\.venv\Scripts\celery.exe -A seedance_project worker --loglevel=info --pool=solo
```

## 主要结构

```text
完整项目/
├─ backend/                 Django + DRF、Ark/TOS 服务、数据库模型
│  ├─ studio/                订单、素材、生成任务、单条结果审核、上游调用日志
│  ├─ seedance_project/      Django / Celery 配置
│  ├─ logs/                  应用日志（运行时创建）
│  └─ media/                 本机开发素材（运行时创建）
├─ frontend/                Vue 3 + TypeScript + Vite
├─ skills/                  七个可独立编辑的生成与 Badcase Skill 草案
├─ .env                     本机密钥与连接配置，不提交版本库
├─ .env.example             配置模板
├─ setup.ps1                安装依赖、建表
├─ start.ps1 / stop.ps1     本地启动与停止
└─ docker-compose.yml        可选 Redis
```

## API 路由

- `GET /api/health/`、`GET /api/bootstrap/`
- `POST /api/assets/`（multipart 上传），`GET /api/assets/`
- `GET /api/assets/{id}/`、`POST /api/assets/{id}/retry-ark-asset/`、`DELETE /api/assets/{id}/delete/`
- `POST /api/requirements/analyze/`
- `GET|POST /api/work-orders/`
- `GET|POST /api/generation-jobs/`，`GET /api/generation-jobs/{id}/`
- `POST /api/outputs/{id}/review/`
- `GET /api/cases/?kind=excellent|badcase`
- `GET /api/requests/{request_id}/`
- `POST /api/prompts/optimize/`

项目当前没有注册、登录和权限页面，适合先在本机单人开发使用。需要多人或公网使用前，再补认证、访问控制、文件访问授权和生产部署设置。
