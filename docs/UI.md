# LumaIsle 界面与交互说明

> 作者：EquinoxX

LumaIsle（光屿）是常驻 Windows 桌面边缘的液态毛玻璃灵动岛。窗口默认置顶、无边框并尽量不抢焦点；收起时是一条贴在屏幕边缘的胶囊，鼠标悬停后弹性展开为 640 逻辑像素宽的面板。

本文档描述当前版本的界面布局、页面清单、交互方式和截图。截图为当前版本 LumaIsle 在本机实际运行时截取，临时使用无文字深色背景隔离桌面，仅保留 LumaIsle 窗口区域；剪贴板页面使用示例文本、邮箱页面不加载个人账户。图片位于 [`docs/screenshots`](screenshots/live/)。

---

## 1. 收起态

<p align="center"><img src="screenshots/live/compact.jpg" width="760" alt="收起态"></p>

收起态默认启用**自动场景**：按“隐私警示 → 音乐歌词 → 临时通知 → 空闲场景”的优先级自动切换。可用鼠标滚轮在灵动岛上手动切换，覆盖自动场景一段时间（默认 30 秒）。

| 视图 | 内容 |
| --- | --- |
| 时钟 / 天气 | 时间、日期、天气与系统状态图标；旁边是小形象 |
| 小形象 | 发光双眼桌面宠物；鼠标靠近会切换表情，按压会被挤歪 |
| 音乐 / 歌词 | 封面、歌名、上一首 / 播放暂停 / 下一首、进度条与当前歌词；有翻译时在下方显示翻译行。歌词支持逐字卡拉 OK 跟随、字号调节、时间偏移；没有歌词时会显示“歌词同步中…”或“暂无歌词”，不会错误回退成歌名 |
| 系统监控 | CPU / GPU / 内存 / 网速仪表（手动切换或旧配置兼容） |

其他收起态形态：

- **顶部刘海 / 悬浮胶囊 / 极简指示条**：设置 → 外观 → 收起形态。
- **极简细边**：收起后在吸附边仅保留 4 逻辑像素细条；鼠标移入展开，移出收回。
- **隐私指示灯**：麦克风 / 摄像头 / 屏幕共享或录制被使用时，在胶囊右上角显示脉动徽标与警示颜色。
- **自绘玻璃**：背景实时模糊透出桌面，带发光描边、柔和边缘和表面张力圆角。

---

## 2. 展开态外壳与导航

<p align="center"><img src="screenshots/live/home.jpg" width="860" alt="展开态主页"></p>

- 展开动画：120–460ms 弹簧缓动，内容跟随液体外形裁剪。
- 顶部为水平导航栏：图标 + 当前页胶囊标签；当项目较多时自动收缩间距。
- **鼠标滚轮悬停在顶部导航栏上**可快速切换页面。
- 导航栏最右侧的独立齿轮按钮与导航中的“设置”均会打开设置控制中心。
- 鼠标右键灵动岛或托盘图标：直接打开设置控制中心（不再弹出旧式右键菜单）。
- **双击不再切换“长关”**；展开方式只在 设置 → 外观 中修改，避免误触。
- 拖动：从收起的胶囊或展开后的导航栏空白处按住拖动，可跨屏移动并吸附到最近的屏幕边缘；收起后可记住显示器、吸附边和位置。设置 → 外观 可一键“居中”或锁定“不可拖动”。

### 交互状态

| 状态 | 行为 |
| --- | --- |
| 悬停展开（`hover`） | 鼠标靠近胶囊自动展开，离开后收起；停在上次查看的页面 |
| 常驻展开（`always`） | 一直保持展开面板 |
| 长关（`never`） | 保持收起；悬停 / 单击都不自动展开，可从托盘或快捷键打开设置修改 |
| 可穿透（`passthrough`） | 鼠标完全穿过灵动岛，只通过全局钩子响应右键 |
| 参与截图 | 开启时灵动岛出现在截图 / 录屏中；关闭时从屏幕捕获中排除自己 |
| 全屏隐藏 | 可选：前台为全屏游戏 / 视频时自动隐藏灵动岛 |

---

## 3. 页面安排

导航页由 `lumaisle/app.py` 注册，实际顺序由 `Island.nav` 过滤 `island.hidden_pages` 后生成；`privacy_notice` 是内部告警页，不进入导航。所有页面统一高度定义见各页面类 `height`。

