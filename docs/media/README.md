# GitSteam demos / 演示与截图

[中文 README](../../README.md) · [English README](../../README.en.md) · [Live site](https://gitsteam.51winwin.com/)

真实网站界面录制，保留深色与琥珀色视觉；无配音或背景音乐。各段视频可直接播放，MP4 与封面也保留下载入口。

Real interface captures with short English captions. No narration or music. Play a video below, or use its MP4 and poster links.

## Videos / 视频

<a id="discover"></a>

### Discover / 发现项目 · 22s

Featured demos, latest projects, charts, topics and related projects.

https://github.com/user-attachments/assets/079c51dc-f3db-4dca-b870-d001d2513808

[MP4 download](discover.mp4) · [Poster](discover-poster.jpg)

<a id="watch-download"></a>

### Watch & download / 看演示与下载 · 30s

Similar-spelling search, project guide, actual KuroCat playback, media filters, macOS and Windows release options.

https://github.com/user-attachments/assets/c5698c1d-3443-4ebe-b436-f0c2a2a74aaa

[MP4 download](watch-download.mp4) · [Poster](watch-download-poster.jpg)

<a id="save-revisit"></a>

### Save & revisit / 收藏与回看 · 13s

A guest Star, My Stars and recent views. The Star stays in the capture browser; no repository is starred on GitHub.

https://github.com/user-attachments/assets/9f8115e2-aead-4834-bc40-fa7eef8f6f66

[MP4 download](save-revisit.mp4) · [Poster](save-revisit-poster.jpg)

<a id="mobile"></a>

### Mobile / 手机浏览 · 27s

Chinese UI at 390 × 844 CSS px. Bottom navigation, charts, topics, project details, guide and downloads. Viewport emulation, not a physical-device recording.

https://github.com/user-attachments/assets/eebcd61b-ef67-4a23-b6cf-59e5e1bd6967

[MP4 download](mobile.mp4) · [Poster](mobile-poster.jpg)

<a id="self-hosted-admin"></a>

### Self-hosted admin / 自托管后台 · 19s

A fresh local instance: empty analytics, saved discovery settings, homepage picks and an empty review queue. No production accounts or analytics.

https://github.com/user-attachments/assets/00db0074-8233-48b4-adf2-3ce8de12fecc

[MP4 download](self-hosted-admin.mp4) · [Poster](self-hosted-admin-poster.jpg)

All MP4s use H.264, 24 fps and `yuv420p`, with fast-start metadata. Browser frames were captured at approximately 8 fps and repeated for delivery; no generated motion or fabricated interface states. Desktop exports are 1600 × 1000; the mobile export is 720 × 1280. Exact durations, dimensions, byte sizes and SHA-256 hashes are in [manifest.json](manifest.json).

## Desktop screenshots / 桌面截图

| 中文首页 / Chinese home | English home |
| --- | --- |
| ![Chinese home](home-zh.jpg) | ![English home](home-en.jpg) |

| 新作 / Latest | 榜单 / Charts |
| --- | --- |
| ![Latest projects](latest-en.jpg) | ![Project charts](charts-en.jpg) |

| 专题 / Topics | 模糊搜索 / Similar-spelling search |
| --- | --- |
| ![Creative topics](topics-en.jpg) | ![Searching for kurcat finds KuroCat](search-en.jpg) |

| 演示与指南 / Player and guide | 媒体筛选 / Media filters |
| --- | --- |
| ![KuroCat player and guide](project-en.jpg) | ![Official image gallery](media-en.jpg) |

| 系统下载 / OS-specific downloads | 本机收藏 / Browser-only Stars |
| --- | --- |
| ![Windows release options](download-en.jpg) | ![Guest Stars](stars-en.jpg) |

## Mobile screenshots / 手机截图

<p>
  <img src="mobile-home-zh.jpg" width="240" alt="Mobile home">
  <img src="mobile-charts-zh.jpg" width="240" alt="Mobile charts">
  <img src="mobile-topics-zh.jpg" width="240" alt="Mobile topics">
</p>
<p>
  <img src="mobile-project-zh.jpg" width="240" alt="Mobile project detail">
  <img src="mobile-guide-zh.jpg" width="240" alt="Mobile practical guide">
  <img src="mobile-download-zh.jpg" width="240" alt="Mobile downloads">
</p>

## Local administration / 本地后台

下面三张图来自全新本地实例，使用仓库自带的 16 项 seed 数据。流量与账号为空；不代表官网运营数据。配置保存和首页固定在该临时实例中实际完成，未发起采集或新增收录。

These captures use the repository's 16 seed projects in a fresh local instance. Empty account and analytics values are not live-site metrics. Settings and homepage pins were saved locally; no collection job or publication was triggered.

![Fresh local admin dashboard](admin-local.jpg)
![Discovery settings in the local instance](discovery-settings-local.jpg)
![Local homepage picks and empty candidate queue](candidates-local.jpg)

## Capture notes and credits / 录制说明与来源

- Recorded on **2026-12-18** using Computer Use. Public pages used the live site's public HTML and read-only APIs through a temporary loopback origin that omitted cookies and blocked server writes. No personal session was recorded. The catalog then contained 47 projects; cloning the repository starts with 16 seed projects.
- Screenshots retain the actual page content. The edit cuts between tasks and trims loading time. Guest Stars stay in the capture browser. The clips show official download choices and do not download or install packages. GitHub OAuth and remote Star sync are described in the main README, not performed in these clips.
- KuroCat's player and artwork belong to **[qianyiai/KuroCat](https://github.com/qianyiai/KuroCat)**; the original fishing video is available at **[kurocat.org](https://kurocat.org/)**. These walkthroughs record the embedded player, not an installation of the desktop pet.
- Featured and catalog screenshots also contain media from their original projects, including **[freefall](https://github.com/walidboulanouar/freefall)**, **[css-doodle](https://github.com/css-doodle/css-doodle)**, **[tdmcp](https://github.com/Pantani/tdmcp)** and **[YHMX](https://github.com/Yhmx6/YHMX)**. Each project page retains the original source links. Media remains the property of its creators; this gallery does not grant new rights to their work.
- No original media file or installer is bundled separately. The GIF, posters and screenshots are demonstrations of GitSteam's interface. No AI-generated substitute for the website or its results was used.

### Refreshing the demos / 更新素材

Capture new desktop frames at 1440 × 900 and mobile frames at 390 × 844 with Computer Use. Keep timestamps in each take's `frames.json`, for example:

```json
[{"file":"00000.jpg","t":0.0},{"file":"00001.jpg","t":0.125}]
```

The take list, captions and cut points are in [scripts/render-demos.py](../../scripts/render-demos.py). With FFmpeg installed and a local Latin TrueType font, run:

```sh
python3 scripts/render-demos.py \
  --capture-dir /path/to/new-captures \
  --font /path/to/font.ttf
```

Raw captures, temporary servers, local databases and private work logs are not published. After a refresh, inspect the exported frames, decode every MP4, update the capture notes and manifest, and check the rendered README links and images.

For GitHub's inline players, upload each MP4 through a Markdown editor and keep its stable `github.com/user-attachments/assets/…` URL in the README and manifest. Put each player URL in its own paragraph. Keep the repository MP4 as a downloadable fallback. Never save the temporary signed CDN URL used internally by a player.

Navigation links should open this gallery's named anchors. A bare attachment URL can return 404 outside rendered GitHub Markdown even when the embedded player works for signed-out visitors.
