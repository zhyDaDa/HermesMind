# HermesMind — 使用指南

<div align="center">
  <img src="HermesMind-logo.png" alt="Logo" width="60%">
</div>

![GitHub stars](https://img.shields.io/github/stars/zhyDaDa/HermesMind)
![GitHub forks](https://img.shields.io/github/forks/zhyDaDa/HermesMind)
![GitHub issues](https://img.shields.io/github/issues/zhyDaDa/HermesMind)
![GitHub last commit](https://img.shields.io/github/last-commit/zhyDaDa/HermesMind)
![GitHub repo size](https://img.shields.io/github/repo-size/zhyDaDa/HermesMind)

本项目是一个个人 AI 助理系统，搭载了聊天、记忆、工具调用等能力，目前支持微信和 QQ 机器人接入。
本项目包含后端（FastAPI + MySQL）与前端（React + TS + Vite），并提供 Docker 一键运行。

相较于OpenClaw, 解决了三大痛点:

1️⃣ AI 主动发起对话
2️⃣ Human-in-the-loop 控制
3️⃣ 敏感信息本地化

**写在前面的话都给我带着脑子听好了!!!**  

1. 这个项目供个人使用的, 绝非商业项目
2. 部署过程有一定难度, 但本人已经尽可能详尽地写明了, 请***务必自己阅读***, 尤其是第二章的配置务必亲自完成, 其余章节的内容可以复制给AI作为context上下文答疑解惑.
3. 部署需要安装Docker, 一台公网服务器, 如果需要启用QQ对话, 还需要有备案的域名, 显然还需要服务器部署的基本常识, 门槛比较高还需要耐心, 如果没有相应的经验, **请谨慎操作!!!**

## 1. 准备

- 安装 Python 3.11+
- 安装 Node.js 20+
- 安装 Docker Desktop（含 docker compose）
- 服务器要求不高, "2核2G"基本配置即可
- 备案了的域名（可选: 启用QQ机器人需要）
- 服务器建议使用`1Panel`做部署, 注意你使用到的所有端口都要记得去服务器安全组放行, **非常容易忘切记切记!!!**
- 可选: navicat 可视化管理MySQL数据库
- 金子般的耐心 ( )

## 2. 配置环境变量（.env）

在项目根目录创建 `.env`（参考 `.env.example`）：

```env
# === MySQL中的环境变量配置 ===
DB_HOST=mysql
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_password
DB_NAME=HermesMind_test

# === Neo4j 图数据库配置 ===
NEO4J_USER=neo4j
NEO4J_PASSWORD=your_neo4j_password
NEO4J_URI=bolt://localhost:7687  # 本地调试用，Docker里会被覆盖
NEO4J_DATABASE=neo4j

# === OpenAI 配置 ===
AI_MODEL=deepseek-chat
OPENAI_API_KEY=your_openai_api_key
OPENAI_API_BASE=https://api.deepseek.com/v1

# === Embedding 专用配置 (SiliconFlow) ===
EMBEDDING_API_KEY=your_embedding_api_key
EMBEDDING_API_BASE=https://api.siliconflow.cn/v1
EMBEDDING_MODEL=BAAI/bge-m3
EMBEDDING_DIMENSION=1024

# === merge memory 专用配置 ===
MEMORY_MERGE_MODEL=deepseek-chat
MEMORY_MERGE_API_KEY=your_memory_merge_api_key
MEMORY_MERGE_API_BASE=https://api.deepseek.com/v1
MEMORY_MERGE_THRESHOLD=0.92
MEMORY_RELATE_THRESHOLD=0.80

# === API 文档与安全中间件 ===
API_DOCS_URL=/my-docs
API_OPENAPI_URL=/my-openapi.json
API_REDOC_URL=
SECURITY_MAX_404=5
SECURITY_WINDOW_SECONDS=300
SECURITY_BLOCK_SECONDS=3600
SECURITY_WHITELIST_IPS=127.0.0.1,::1

# === Web Push 通知配置 ===
VAPID_PUBLIC_KEY=your_vapid_public_key
VAPID_PRIVATE_KEY=your_vapid_private_key
VAPID_SUBJECT=mailto:your_email@mail.com

# === 微信 公众号配置 ===
WX_APPID=your_wx_appid
WX_SECRET=your_wx_secret
WX_TOKEN=your_wx_token
WX_USER_ID=your_wx_user_id

# === QQ 机器人配置 ===
QQ_BOT_APP_ID=your_qq_bot_app_id
QQ_BOT_SECRET=your_qq_bot_secret
QQ_BOT_CALLBACK_PATH=https://yourWebsite.com/api/qq/callback
QQ_BOT_API_BASE=https://api.sgroup.qq.com
QQ_BOT_TOKEN_URL=https://bots.qq.com/app/getAppAccessToken
```

### MySQL 配置说明

数据库使用 MySQL；请确保已创建数据库 `HermesMind`（或改为你自己的名字, 具体操作烦请自行ai）。 推荐使用 Navicat 可视化管理你的数据库。

### Neo4j 配置说明

注意!!! 这里需要操作, 第一次启动时, `NEO4J_PASSWORD`需要设置为`neo4j`, 因为这是Neo4j的默认密码, 启动后, 进入[Neo4j控制台](http://localhost:7474), 使用用户名`neo4j`和密码`neo4j`登录, 系统会提示你修改密码, 新的密码保存到`.env`里, 改掉`NEO4J_PASSWORD`, 之后就ok了.

> 其他几个别改, 因为使用的是Neo4j的社区版本, 不支持多数据库, 不支持修改用户名, 所以也改不了其实orz...

### OpenAI/Embedding/Memory Merge 配置说明

这三个部分分别是:

- 用来主要对话聊天的模型: `OpenAI`
  - 参数没什么特别的, 模型名称, API Key, API Base
- 用来处理RAG相关, 向量化的内嵌模型: `Embedding`
  - 多了一个维度参数, 不用变, 供有理解的同学发挥
- 用来反刍记忆, 提炼记忆要点, 形成有关联的知识图谱的模型: `Memory Merge`  
  - 最下面的两个阈值用来控制记忆的合并和关联的程度, 含义: 当两条记忆的相似度超过 `MEMORY_MERGE_THRESHOLD` 就会被合并成一条记忆, 当两条记忆的相似度超过 `MEMORY_RELATE_THRESHOLD` 就会被认为是有关联的, 在知识图谱里形成一条关联边. 这两个参数可以根据你的实际情况调整, 比如说如果你觉得记忆太碎了, 可以适当降低合并的阈值, 反之则提高.

注意: 地址填写的部分, 由于`v1`这个路由的特殊性, **请一律加上**, 代码中会做相应处理确保有且仅有一个`v1`在路径里.  
如果地址是什么搞不清楚... 请AI帮你看模型公司的*开放平台*的文档

> 我拆开来是因为不同模型的调用频次和成本差别很大(这也就是为什么我们反对OpenClaw), 而且模型针对性不同, 就应当**各司其职**, 这样后续如果想换模型或者增加模型也会非常方便, 不会牵一发而动全身  
> 我这里用来做Embedding的模型是SiliconFlow的BAAI/bge-m3, 比较*适合*, 推荐大家使用

### Web Push 配置说明

这是用于网页版的, frontend 会使用这里的配置, 可以随便填  
网页版的聊天界面用的是淘宝的客服对话聊天框, 勉强凑合, 主要用于测试和数据管理, 算是后台

### 微信公众号配置说明

由于微信机器人非常难搞, 这边使用的方案是通过 [微信公众平台](https://mp.weixin.qq.com/), 创建一个测试公众号, 从而可以有无限制地对用户主动发起对话, 详细配置步骤如下(比较繁琐请耐心, 本人摸索了很久才成功):

> 注意因为是测试号, 所以仅供自己使用, 而且无需注册正式号  
> 本人在正式号这个坑这边踩了好久 ///-_-  
> lucky you, 有我的教训铺路 ; )

1. 进入 [微信公众平台接口测试账号](https://mp.weixin.qq.com/debug/cgi-bin/sandbox?t=sandbox/login), 直接登录
2. 这时候你可以看到`测试号信息`, 这里有最重要的 `AppID` 和 `AppSecret`, 加入到我们的 `.env` 里
3. `接口配置信息` 这里需要你填写 `URL` 和 `Token`, 这里的`Token`相当于是你的暗号, 可以随便定, 定下之后, `.env`保存一份, 然后填到这里. `URL`
就是 `https://你部署了docker的域名/api/wechat/tokenCertificate`, 这里的域名需要是公网可访问的, 本地开发可以使用 `FRP` 开隧道穿透代理, 文末有介绍. 这个`URL`相当于是微信服务器和你对暗号用的, 这里接口配置通过了说明你的暗号和URL都对了, 而且访问docker正常, 那基本没问题了.
   > 这里的 url 允许是*裸露的*, 即, `http://1.2.3.4:5678/api/wechat/tokenCertificate` 也是被允许的
4. js接口别管
5. 测试二维码这里, 要用的人扫了就能加上了, 因为是测试, 你会看到公众号的名称是很长的, 而且没有头像, 然而, *这也是无可奈何的事情...*. 关注之后这里的列表会出现你的昵称, 除了昵称还有一个你的 `微信号` (**是你的唯一表示id**), 把这个复制到 `.env` 的 `WX_USER_ID` 里, 这个是用来让后端知道发消息给谁的.  
6. 模板消息没用, 我们不管
7. 如果第三步你是ok的话, 现在尝试发送消息, 助理就会回消息了!  

> 贴心如我, 如果你遇到了报错, 可以使用 [错误码解释](https://developers.weixin.qq.com/platform/login?redirect=%2Fconsole%2Fdevtools%2Fdebug%3Futm_source%3Dapi_errcode)这个工具来查询错误码的含义, 以及解决方案  
> 贴贴贴贴心如我, 如果你想玩一下测试接口寻找更多玩法(agent), 可以使用 [微信接口调试工具](https://mp.weixin.qq.com/debug/)和[微信消息推送调试](https://developers.weixin.qq.com/apiExplorer?type=messagePush) 来测试更多微信接口, 以及调试消息推送
> > 微信的文档是真的... 我的评价为: 环回文档 [/笑哭], 快感谢我吧库库库~(防转载投自制: 我叫 ***zhyDaDa*** )

### QQ 机器人配置

同理, 只要玩的是沙箱, 我们能绕开很多没必要的事情, 相较于微信好一点是QQ的这个机器人它可以是**直接在聊天列表**里出现的, **有名有姓有头像**, 这就很方便了; 相较于微信, QQ烦的一点是他需要你的服务器域名**备案**.

1. 进入 [QQ开放平台](https://q.qq.com/#/apps), 创建一个机器人, 超简单
2. 回去点开, 进入管理页面, 点左侧 `管理 > 开发管理`, 记录这里的 `AppID(机器人ID)` 到 `.env`的 `QQ_BOT_APP_ID`里, `AppSecret(机器人密钥)`需要先生成, 会提示重置, 因为是第一次创建, 选择重置, 之后会出现密钥, 立刻保存到 `.env`的 `QQ_BOT_SECRET`里 (密钥出现之后不会再显示, 务必确认保存, 不过再重置也是被允许的啦)
3. 这里`IP白名单`必须填写, 请填写有确定IP地址的公网服务器IP地址.
4. 点击左侧的 `开发 > 回调配置`, 这里出现了请求地址, 填写你的 `https://你部署了docker的域名/api/qq/callback`, 同样需要公网可访问, 本地开发可以使用 `FRP` 开隧道穿透代理, 文末有介绍. 这里的回调地址是用来接收QQ服务器发来的消息的, 以及验证服务器有效性的. 填写之后, 点击验证, **应该会有两次**, 一次验证接口正确, 一次需要你扫码验证来保存配置. 如果一切正常的话, 就会提示验证成功了.(同样的地址记得保存到 `.env` 的 `QQ_BOT_CALLBACK_PATH`里)
5. 下面的事件中, 要选择开启`C2C_MESSAGE_CREATE`这个事件, 这个事件就是当有人给机器人发消息的时候, QQ服务器会把消息内容通过我们上面配置的回调地址发给我们后端的接口的. 其他事件可以先不管.(别忘了 **确定配置** !)

现在就大功告成了! 你可以试着给机器人发消息了, 机器人应该会回复的!

## 3. 后端（开发模式）

在项目根目录执行：

```cmd
python -m venv .venv
.\.venv\Scripts\pip install --upgrade pip
.\.venv\Scripts\pip install -r backend\requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

- 访问健康检查：`http://localhost:8000/health`
- API 前缀：`/api`
  - `/api/chat`（POST）：聊天
  - `/api/chat/long`（POST）：长会话
  - `/api/logs`（GET）：消息历史（前端轮询）
  - `/api/memory`（GET/POST）：AI 记忆变更
  - `/api/wechat/token`（GET）：获取微信 `access_token`
  - `/api/wechat/message`（POST）：接收消息（异步入队占位）
  - `/api/qq/callback`（POST）：QQ 机器人回调入口（验签 + 异步入 pipeline）
  - `/api/qq/token`（GET）：获取 QQ `access_token`（调试用）

## 4. 前端（开发模式）

在前端目录执行：

```cmd
cd frontend
npm install
npm run dev
```

- 打开：`http://localhost:5173`
- 已内置 Vite 代理到 `http://localhost:8000/api`

## 5. 使用 Docker 一键运行

在项目根目录执行：

```cmd
docker compose up --build
```

- 后端：`http://localhost:8000`
- 前端：`http://localhost:5173`

## 6. 常见操作与对应指令

- 新建 Python 虚拟环境：

```cmd
python -m venv .venv
```

- 激活并安装后端依赖：

```cmd
.\.venv\Scripts\pip install -r backend\requirements.txt
```

- 启动后端（热重载）：

```cmd
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

- 初始化前端：

```cmd
cd frontend
npm install
npm run dev
```

- 构建前端生产包：

```cmd
cd frontend
npm run build
```

- [ ] 后端 Dockerfile（已就绪，路径：`backend/Dockerfile`）
  - [ ] 如需自建：在 `backend/Dockerfile` 中定义基础镜像、安装依赖、复制代码、启动 uvicorn。
- [ ] 前端 Dockerfile（已就绪，路径：`frontend/Dockerfile`）
  - [ ] 如需自建：在 `frontend/Dockerfile` 中用 `node:20-alpine` 构建，再用 `nginx` 提供静态文件。
- [ ] 一键编排：

```cmd
docker compose up --build
```

## 7. 能力说明

- 日志视图
- 聊天（含记忆）
- 微信接入
- QQ 机器人沙箱单聊接入。

## 7.1 聊天接入分层规范（Web / WeChat 统一）

为保证后续扩展平台时结构清晰，聊天链路统一遵循以下职责划分：

- `router`：只做 API 路由与参数接收，不做复杂数据处理。
- `service`（平台适配层）：处理平台特有协议，转换成统一 `ChatMessage`。
- `ChatAPI`：统一聊天编排入口，负责把消息送入 `pipeline` 并处理回包。
- `pipeline`：承接所有与聊天内容相关的公共逻辑（上下文、工具、AI、记忆等）。

### 统一流水线形态

```text
Ingress(平台请求)
  -> Platform Service(协议解析/签名校验/字段翻译)
  -> ChatAPI.handle_message(...)
  -> run_chat_pipeline(...)
  -> Egress(按平台异步/同步回发)
```

### Web 链路

- `POST /api/chat` 直接接收标准请求体。
- `router` 将请求映射为 `ChatMessage(platform="web")` 后交给 `ChatAPI`。
- `ChatAPI.handle_message` 进入 `run_chat_pipeline`。
- 返回 HTTP JSON；主动消息使用 SSE (`/api/chat/events`) 推送。

### WeChat 链路

- `GET /api/wechat/tokenCertificate`：`router` 仅透传参数到 `WeChatClient.verify_server`。
- `POST /api/wechat/tokenCertificate`：`router` 仅读取 `raw_body` 并交给 `WeChatClient.receive_callback`。
- `WeChatClient` 在 service 内完成签名校验、XML 解析、字段归一化。
- `WeChatClient` 将归一化结果构造成 `ChatMessage(platform="wechat")` 并调用 `ChatAPI.handle_message`。
- AI 回复通过微信发送接口异步回发给用户；回调接口先返回 `success`。

> 结论：Web 与 WeChat 的差异只保留在 Ingress/Egress，核心聊天逻辑统一收敛到 `ChatAPI + pipeline`。

### QQ（沙箱单聊）链路

- `POST /api/qq/callback`：`router` 只接收 header + raw body，并转交 `QQService.receive_callback`。
- `QQService` 负责：回调验签、`op=13` 地址验证、事件归一化（`C2C_MESSAGE_CREATE` -> `ChatMessage(platform="qq")`）。
- 归一化后统一调用 `ChatAPI.handle_message`，从而进入 `run_chat_pipeline`。
- pipeline 回包通过 QQ 单聊消息接口异步回发，HTTP 回调先返回 `{"status":"success"}`。

---

## 7.2 QQ 沙箱单聊接入步骤（实操）

本项目已按 `router -> service -> ChatAPI -> pipeline` 结构接好 QQ 沙箱单聊最小链路，目标事件为 `C2C_MESSAGE_CREATE`。

### 第一步：准备环境变量

在根目录 `.env` 确保以下变量存在：

```env
QQ_BOT_APP_ID=你的AppID
QQ_BOT_SECRET=你的Secret
QQ_BOT_API_BASE=https://api.sgroup.qq.com
QQ_BOT_TOKEN_URL=https://bots.qq.com/app/getAppAccessToken
```

### 第二步：安装后端依赖

```cmd
.\.venv\Scripts\pip install -r backend\requirements.txt
```

### 第三步：本地启动后端

```cmd
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000 --reload
```

### 第四步：QQ 开放平台控制台配置（沙箱）

在 QQ 机器人控制台（沙箱环境）中配置：

1. **回调地址**：`https://你的公网域名/api/qq/callback`
2. **事件订阅**：启用私聊消息事件（`C2C_MESSAGE_CREATE`）
3. **权限/意图（Intents）**：按官方要求勾选对应消息事件权限

> 本地开发通常需配合内网穿透（如 frp/ngrok）提供 HTTPS 公网地址。

### 第五步：联调验证

1. 先在控制台触发回调地址验证（`op=13`）
2. 在沙箱里给机器人发送一条文本私聊
3. 观察后端日志是否出现 QQ 回调、pipeline 处理与回发

可用调试接口检查 token：

```cmd
curl http://localhost:8000/api/qq/token
```

### 代码落点（对应关系）

- 路由入口：`backend/app/routers/qq.py`
- payload 模型：`backend/app/models/qq_models.py`
- token 缓存服务：`backend/app/services/qq_token_service.py`
- 平台适配服务：`backend/app/services/qq_service.py`
- 统一编排入口：`backend/app/services/chatAPI.py`（`handle_message`）
- pipeline：`backend/app/pipelines/chat_pipeline.py`

## 8. 注意事项

- 确保 MySQL 可连通（`DB_HOST/PORT/USER/PASSWORD/DB_NAME` 正确）。
- 首次运行会自动创建表：`messages`, `memory_changes`, `long_chat`。
- 前端日志推送采用轮询方式，后续可升级 SSE/WebSocket。

## 9. PWA + iPhone Web Push（含定时任务主动提醒）

本项目已支持：

- 前端 PWA（`manifest.webmanifest` + `service worker`）
- 前端订阅 Web Push（`/api/push/subscribe`）
- 后端发送 Web Push（`pywebpush` + VAPID）
- 当 AI 定时任务触发消息时，自动追加 Web Push 到 iPhone

### 9.1 环境变量

后端 `.env` 增加：

```env
VAPID_PUBLIC_KEY=你的VAPID公钥
VAPID_PRIVATE_KEY=你的VAPID私钥
VAPID_SUBJECT=mailto:you@example.com
```

前端（`frontend/.env`）增加：

```env
VITE_VAPID_PUBLIC_KEY=你的VAPID公钥
```

生成密钥（本地安装 Node 后）：

```bash
npx web-push generate-vapid-keys
```

### 9.2 iPhone 使用路径（必须）

1. 在 Safari 打开你的 HTTPS 域名。
2. 点击“分享”→“添加到主屏幕”。
3. 从主屏幕打开 `HermesMind`。
4. 在首页点击“开启 AI 主动提醒”。
5. 点击“发送测试推送”验证通知。

> iOS 的 Web Push 仅对“添加到主屏幕”的 Web App 生效。

### 9.3 与定时任务联动

- 任务在 `Tasks` 页面创建时使用 `platform="web"`。
- 任务到点后，后端会先通过 SSE 发到在线页面，再尝试 Web Push。
- 通知点击后会跳转到 `/chat?from=push&task_id=...`。

## 10. 项目定位与设计目标（OpenClaw 的个人化替代）

HermesMind 的目标不是“全自动高权限执行器”，而是一个**可控、可追溯、可扩展**的个人 AI 助理：

- **能力来源**：调用外部大模型（当前由 [`AIService.chat`](backend/app/services/ai_service.py) / [`AIService.pure_chat`](backend/app/services/ai_service.py) 统一封装）。
- **行为控制**：通过 Agent 工具白名单 + pipeline 编排，避免“黑盒直连系统”。
- **长期记忆**：MySQL 做审计与日志，Neo4j + embedding 做语义检索与关联。
- **主动交互**：支持定时任务到点触发 AI，再通过 SSE / Web Push 主动触达用户。

> 一句话：把“模型能力”与“系统控制权”解耦，优先保证个人场景下的隐私与可控性。

---

## 11. 核心链路总览（代码对应）

### 11.1 统一聊天入口（多平台收敛）

统一链路：

`Ingress -> Platform Service -> ChatAPI -> ChatPipeline -> Egress`

对应实现：

- 路由入口：[`chat`](backend/app/routers/chat.py) in [backend/app/routers/chat.py](backend/app/routers/chat.py)
- 统一消息模型：[`ChatMessage`](backend/app/services/chatAPI.py) in [backend/app/services/chatAPI.py](backend/app/services/chatAPI.py)
- 编排入口：[`ChatAPI.handle_message`](backend/app/services/chatAPI.py)
- 流水线执行：[`run_chat_pipeline`](backend/app/pipelines/chat_pipeline.py) / [`ChatPipeline.run`](backend/app/pipelines/chat_pipeline.py)
- 上下文容器：[`PipelineContext`](backend/app/models/pipeline_context.py)

### 11.2 Pipeline 分层职责

[`ChatPipeline`](backend/app/pipelines/chat_pipeline.py) 关键步骤：

1. 请求预处理（`_prepare_request`）
2. 证据门控（`_evidence_gate`）：证据不足时优先反问，降低幻觉风险
3. AI 执行（[`ChatPipeline._execute_ai`](backend/app/pipelines/chat_pipeline.py) -> [`AIService.chat`](backend/app/services/ai_service.py)）
4. 构造与回发（[`ChatPipeline._build_reply`](backend/app/pipelines/chat_pipeline.py), [`ChatPipeline._emit_reply`](backend/app/pipelines/chat_pipeline.py)）
5. 异步记忆反思（`_run_memory_reflection_async`）

---

## 12. 记忆系统原理（Memory Writer / Store / Reader）

当前记忆系统是分层实现，而不是单体 service：

- 兼容封装：[`MemoryService`](backend/app/services/memory_service.py)
- 写入抽取：[`MemoryWriter.extract_and_store`](backend/app/services/memory_writer.py)
- 存储与检索：[`MemoryStore.put_item`](backend/app/services/memory_store.py), [`MemoryStore.retrieve_relevant_memories`](backend/app/services/memory_store.py)
- 上下文拼装：[`ContextBuilder.get_context`](backend/app/services/context_builder.py)

### 12.1 写入时“先分类再存”

[`MemoryWriter._build_dialogue_aware_prompt`](backend/app/services/memory_writer.py) 会将对话抽取为结构化类型（instruction / profile / skill / episodic / schedule），并对 schedule 强约束 TTL/过期字段。  
落库由 [`MemoryStore.put_item`](backend/app/services/memory_store.py) 执行：

- MySQL：审计与可追溯
- Neo4j：节点/关系 + 向量索引（见 [`MemoryStore._init_vector_indexes`](backend/app/services/memory_store.py)）

### 12.2 读取时“按类拼上下文”

[`ContextBuilder.get_context`](backend/app/services/context_builder.py) 会组合：

1. 系统提示词（长期规则）
2. 环境信息（时间等）
3. 历史对话（today history）
4. RAG 召回记忆（相关片段）

模型最终看到的是拼装后的上下文，不是裸 prompt。

### 12.3 对话后自动记忆沉淀

- pipeline 侧后台触发：[`ChatPipeline._run_memory_pipeline`](backend/app/pipelines/chat_pipeline.py)
- API 侧兼容触发：[`ChatAPI._run_memory_pipeline`](backend/app/services/chatAPI.py)

---

## 13. Agent 与主动提醒机制

### 13.1 工具注册与执行

- 工具定义：[`TOOLS`](backend/app/models/agent.py) in [backend/app/models/agent.py](backend/app/models/agent.py)
- 实现与包装：[`AgentService.get_agent_tool_functions`](backend/app/services/agent_service.py)
- 定时任务创建：[`AgentService._impl_create_scheduled_task`](backend/app/services/agent_service.py)

参考文档：[backend/AGENT_TOOLS_USAGE.md](backend/AGENT_TOOLS_USAGE.md)

### 13.2 主动触达（SSE + Push）

- SSE 订阅：[`chat_events`](backend/app/routers/chat.py)
- Web 事件订阅分发：[`ChatAPI.subscribe_web_events`](backend/app/services/chatAPI.py), [`ChatAPI.format_sse_event`](backend/app/services/chatAPI.py)
- Web Push 接口：[`get_push_config`](backend/app/routers/push.py) in [backend/app/routers/push.py](backend/app/routers/push.py)

---

## 14. 安全与隐私边界（当前能力 + 演进路线）

### 14.1 当前已具备

- 后端私有部署（MySQL/Neo4j/服务端代码在你控制范围）
- 工具调用通过 Agent 白名单，不是任意系统调用
- pipeline 证据门控，降低不可靠输出

### 14.2 推荐下一步（你提出的方向）

1. **本地小模型隐私网关（Privacy Gateway）**
   - 在调用第三方大模型前做脱敏（人名/地址/ID/联系方式）
   - 返回后再映射还原
2. **高风险工具 HITL 审批**
   - 工具元数据增加 `requires_confirmation`
   - 前端确认后再执行
3. **分级防护**
   - 规则（正则）优先
   - NER/小模型补充
   - 低置信度触发人工确认

> 这条路线与现有分层架构兼容，不需要推倒重来。

---

## 15. 代码地图（建议从这里读源码）

- 聊天入口与编排：
  - [backend/app/routers/chat.py](backend/app/routers/chat.py)
  - [backend/app/services/chatAPI.py](backend/app/services/chatAPI.py)
  - [backend/app/pipelines/chat_pipeline.py](backend/app/pipelines/chat_pipeline.py)
- AI 与 Agent：
  - [backend/app/services/ai_service.py](backend/app/services/ai_service.py)
  - [backend/app/services/agent_service.py](backend/app/services/agent_service.py)
  - [backend/app/models/agent.py](backend/app/models/agent.py)
- 记忆系统：
  - [backend/app/services/memory_service.py](backend/app/services/memory_service.py)
  - [backend/app/services/memory_writer.py](backend/app/services/memory_writer.py)
  - [backend/app/services/memory_store.py](backend/app/services/memory_store.py)
  - [backend/app/services/context_builder.py](backend/app/services/context_builder.py)
  - [backend/app/services/memory_refiner.py](backend/app/services/memory_refiner.py)
- 基础设施：
  - [backend/app/services/db_helper.py](backend/app/services/db_helper.py)
  - [backend/app/services/neo4j_helper.py](backend/app/services/neo4j_helper.py)
  - [docker-compose.yml](docker-compose.yml)

## 备注

### ABOUT 作者

笔名 ***zhyDaDa***, 叫名 ***小小一nightmare***
React重度依赖, 业余全栈工程师, 可以独立搭建网站, ~~目前在游手好闲~~

- 个人主页: [origin.zhyDaDa.com](https://origin.zhyaoda.com/)
- GitHub: [zhyDaDa](https://github.com/zhyDaDa)
- B站: [zhyDaDa](https://space.bilibili.com/475221432)

### FRP 穿透

所谓 FRP 穿透, 就是在你的公网服务器上开一条隧道, 把公网服务器的某个端口映射到你本地开发机器的某个端口, **效果**: 别人以为访问的是你的服务器, 其实数据交互全是你的本地机器.  
本项目几个docker一跑, 直接就是2G的内存占用, 租服务器成本有点紧, 所以本人的策略是使用 FRP 穿透到本地开发, docker 跑在本地, 服务器转发, **各司其职**.  

FRP 的使用方法具体怎么做请自行AI, 这边提供一个我的frp配置事例, 服务器端用`1Panel`部署一个`FRPs`, 本地用`FRPc`连接, 本地的`frpc.yaml`配置如下:

```yaml
serverAddr: 1.2.3.4
serverPort: 7000
auth:
  method: token
  token: your_frp_token

proxies:
  - name: wx-tcp
    type: tcp
    localIP: 127.0.0.1
    localPort: 38000
    remotePort: 3001
```