| 顺序 | 页面 | key | 导航图标 | 布局高度 | 主要界面 |
| --- | --- | --- | --- | --- | --- |
| 1 | 主页 | `home` | HOME | 316 | 音乐封面 / 控制、小形象、保持展开 / 可穿透 / 静音 / 实时字幕按钮、歌词字号滑条、翻译 / 歌词跟随 / 时间偏移按钮、应用启动器 |
| 2 | 消息 | `msg` | MESSAGE | 350 | BrimDeck 风格消息中心：全部 / 应用 / 邮件 / QQ·微信筛选、消息列表与详情、未读计数、下载任务 |
| 3 | 股票 | `stock` | STOCK | 330 | A 股 / 港股 / 美股自选行情与分时，可搜索添加、右键删除（隐藏股票页会暂停行情与提醒） |
| 4 | 天气 | `weather` | CLOUD | 318 | 多城市当前天气、体感 / 湿度 / 风 / 气压 / 能见度 / 云量 / 日出日落、逐小时和 5 天预报；默认 Open-Meteo，无需 Key |
| 5 | 网络 | `net` | GLOBE | 226 | Clash Verge 状态卡，以及通用 Windows 代理 / TUN 检测：运行状态、模式、节点、流量、TUN 与系统代理开关、打开 Clash Verge / 系统代理设置 |
| 6 | 系统检测 | `sys` | MONITOR | 386 | BrimDeck 风格四列仪表盘：CPU / GPU / 内存 / 网络 / 磁盘 / 电源，隐私占用，设备电量，最高占用进程；顶部整体健康状态 |
| 7 | 设备电量 | `devices` | POWER | 214 | 蓝牙 / HID 标准电池报告与 XInput 手柄电量（只读） |
| 8 | 控制 | `ctl` | SLIDERS | 286 | 音量 / 亮度双列滑条、WLAN / 蓝牙等宽卡片、键盘状态、麦克风静音、电源模式、睡眠 / 锁屏 / 重启 / 关机（需二次确认）、截图 / 录屏 / 输出设备 |
| 9 | 剪贴板 | `clip` | CLIP | 400 / 150 | 剪贴板文字 / 图片历史、文件暂存区、中转箱；点击条目复制 |
| 10 | 翻译 | `trans` | TRANSLATE | 330 | 文本翻译与实时字幕入口、历史记录、点词查词、单词本与 Anki 同步 |
| 11 | 歌词 | `lyrics` | MUSIC | 300 | 无卡片极简歌词大屏：紧凑头部、逐词渐变高亮、翻译行、多行自动居中与边缘渐隐；滚轮手动查看时暂停自动滚动 |
| 12 | 邮箱 | `mail_accounts` | MAIL | 448 | 分级一键邮箱托管：服务商下拉与自动识别、应用授权码、DPAPI 加密保存、未读检查状态行 |
| 13 | Agent | `agents` | CHAT | 430 | 只读汇总 DSH / Codex / Claude Code 任务：需处理 / 进行中 / 已完成，后台异步扫描 |
| 14 | 设置 | `settings` | GEAR | 520 | 7 标签控制中心：外观 / 收起 / 歌词 / 隐私 / 页面 / 更新 / 高级 |
| — | 隐私提示 | `privacy_notice` | LIVE | 230 | 内部告警卡，不进入导航；检测到麦克风 / 摄像头 / 屏幕共享或录制时自动弹出 |
| — | 代理提醒 | `proxy_notice` | GLOBE | 236 | 内部告警卡，不进入导航；代理启用 / 关闭时自动弹出（蓝色主题） |
| — | 邮件提醒 | `mail_notice` | MAIL | 236 | 内部告警卡，不进入导航；收到新邮件时自动弹出（琥珀主题，默认 3 秒） |
| — | Agent 提醒 | `agent_notice` | CHAT | 236 | 内部告警卡，不进入导航；Agent 需要处理 / 任务完成时自动弹出，显示来源（默认 3 秒） |

> 默认配置 `hidden_pages: []`，全部页面可见。可在 设置 → 页面 中开 / 关导航页；关闭股票页同时停止行情刷新。

---

## 4. 页面截图

