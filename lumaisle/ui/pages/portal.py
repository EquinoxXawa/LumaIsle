"""光寻统一入口、回响时间线、今日概览及诊断。页面不拥有服务，操作由显式点击触发。"""
from __future__ import annotations
import json
import math
import time
from pathlib import Path
from PySide6 import QtCore, QtGui, QtWidgets
from ...core.config import cfg
from ...core.preferences import ALIASES, page_title
from ...core.voyage import SCENES, WIDGETS, interpret
from ..theme import G, W, theme
from ..signal_flow import GROUPS, FAMILY, protected
from ..widgets import LineEdit, Label, PillButton, Segmented, hbox, vbox
from ..horizon import Stream, Heading, Cape
from ..anim import Motion
from .base import Page

Qt = QtCore.Qt


def button(title, fn, glyph=''):
    b = PillButton(title, glyph, height=30)
    b.clicked.connect(fn)
    return b


class Choice(QtWidgets.QComboBox):
    @QtCore.Slot()
    def restyle(self):
        box = self
        bg, fg, sel = theme.menu_qss()
        box.setStyleSheet(f'QComboBox{{color:{fg};background:{theme.qss_color(theme.card())};padding:0 10px;border-radius:9px;}} QAbstractItemView{{color:{fg};background:{bg};selection-background-color:{sel}}}')


def combo(entries, desc='选择'):
    box = Choice()
    box.setAccessibleName(desc)
    box.setFixedHeight(30)
    for key, label in entries:
        box.addItem(label, key)
    box.restyle()
    theme.changed.connect(box.restyle)
    return box


def choose_file(page, save, title, types):
    if page.island:
        page.island.locks.add('dialog')
    try:
        fn = QtWidgets.QFileDialog.getSaveFileName if save else QtWidgets.QFileDialog.getOpenFileName
        return fn(page, title, str(Path.home()), types)[0]
    finally:
        if page.island:
            page.island.locks.discard('dialog')


