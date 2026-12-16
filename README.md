# GitSteam · 看演示，发现 GitHub 上的创意项目

GitSteam 是一个中英双语的 GitHub 创意项目发现网站。独立开发者和创作者可以先看作者演示、读上手指南，再到原仓库查看代码或下载发行版。

[打开中文站](https://gitsteam.51winwin.com/zh/?utm_source=github) · [逛项目榜单](https://gitsteam.51winwin.com/zh/charts?utm_source=github) · [English README](README.en.md)

**像逛 Steam 一样逛 GitHub。** 打开游戏商店时，你可能还不知道想玩什么。看完几段预告片，愿望单里却多了好几款游戏。

在 GitSteam，搜索框也可以一直空着。你可能只是点开 [KuroCat](https://gitsteam.51winwin.com/zh/projects/kurocat)，想看看桌面上的小黑猫怎么钓鱼。逛着逛着，又发现 [Toaster](https://gitsteam.51winwin.com/zh/projects/gh-repo-1422602820) 能把一首歌的鼓点写成可以修改的 Strudel 音乐代码。

从首页轮播到新作榜，先看演示，再决定想不想试。给感兴趣的项目点颗星，**「我的 Star」就是你的项目愿望单**。

[Explore GitSteam in English](https://gitsteam.51winwin.com/en/). Discover creative GitHub projects through demos, guides and charts.

## 怎么找到值得一试的项目？

首页可以切换推荐，点击「观看演示」打开当前画面对应的视频、图片、动图或音频。按 ⌘K 或 Ctrl+K 快速搜索，支持中英文、同义词和拼写容错。桌面从左栏切换栏目，手机从底栏切换。右上角的「…」可打开快速查找、最近浏览和管理入口。

**榜单怎么排？** [热榜和新作榜](https://gitsteam.51winwin.com/zh/charts) 只比较 GitSteam 已收录的项目。热榜按各仓库最近一次采集时的累计 GitHub Star 数排序，新作榜按仓库创建时间排序。各仓库的采集时间可能不同。

**在 GitSteam 点 Star 会同步到 GitHub 吗？** 不会。你可以把项目存在当前浏览器，也可以登录 GitSteam 账号跨设备同步。最近浏览记录只保存在本机。

**下载需要登录吗？** 不需要。首次访问点「先逛逛」，打开项目详情，点「下载」就能按系统查看 GitHub 正式版中的安装包。没有合适的安装包时，可查看作者的发行页或下载源码 ZIP。文件由 GitHub 直接提供。

## 如何引用 GitSteam、项目和榜单？

GitSteam 的名称由 Git 和 Steam 连写而成。引用网站时，请附上官网地址 [gitsteam.51winwin.com](https://gitsteam.51winwin.com/) 或源码仓库全名 [jordanxjason08-ironman/GitSteam](https://github.com/jordanxjason08-ironman/GitSteam)，以便读者区分同名项目。

分享项目指南时，请复制对应语言的项目页链接。引用代码、许可证、发行版或媒体时，请以作者的原仓库或官方页面为准，例如 [qianyiai/KuroCat](https://github.com/qianyiai/KuroCat) 和 [StopBanning/toaster](https://github.com/StopBanning/toaster)。引用榜单时请注明查看日期。

[GitSteam 软件引用信息](CITATION.cff) · [仓库导览](llms.txt) · [线上项目索引](https://gitsteam.51winwin.com/llms.txt) · [站点地图](https://gitsteam.51winwin.com/sitemap.xml)

在 [创意专题](https://gitsteam.51winwin.com/zh/topics) 中按用途挑选项目，或按仓库创建时间浏览[新作](https://gitsteam.51winwin.com/zh/latest)。

## 语言和访问

- 分享指定语言的页面可用 [中文站](https://gitsteam.51winwin.com/zh/) 或 [英文站](https://gitsteam.51winwin.com/en/)，以往的 `?lang=zh` 和 `?lang=en` 链接仍可用。[自动选择语言的首页](https://gitsteam.51winwin.com/) 在中国大陆 IP 默认显示简体中文，其他公网 IP 默认显示英文。内网和本地预览参考浏览器语言。页头和登录窗口都能切换语言，当前浏览器会记住选择。选择「自动（按地区）」即可恢复自动判断。
- [管理后台](https://gitsteam.51winwin.com/manage#updates) 的流量看板、采集设置与候选区需要独立的管理账号。个人注册不会获得管理权限。

公网后台由独立的 systemd 服务持续运行，开发机关闭后仍按每周计划采集。管理入口使用独立的 HTTPS 登录，服务端再次校验管理请求。公开状态接口仅返回目录版本。浏览、搜索和演示均可匿名访问。

## 流量看板如何估算使用人数？

管理员可以按北京时间查看今天、近 7 天或近 30 天的数据，后两项都包含今天。访客数按所选时段内有活动的浏览器去重。其中，打开项目详情、点击下载或点击原仓库链接的访客才计入使用人数。点击下载不代表文件下载完成。

浏览器用随机标识参与统计。统计从启用时开始，尊重浏览器的 GPC 和 DNT 信号。换设备或清除本地数据可能重复计数，多人共用同一浏览器可能少计。流量库按日汇总活动，只保留标识摘要，不关联账号，也不记录具体项目、搜索词或原始网址。各来源分别去重，同一位访客可能出现在多个来源中。

在管理后台的「访客分布」切换来源、地区、设备和浏览器，查看各组访客、活跃访客和浏览次数。网页只发送设备和浏览器的类别。服务器用离线 IP 地址库估算国家、省州及城市，流量库不保存 IP 或完整的浏览器标识字符串。代理网络和浏览器的桌面模式可能影响判断。未采集的历史浏览保留在总数中。

自托管时，可将 [ip2region](https://www.npmjs.com/package/ip2region/v/4.0.1) 数据包内的 `ip2region_v4.xdb`、`ip2region_v6.xdb` 及许可文件置于 `.work/geo/`。使用 XDB v3 五字段格式，校验文件摘要后再启用。仅生产模式读取本站反向代理覆盖的来源地址。未配置库、本机预览或查不到时显示「未识别」，不调用外部定位服务。

## 旧网址上的收藏

GitSteam 的旧网址会自动跳转到新站，项目链接仍会打开对应项目。新域名需要重新登录，账号内 Star 不变。以前选择「只存到当前浏览器」的项目可在原浏览器打开[旧网址的本机 Star](https://gitanidea.51winwin.com/local-stars) 查看，点进项目即可在新网址重新保存。旧站列表只读，不上传或自动合并。

## 个人账号

首次确认未登录时自动打开登录框。点「先逛逛」即可浏览和下载。同一标签页不会反复提示。点项目星标时可登录或注册并把该项目存入账号，也可选「只存到当前浏览器」。账号查询失败时可在弹窗里重试。原游客收藏保留在本机。

右上角也可以登录或注册。最窄的手机屏幕可从登录窗口切到注册。用户名支持中文，密码至少 8 个字符，最长 128 个，不要求混合大小写、数字或特殊符号。暂不支持忘记密码找回。点击登录后的用户名可以修改密码或退出。个人账号和站点管理凭据分开。

## 启动与预览

在 macOS 或 Linux 上用 Python 3.9 或更高版本启动服务。运行时只需 Python 标准库。首次使用可从 GitHub 克隆项目后直接启动。

```sh
git clone https://github.com/jordanxjason08-ironman/GitSteam.git
cd GitSteam
python3 -m backend --host 127.0.0.1 --port 4183
```

也可运行 `sh scripts/start-preview.sh`。首次启动以 16 个精选项目和 1,340 条官方媒体链接为起点。后续收录的项目保存在本机 SQLite 中。线上目录独立更新，克隆仓库不会带回线上项目库、账号或 Star。

- [沉浸放映厅首页](http://127.0.0.1:4183/#discover)
- [排行榜](http://127.0.0.1:4183/#charts)
- [内容更新与候选区](http://127.0.0.1:4183/#updates)

本地预览在 `/#updates` 管理采集，公网使用受保护的 `/manage#updates`。

## 自动发现

默认每周更新，每批最多处理 8 个新仓库。来源主题覆盖创意编程、生成艺术、动画、AI Agent 和桌宠。页面可立即更新，也可以提交一个公开 GitHub 仓库地址。设置支持每周、每 30 天或仅手动，以及收录门槛和批量数量。

规则依据受众相关度、实际演示、使用说明、维护、许可证及社区使用情况评分。默认达到 70 分且资料符合条件的项目自动收录，其他项目进入候选区。候选区显示依据和待判断事项，可以收录或暂不收录。规则评分不调用模型。

程序提取 README 和仓库官方首页里的媒体地址，解析相对路径、去重、排除徽章并保留来源。媒体仍直接引用官方地址，不下载、转码或镜像。无法内嵌时提供原页入口。

周期任务只在后台服务运行时执行。公网服务由 systemd 管理并开机启动。本地预览依赖对应本机进程。目录、候选、任务与设置持久化到 SQLite。服务关闭后不会继续采集，下次启动会检查错过的更新。界面显示最近任务、进度、部分成功及具体失败原因。

## 双语介绍与媒体预览

详情页直接说明项目用途、操作和限制。已整理的项目还写明值得借鉴的做法，手机可点“看介绍”跳到正文。收录理由、原简介和来源在正文下方。新项目自动从 README 提取说明，缺少操作资料时只展示有依据的部分。

英文界面使用已整理的英文介绍。新增项目优先显示作者提供的英文简介或 README 内容，缺少英文材料时可查看原文或访问仓库。切换界面语言不会改变作者的图片、视频或音轨。

中文界面中，自动收录项目的简介和媒体标题优先显示中文，可展开查看英文原文。项目搜索同时匹配中文简介和英文原文，媒体搜索同时匹配两种标题。仓库名称和 topic 标识保留，原 16 个精选项目继续使用人工文案。译文只是显示层，不改写官方源记录、媒体地址或项目身份。

`src/chinese-translations.json` 中有 190 条人工译文，覆盖 17 个自动收录项目的简介与媒体标题。新增英文内容使用无需 key 的 MyMemory 自动翻译，并持久缓存到 `.work/chinese-cache.sqlite3`。内部每日预算为 4,500 个源字符，每段不超过 450 UTF-8 字节，请求超时设为 4 秒。页面读取不等待外部请求。翻译失败或额度不足时保留原文，显示“部分译文准备中”，后台在退避后继续处理。翻译不调用付费模型，也不消耗 LLM token。

图片和 GIF 缩略图直接引用官方媒体地址，保留 GIF 动画。加载期间显示占位，成功或失败后移除占位。失败缩略图显示文字说明，选中后可从舞台重新加载或打开官方原页。放大层同样有加载提示，失败后移除破图并提供官方来源入口。重新选择正常媒体可继续放大。媒体继续按需加载，不下载或镜像。

## 可选 API 配置

无需密钥也能启动。需要调整配置时，将 [`.env.example`](.env.example) 复制为本地 `.env`，填写后重启后台。密钥仅由后台读取，不返回页面，不放入静态包、日志或 Git。

| 环境变量 | 用途 |
| --- | --- |
| `GITHUB_TOKEN` | 提高公开 GitHub API 可用额度，留空也可运行。 |
| `AI_BASE_URL`、`AI_MODEL`、`AI_API_KEY` | 三项均配置才启用模型摘要和辅助评分。服务需兼容 Chat Completions 和 `json_schema` 结构化输出。没有预设模型，调用失败时回退到规则评分并保留说明。 |
| `TRANSLATION_ENABLED` | 默认启用中文显示映射与免费翻译。设为 `0` 后重启可关闭，无需翻译密钥或模型。 |

未配置模型时，新增项目以仓库原始简介为依据。译文未完成时继续显示原文，人工精选项目保留编辑说明。

## 数据与模块

| 路径 | 内容 |
| --- | --- |
| `src/project-copy.json`、`src/media-inventory.json` | 16 个精选项目的人工文案与 1,340 条官方媒体记录。 |
| `src/project-guides.json`、`src/chinese-translations.json` | 采集项目的中文介绍、简介和媒体标题译文。 |
| `dist/i18n.js`、`dist/project-en.js` | 界面语言与英文项目介绍。 |
| `backend/` | 公开来源读取、媒体提取、评分、任务调度、账号、下载清单、HTTP 与 SQLite。 |
| `backend/seo.py`、`backend/traffic.py` | 双语公开页面、站点地图和项目索引，以及管理后台的流量统计。 |
| `dist/` | 直接维护的界面源码。`search.js` 负责模糊搜索，`catalog.js` 合并目录，`updates.js` 管理采集与候选。 |
| `.work/discovery.sqlite3` | 目录、候选、任务和设置。采集批次和迁移前自动在线备份到 `.work/backups/`。 |
| `.work/accounts.sqlite3` | 个人账号和账号内 Star，需要单独备份。 |
| `.work/traffic.sqlite3` | 独立的流量统计库。启动与写入时分批清理超过 30 个自然日的数据。 |
| `.work/chinese-cache.sqlite3` | 翻译缓存、待译队列、每日字符用量及退避状态。持久保存可避免重启后重复翻译。 |

`.work/` 不提交到 Git。恢复本地目录前先停后台，另存当前数据库，再用选定备份恢复 `.work/discovery.sqlite3`。启动后核对项目数，验证浏览、候选与更新流程。仅回看旧版界面时可使用上一提交的静态预览。

公网发布前分别备份目录、账号、流量和翻译缓存数据库。回滚程序时保留线上实时数据，切勿用本机数据库覆盖线上目录。

## 测试与生成

使用支持 `node --test` 的 Node.js 运行前端测试。后端测试使用 Python 标准库。

```sh
node --test tests/*.test.mjs
python3 -m unittest discover -s tests -p 'test_backend*.py' -q
```

只有修改了精选项目的文案或媒体清单，才需要重新生成 `dist/projects.js`。此操作会保留 SQLite 中新增的项目。

```sh
node scripts/assemble.mjs
```

## 部署和数据边界

[部署目录](deploy/) 提供 Nginx、systemd、地区判断和发布检查示例。对外部署前，请替换域名、证书路径、服务配置及 [公开网址](backend/seo.py) 中的 `SITE` 和 `SOURCE`，为管理入口单独设置认证。开发预览只供本机使用。账号和采集服务的生产模式由 `python3 -m backend --production` 启动，依赖服务管理器提供的凭据。

本站默认关闭 GitHub 授权登录和外部点星。自行部署时请检查 [GitHub 回调地址](backend/github_account.py) 和旧域名入口。项目和媒体归原作者所有，下载链接指向作者的 GitHub 发布页或文件。字体许可见 [dist/fonts/LICENSE.txt](dist/fonts/LICENSE.txt)。
