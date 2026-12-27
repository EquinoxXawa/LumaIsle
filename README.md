# LumaIsle · 光屿

> 桌面上的第二条状态栏 —— 一款为 Windows 打造的开源液态毛玻璃灵动岛。  
> Python + PySide6 · Windows 10 / 11 x64 · Apache-2.0 License
> 作者：[EquinoxX](https://github.com/EquinoxXawa) · 项目地址：[EquinoxXawa/LumaIsle](https://github.com/EquinoxXawa/LumaIsle)

<p align="center">
  <img src="docs/screenshots/live/home.jpg" width="860" alt="LumaIsle 主页">
</p>

LumaIsle（光屿）常驻在屏幕边缘：收起时是一枚液态玻璃胶囊，鼠标靠近后带弹簧回弹展开成完整的桌面控制中心。它把音乐歌词、隐私提醒、系统监控、消息中心、邮箱托管、本地 Agent 任务监控、实时字幕、剪贴板、行情天气、设备电量与常用控制集中在一个不打扰桌面的悬浮面板里。

---

## ✨ 功能亮点

### 🫧 液态玻璃灵动岛
- **毛玻璃与液态外形**：实时模糊透出桌面，边缘带高光与表面张力圆角；按住拖动会拉出液桥，松手吸附到最近的屏幕边缘。
- **三种收起形态**：顶部刘海 / 悬浮胶囊 / 极简指示条。
- **三种展开方式**：悬停展开 / 常驻展开 / 长关（仅保持收起）。
- **一键居中 & 位置锁定**：设置 → 外观中一键把灵动岛居中；可开启“不可拖动”锁定位置。
- **半透明玻璃滑条**：25%–100% 背景不透明度实时调节。
- **可穿透 / 参与截图**：鼠标穿透灵动岛，或决定灵动岛是否出现在截图与录屏中。
- **多屏与全屏**：支持跨屏拖动并记住显示器、吸附边与位置；可选全屏应用前台时自动隐藏。

### 🐱 桌面小形象
- 发光双眼小宠物，鼠标靠近会随机切换表情，会眨眼、犯困，按压会被挤歪。

### 🎵 音乐与歌词
- 通过 Windows 系统媒体会话（SMTC）控制网易云音乐、QQ 音乐、Spotify、浏览器等播放器。
- **逐字歌词**：支持网易云 YRC 逐字时间轴与增强 LRC，优先显示本地日志缓存歌词，未命中时回退 LRCLIB。
- **歌词动效**：逐字弹性高亮 / 声波推进、行切换液态滑入与宽度弹性过渡、翻译行延迟淡入与擦除、间奏三点呼吸与下一句预告、节拍驱动光晕与均衡器。
- **歌词增强**：可调歌词字号（10–28px，自适应胶囊高度 / 宽度）、翻译显示、歌词跟随、时间偏移 ±0.5s。
- **歌词页**：展开后的多行滚动歌词大屏，逐字高亮并自动居中；滚轮手动查看时暂停自动滚动。
- **收起态歌词**：播放音乐时自动展示胶囊歌词，右侧可直接播放 / 暂停。
- **自动场景**：收起态按“隐私警示 → 音乐歌词 → 临时通知 → 空闲场景”优先级自动切换；空闲时可在时间与小脸之间按间隔轮换；滚轮手动切换会临时覆盖自动场景。设置 → 收起 可调整自动开关、空闲内容、轮换间隔、手动覆盖时长与音乐暂停保留时间。

### 🛡️ 隐私保护
- 读取 Windows 隐私设备使用状态：**麦克风、摄像头、屏幕共享、屏幕录制**。
- **多重警示**：醒目隐私警示页、柔和提示音、收起态脉动隐私指示灯、边缘呼吸警示框；记录最近 24 小时访问历史。
- **仅用提示，不做阻止**：不会关闭应用，也不会阻止屏幕共享或屏幕录制。
- 数据全部保存在本机 `data/`，不上传。

### 📊 系统监控与网络代理
- **系统检测**：BrimDeck 风格四列仪表盘，展示 CPU / GPU / 内存 / 网络 / 磁盘 / 电源、隐私占用、设备电量与最高占用进程，带整体健康状态。
- **网络代理**：Clash Verge 状态卡，显示运行状态、模式、节点、流量、TUN 与系统代理开关，可打开 Clash Verge；同时提供**通用 Windows 代理 / TUN 检测**，即使 Clash 未运行，也能识别系统代理、WinHTTP、PAC 与虚拟 TUN 网卡（如 Meta Tunnel）。
- **代理状态提醒**：代理启用或关闭时，灵动岛弹出与隐私提醒同级的蓝色状态卡（系统代理 / TUN / 监听端口），默认展示 3 秒。
- **设备电量**：只读读取蓝牙 / HID 标准电池报告与 XInput 手柄电量。

### 💬 消息、行情与天气
- **消息中心**：汇总 Windows 系统通知中的 QQ / 微信 / 邮件提醒（含发送者与内容摘要），展示未读数量与下载任务。
- **天气**：多城市当前天气、体感 / 湿度 / 风 / 气压 / 能见度 / 云量 / 日出日落、逐小时与 5 天预报；默认 Open-Meteo 无需 Key。天气请求会绕过失效的系统代理，代理残留时自动直连回退并缓存结果，收起态同步显示日期与天气。
- **股票**：A 股 / 港股 / 美股自选与分时，搜索添加、右键删除；隐藏股票页会暂停行情与提醒。

### ✉️ 邮箱托管与到达提醒
- **分级一键登录**：支持 QQ 邮箱、网易 163 / 126、Gmail、Outlook、iCloud 与自定义 IMAP；选择服务商后自动填入服务器和端口，填写应用授权码即可托管。
- **凭据安全**：授权码使用 Windows DPAPI 加密后保存在本机配置，仅当前 Windows 用户可解密；界面不显示明文。
- **只读未读检查**：使用 IMAP UID 搜索未读邮件，只解析最新邮件头的发件人与主题，不读取正文、不标记已读；检查完成或失败都会在邮箱页状态行明确反馈。
- **到达提醒**：新邮件到达时在灵动岛弹出琥珀色提醒卡（发件人 / 主题 / 未读数量），默认展示 3 秒，可在 设置 → 隐私 调整为 1–10 秒。

### 🤖 本地 Agent 任务监控
- **多工具发现**：只读检索本机运行的 DSH、Codex CLI、Claude Code 会话，并发现 Gemini/Antigravity、GitHub Copilot 等本机 Agent 工具痕迹。
- **任务状态**：统一归并“需处理 / 进行中 / 已完成”，在 Agent 页面按来源显示任务标题与摘要；扫描在后台线程执行，打开/关闭页面不卡顿。
- **主动提醒**：Agent 需要确认或任务完成时，在灵动岛弹出提醒卡（显示 Codex / DSH / Claude Code 等来源），默认展示 3 秒，可在 设置 → 隐私 调整。
- **纯只读**：不会修改任何 Agent 会话，也不会代替你回答或执行操作。

### 🎛️ 控制中心与效率工具
- **控制**：音量、亮度、WLAN、蓝牙、麦克风静音、电源模式，以及睡眠 / 锁屏 / 重启 / 关机（需二次确认）。
- **剪贴板与文件暂存**：文字 / 图片剪贴板历史、文件暂存区与中转箱，点击即复制。
- **实时翻译**：系统声音 → 本地日语语音识别 → 中文翻译；滚轮上翻历史、点词查词、一键加入单词本并同步 Anki。
- **用量统计**：DeepSeek API 余额、LumaIsle 翻译与字幕累计 token；Codex 最近本地会话与账户额度。
- **开机自启 / 全局快捷键**：设置 → 高级中管理开机自启；默认快捷键 `Ctrl+Alt+I`（显示/隐藏）、`Ctrl+Alt+J`（实时翻译）、`Ctrl+Alt+V`（剪贴板）。

---

## 🖼️ 界面预览

完整界面布局与页面说明见 **[docs/UI.md](docs/UI.md)**。

以下截图均来自本机实际运行的 LumaIsle：临时使用无文字深色背景隔离桌面，只截取灵动岛窗口区域；剪贴板页面使用示例文本，邮箱页面不加载个人账户，不包含其他应用或个人数据。

<p align="center">
  <img src="docs/screenshots/live/compact.jpg" width="420" alt="收起态">
  <img src="docs/screenshots/live/lyrics.jpg" width="420" alt="歌词页">
</p>
<p align="center">
  <img src="docs/screenshots/live/system.jpg" width="420" alt="系统检测">
  <img src="docs/screenshots/live/settings-appearance.jpg" width="420" alt="设置-外观">
</p>
<p align="center">
  <img src="docs/screenshots/live/messages.jpg" width="420" alt="消息中心">
  <img src="docs/screenshots/live/privacy-alert.jpg" width="420" alt="隐私提醒">
</p>
<p align="center">
  <img src="docs/screenshots/live/mail-accounts.jpg" width="420" alt="邮箱托管">
  <img src="docs/screenshots/live/agents.jpg" width="420" alt="本地 Agent">
</p>
<p align="center">
  <img src="docs/screenshots/live/mail-notice.jpg" width="420" alt="邮件提醒">
  <img src="docs/screenshots/live/proxy-notice.jpg" width="420" alt="代理状态提醒">
</p>

---

## 🚀 安装与运行

### 方式一：Windows 安装包

1. 从项目 Releases 下载最新安装包（`LumaIsle-<版本>-windows-x64.exe`）。
2. 运行安装向导，选择安装目录（默认 `%LOCALAPPDATA%\Programs\LumaIsle`）。
3. 安装包自带独立 Python 运行环境与依赖，无需本机另装 Python。
4. 从开始菜单启动 **LumaIsle**。实时字幕的日语识别模型在首次使用时下载。

卸载：在设置控制中心先取消“开机自启”并退出 LumaIsle，再从 Windows“设置 → 应用”卸载。安装目录内的 `config.json`、`data/`、`models/` 会保留，便于重装后继续使用。

### 方式二：从源码运行

1. 安装 **Python 3.10 或更新版本**（安装时勾选 *Add python.exe to PATH*）。
2. 克隆或下载本项目源码：
   ```powershell
   git clone https://github.com/EquinoxXawa/LumaIsle.git
   cd LumaIsle
   ```
3. 双击 `setup.bat`：自动创建 `.venv`、安装 `requirements.txt`（PyPI 不可用时自动切换清华镜像）。
4. 双击 `lumaisle.vbs` 启动（未初始化的环境会自动提示运行 `setup.bat`）。

也可手动运行：

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pythonw .\run.pyw
```

开机自启：设置控制中心 → 高级 → 开机自启。

---

## 🧭 操作与界面安排

| 操作 | 行为 |
| --- | --- |
| 鼠标悬停胶囊 | 按“展开方式”设置自动展开；停在最后查看的页面 |
| 左键单击收起态 | 在允许展开时临时展开（长关模式除外） |
| 鼠标滚轮在顶部导航 | 切换页面 |
| 鼠标滚轮在收起胶囊 | 切换 时钟/天气、小形象、音乐/歌词、系统监控 视图（自动场景下为临时手动覆盖） |
| 右键灵动岛 / 托盘 | 打开设置控制中心（外观 / 收起 / 歌词 / 隐私 / 页面 / 更新 / 高级） |
| 拖动胶囊或导航栏空白 | 跨屏移动并吸附到最近的屏幕边缘（“不可拖动”开启时禁用） |
| 双击灵动岛 | 不再切换“长关”；展开方式只在 设置 → 外观 修改，避免误触 |

页面顺序（可在 设置 → 页面 中开关）：

| 页面 | 内容概要 | 文档 |
| --- | --- | --- |
| 主页 | 音乐封面与控制、小形象、展开/穿透/静音/字幕按钮、歌词字号滑条、翻译/跟随/偏移、启动器 | [docs/UI.md](docs/UI.md#主页) |
| 消息 | BrimDeck 风格消息中心、QQ/微信/邮件通知、下载任务 | [docs/UI.md](docs/UI.md#消息中心) |
| 股票 | A 股 / 港股 / 美股自选与分时 | [docs/UI.md](docs/UI.md#页面安排) |
| 天气 | 多城市天气、逐小时与 5 天预报 | [docs/UI.md](docs/UI.md#天气) |
| 网络 | Clash Verge 状态、节点、流量、TUN / 系统代理 | [docs/UI.md](docs/UI.md#网络代理) |
| 系统检测 | CPU/GPU/内存/网络/磁盘/电源、隐私占用、设备电量、占用进程 | [docs/UI.md](docs/UI.md#系统检测) |
| 设备电量 | 蓝牙 / HID / 手柄电池 | [docs/UI.md](docs/UI.md#页面安排) |
| 控制 | 音量、亮度、WLAN、蓝牙、麦克风静音、电源模式与电源操作 | [docs/UI.md](docs/UI.md#控制中心) |
| 剪贴板 | 剪贴板历史、文件暂存区、中转箱 | [docs/UI.md](docs/UI.md#剪贴板与文件暂存) |
| 翻译 | 实时字幕、历史、点词查词、单词本 / Anki | [docs/UI.md](docs/UI.md#实时翻译) |
| 歌词 | 多行滚动大屏歌词 | [docs/UI.md](docs/UI.md#歌词页) |
| 邮箱 | IMAP 邮箱托管、分级一键登录、DPAPI 加密凭据、未读检查状态 | [docs/UI.md](docs/UI.md#邮箱托管) |
| Agent | 本地 DSH / Codex / Claude Code 任务列表与状态 | [docs/UI.md](docs/UI.md#本地-agent-任务) |
| 设置 | 外观 / 收起 / 歌词 / 隐私 / 页面 / 更新 / 高级 | [docs/UI.md](docs/UI.md#设置控制中心) |

> 隐私提示、代理状态、邮件到达、Agent 提醒卡片都是内部告警页，不进入导航；分别在隐私占用、代理启用/关闭、新邮件到达、Agent 需处理/完成时自动弹出。
>
> 默认 `island.hidden_pages` 为空，全部页面可见；隐藏股票页会同时停止行情刷新与提醒。

---

## ⚙️ 配置与可选设置

配置文件为根目录 `config.json`（首次启动自动生成）；完整默认值见 [config.example.json](config.example.json)。修改后可在 设置 → 高级 → 重新加载配置，或重启应用。

| 功能 | 需要什么 |
| --- | --- |
| 翻译、实时字幕中文翻译 | DeepSeek API Key → `translate.api_key` |
| Codex 额度 | 登录本机 Codex 桌面应用或 CLI，选择工作区账户后打开“用量”或刷新 |
| 实时字幕日语识别 | 首次点“开始聆听”自动下载识别模型（约 630 MB，支持断点续传，自动回退 hf-mirror） |
| 点词查词词典 | 源码版：`.\.venv\Scripts\python.exe scripts\download_models.py --dict`；安装版：`.\runtime\python.exe scripts\download_models.py --dict` |
| 天气使用 OpenWeather | `weather.api_key`（留空用 Open-Meteo） |
| 自选股 | 股票页点 **+** 搜索添加，或编辑 `stocks.watchlist` |
| 邮件未读提醒（不开 Thunderbird） | 在 `mail.imap` 填写 IMAP 授权码 |
| 同步 Anki | 安装 Anki 插件 [AnkiConnect](https://foosoft.net/projects/anki-connect/) |
| Clash Verge 代理状态 | 安装并运行 Clash Verge Rev；默认配置目录见 `config.example.json → clash` |

### 常用配置键

```jsonc
{
  "island": {
    "expand_mode": "hover",        // hover / always / never
    "shape": "notch",              // notch / capsule / indicator
    "glass_opacity": 1.0,          // 0.25–1.0
    "draggable": true,             // false = 锁定位置不可拖动
    "compact_view": "clock",       // clock / pet / music / monitor
    "exclude_from_capture": false  // true = 不出现在截图/录屏中
  },
  "privacy": {
    "sound": true,
    "popup": true,
    "indicator": true,
    "flash": true,
    "duration_ms": 5200
  },
  "media": {
    "auto_show": true,
    "lyrics": true,
    "lyric_size": 13,
    "lyric_offset_ms": 0,
    "lyric_translation": true,
    "lyric_karaoke": true
  },
  "mail": {
    "notice_enabled": true,
    "notice_duration_ms": 3000
  },
  "agents": {
    "enabled": true,
    "interval_s": 4,
    "notice": true,
    "notice_duration_ms": 3000
  },
  "hotkeys": {
    "toggle": "Ctrl+Alt+I",
    "translate": "Ctrl+Alt+J",
    "clipboard": "Ctrl+Alt+V"
  }
}
```

> `config.json` 包含 API Key、IMAP 授权码等敏感信息，已被 `.gitignore` 排除；请不要提交到公开仓库。`config.example.json` 中的值均为安全占位默认值。

---

## 🧱 项目结构

```
LumaIsle/
├─ run.pyw / lumaisle.vbs / setup.bat   源码启动与初始化脚本
├─ lumaisle/
│  ├─ app.py                   应用入口、页面注册、托盘/快捷键、服务编排
│  ├─ core/
│  │  ├─ config.py             配置默认值与读写
│  │  ├─ lifecycle.py          ServiceManager 统一服务生命周期 / 自动暂停
│  │  ├─ theme.py              调色板、字体与 BrimDeck 主题加载
│  │  ├─ version.py            版本号与版本比较
│  │  ├─ comsafe.py            COM 对象销毁线程安全兜底
│  │  ├─ secret.py             Windows DPAPI 凭据加密
│  │  └─ hotfix_loader.py      运行时安全热修复加载器
│  ├─ services/                媒体、歌词、天气、股票、Clash、通知、邮箱检查、
│  │                          本地 Agent 监视、更新检查、隐私检测、设备电量、剪贴板、翻译、用量等服务
│  ├─ ui/
│  │  ├─ island.py             灵动岛窗口、拖动/吸附/展开/隐私边框
│  │  ├─ compact.py            收起态绘制、歌词动效、隐私指示
│  │  ├─ pages/                所有功能页面（home、insight、system、brim、agents、mailaccounts、notices、settings 等）
│  │  ├─ theme.py / widgets.py / glass.py / shape.py ...
│  ├─ live/                    实时字幕本地识别 / 翻译流水线
│  └─ learn/                   日语单词本与 Anki 同步
├─ assets/brand/               LumaIsle 图标源文件与多尺寸 png / ico
├─ docs/
│  ├─ UI.md                    界面与交互说明
│  └─ screenshots/             仅包含 LumaIsle 界面的截图
├─ packaging/                  Inno Setup 构建脚本与安装向导
├─ packaging/release.py        自动递增版本、构建、提交、打 tag、上传 Release
├─ third_party/BrimDeck/       BrimDeck 参考源码（Apache-2.0）
├─ scripts/                    模型下载等辅助脚本
├─ config.example.json         完整示例配置
├─ LICENSE                     Apache-2.0
└─ README.md
```

### 服务生命周期

应用启动时由 `core/lifecycle.py` 中的 `ServiceManager` 统一注册并启动服务，按功能分组响应：

- 灵动岛收起 / 展开：暂停非必要的轮询与后台刷新，展开时恢复；
- 全屏应用前台（可选）：整体暂停；
- 退出时统一安全停止所有服务。

后台线程、COM 对象与 PowerShell 探测均有缓存 / 退避 / 主线程兜底，避免启动与切换时的卡顿。

### 更新与热修复

- 设置 → 更新：检查 GitHub Releases 最新 `vX.Y.Z`，显示中文更新说明并下载唯一的 custom 安装包；随后后台静默运行安装向导（保留 `config.json` 与 `data/`）并自动重启。
- 热修复：客户端运行时会读取预发布 Release 中的 `.hotfix.zip` 小补丁（带哈希与版本兼容校验），只需下载修改的 Python 文件，无需重装完整安装包；所有补丁仍需通过版本兼容与哈希校验，不兼容的旧热修复会被自动忽略。

---

## 🧩 开发与构建安装包

```powershell
# 语法检查与单元测试
.\.venv\Scripts\python.exe -m compileall -q lumaisle
.\.venv\Scripts\python.exe -m unittest discover -s tests -v

# 构建 Windows 安装包（需要 Python 3.12 x64、uv、Inno Setup 6）
python .\packaging\build_installer.py --version 1.6.0-hotfix.fix --iscc "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" --output .\dist
```

自定义安装向导外壳位于 `packaging/`，构建产物输出到 `dist/`（已被 `.gitignore` 忽略）。

### 发布新版本（GitHub Release）

每次代码更新后运行发布脚本，它会自动完成版本号递增、构建唯一的 custom 安装包、提交并打 tag、创建 GitHub Release 并上传资产：

```powershell
# 自动把最新 Release 的 patch 版本 +1（例如 1.3.0 → 1.3.1）
.\.venv\Scripts\python.exe .\packaging\release.py

# 首次发布或指定版本
.\.venv\Scripts\python.exe .\packaging\release.py --version 1.3.0
```

发布资产只有两个：`LumaIsle-<version>-windows-x64.exe`（PySide6 液态玻璃 custom 安装包，内置完整运行环境）和 `LumaIsle-<version>-SHA256SUMS.txt`（安装包 SHA-256 校验文件）。不要再上传标准 Inno 安装包或旧资产名。发布凭据从本机 `git credential fill` 读取，不写入仓库。

---

## ❓ 常见问题

- **双击 `lumaisle.vbs` 报错 80070002 / No module named 'PySide6'**：运行 `setup.bat`，不要用全局 pip；仍失败可删除 `.venv` 后重试。日志位于 `data/lumaisle.log`。
- **实时字幕没反应**：首次使用需下载识别模型，按钮会显示进度；下载失败检查网络/代理后重试，会断点续传。没有 DeepSeek Key 时只显示日语、不翻译。
- **没有歌词 / 没显示正在播放**：网易云无需设置（读取本地日志）；QQ 音乐需在设置 → 常规设置勾选“显示系统媒体传输控制 (SMTC)”。同步歌词取决于网易云 / LRCLIB 是否收录了匹配版本。
- **不想自动显示音乐 / 不要歌词**：将 `config.json → media.auto_show` / `media.lyrics` 设为 `false`。
- **蓝牙磁贴灰色**：设备无蓝牙适配器或不支持系统开关，点击会打开系统蓝牙设置。
- **热键无效**：可能被其他软件占用，在 `config.json → hotkeys` 中更换。
- **邮箱登录失败**：QQ / 163 / Gmail 等需要使用网页端开启 IMAP 后生成的**应用授权码**，不是邮箱登录密码；保存后邮箱页状态行会显示检查成功或具体 IMAP 登录错误。
- **Agent 页面没有任务**：只读扫描本机 DSH、Codex CLI 与 Claude Code 的会话/任务记录（以及常见安装工具），其他 Agent 是否出现取决于它是否在本机留下了可识别的会话文件；扫描始终只读，不会接管或改动会话。
- **屏幕录制触发了隐私提醒**：LumaIsle 只做提示与记录，不会阻止录制，也不会关闭你的录制软件。
- **隐私提醒需要关闭**：在 设置 → 隐私 中可单独关闭提示音、弹窗、指示灯、呼吸警示框；隐私检测仍可在系统检测页与 24h 历史中查看。

---

## 🖼️ 更多截图

<p align="center">
  <img src="docs/screenshots/live/weather.jpg" width="300" alt="天气">
  <img src="docs/screenshots/live/network.jpg" width="300" alt="网络">
  <img src="docs/screenshots/live/settings-update.jpg" width="300" alt="设置-更新">
</p>
<p align="center">
  <img src="docs/screenshots/live/settings-collapse.jpg" width="300" alt="设置-收起">
  <img src="docs/screenshots/live/settings-pages.jpg" width="300" alt="设置-页面">
  <img src="docs/screenshots/live/settings-advanced.jpg" width="300" alt="设置-高级">
</p>

---

## 🙏 致谢与许可

- 本项目以 **Apache License 2.0** 开源，见 [LICENSE](LICENSE)。
- 原始项目与灵感来源 **[Wisland](https://github.com/AsamiAkito/wisland)**（MIT）；其原始版权与 MIT 声明保留在 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
- 系统监控、剪贴板、消息与天气等界面的视觉结构参考 **BrimDeck**（Apache-2.0）；参考源码与许可文件位于 `third_party/BrimDeck/`。
- 实时字幕与单词本流水线移植自 **[YishengTranslator-White](https://github.com/kayson-39/YishengTranslator-White)**（MIT）。
- 感谢所有开源依赖与贡献者。
