# GitSteam 更新日志 · Changelog

## 2026-12-31

### 飙升榜与项目发现

- 榜单新增「飙升榜」。按已收录项目近一天的 GitHub Star 增量排序，显示核对时间。优先比较两次记录，缺少可比记录时采用 GitHub Trending 日榜数据。中文页面保留项目原名。
- 立即更新和定时采集都会查找飙升项目。默认每批 16 个名额中优先留 4 个给日榜。站主可在「候选项目 → 飙升项目」查看增量并决定是否收录。

### English

- The new Rising chart ranks listed projects by daily GitHub star gains. It shows when each count was checked and uses GitHub Trending daily data when comparable observations are unavailable.
- Manual discovery and scheduled updates now check GitHub Trending. By default, four of the 16 slots go to rising projects when available. The owner can review them in Candidates → Rising before publication.

## 2026-12-28

### 浏览与 Star

- 从项目详情返回列表时，会回到刚才浏览的位置。补充了 55 个项目的介绍和体验建议。
- 新登录有效期为 90 天，新授权的 GitHub Star 同步最长 90 天。已有登录和授权仍按原日期到期。退出登录或关闭同步会停止本次登录的同步。
- 在邀请弹窗里支持 GitSteam 只会尝试给 GitHub 仓库点星，不会把 GitSteam 加进「我的 Star」。未开启同步时，可前往 GitHub 自行点星。选择「暂时不用」或按 Esc 只关闭弹窗。项目卡片和详情页的收藏方式不变。
- 用 GitHub 注册且上次未接受邀请的用户，点击下载文件、给其他项目点 Star 或前往仓库后，可能会再收到一次邀请。三种操作共用一次提醒，下载和跳转照常进行。
- 站主可在流量看板查看定向提醒的显示、点击和新增 Star，并按注册地区查看 GitSteam 仓库的点星情况。

### English

- Returning from a project restores your place in the list. We expanded descriptions and tips for 55 projects.
- New sessions last 90 days. Newly authorized GitHub Star sync lasts up to 90 days. Existing sessions and grants keep their original expiration dates. Signing out or disabling sync stops it for that session.
- Accepting an invitation to star GitSteam on GitHub leaves My Stars unchanged. With sync off, the button opens GitHub so you can star the repository yourself. “Not now” and Escape simply dismiss the dialog. Project cards and detail pages still save your stars.
- If you signed up with GitHub and didn’t accept the invitation, you may see one more reminder after clicking a download link, starring another project or visiting a repository. The three actions share a single reminder across devices.
- The owner dashboard shows displays, clicks and new GitHub stars for targeted invitations, plus GitSteam star counts by signup region.

## 2026-12-27

### 浏览与下载

- **Star 数定期更新。** 已收录项目会分批核对 GitHub 累计 Star。详情页显示最近核对日期。遇到限流或超时，保留上次核实的数字。
- **优先展示有图的项目。** 默认推荐中，缺少封面且 Star 未超过 200 的项目往后排。热度榜仍按累计 Star 排列，新作榜仍按仓库创建时间排列。
- **归档后仍可访问。** 项目退出推荐后，仍可通过搜索、收藏和原链接打开，也可以继续下载。
- **标明文件来源。** 在站内选好版本和系统后，浏览器直接从 GitHub 获取文件。下载需要能访问 GitHub 的文件服务。

### 站主管理

- 使用绑定的站主账号登录后，可以直接进入管理后台和反馈收件箱，无需再输入独立密码。其他账号和游客没有管理权限。
- 自动采集默认安排在每周四北京时间 09:00，目标是 16 个新候选。不同主题轮流提供项目，个别采集失败时从同批结果中补缺。结果不足或限流时保留已完成的部分。
- 粘贴仓库地址后，点「查看这个候选」就能定位到对应项目。新项目只在站主点击「收录到网站」后公开。手动采集不改变周四计划。
- 首页大屏可以按封面选项目、搜索、只看有图或按 Star 排序。先预览构图，保存后再更新首页。
- 「30 天复查」支持继续推荐、归档和恢复。没有准确收录日期的老项目从启用复查时开始计时，也可以提前处理。

### English

- GitSteam periodically checks GitHub star counts and shows the last check date. If a request fails, the last verified count stays visible.
- Projects without a cover appear lower in recommendations unless they have more than 200 stars. The charts keep their original sorting rules.
- Archived projects remain available through search, favorites and direct links. Release files and source archives download directly from GitHub.
- The linked owner account can open the dashboard and feedback inbox without a second password. Other accounts and visitors have no management access.
- Discovery now targets 16 new candidates every Thursday at 09:00 Beijing time (UTC+8). A pasted repository URL leads straight to its review card. Publishing still requires the owner's approval.
- The owner can browse covers, preview homepage slots before saving, and review projects after 30 days to keep, archive or restore them.
