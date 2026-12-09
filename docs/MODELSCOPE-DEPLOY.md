# 下一站 · 魔搭创空间部署

2026-11-18。创空间已创建，源码与运行配置已上传，首次构建和启动完成，8项无模型HTTP检查通过；国内手机、浏览器地图/SSE与跨重启持久化仍待验。

## 已核实的平台要求

来源：[用户指定教程](https://modelscope.cn/posts/434564)、[官方部署技能](https://github.com/modelscope/modelscope-skills/blob/main/skills/ms-studio-deploy/SKILL.md)及其 `references/deployment-workflow.md`、`docker-templates.md`、`openapi-studio-endpoints.md`。

- SDK选择Docker；项目有Python后台和网页，不能当纯静态页面上传。
- 网页必须监听`0.0.0.0:7860`。8080由平台占用，内部智能体改用`127.0.0.1:18080`。
- Docker要求魔搭绑定阿里云账号并实名认证。只选免费CPU；实际可用规格应登录后查询，不能凭教程旧枚举创建付费资源。
- 默认磁盘重启丢失；运行时`/mnt/workspace`可保存数据，空间迁移或改名不保证保留。不要把本机用户数据搬过去。
- 空间采用protected（仅公开体验）：应用公开，源码私有。比赛提交仍独立进行。
- 密钥以运行时密文变量注入，不能放进构建参数或镜像。管理创空间的魔搭令牌不传给应用容器。

## 本次适配

专用文件在`scripts/modelscope/`。项目根目录有macOS `uchg`标记，本次保持该标记，既有本机`start.sh`、`share.sh`及根目录旧Docker模板不变。发布包使用专用Dockerfile替换包内的根Dockerfile，并生成`.dockerignore`；不会误用旧模板。

单容器运行两个单进程服务：ADK只允许容器内访问，网页为唯一公共入口。业务库使用`NEXT_STOP_DATA_DIR=/mnt/workspace/next-stop`，ADK会话库单独保存；上海时区。启动两个服务并等待ADK与网页健康检查均通过，任一进程失败会停止本启动器的另一个子进程，健康检查不调用模型。

业务数据库的默认路径仍是本机`data/travel.db`。新变量只让云端选择持久目录；不会迁移、重建或修改本机旧数据库。单实例/单worker限制保持，不能直接水平扩容，因为请求互斥与部分限额仍在进程内。

## 打包与检查

在项目终端运行（输出文件存在时请换新名字，脚本不会覆盖）：

```bash
uv run --no-sync python scripts/modelscope/package.py --output data/modelscope-release.zip
```

发布白名单为`app/`、`frontend/`、`seed/`、项目依赖文件、专用README、Dockerfile及启动器。排除所有`.env`、Git历史、运行数据库、日志、缓存、测试和参赛文档；检查符号链接和常见凭据模式。包内`DEPLOY-MANIFEST.json`记录逐文件SHA256。

离线检查仍只使用项目默认入口：

```bash
uv run --no-sync python scripts/verify_offline.py
```

本机Docker守护进程当前未运行，不能把离线脚本测试当成镜像成功构建。实际镜像、平台持久目录、HTTPS/SSE、代理域名及手机行为均需上线环境验证。

## 还缺的账号信息

2026-11-18：用户已授权并亲自把MODELSCOPE_API_KEY保存到本机.env。官方API验证成功，账号b1990d；令牌不打印、不进入Git或部署包。此前创建被账号绑定拦截；用户随后确认已绑定并实名，目标b1990d/next-stop已创建成功，免费2核8GB、protected、Docker。源码版本8e4e79eeb639c20a38ac7974eab23d53acef6b67已推送，4项密文及7项普通变量已设置；应用尚待构建与可用性验证。

有授权后只向`https://modelscope.cn/openapi/v1`发送魔搭凭据，先读`users/me`确认账号，再查已有空间和免费硬件。不要猜账号名、覆盖同名他人空间，或新购付费机器。

应用密文变量只配置`CONTEST_API_KEY`、`AMAP_WEB_KEY`、`AMAP_JS_KEY`、`AMAP_JS_SECURITY_CODE`。普通变量读取本机既定模型/快排、超时与限额配置，保持`MODEL_PROVIDER=contest`、现有模型与接口地址，不因为部署到魔搭而切换为魔搭模型。不会自动上传其他备用密钥。高德网页SDK配置保持原行为，须按实际应用域名核对白名单。

源码上传应使用独立、已核对的发布包/空间工作目录，不能把整个本机Git历史推到新平台；正常新提交，不强推。若平台已有文件，先核对差异。创建/推送/部署完成后记录实际空间网址、版本和日志结论。

## 验收边界

先检查进程启动、首页/静态资源、无模型会话建立、会话与业务库持久化、HTTPS分享地址和SSE连接。模型真实消息额度沿用原账本，M12为11/11，部署请求不自动增加测试额度。若要重启本机8080/8091仍需新的单次同意；云端首次启动不操作本机服务。

预算内选店、营业冲突未修正和回复误称已顺延仍是已知未通过项。本轮部署适配不修复这些逻辑，不把旧1580项通过当成全部功能验收完成。M4仍后置、设计待确认。

## 实际入口

应用：https://b1990d-next-stop.ms.show/

空间：https://modelscope.cn/studios/b1990d/next-stop

使用免费CPU，仅公开体验、源码私有。二维码见competition/fixed-entry/modelscope/；国内手机验收前暂不印刷。默认Python客户端会被平台路由识别为SDK并返回403，本次匿名浏览器User-Agent检查通过，不等同于真实浏览器视觉验收。