### 主页
<p align="center"><img src="screenshots/live/home.jpg" width="760" alt="主页"></p>

### 消息中心
<p align="center"><img src="screenshots/live/messages.jpg" width="760" alt="消息中心"></p>

### 天气
<p align="center"><img src="screenshots/live/weather.jpg" width="760" alt="天气"></p>

### 网络代理
<p align="center"><img src="screenshots/live/network.jpg" width="760" alt="网络代理"></p>

### 系统检测
<p align="center"><img src="screenshots/live/system.jpg" width="760" alt="系统检测"></p>

### 控制中心
<p align="center"><img src="screenshots/live/controls.jpg" width="760" alt="控制中心"></p>

### 剪贴板与文件暂存
<p align="center"><img src="screenshots/live/clipboard.jpg" width="760" alt="剪贴板"></p>

### 实时翻译
<p align="center"><img src="screenshots/live/translate.jpg" width="760" alt="实时翻译"></p>

### 歌词页
<p align="center"><img src="screenshots/live/lyrics.jpg" width="760" alt="歌词页"></p>

### 设备电量
<p align="center"><img src="screenshots/live/devices.jpg" width="760" alt="设备电量"></p>

### 邮箱托管
<p align="center"><img src="screenshots/live/mail-accounts.jpg" width="760" alt="邮箱托管"></p>

### 本地 Agent 任务
<p align="center"><img src="screenshots/live/agents.jpg" width="760" alt="本地 Agent"></p>

---

## 5. 设置控制中心

<p align="center"><img src="screenshots/live/settings-appearance.jpg" width="760" alt="设置-外观"></p>

<p align="center"><img src="screenshots/live/settings-collapse.jpg" width="760" alt="设置-收起"></p>

<p align="center"><img src="screenshots/live/settings-update.jpg" width="760" alt="设置-更新"></p>

七标签页（点击顶部胶囊切换）：

1. **外观**
   - 主题：跟随背景自动 / 浅色毛玻璃 / 深色毛玻璃 / 胭脂撞色 / 晴空渐变，以及 `data/brim-themes` 中加载的 BrimDeck 主题（如 Brim · Dracula Neon）
   - 半透明玻璃：25%–100% 不透明度滑条
   - 收起形态：顶部刘海 / 悬浮胶囊 / 极简指示条
   - 展开方式：悬停展开 / 常驻展开 / 长关
   - 位置居中、一键居中
   - 不可拖动（锁定位置）
   - 收起时显示极简细边
   - 可穿透
   - 参与截图
2. **收起**
   - 自动场景切换开关
   - 空闲显示：自动轮换时间/小脸 / 时钟 / 小脸
   - 空闲轮换间隔（15 / 30 / 60 / 120 秒）
   - 手动覆盖保留（10 / 30 / 60 / 120 秒）
   - 音乐暂停后保留（0 / 3 / 5 / 8 / 15 秒）
   - 当前收起场景与优先级提示
3. **歌词**
   - 歌词字号 10–28px（自适应胶囊宽度与高度）
   - 显示翻译
   - 歌词卡拉 OK 跟随
   - 提前 0.5s / 偏移 -0.5s / 延后 0.5s
   - 提示：每个字对应胶囊宽高；滑条拖动即时生效
4. **隐私**
   - 隐私提示音（柔和提示音）
   - 隐私警示弹窗
   - 胶囊隐私指示灯
   - 隐私呼吸警示框
   - 警示展示时长（1–10 秒）
   - 邮件提醒时长（默认 3 秒，1–10 秒可调）
   - Agent 提醒时长（默认 3 秒，1–10 秒可调）
   - 当前设备状态（麦克风 / 摄像头 / 屏幕共享）
   - 最近 24 小时隐私访问记录（开始 / 结束、设备、应用）
5. **页面**
   - 动态列出所有导航页，点击切换显示 / 隐藏；页面即时生效
6. **更新**
   - 当前版本与最新版本检查
   - 中文更新说明、下载更新 / 忽略此版本
   - 自动检查更新开关、后台静默更新说明
7. **高级**
   - 后台服务状态（ServiceManager 快照）
   - 编辑配置 / 重新加载配置
   - 打开数据目录
   - 开机自启
   - 退出
   - 关于：LumaIsle · 光屿桌面控制中心，参考 BrimDeck (Apache-2.0) 视觉结构