class Finder(Page):
    key, glyph, title, height = 'find', G.SEARCH, '光寻', 398

    def __init__(self, ctx):
        super().__init__(ctx)
        self.composing = self.pointer_seen = False
        self.keyboard_until = 0.
        self.input = LineEdit('搜索功能、应用、暂存文件或输入 25m、12 km、音量 30…')
        self.input.focus_wanted.connect(self.want_focus)
        self.input.setClearButtonEnabled(True)
        self.input.textChanged.connect(self.refresh)
        self.input.returnPressed.connect(self.execute)
        self.input.installEventFilter(self)
        self.list = Stream('光寻结果')
        self.list.itemClicked.connect(lambda _:self.execute())
        self.list.installEventFilter(self)
        self.hint = Label('↑↓ 选择   ·   Enter 执行   ·   Esc 返回', 11, level=2)
        self.setLayout(vbox(Heading('光寻', cfg.get('hotkeys.find') or '未设置快捷键'), self.input, (self.list, 1), self.hint, spacing=8))
        self.ops = []

    def eventFilter(self, obj, event):
        if event.type() in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.InputMethod):
            self.keyboard_until = time.monotonic()+8.
            self.pointer_seen = False
            if event.type() == QtCore.QEvent.Type.InputMethod:
                self.composing = bool(event.preeditString())
            elif event.key() == Qt.Key.Key_Escape and obj is self.list:
                self.island.close_finder()
                return True
        if obj is self.input and event.type()==QtCore.QEvent.Type.FocusOut:
            self.composing = False
        if obj is self.list and event.type() == QtCore.QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.execute()
            return True
        if obj is self.input and event.type() == QtCore.QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
                self.list.setCurrentRow(max(0, min(len(self.ops)-1, self.list.currentRow()+(1 if key == Qt.Key.Key_Down else -1))))
                return True
            if key == Qt.Key.Key_Escape:
                if self.input.text():
                    self.input.clear()
                else:
                    self.island.close_finder()
                return True
        return super().eventFilter(obj, event)

    def on_show(self):
        super().on_show()
        self.pointer_seen = self.composing = False
        self.keyboard_until = time.monotonic()+6.
        self._last_action = -1.
        self.refresh()
        self.want_focus()
        self.input.setFocus()
        self.input.selectAll()

    def on_hide(self):
        super().on_hide()
        self.keyboard_until = 0.
        self.composing = False
        if self.island:
            self.island.release_focus()
        self.input.clear()
        self.ops = []
        self.list.populate([])

    def refresh(self, *_):
        if not self.active:
            return
        self.input.setPlaceholderText('Find pages, settings, tasks or enter 15m, 12 km…' if cfg.get('public.language')=='en' else '搜索功能、应用、暂存文件或输入 25m、12 km、音量 30…')
        self.redacted = protected(self.island.compact.privacy)
        i = self.island
        ctx = self.ctx
        text = self.input.text().strip()
        q = ALIASES.get(text,text).casefold()
        english=cfg.get('public.language')=='en'
        rows = []
        self.ops = []

        def add(name, detail, func, icon=G.OPEN, force=False):
            if not force and q not in (name+' '+detail).casefold():
                return
            rows.append((len(rows), icon, name, detail, '↵', 'info', None))
            self.ops.append(func)
        cmd = interpret(text)
        if cmd:
            add(cmd[2], '按回车执行 · 不会运行脚本', lambda:self.command(*cmd[:2]), G.PULSE, True)
        pages = i.nav.keys()
        if 'modules' in pages:
            for k,title,words in [(0,'模块授权','后台服务 Agent 邮件 剪贴板 下载'),(1,'隐私中心','隐藏 密钥 保护 安全'),
                                  (2,'文字翻译服务','API 语言 翻译模型'),(3,'性能与兼容','性能 节能 远控 显示器 语言'),(4,'体验模式','演示 动画')]:
                if q:add(title,words,lambda j=k:i.follow('modules',j),G.SLIDERS)
        for key in dict.fromkeys([*i.recent, *pages]):
            if key not in pages or key == 'find':
                continue
            pg = i.page_by_key[key]
            add(page_title(pg,cfg.get('public.language')), ('Recent' if key in i.recent else 'Page · '+key) if english else '最近使用' if key in i.recent else '页面 · '+key, lambda k=key:i.follow(k), pg.glyph)
        for key, label in [('mute', '切换静音'), ('focus', '结束专注' if i.quiet else '专注 30 分钟'), ('theme', '主题与外观')]:
            add(label, '快捷操作', lambda k=key:self.command(k, None))
        for key, label in WIDGETS.items():
            add('浮窗 · '+label, '桌面组件', lambda k=key:ctx.hub.detach(k), G.PIN)
        settings = ctx.pages['settings']
        if q:
            for _, title in settings._filter_rows:
                if q in title.casefold():
                    add(title.strip(), '设置', lambda:self.command('setting', text), G.GEAR)
                    break
        if not protected(i.compact.privacy):
            for j in i.work.jobs:
                add(j.title, j.status, lambda job=j:i.follow(*job.route), j.glyph)
            for item in ctx.pages['home'].strip.findChildren(QtWidgets.QWidget):
                if hasattr(item, 'item') and hasattr(item, 'run'):
                    add(item.item.get('name') or '应用', '已配置的启动器', item.run, G.APPS)
            for path in ctx.stash.files[:60]:
                add(Path(path).name, '暂存文件 · 打开目录', lambda p=path:QtGui.QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(str(Path(p).parent))), G.OPEN)
            if q and cfg.get('hub.clip_search', False):
                for d in ctx.clipboard.items()[:40]:
                    if d.get('kind') == 'text':
                        add(d['text'][:90], '剪贴板 · 复制', lambda k=d['id']:ctx.clipboard.copy(k), G.CLIP)
        self.list.populate(rows, reset=True)
        self.list.setCurrentRow(0 if rows else -1)
        self.hint.setText(('↑↓ Select    ·    Enter Run    ·    Esc Back' if english else '↑↓ 选择    ·    Enter 执行    ·    Esc 清空或返回') if rows else '未找到结果。可输入「笔记 内容」「翻译 内容」「亮度 50」「15m」')

    def execute(self):
        if not self.active or self.decision:return
        if self.redacted != protected(self.island.compact.privacy):
            self.refresh()
            return
        j = self.list.currentRow()
        if 0 <= j < len(self.ops):
            now = time.monotonic()
            if now-getattr(self, '_last_action', -1) < .32:
                return
            self._last_action = now
            self.ops[j]()

    def command(self, key, value):
        ctx = self.ctx
        i = self.island
        if key == 'setting':
            i.follow('settings')
            ctx.pages['settings'].search.setText(value)
            return
        if key == 'theme':
            i.follow('settings')
            ctx.pages['settings'].set_tab(0)
            return
        if key == 'timer':
            if i.work.deadline:
                serial = i.work.serial

                def current():
                    if serial != i.work.serial:return '计时已变更',0.
                    remaining = max(0, math.ceil(i.work.paused or i.work.deadline-time.monotonic()))
                    state = '暂停' if i.work.paused else '剩余'
                    return f'{state} %02d:%02d'%divmod(remaining,60),i.work.timer_fraction() or 0.

                def change(extend):
                    if i.work.serial != serial:
                        self.hint.setText('计时已变更，请重新操作')
                        return
                    if extend:
                        if not i.work.deadline:
                            self.hint.setText('原计时已结束，请重新开始')
                            return
                        i.work.extend(value)
                    else:
                        i.work.countdown(value)
                    i.close_finder()

                self.confirm_time('已有一个倒计时', current, '新计时 %02d:%02d'%divmod(value,60),
                                  lambda:change(False), lambda:change(True))
                return
            i.work.countdown(value)
        elif key == 'focus':
            i.set_quiet(not i.quiet)
        elif key == 'copy':
            QtGui.QGuiApplication.clipboard().setText(value)
        elif key == 'volume':
            ctx.pages['ctl']._set_vol(value/100.)
        elif key == 'mute':
            ctx.audio.toggle_mute()
        elif key == 'brightness':
            if not ctx.pages['ctl'].bri.isEnabled():
                self.hint.setText('当前没有可写的显示器')
                return
            ctx.brightness.set(None, value)
        elif key == 'note':
            ctx.stash.add_note(value)
        elif key == 'translate':
            ctx.actions.translate_text(value, True)
            return
        elif key == 'weather':
            page = ctx.pages['weather']
            i.follow('weather')
            for j, name in enumerate(page.chips):
                if value in name:
                    page.select(j)
                    return
            page._start_add()
            page.add_edit.setText(value)
            return
        i.close_finder()


