# PopoNa 后端使用说明

[返回项目和启动步骤](../README.md) · [DeepSeek 对话接口](https://api-docs.deepseek.com/) · [JSON 输出约定](https://api-docs.deepseek.com/guides/json_mode)

以下运行配置适用于本机 Flask 服务。腾讯云部署使用 [EdgeOne 入口](../deploy/edgeone/entry.py)，详见 [部署和验收步骤](../docs/DEVELOPMENT.md#腾讯云-edgeone-部署与验收)。在未绑定数据库的云端演示中，若状态返回 `inviteRequired=true`，前端先向 `POST /api/design/access` 提交团队体验码，取得 HttpOnly Cookie 后刷新状态。不要将模型密钥当作体验码。

## 运行配置

从项目根目录启动 `python -m server`。Windows 可用 `start.cmd`。Waitress 默认仅监听 `127.0.0.1:4374`，同一地址托管 `public/` 和 `/api/`。Flask 读取本机环境变量和根目录的 `.env`，环境变量优先。启动时自动建立 `instance/popona.sqlite3` 和数据表。开发测试使用独立的临时数据库。

| 配置 | 默认值 | 行为 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | 空 | 有值时提供 DeepSeek 选项。前端从不接收密钥 |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 只由服务端指定，使用 Chat Completions 的 JSON 输出 |
| `POPONA_MODEL_CALLS_PER_DAY` | 100 | 全站总调用次数上限，按 UTC 日计算。上游请求发出前占用一次，失败也计数。设为 0 可停止调用 |
| `POPONA_MODEL_CONCURRENCY` | 3 | 单进程同时等待模型响应的最大请求数，超出直接使用规则 |
| `POPONA_ORIGIN` | `http://127.0.0.1:4374` | 浏览器实际访问的完整源，限制 Host 和写请求来源，禁止带路径 |

1. 从 `.env.example` 复制出 `.env`，填写 `DEEPSEEK_API_KEY` 后重启并刷新。默认保留「设计师规则」。在工作台输入框下点「设计师规则」选「开启 DeepSeek 对话」。当前标签页记住选择，切换到「仅浏览器改稿」后不再发送新设计请求。若开启账号同步，工作区备份仍独立运行。
2. 访问 `/api/status` 可查看模型是否已配置。字段 `ready` 仅代表存在服务端配置，无法证明密钥或余额有效。可在工作台主动发出一句设计请求，并检查 `POST /api/design` 响应的 `mode`。返回 `model` 代表通过了模型结果校验，`local` 代表规则回答。
3. 一次模型请求包含设计师设定、用户本次输入、最近六句对话（单句最多 250 字，纯文字方案可能附上轮简报目标）、材料编号及名称、当前稿参数、限制、候选模板和相应的灵感纸条。账号、未发出的输入和完整工作区不会作为模型上下文发送。手工输入的个人信息仍会随正文发送。
4. 客户端等待 24 秒，模型连接与读操作超时设为 18 秒。上游错误、余额或权限问题、无效 JSON、无效改稿命令及限额会触发降级，响应附 `fallback` 代码。切换页面会取消客户端等待，已经发出的模型调用仍可能计费。

## 六位设计师如何协作

「换位设计师」会把同一篮材料和限制交给六套独立的选型与复核规则，仅一次本站请求。点击名片可切换作品和本次建议。确认后由选中的设计师继续对话，直接看草图和比稿都不消耗模型额度。

| 角色与 ID | 选择与检查重点 |
| --- | --- |
| Nora · `guang` | 侧光、遮光和安装位置。核对视线、间距和支撑 |
| Iris · `sen` | 容器、采光和植物。核对干湿分区、取放和防漏 |
| Miles · `fang` | 原有开关、旋钮和发声单元。核对控件用途、手感和适配 |
| Tess · `weave` | 口袋、明线和磨损轮廓。核对布边、开口余量和拆洗 |
| June · `fold` | 折面、留白和透光。先用纸样试开合、遮挡和间距 |
| Otto · `drift` | 结构、孔位与接口。核对可拆换、受力位置和取出路径 |

- `agents.py` 用固定 ID 区分策略，兼容旧名。先按材料目录、用户明示需求、可否拆解和用电边界筛选，再按专长排序。10 个已有模板可生成参数化画稿。另有 40 个条目对应 80 个单物构想和 28 个组合构想，文字建议与画稿分开处理。
- `deepseek.py` 负责受限的模型请求。六位设计师共用一个可选模型适配器，各有专业提示、模板偏好、材料和检查规则。模型可以提出说明、候选 ID、操作短语和简报建议。只有批准的操作短语才会进入改稿流程。输出经后端筛选，再交给 `public/make/edits.js` 计算真实差异，以画布生效的参数生成下一稿。原稿保留。物料表以当前版本的实际选材和配方为准。
- `recipes.py` 校验 `p1` 分享码，要求版本、设计师编号、物品索引、调色板与参数范围匹配前端。模型无法直接修改数据库、公开作品或代用户提交工坊单。
- `storage.py` 保存用户、会话、工作区快照与调用计数。密码使用 Werkzeug 的 scrypt 哈希，服务端保存会话令牌摘要，会话有效期 14 天。开启同步后使用版本条件更新。冲突返回 HTTP 409，由用户选择恢复或覆盖。
- `community.py` 负责社区、材料和工坊状态变更。请求在 SQLite 事务中检查权限并写入，使用 WAL。工坊状态与事件记录同时提交，私密说明不进入公开配方。

## 从一句委托到分稿简报

`POST /api/design` 在已有的 `reply`、`ideas`、`edit`、`check` 之外返回 `briefKind` 与 `designBrief`。每个简报值是至多 120 字的纯文本。前端用 [brief.js](../public/make/brief.js) 将它和设计师、稿号、材料绑定，换稿时只读匹配的简报。库存发生变化或旧服务没有简报时，浏览器可以用当前画稿和材料表重新整理。

| 字段 | 用途 |
| --- | --- |
| `stage` | 需求澄清、概念提案、改稿推敲或落地核验 |
| `goal`、`concept`、`style` | 用途与限制、设计方向、外观与手感 |
| `materials`、`structure` | 已有和待试配材料、结构和工艺 |
| `budget`、`safety` | 用户预算与取舍、仍要由实物或工坊核验的风险 |
| `nextStep`、`question` | 下一次试验和一个可选的关键追问 |
| 顶层 `briefKind` | 适用的画稿类型。空串表示没有绑定具体画稿 |

例如用 `designerId=weave` 和 `basket=[{"id":"denim"}]`，在构思阶段输入「想做随身托特包，保留明线，预算 80 元」。规则会给出承力内袋与包边方案，`ideas` 为空，`edit` 为空字符串。继续传入历史和「预算改为 120 元」可更新预算。改做织光匣时，先选中对应画稿，改稿请求带上 `selected.kind=denim` 和当前参数。

- 方案超出画布时，用文字展开。十类补充方案覆盖包袋、笔座、收纳、支架、家具、花器、纪念展示、灯具、相框和音响。它们并不自动扩展图形或模型库。
- 模型简报是可选字段。旧回复、缺项或不合规范的字段由本机规则补齐。服务端根据用户近期输入提取预算和约束，生成阶段与风险提醒。上游文字不会直接写入画稿参数。
- 每次只使用最近六句，早期限制可能离开上下文。定稿前请对照简报、当前用料和实际尺寸。点击复制只导出简报文本。简报随私有工作区保存，公开配方不打包完整对话或简报。

回归覆盖见 [简报测试](../tests/test_design_brief.py)、[分稿与界面测试](../tests/studio-brief.mjs)、[EdgeOne 处理器测试](../tests/test_edge_upload.py)。集成测试模拟了上游模型响应，线上模型质量和余额需在实际部署后另行验证。

## 跑通一个工坊流程

1. 在「我的作品」分别注册普通账号和用于演示工坊的账号，例如 `maker`。用不同的浏览器配置文件分别登录，避免共享登录 Cookie。
2. 在项目根目录执行 `.\.venv\Scripts\python.exe -m server role maker workshop`，刷新「我的作品」即可看见工坊收件箱。恢复普通角色用 `.\.venv\Scripts\python.exe -m server role maker user`。注册接口只创建普通用户。
3. 普通用户进入定稿后的 DIY 秘方，点「请工坊评估」，填补充说明并提交。工坊可接单、要求补充、回复评估，普通用户可补交、撤回或确认结单。工坊账号可见本站所有询样，只授予可信工作人员。自己的单不能自己接。
4. 公开分享走独立的「发布到社区」按钮。闲置材料支持发布、独占预留、撤销预留和交接确认。系统记录意向和状态，实物交接、报价核验与交易仍由参与者完成。

## API 速查

写入使用同源 JSON。先 `GET /api/status`，保留返回的 HttpOnly Cookie，并将 JSON 中的 `csrf` 传入写请求头 `X-CSRF-Token`。前端统一由 `public/shared/api.js` 处理。列表可用 `?before=<next>` 翻页，每页最多 20 条。

| 方法与路径 | 内容 |
| --- | --- |
| GET `/api/status`、`/api/designers` | 当前用户、连接模式、CSRF 或六位设计师目录 |
| POST `/api/design/compare` | 传入 `basket` 与可选 `limit`，获得六人各自的规则提案 |
| POST `/api/design` | `phase` 取 `brief/chat/edit`，另传 `designerId, text, basket, history, available, selected, limit, localOnly`。改稿需选中稿。限值为留空、`intact` 整件、`outer` 外壳且不通电或 `full` 可拆。显式传 `localOnly:true` 可避免模型开销 |
| POST `/api/auth/register`、`login`、`logout` | 注册或登录使用 `username, password`，退出清除会话 |
| GET、PUT `/api/workspace` | 当前账号私有快照。写入传 `ownerId, version, data`，从 0 起，最多 5 MiB。仅接收允许的工作区键 |
| GET、POST `/api/community/posts` | 查看作品或发布 `kind, code`。POST `/api/community/posts/{id}/withdraw` 撤回 |
| GET、POST `/api/community/posts/{id}/comments` | 评论列表和新评论，POST `/api/community/comments/{id}/delete` 删除自己的评论 |
| GET、POST `/api/community/offers` | 材料列表或发布。POST `/api/community/offers/{id}/{action}`，操作为 `claim/release/complete/withdraw` |
| GET、POST `/api/workshop/requests` | 可见询样记录或提交 `kind, code, note, clientId`。POST `/api/workshop/requests/{id}/status` 提交 `status, version, note` |

客户端在新建评论、材料和询样时为每次操作生成 `clientId`，同一次重试使用同一个值。工坊版本从 1 开始。返回错误主体为 `{"error":"…"}`。

```js
// 在本机工作台页面的浏览器控制台执行，仅使用规则
const {api} = await import('/shared/api.js')
await api('/api/design', {method:'POST', body:{
  phase:'brief', designerId:'weave', basket:[{id:'denim'}],
  text:'想保留后袋和原来的明线', localOnly:true
}})
```

## 运维与验证

- 以单台机器、小规模内测为目标。数据库文件包含私有对话，限制文件访问权限。停服后备份整个 `instance/`，恢复时先停服。不要只复制正在写入的主数据库。限制匿名注册、内容审核、账号找回、数据删除和备份演练应在正式开放前按团队政策补齐。
- 外网需另配可信的 HTTPS 反向代理，传递原始 Host，将 `POPONA_ORIGIN` 设置为公开源并转到回环端口 4374。HTTPS 模式调用模型需先登录。代理需额外做访问控制、按真实客户端限流与请求体大小限制。不要把项目根目录、数据库、`.env` 或旧活动凭证公开。
- 运行 [根目录测试命令](../README.md)。`tests/test_agents.py` 校验设计策略、灵感与真实画布短语。`tests/test_api.py` 覆盖 HTTP、真实 SQLite、模型降级、并发计数、跨用户隔离及前端分享码。`tests/test_community.py` 覆盖物品预留、评论、工坊状态和重复提交。
- 修改 `public/make/inspiration.js` 后，在根目录执行 `python -X utf8 -c "import runpy; runpy.run_path('tests/test_agents.py')['save_catalog']()"`，再运行测试，确认 `server/inspiration.json` 与页面一致。
- [旧活动演示资料](legacy.md) 单独存档。新版不启动旧服务，也不读取活动凭证。
