<h1 align="center">
  <img src="docs/showcase/brand/lighthouse.png" width="100%" alt="LumaIsle 光屿 · 把歌词、任务和提醒，收进屏幕边缘。">
</h1>

<p align="center">
  <a href="#安装"><img src="docs/showcase/brand/windows.svg" height="28" alt="Windows 10 / 11 · x64"></a>
  <a href="requirements.txt"><img src="docs/showcase/brand/python.svg" height="28" alt="Python 3.10+"></a>
  <a href="#开发与许可"><img src="docs/showcase/brand/qt.svg" height="28" alt="PySide6"></a>
  <a href="LICENSE"><img src="docs/showcase/brand/license.svg" height="28" alt="Apache 2.0"></a>
</p>

<p align="center">
  <strong><a href="https://github.com/EquinoxXawa/LumaIsle/releases/latest">下载 Windows 版</a></strong>　·　<a href="docs/showcase/motion/lumaisle.mp4">20 秒演示</a>　·　<a href="#界面图集">界面图集</a>　·　<a href="#安装">安装</a>　·　<a href="#快捷操作">快捷操作</a>　·　<a href="#english">English</a>
</p>

**LumaIsle（光屿）是一个贴在 Windows 屏幕边缘的桌面控制中心。** 平时它只占一小条位置，显示时间、天气或正在唱的那一句。把鼠标移过去，就能切歌、查看任务、调节音量；移开后，桌面又留给手头的工作。

<p align="center">
  <img src="docs/showcase/motion/lyrics-task.gif" width="780" alt="双语歌词继续滚动，Codex 任务完成摘要在歌词下方展开，随后收回。">
  <br>
  <sub>一首歌，两件事。上面继续显示歌词，下方展开 Agent 的检查结果。</sub>
</p>