class Today(Page):
    key, glyph, title, height = 'today', G.BELL, '回响', 451

    def __init__(self, ctx):
        super().__init__(ctx)
        self.head = Heading('今日概览', '', button('工作室', lambda:self.island.follow('studio'), G.SLIDERS))
        self.sky = Cape(98)
        self.status = Label('', 15, W.DemiBold)
        self.extra = Label('', 11, level=2, wrap=True)
        self.sky.setLayout(vbox(self.status, self.extra, spacing=3, margins=(17, 8, 95, 8)))
        self.query = LineEdit('搜索事件类型')
        self.query.setMinimumWidth(56)
        self.query.focus_wanted.connect(self.want_focus)
        self.query.textChanged.connect(self.refresh)
        self.filters = Segmented(['全部', '未处理', '已固定', '已处理'])
        self.filters.setMinimumWidth(184)
        self.filters.changed.connect(self.refresh)
        self.list = Stream('回响事件')
        self.list.itemActivated.connect(lambda _:self.act('go'))
        self.note = Label('', 11, level=2)
        self.filtered = []
        self.actions = {key:button(title, lambda k=key:self.act(k)) for key, title in [('go', '打开'), ('pin', '固定'), ('done', '已处理'), ('later', '10 分钟后')]}
        self.list.currentRowChanged.connect(self.selection)
        self.setLayout(vbox(self.head, self.sky, hbox((self.query, 1), self.filters), (self.list, 1), self.note,
                            hbox(*self.actions.values(), spacing=4), spacing=6))

    def selection(self, *_):
        index = self.list.currentRow()
        event = self.filtered[index] if 0 <= index < len(self.filtered) else None
        for b in self.actions.values():
            b.setEnabled(event is not None)
        if event:
            self.actions['pin'].set_text('取消固定' if event.pinned else '固定')
            self.actions['done'].set_text('待处理' if event.done else '已处理')
            self.actions['later'].set_text('取消提醒' if event.remind else '10 分钟后')

    def on_show(self):
        super().on_show()
        self.refresh()

    def refresh(self, *_):
        if not self.active:
            return
        ctx = self.ctx
        i = self.island
        hub = ctx.hub
        timeline = hub.timeline
        self.head.hint.setText(f'{time.strftime("%m 月 %d 日")}    /    {SCENES[hub.scene.current]}')
        weather = ctx.weather.last or {}
        self.sky.conditions = weather.get('icon', '')
        jobs, unread = len(i.work.jobs), sum(ctx.notify.counts.values())
        self.status.setText(f'{jobs} 项任务 · {unread} 条未读' if self.width() < 420 else f'{jobs} 项任务  ·  {unread} 条未读  ·  今日 {timeline.today()} 条动态')
        devices = [f"{x.get('name', '无线设备')} {x['level']}%" for x in ctx.devices.items if x.get('level') is not None]
        info = [f"{weather.get('desc', '')} {weather.get('temp', '—')}°" if weather.get('temp') is not None else '暂无天气', *devices[:2]]
        if ctx.desktop.due:
            info.append(time.strftime('%H:%M 有提醒', time.localtime(ctx.desktop.due[0])))
        self.extra.setText('   /   '.join(info))
        rows = []
        self.filtered = []
        for event in sorted(timeline.events, key=lambda x:not x.pinned):
            names = {'privacy':'隐私活动', 'capture':'取景 · 图片操作', 'stash':'中转站', 'audio':'声音输出', 'mic':'麦克风', 'lyrics':'歌词同步', 'hotfix':'热修复', 'translate':'翻译'}
            title = names.get(event.source) or GROUPS.get(FAMILY.get(event.source, event.source), '本地动态')
            when = time.strftime('%m/%d  %H:%M:%S', time.localtime(event.stamp))
            if self.query.text().strip().casefold() not in (title+when+event.source).casefold():
                continue
            if not (True, not event.done, event.pinned, event.done)[self.filters.index]:
                continue
            self.filtered.append(event)
            rows.append((event.stamp, G.PIN if event.pinned else G.BELL, title, when,
                '稍后提醒' if event.remind else '已处理' if event.done else '待查看', 'success' if event.done else '', None))
        self.list.populate(rows)
        self.selection()
        self.note.setText(f'{len(rows)} 条记录 · 仅保存类别、时间和处理状态' if rows else '还没有匹配的动态')

    def act(self, key):
        n = self.list.currentRow()
        if not 0 <= n < len(self.filtered):
            return
        e = self.filtered[n]
        t = self.ctx.hub.timeline
        if key == 'go':
            if e.page not in self.island.nav.keys():
                self.note.setText('来源页面已隐藏')
                return
            self.island.follow(e.page)
            return
        if key == 'pin':
            e.pinned = not e.pinned
        if key == 'done':
            e.done = not e.done
            e.remind = 0
        if key == 'later':
            e.remind = 0 if e.remind else time.time()+600
            if e.remind:
                e.done = False
        t.dirty = True
        self.refresh()