<p align="center"><img src="screenshots/live/settings-lyrics.jpg" width="760" alt="设置-歌词"></p>
<p align="center"><img src="screenshots/live/settings-privacy.jpg" width="760" alt="设置-隐私"></p>
<p align="center"><img src="screenshots/live/mail-notice.jpg" width="760" alt="邮件提醒"></p>
<p align="center"><img src="screenshots/live/proxy-notice.jpg" width="760" alt="代理状态提醒"></p>
<p align="center"><img src="screenshots/live/agent-notice.jpg" width="760" alt="Agent 任务提醒"></p>

---

## 6. 隐私提示界面

<p align="center"><img src="screenshots/live/privacy-alert.jpg" width="760" alt="隐私提示"></p>

- 检测范围：麦克风、摄像头、屏幕共享（`graphicsCaptureProgrammatic`）、屏幕录制（`graphicsCaptureWithoutBorder`）。
- 视觉：左侧大型警示图标、警告色标题、细分项（麦克风（设备）/摄像头（设备）/屏幕共享/录制（设备））与正在使用的应用。
- 行为：**仅提示**。不会关闭应用，也不会阻止屏幕共享或屏幕录制；点击卡片可收起。
- 配套：收起态右上角脉动指示灯、边缘呼吸警示、提示音、最近 24 小时历史记录。
- 个人数据、隐私记录均保存在本机 `data/`，不上传。
- 与隐私提醒同级的内部提示还包括：代理状态提醒（蓝色）、邮件到达提醒（琥珀色）、Agent 任务提醒（蓝绿 / 琥珀色）；都只做提醒，点击卡片可收起。

---

## 7. 目录与主题

```
LumaIsle/
├─ lumaisle/
│  ├─ app.py                   应用入口、页面注册、服务生命周期、托班与菜单
│  ├─ core/                    配置、主题、服务生命周期管理（ServiceManager）
│  ├─ services/                媒体、歌词、天气、股票、Clash、通知、隐私、设备电量等
│  ├─ ui/
│  │  ├─ island.py             液态灵动岛窗口
│  │  ├─ compact.py            收起态绘制（时钟/小形象/音乐/歌词/隐私指示）
│  │  ├─ pages/                各功能页面（home、insight、system、brim 等）
│  │  └─ theme.py              主题调色板与 BrimDeck 主题加载
│  ├─ live/                    实时字幕本地识别流水线（移植自 YishengTranslator）
│  └─ learn/                   单词本与 Anki 同步
├─ assets/brand/               LumaIsle 图标源文件与多尺寸 png / ico
├─ docs/                       界面说明 docs/UI.md 与 screenshots/live/
├─ packaging/                  Inno Setup 构建脚本与安装向导外壳
├─ third_party/BrimDeck/       BrimDeck 参考源码（Apache-2.0）
├─ config.example.json         完整示例配置
├─ setup.bat / lumaisle.vbs    源码版安装与启动
└─ LICENSE (Apache-2.0)
```

内置主题：`auto`、`light`、`dark`、`rouge`、`sky`。另外应用启动时扫描 `data/brim-themes/*.json` 动态加载 BrimDeck 主题（缺失时使用内置 `brim-dracula` 等）。

---

## 8. 快捷键与托盘

默认快捷键（可在 `config.json → hotkeys` 修改）：

| 动作 | 默认快捷键 |
| --- | --- |
| 显示 / 隐藏灵动岛 | `Ctrl+Alt+I` |
| 打开实时翻译 | `Ctrl+Alt+J` |
| 打开剪贴板 | `Ctrl+Alt+V` |

托盘图标：左键显示 / 隐藏灵动岛，右键打开设置控制中心。开机自启由 设置 → 高级 → 开机自启 管理。

---

## 9. 数据与隐私

- 所有配置与数据保存在本地：`config.json`、`data/`（剪贴板历史、单词本、通知数据库缓存、隐私历史等）。
- API Key 仅用于直接请求对应服务（DeepSeek / OpenWeather 等），不会发送到其他服务器。
- 实时字幕识别模型在本地运行；模型首次使用时下载到 `models/`。
- 仓库发布时不包含 `config.json`、`data/`、`models/`、`.venv/` 等个人或体积较大目录（见 `.gitignore`）。