> **开发版预览** · 截图和动图采自实际运行的 Windows 客户端，使用隔离的演示数据。工作室、光寻等新功能可能尚未进入公开源码或安装包。已发布的功能以 [版本说明](https://github.com/EquinoxXawa/LumaIsle/releases) 为准。

## 在屏幕边缘

**先看一眼，再决定要不要展开。** 空闲时，小脸旁边是时钟和天气。任务开始后，日期的位置让给任务环；有多项任务时，环内显示数量。想知道哪一项在等你，点一下就能查看。

<p align="center">
  <img src="docs/showcase/screens/clock.webp" width="43%" alt="空闲时的小脸、时钟、日期与天气">
  &nbsp;&nbsp;
  <img src="docs/showcase/screens/tasks.webp" width="38%" alt="两项本地任务占用原日期位置，时钟和天气仍然可见">
</p>

<p align="center">
  <img src="docs/showcase/screens/home.webp" width="690" alt="展开的月港主页：海岬时钟、媒体播放、快捷操作、实时负载与今日概览">
</p>

### 听歌时，想看上一句

点收起态封面，歌词页会从当前句展开。滚轮向上回看，按 <kbd>Home</kbd> 回到正在唱的那一行。播放器支持定位时，还能点一句歌词，从那里重听。

| 播放台 · 流光 | 歌词页 · 双语跟随 |
| :---: | :---: |
| ![封面取色、播放进度和音量波形](docs/showcase/screens/player.webp) | ![以当前句为中心显示双语上下文](docs/showcase/screens/lyrics.webp) |

- 通过 Windows 媒体会话控制已有播放器。可切换流光、[黑胶](docs/showcase/screens/vinyl.webp)、纯净三种外观，也可以把播放台拖到桌面上。
- 普通 LRC 按行切换；YRC 或增强 LRC 有逐词时间戳时，按时间轴高亮。支持绑定本地原文、译文和罗马音文件。
- 只有一首歌不同步，就校准这一首；同一个播放器总是慢半拍，再调整播放器偏移。译文和跳转能力取决于歌词源与播放器。

### 写代码时，等一条结果

光屿从本机 **Codex、Claude Code、DeepSeek Harness** 的会话记录中识别任务状态。需要确认和已经完成的任务分开显示。你可以先读摘要，再回到原会话做决定。光屿只读这些记录，不代替你回复或执行命令。

| Agent · 哪一项在等我 | 回响 · 刚才错过了什么 |
| :---: | :---: |
| ![任务列表按需处理、进行中、已完成筛选](docs/showcase/screens/agents.webp) | ![今日概览、固定事件、已处理与稍后提醒](docs/showcase/screens/dashboard.webp) |

**回响**只记事件类别、目标页、时间和处理状态。可以固定一条动态，或让它十分钟后再提醒。想查看消息正文或下载记录，去对应的来源页。

### 不切窗口，调低一点声音

<p align="center">
  <img src="docs/showcase/motion/controls.gif" width="580" alt="收起态下，音量波形随数值变化，随后切换为弧形亮度滑轨。">
</p>

音量用波形表示，亮度沿弧线移动。面板已展开时，反馈临时借用导航栏，不把你带离当前页面。亮度调节需要显示器和驱动支持。

| 麦克风被占用 | 截图刚进入剪贴板 |
| :---: | :---: |
| ![麦克风使用提示和访问记录入口](docs/showcase/screens/privacy.webp) | ![截图后可选择识别文字、暂存或复制图片](docs/showcase/screens/capture.webp) |
| 查看使用中的应用，或打开系统权限设置。 | 选「识别文字」后才调用 Windows 本机 OCR。 |

## 界面图集

[查看全部原图](docs/showcase/screens/) · 这里展示的都是 Windows 桌面窗口。窄屏时，主页卡片会排成单列。

<details>
<summary><strong>从第一次启动到自己的主页</strong>　引导、主题、卡片编排与窄屏</summary>

| 首次启动 · 可跳过的五步引导 | 晨雾 · 浅色主页 |
| :---: | :---: |
| ![首次打开的初见光屿引导](docs/showcase/screens/welcome.webp) | ![晨雾主题下的媒体与天气卡片](docs/showcase/screens/light.webp) |
| **主页编排 · 拖动排序与列数** | **主题工作室 · 配色、圆角与字体** |
| ![主页卡片预设和排序](docs/showcase/screens/layout.webp) | ![主题工作室的色板、撤销和导入导出](docs/showcase/screens/studio.webp) |

在「工作室 → 主页」选择陪伴、开发、沉浸或效率预设，再调整卡片顺序和大小。导航图标可以右键收藏，按住 <kbd>Shift</kbd> 拖动排序。想从头配色，可以单独分享外观主题，不必分享个人配置。

<p align="center">
  <img src="docs/showcase/screens/gallery.webp" width="56%" alt="主题画廊：随光自动和十一套内置配色">
  &nbsp;&nbsp;
  <img src="docs/showcase/screens/narrow.webp" width="34%" alt="窄屏下的 Windows 主页，卡片自动切换到单列">
</p>

</details>

<details>
<summary><strong>光寻与动效实验室</strong>　找功能、处理重复计时、预览通知</summary>

| 光寻 · 同时找到页面、组件和设置 | 计时器 · 先确认，再替换 |
| :---: | :---: |
| ![搜索天气时显示不同类型的匹配结果](docs/showcase/screens/search.webp) | ![岛内确认保留、追加时长或替换原倒计时](docs/showcase/screens/timer.webp) |

在「设置 → 通知」里可以重播示例，比较不同宽度、速度和动效强度。实验室只做预览，不会真的打开文件或调节设备。

<p align="center"><img src="docs/showcase/screens/lab.webp" width="530" alt="动效实验室中的下载完成通知与交互预览"></p>

</details>

<details>
<summary><strong>系统与天气</strong>　把实时读数放在手边</summary>

<p align="center"><img src="docs/showcase/screens/monitor.webp" width="470" alt="收起态显示 CPU、GPU、内存及上下行速度"></p>

| 系统检测 · 资源对比 | 天气 · 逐小时预报 |
| :---: | :---: |
| ![CPU 与内存曲线、均值和峰值](docs/showcase/screens/system.webp) | ![厦门示例天气、温度和降水概率](docs/showcase/screens/weather.webp) |

- 资源曲线可以切换时间范围，进程可按名称或 PID 检索、排序和置顶。设备页读取支持电量上报的蓝牙、HID 设备与手柄。
- 天气默认使用 Open-Meteo，无需密钥；可选多座城市，查看逐时、五日预报和气象详情。
- 还可查看网络代理状态、管理自选行情，或在「工作室 → 场景」为会议、播放音乐和电池供电等情况设置规则。手动选择优先。

</details>

<details>
<summary><strong>消息与中转</strong>　邮件、下载、剪贴板和翻译</summary>

| 消息中心 · 按来源筛选 | 剪贴板 · 搜索和置顶 |
| :---: | :---: |
| ![消息中心中的邮件、聊天和下载分类](docs/showcase/screens/messages.webp) | ![剪贴板的文字、图片筛选和文件暂存入口](docs/showcase/screens/clipboard.webp) |

- 「全部已读」只清除光屿内的未读计数。可选 IMAP 提醒只读检查新增未读邮件，展示发件人和主题。使用界面保存的授权码由 Windows DPAPI 保护。
- 下载识别利用本地固定盘上的常见临时文件与改名事件。直接写入最终文件名的工具可能无法识别，可在高级设置添加下载目录。速度表示文件增长速率。
- 拖入文字可以记笔记、准备翻译或生成短文本二维码。实时字幕支持本地日语识别，译文使用配置的翻译服务；还能查词、记录生词或导出到 Anki。

<p align="center"><img src="docs/showcase/screens/translate.webp" width="550" alt="日语短句与中文译文的演示数据"></p>

</details>

<details>
<summary><strong>独立桌面组件</strong>　只留下此刻需要的那一块</summary>

在「工作室 → 组件」打开或收回浮窗。也可以直接拖出播放台封面，拖回主岛收纳，右键关闭。

| 音乐播放台 | 实况天气 |
| :---: | :---: |
| ![独立音乐播放台](docs/showcase/screens/float-music.webp) | ![独立天气浮窗](docs/showcase/screens/float-weather.webp) |
| **任务台** | **倒计时** |
| ![独立 Agent 任务浮窗](docs/showcase/screens/float-agents.webp) | ![独立倒计时浮窗](docs/showcase/screens/float-timer.webp) |
| **性能曲线** | **桌面歌词** |
| ![独立 CPU 性能曲线](docs/showcase/screens/float-sys.webp) | ![独立双语桌面歌词](docs/showcase/screens/float-lyrics.webp) |

</details>

<details>
<summary><strong>这些画面是怎样拍的？</strong>　截图来源与演示边界</summary>

在 Windows 上从隔离的源码副本运行 `run.pyw`，通过 Qt 事件循环实际切页、点击、输入和触发通知，直接抓取 LumaIsle 窗口。静态截图按 200% 缩放采集并无损转码；动图和视频只做取景、缩放、背景衬底、剪辑和编码。顶部灯塔插画是品牌图，演示曲目《灯塔来信》的封面和双语文字为本次展示创作。

展示使用样例媒体会话、任务、天气、系统读数及消息等输入，不含个人桌面、账户、真实会话或第三方音乐。画面可用于了解交互方式，不代表外部服务已连接，也不是性能基准。 [下载无声演示](docs/showcase/motion/lumaisle.mp4)

</details>

## 安装

**Windows 10 / 11 x64** · 普通用户推荐安装包，不需要另外安装 Python。

1. 打开 [最新正式版](https://github.com/EquinoxXawa/LumaIsle/releases/latest)，在 **Assets** 中下载 `LumaIsle-<版本>-windows-x64.exe`。不要把源码压缩包当作安装包。
2. 运行安装向导。默认目录为 `%LOCALAPPDATA%\Programs\LumaIsle`。从开始菜单打开 **LumaIsle**。
3. 把鼠标移到屏幕边缘的光屿上。找不到某个功能时，先看导航栏的 **…** 或托盘菜单。

<details>
<summary><strong>从源码运行</strong>　Python 3.10+ · Windows x64</summary>

安装 [Python](https://www.python.org/downloads/windows/) 和 [Git](https://git-scm.com/downloads/win)，然后在 PowerShell 中运行：

```powershell
git clone https://github.com/EquinoxXawa/LumaIsle.git
cd LumaIsle
.\setup.bat
```

脚本创建 `.venv` 并安装 [依赖](requirements.txt)。安装结束后可按提示启动，之后双击 `lumaisle.vbs` 即可。已有环境也可直接执行：

```powershell
.\.venv\Scripts\pythonw.exe -B .\run.pyw
```

如已安装其他版本，先从托盘退出旧实例。克隆取得的是 GitHub 当前分支的内容，不包含未推送的开发改动。

</details>

<details>
<summary><strong>配置、联网与隐私</strong>　哪些功能需要额外设置？</summary>

| 功能 | 使用前须知 |
| --- | --- |
| 音乐 | 先在播放器中开始播放。系统媒体会话的支持程度因播放器而异。在线歌词匹配会使用曲目信息；也可绑定自己的本地歌词。 |
| 文字翻译与字幕 | 设置 `translate.api_key` 或使用 `translate.import_from` 指向本机独立配置。日语识别模型首次使用时下载。识别在本地进行；需要译文时，文本会发给所配置的服务。 |
| 邮箱 | 在邮箱页添加支持 IMAP 的账户。按提供商要求使用应用专用密码或授权码，不要把凭据贴到 Issue。 |
| 共享屏幕 | 隐私提示依赖 Windows 提供的状态，不会阻止录制，也无法保证识别所有工具。演示前可开启隐藏敏感正文，并检查「参与截图与远控」。 |
| 截图与剪贴板 | 已知截图工具复制新图片时可询问处理方式，不自动上传或识别。剪贴板历史仍可能保存在本机，可在工作室偏好中关闭截图询问。 |
| 更新 | 完整版检查与热修复分开。适用的热修复会自动下载、校验，并在下次启动时加载。 |

配置字段见 [config.example.json](config.example.json)。请勿公开 `config.json`、`.credentials.yaml`、`data/` 或包含个人信息的日志。卸载前建议先关闭自启动、退出程序并备份本机数据。

</details>

## 快捷操作

| 默认按键 | 用途 |
| --- | --- |
| <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>Space</kbd> | 呼出或收回光寻。输入 `15m` 开始倒计时，`12 km` 换算单位，或直接搜索「天气」。 |
| <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>I</kbd> | 展开或收起光屿。 |
| <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>J</kbd> | 翻译剪贴板里的文字。 |
| <kbd>Ctrl</kbd> + <kbd>Alt</kbd> + <kbd>V</kbd> | 打开剪贴板页。 |
| <kbd>F6</kbd> / <kbd>Alt</kbd> + <kbd>←</kbd> | 聚焦导航 / 从详情页返回。 |

全局快捷键可在「设置 → 高级」调整。想减少动画，在「设置 → 外观」开启「减少动态效果」。

## 开发与许可

光屿使用 **Python 和 PySide6**。想了解一条任务如何从会话日志变成屏幕边缘的提示，可以沿着这条路径读代码：

1. [任务监听](lumaisle/services/agentwatch.py) 读取本机会话，区分工作中、等待确认和已完成。
2. [应用入口](lumaisle/app.py) 分发状态变化，开发版的 `WorkFeed` 将持续任务汇总到同一个入口。
3. [岛身窗口](lumaisle/ui/island.py) 处理展开、收起和输入；[收起态绘制](lumaisle/ui/compact.py) 在同一块区域组合歌词、进度和任务状态。

欢迎提交 [问题反馈](https://github.com/EquinoxXawa/LumaIsle/issues) 或 Pull Request。复现界面问题时，请附上 Windows 版本、屏幕缩放、操作步骤和脱敏截图。提交前请验证正常动效与减少动态效果两种模式。

[界面与交互说明](docs/UI.md) · [测试目录](tests/) · [版本记录](https://github.com/EquinoxXawa/LumaIsle/releases) · [项目许可](LICENSE) · [版权声明](NOTICE) · [第三方许可](THIRD_PARTY_NOTICES.md)

由 **EquinoxX** 与贡献者维护，采用 **Apache License 2.0**。感谢所有参与测试、翻译和改进体验的人。

## English

**LumaIsle** is a floating desktop companion for Windows 10 and 11 (x64). A local coding task can finish while the current lyric stays on screen. Hover to open the dashboard, check system activity or adjust playback, then move away to collapse it.

[Download the Windows installer](https://github.com/EquinoxXawa/LumaIsle/releases/latest) · [Watch the silent demo](docs/showcase/motion/lumaisle.mp4) · [Report an issue](https://github.com/EquinoxXawa/LumaIsle/issues)

The screenshots show a development build running on Windows with sample data. Some features may not yet be in a published build. The interface is primarily in Chinese. For a source checkout, install Python 3.10+ and run `setup.bat`, then launch `lumaisle.vbs`. See [LICENSE](LICENSE) for the Apache 2.0 terms.