class Diagnostics(Page):
    key, glyph, title, height = 'health', G.PULSE, '诊断', 420

    def __init__(self, ctx):
        super().__init__(ctx)
        self.head = Heading('运行诊断', '', button('导出脱敏报告', self.export, G.OPEN))
        self.list = Stream('性能与后台服务')
        self.note = Label('', 11, level=2, wrap=True)
        self.clock = QtCore.QTimer(self, interval=1500, timeout=self.refresh)
        self.setLayout(vbox(self.head, (self.list, 1), self.note, hbox(button('重试异常服务', self.retry), button('启动检查', self.check), button('修复自启动', self.repair))))

    def on_show(self):
        super().on_show()
        self.refresh()
        self.clock.start()

    def on_hide(self):
        super().on_hide()
        self.clock.stop()

    def retry(self):
        self.ctx.lifecycle.retry_failed()
        self.refresh()

    def check(self):
        from ... import app
        app._logon_task.cache_clear()
        task = app._logon_task()
        registry = app._registered_autostart()
        enabled = app.autostart_enabled()
        if registry and registry.casefold() != app._autostart_cmd().casefold():
            self.note.setText('检测到注册表中的其他版本启动项 · 请检查启动应用')
        elif task and registry:
            self.note.setText('同时存在登录任务和注册表入口 · 建议只保留一个')
        else:
            self.note.setText(('登录任务' if task else '注册表')+(' · 已开启' if enabled else ' · 未开启'))

    def repair(self):
        if self.confirm('修复自启动', '启用当前目录的登录启动？其他目录的程序文件不会被改动。'):
            from ... import app
            try:
                app.set_autostart(True)
                self.check()
            except (OSError, app.COMError):
                self.note.setText('未能启用启动项，请检查系统权限。')

    def report(self):
        report=self.ctx.hub.metrics.report(Motion.FRAME_MS, self.ctx.lifecycle.snapshot())
        import platform
        m=self.island.compact.media
        report['compatibility']={'system':platform.system(),'release':platform.release(),'qt':QtCore.qVersion(),
            'screens':[dict(width=s.geometry().width(),height=s.geometry().height(),scale=s.devicePixelRatio(),hz=round(s.refreshRate())) for s in QtGui.QGuiApplication.screens()],
            'media':bool(m.get('has_session')),'seek':bool(m.get('can_seek')),'brightness':self.ctx.pages['ctl'].bri.isEnabled(),
            'hotkey_failures':sum(not v for v in self.island.effective_hotkeys.values()),'profile':cfg.get('public.performance')}
        return report

    def refresh(self):
        d = self.report()
        self.head.hint.setText(f"运行 {d['uptime_s']//60} 分钟 · {d['budget_ms']} ms 帧预算")
        rows = []
        for k, title in [('draw', '窗口绘制'), ('frame_intervals', '活动帧间隔')]:
            stats = d[k]
            rows.append((k, G.PULSE, title, '中位 / P95 · 仅活动帧', f"{stats['median_ms']} / {stats['p95_ms']} ms" if stats else '等待采样', 'info', None))
        memory = d['memory_mb']
        cpu = d['process_cpu']
        rows.extend([('heap', G.CPU, '光屿进程', f"CPU {cpu:.2f}%" if cpu is not None else '等待采样', f'{memory[-1]} MB' if memory else '—', '', None), ('frames', G.SPEED, '超过预算 1.5 倍', f"首帧 {d['first_paint_ms']} ms", str(d['over_budget']), '', None)])
        compat=d['compatibility']
        rows.append(('desktop',G.MONITOR,'显示器与快捷键',f"{len(compat['screens'])} 块屏幕 · {compat['hotkey_failures']} 个快捷键未注册",compat['profile'],'',None))
        rows.append(('capabilities',G.MUSIC,'媒体与显示','定位可用' if compat['seek'] else '暂无可定位的媒体','亮度可调' if compat['brightness'] else '亮度不可用','',None))
        for item in d['services']:
            rows.append((item['name'], G.PULSE, item['name'], item['status'], str(item.get('init_ms') or 0)+' ms', 'warning' if item['status'] == 'degraded' else '', None))
        from ...core.start_guard import recovery
        if recovery:
            self.note.setText(recovery)
        self.list.populate(rows)

    def export(self):
        target = choose_file(self, True, '导出诊断数据', 'JSON (*.json)')
        if target:
            try:
                Path(target).write_text(json.dumps(self.report(), ensure_ascii=False, indent=2), encoding='utf8')
                self.note.setText('已导出，不含路径、账户或消息内容。')
            except OSError:
                self.note.setText('写入失败，请更换位置。')
