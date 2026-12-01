# 研发管理论坛

[进入本机论坛](http://127.0.0.1:4567/)　[管理后台](http://127.0.0.1:4567/admin)　[开源版本与校验值](UPSTREAM.md)

研发管理论坛基于 NodeBB v4.16.9 和 PostgreSQL 16。默认只有受邀员工可登录，公司公告、跨团队讨论和部门工作区各自使用独立的发帖与阅读权限。

## 开始使用

在本机双击 **启动研发管理论坛.command**。首次管理员用户名为 `forumadmin`，随机生成的密码保存在 `.local/admin.json`。该文件仅供机器所有者读取。首次登录后，在账号设置中绑定实际管理员邮箱并更换密码。凭据文件记录安装时的密码。

| 角色 | 日常入口与操作 |
| --- | --- |
| 管理员 | 在「管理后台 → 管理 → 用户」创建账号；接通邮件后也可邀请员工。通过「用户组」分配「研发组」「公告编辑」或版主角色。 |
| 员工 | 在「综合讨论」或「技术问答」新建主题，使用 Markdown、附件和 @ 提及；可在帖子菜单收藏、关注、举报。铃铛显示站内通知。 |
| 部门成员 | 加入「研发组」后可见「研发工作区」，可在其中做设计评审、上传资料。其他普通员工无法查看其主题、搜索结果和附件。 |
| 公告编辑 | 向「公司公告」发布或定时发布通知。普通员工可读。管理员可置顶、锁定主题。 |
| 版主 | 在「发帖审核队列」处理待审内容，在「举报」查看原因、记录处置和结案。管理员可在「高级 → 事件」查看操作记录。 |

新员工的首帖会先进入审核队列。后续是否送审依据信誉和外链等后台策略决定。「知识沉淀」已放入项目复盘模板，搜索“复盘”即可找到。六个预设板块的文字、颜色与初始指南在 `scripts/boards.cjs` 中维护。

## 安装与启停

在本目录运行下列命令。可迁移源码包随附同版本 NodeBB 官方归档，首次安装会从 npm 下载锁定的依赖。需要 Node.js 22 或更高版本、npm、Python 3.9 或更高版本、curl、tar 和 PostgreSQL 16 工具集。`initdb`、`pg_ctl`、`psql`、`pg_dump`、`pg_restore`、`createdb` 和 `dropdb` 须在 PATH 中。使用普通系统账号执行。

```sh
./forum setup
./forum start
./forum status
```

`setup` 校验上游归档，按锁文件安装依赖，初始化专属数据库，配置权限、指南和主题，最后构建前端。重复执行会重新应用本项目管理的板块和权限配置。已运行的实例先执行 `./forum stop-web`。数据库和上传文件跨重启保留。

| 命令 | 用途 |
| --- | --- |
| `./forum start` | 启动数据库和论坛 |
| `./forum stop-web` | 仅停止论坛，供备份和维护 |
| `./forum start-db` | 单独启动数据库 |
| `./forum stop` | 停止本项目的论坛和数据库 |

从旧版备份恢复后，可在本目录依次运行 `./forum stop-web`、`node scripts/provision.cjs --rename-only` 和 `./forum start`，同步站名、登录页和原有置顶指南。

本机应用绑定 `127.0.0.1:4567`，数据库绑定 `127.0.0.1:55432`。从同事电脑访问需要部署到内网服务器并配置域名。运行数据位于 `.local/`、`upstream/config.json` 和 `upstream/public/uploads/`。管理员可在后台「设置 → 邮件」填写公司 SMTP 并发送测试邮件，之后可用邀请、邮件提醒和密码重置。

## 功能与实现

| 范围 | 实现 |
| --- | --- |
| 内容协作 | 原生主题和回复、草稿、编辑记录、引用、Markdown、附件、提及、赞同、收藏、主题关注、未读列表和实时聊天 |
| 知识检索 | 按标题、正文、标签、作者、板块查找；中文索引覆盖标题、正文和聊天消息，查询沿用 NodeBB 的可见范围 |
| 身份与权限 | 管理员邀请、用户组、公告发布权限、部门板块、版主管理、会话管理、可选企业 OIDC |
| 数据保护 | 关闭联邦及公共订阅；文件根据关联帖或聊天成员身份授权下载；封禁账号时撤销会话并回收其 API 令牌 |
| 运营与运维 | 首帖审核、举报处置、置顶、锁帖、审计事件、后台统计、数据库健康探针、备份校验与隔离还原 |

`branding/`、`privacy/`、`search/`、`oidc/` 各自作为 NodeBB 插件或其安装资源交付。首次配置完成后，可从原生后台管理内容和人员。上游许可证在安装后的 `upstream/LICENSE` 中。

## 公司内网部署

Linux 单节点部署模板位于 `ops/linux/`。示例宿主使用系统用户 `tongpin`、应用目录 `/srv/tongpin`、PostgreSQL 16。服务文件中的路径应与服务器一致。

1. 将本项目源码放入 `/srv/tongpin`，由 `tongpin` 用户执行 `./forum setup` 并完成本机验收。创建安装包和迁移源码时排除实际数据和密钥；已有内容另行备份迁移。
2. 把 `ops/linux/service.env.example` 复制为 `.local/service.env`，将 `url` 改为公司实际 HTTPS 域名。按公司内网 DNS 配置该域名，在网关设置允许的访问网络。
3. 使用 `ops/linux/nginx.conf` 配置 TLS 证书和服务域名。所有论坛路径（含附件和 WebSocket）均转发给 NodeBB，附件读取需要经过论坛权限检查。配置生效前执行 `nginx -t`。
4. 执行 `./forum stop` 将进程管理交给 systemd。将两个 `.service` 模板安装到 `/etc/systemd/system/`，执行 `systemctl daemon-reload` 和 `systemctl enable --now tongpin.service`。该服务会拉起其依赖的独立数据库服务。
5. 从员工所在网络访问公司域名，验证登录、邮件邀请、部门权限和附件。监控 `/sping` 的状态码及 `healthy` 正文，同时监控磁盘空间、备份时间、数据库连接数和错误日志。启动问题可用 `journalctl -u tongpin -u tongpin-db` 排查。

本机 HTTP 实例使用站内通知。需要浏览器系统推送时，在 HTTPS 环境的插件管理中启用 Web Push。双因素认证插件随 NodeBB 依赖提供，可在后台启用，再按组织策略配置。企业身份提供方也可执行 MFA。

横向扩容需要结合公司峰值并发、正文和附件规模确定实例数、共享附件、会话与消息分发方式。多节点部署应将数据库与附件存储从应用进程独立出来，并在目标基础设施上验证节点切换、备份恢复时间和峰值流量。[NodeBB 多实例部署说明](https://docs.nodebb.org/configuring/scaling/)

## 企业单点登录

配套插件使用 OpenID Connect 授权码流程、PKCE、一次性 state 和 nonce，通过签名验证 ID Token。管理员按签发方和稳定的 `sub` 值将企业身份绑定到已有论坛 UID，部门和管理员权限由论坛用户组管理。

1. 在企业身份平台登记保密客户端，回调地址为 `https://实际论坛域名/auth/tongpin-oidc/callback`，如身份提供方要求通过表单认证，配置 tokenEndpointAuthMethod 为 client_secret_post，默认使用 client_secret_basic。授权范围包含 `openid`。签发者需要支持 OIDC Discovery 和 S256 PKCE。
2. 在论坛创建对应员工账号并取得 UID。根据 `oidc/config.example.json` 创建 `.local/oidc.json`，填写 issuer、clientId、clientSecret 和账号映射，并将文件权限设为 0600。
3. 执行 `./scripts/install-oidc.sh`。在 systemd 的 `.local/service.env` 指定 `FORUM_OIDC_CONFIG=/srv/tongpin/.local/oidc.json`。在 `upstream/` 运行 `./nodebb build` 后重启论坛，用已分配员工和未分配员工各验一次。
4. 公司若要求员工统一使用 SSO，在后台「管理 → 权限」的全局权限中调整普通员工的本地登录权限，并验证应急管理员入口。重新执行初始化会重应用权限基线。员工离职时封禁论坛账号、移除部门或管理身份、撤除 OIDC 映射并重启加载新映射，同时停用其企业身份。

签名授权流程可在本机运行 `cd oidc && npm ci && node --test flow.test.mjs`。实际企业租户的密钥、映射和 MFA 策略由部署环境提供。

## 备份与恢复

本地备份包含数据库逻辑转储、附件、应用配置、上游版本和 SHA-256 文件清单。备份含账号数据及应用密钥，放在仅运维人员可访问的位置。企业 OIDC 密钥、SMTP 外部依赖、域名证书及服务环境文件应独立保管。

```sh
./forum stop-web
python3 ops/snapshot.py backup .local/backups/before-upgrade
python3 ops/snapshot.py verify .local/backups/before-upgrade
./forum start
```

生产环境用 systemd 时，将上述停启改为 `systemctl stop tongpin` 和 `systemctl start tongpin`，保留数据库服务。恢复时应使用对应版本的代码和插件，从新的库名和空目录开始。

```sh
python3 ops/snapshot.py restore .local/backups/before-upgrade internal_forum_recovery .local/recovery
```

恢复会使用当前服务器的数据库连接，创建新库，并将配套配置和附件写入新目录。可在恢复配置副本中填写独立端口和匹配的 URL，用 `CONFIG=/绝对路径/config.json node app.js` 从 `upstream/` 启动验证。正式切换时停写，保留旧数据库，指向已确认的恢复配置和附件目录，重新启动后核对账号、主题和权限。

## 重跑验收

使用刚初始化的专用验收快照，保持数据库运行。脚本仅绑定本机，使用随机命名的还原库和临时账号，验收结束后删除该测试副本。功能演练使用端口 4568，并发基线使用端口 4569。

```sh
python3 ops/rehearse.py .local/backups/delivery
python3 ops/rehearse.py --baseline .local/backups/delivery
```

验收覆盖员工与部门成员的登录和访问、首帖审批、发帖回帖、关注收藏、中文检索、举报结案、锁帖、部门与私聊附件隔离、邀请注册和停用账号撤权。时间、样本量及本机并发读测量见验收记录。[本次验收记录](ops/verification.md)
