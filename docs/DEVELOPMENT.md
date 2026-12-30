# 婆婆纳 PopoNa · 开发与部署

[项目与快速启动](../README.md) · [接口、数据和权限](../server/README.md)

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

可选的 PostgreSQL 权限与并发回归用独立的 PGlite 实例，环境准备见 [SQL 集成测试](../tests/edgeone-schema.test.js)。调整素材来源时，更新 `public/objects/credits.json` 并运行 `python -X utf8 ops/credits.py`，脚本仅更新导览中的图片署名和 Three.js 许可。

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
4. 如需持久化，在绑定的 Makers PostgreSQL 数据库中执行 [初始化 SQL](../deploy/edgeone/schema.sql)，同时配置服务端的 `MY_PG_URL` 和 `MY_PG_SECRET_KEY`。只配一项会返回 503。绑定后使用账号登录开启模型。该实现把小规模演示站的数据存入单个版本化快照，编码后上限为 8 MiB，解压后为 16 MiB。
5. 发布后检查 `GET /api/status` 中的 `release` 为 `popona-hackbridge-1`，`storage` 为 `browser` 或 `postgres`。先启用 DeepSeek，再用工作台手动输入需求、选中草图后改稿，确认两次 `POST /api/design` 都返回 `mode=model`，且第二稿出现、第一稿仍可查看。响应中的 `designBrief` 要有用料、结构和下一步验证，`briefKind` 应与对应稿件一致。六人比稿走规则，不消耗模型额度。绑定数据库后还需用测试账号保存并重新加载一份草稿。

## 发布前走查

| 在全新浏览器标签页里操作 | 应看到的结果 |
| --- | --- |
| 首页向前、向后切换，再点「用它设计」 | 主图、画廊和设计室都指向同一种旧物 |
| 在百宝箱查找「牛仔」，选择后再带一份辅材 | 设计室能同时看到两件材料。个人故事需要确认后才用于对话 |
| 用 Tess 直接看草图，输入「布料换成深蓝色，光暖一点」 | v1 和 v2 都可查看。打开 v2 简报可见两处变化，导出的秘方使用选定版本 |
| 另开一页，给旧牛仔裤提出「做随身托特包，保留明线，预算 80 元」，再说「改成 120 元」 | 显示文字方案，载明明线、提手受力和更新后的预算。不会显示托特包 3D |
| 在星穹舱页面点「拆开看旧件去向」 | 分出铁皮玩具、玻璃罩和底座，可切回整件 |
| 停用模型服务后再次提交设计需求 | 明确显示规则或浏览器模式，可以继续操作 |

公开发布前再检查上传目录，确认没有 `.env`、团队体验码、开发数据库或任何个人对话。旧提案幻灯素材留在源码存档，默认构建不发布。
