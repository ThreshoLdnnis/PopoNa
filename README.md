# 废墟里的婆婆纳 · PopoNa

PopoNa 帮人把舍不得扔的旧物变成可讨论、可改稿、能带去工坊核对的设计。选好旧物和辅材后，比较六位设计师的提案，试改颜色、结构或配件，再保存 DIY 秘方、分享作品或提交询样。

可直接打开 [EdgeOne 设计室](https://popona-sjt4yzvw.edgeone.dev/make/?item=denim&designer=weave) 体验规则提案。团队成员可以在「设计师规则」中输入体验码，再选择「开启 DeepSeek 对话」。[云端部署与验收](#edgeone) 说明了模型与存储两种配置。

## 在本机启动完整版本

Windows 安装 Python 3.11 或更新版本后，解压整个项目，双击 `start.cmd`。第一次需要联网安装依赖，启动成功后打开 [本机工作台](http://127.0.0.1:4374/make/)。关闭服务可在运行窗口按 Ctrl+C。也可以手动执行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m server
```

macOS / Linux 使用以下命令。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m server
```

**先用规则试跑。** 无需密钥，打开 [四种旧物的设计台](http://127.0.0.1:4374/make/?from=box&items=phone,denim,toy,headphone)，点「换位设计师」后翻看各人对同一篮材料的提案。也可以单独带上[旧牛仔裤](http://127.0.0.1:4374/make/?item=denim&designer=weave)，输入「可以剪开，保留后袋」，再说「布料换成深蓝色，光暖一点」。点「用料」核对当前稿。

**接入 DeepSeek。** 启动脚本会在根目录生成本机 `.env`。手动启动时可复制 `.env.example` 为 `.env`。填入 `DEEPSEEK_API_KEY`，重启服务并刷新工作台，点输入框下的「设计师规则」选择「开启 DeepSeek 对话」。只在自己的机器上填密钥。空密钥、超时、无效回复和超额时均可继续用规则。详见 [后端、接口和测试说明](server/README.md)。

## 使用入口

| 页面 | 可以做什么 |
| --- | --- |
| [百宝箱](http://127.0.0.1:4374/box/) | 从目录选物、记录旧物护照和带入材料 |
| [一起设计](http://127.0.0.1:4374/make/) | 六位设计师比稿、追问、改稿和版本对照 |
| [灵感墙](http://127.0.0.1:4374/gallery/) | 查看既有示例，选方向再设计 |
| [3D 与秘方示例](http://127.0.0.1:4374/work/?kind=toy) | 拆解预览、查看用料、导出秘方、申请工坊评估 |
| [我的作品](http://127.0.0.1:4374/mine/) | 注册或登录、授权保存、恢复私有工作区 |
| [社区](http://127.0.0.1:4374/community/) | 发布配方、评论和撤回，内置示例与成员发布内容分开 |
| [闲置材料](http://127.0.0.1:4374/community/sharing.html) | 发布、预留、取消预留及确认交接 |
| [工坊询样单](http://127.0.0.1:4374/community/workshop.html) | 提交后跟踪评估与补充信息。工坊账号可接单回复 |

## 体验边界

- 当前有 45 个目录条目，10 款参数化草图对应已有 3D 装配，其他材料可打开文字构想。模型不能凭空增加新 3D 资产。模型与规则都由画布核对实际修改。
- 访客默认在当前标签页保留工作。注册后点「保存并同步」可将旧物护照、选材、已发送对话、草图与秘方存入账号。未发送的文字不上传。不同设备需要访问同一服务。本机回环地址只供当前电脑使用。
- 公开发布由用户确认，分享配方仅携带作品、版本、设计师、参数和选材编号。工坊询样单另存，可由提交人和具备工坊权限的账号查看。
- 工坊评估需要真实人员处理，交接由发布者确认。支付、物流、实物打样、材料安全认证、相机识别和减排核算尚未接入。

## 仅预览静态前端

```sh
python -m http.server 4372 --bind 127.0.0.1 --directory public
```

打开 [静态版](http://127.0.0.1:4372/)。静态托管只发布 `public/` 或 `build/`，可用浏览器本地配方、画布和示例，账号、跨设备同步、在线社区、工坊和 DeepSeek 需要运行完整服务。不要把项目根目录作为静态目录。

## 开发与测试

前端源码在 `public/`，后端在 `server/`，构建脚本在 `ops/`，回归测试在 `tests/`。运行后端不依赖 Node.js。开发测试建议 Node.js 24，并安装 WebP 命令行工具 `dwebp` 或给系统 Python 安装带 WebP 支持的 Pillow。

```powershell
npm ci
npm test
.\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests -p "test_*.py"
.\.venv\Scripts\python.exe -X utf8 ops/build.py
```

测试使用临时数据库和模拟模型，不需要付费请求。旧活动的 `server/design.py`、`ops/build.py --personal` 与 `tests/server_test.py` 单独保留，依赖 POSIX 环境，不参与新版运行或验收。

<a id="edgeone"></a>
## 腾讯云 EdgeOne 部署与验收

在仓库根目录安装前端依赖并生成直接上传包。需要 Python 3.11 或更新版本和 Node.js，macOS / Linux 可将 `python` 换为 `python3`。

```sh
npm ci
python -X utf8 ops/build.py
python -X utf8 deploy/edgeone/package.py ../popona-release
```

1. 只上传输出目录中的 `PopoNa-EdgeOne.zip`。同目录的 `PopoNa-Team.txt` 是私密体验码，重新打包时复用同一文件可保留原码。不要将体验码、密钥或本机数据库放入网站目录或提交到 Git。
2. 在项目生产环境设置 `DEEPSEEK_API_KEY`，可选设置 `DEEPSEEK_MODEL`。如使用新域名，将 `POPONA_ORIGIN` 设为浏览器访问的完整源，包含协议和非默认端口，不带路径。自建反向代理须同时转发静态资源和 `/api/`，保留请求方法、Origin、Cookie 和 CSRF 请求头。
3. 不绑定数据库时，工作台使用浏览器存储，体验码授权有效期为 24 小时。模型限额按云函数实例计数，无法跨实例强制执行全站上限。账号、跨设备同步、社区写入和工坊单需要数据库。
4. 如需持久化，在绑定的 Makers PostgreSQL 数据库中执行 [初始化 SQL](deploy/edgeone/schema.sql)，同时配置服务端的 `MY_PG_URL` 和 `MY_PG_SECRET_KEY`。只配一项会返回 503。绑定后使用账号登录开启模型。该实现把小规模演示站的数据存入单个版本化快照，编码后上限为 8 MiB，解压后为 16 MiB。
5. 发布后检查 `GET /api/status` 中的 `release` 为 `popona-eo-2`，`storage` 为 `browser` 或 `postgres`。用工作台手动输入需求、选中草图后再改稿，确认两次 `POST /api/design` 都返回 `mode=model`，且第二稿出现、第一稿仍可查看。六人比稿走规则，不消耗模型额度。绑定数据库后还需用测试账号保存并重新加载一份草稿。

## 素材与许可

关于页（`public/credits.html`）与百宝箱图源页（`public/box/credits.html`）完整保留了 Wikimedia Commons 素材来源与授权，内置字体与第三方物理、三维及二维码库均保留原始许可文件。
