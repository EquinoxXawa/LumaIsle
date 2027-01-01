"""短时信号：只在显式点击动作时跳转，背景与关闭按钮均只收起。"""
import time
from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import cfg
from ..reading import agent_copy, wrap
from ..anim import Motion, ease_out
from ..aurora import signal_mark
from ..lyric_flow import alpha, pool

from ...services.privacy import friendly_app
from ..horizon import Heading
from ..theme import G, W, theme, ui_font, ui_metrics, icon_font
from ..widgets import Card, IconButton, Label, PillButton, hbox, vbox
from .base import Page


Qt = QtCore.Qt
Rect = QtCore.QRectF


def _duration(seconds):
    minutes, seconds = divmod(max(0, int(seconds)), 60)
    if minutes >= 60:
        return f'{minutes//60} 小时 {minutes%60} 分'
    return f'{minutes} 分 {seconds} 秒' if minutes else f'{seconds} 秒'


class SignalBody(QtWidgets.QWidget):
    """仅可见时刷新。用相同的状态色和图标表达结果或权限活动。"""
    def __init__(self):
        super().__init__()
        self.rows = []
        self.titles, self.paragraph = [], ()
        self.row_height = 62
        self.layout_width = 580
        self.cue = None
        self.result = ''
        self.tone = 'info'
        self.started = 0.
        self.timer = QtCore.QTimer(self, interval=25, timeout=self._tick)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def animated(self):
        return (not Motion.reduced and cfg.get('effects.enabled', True) and cfg.get('effects.alerts', True)
                and cfg.get('effects.level', 2) != 0)

    def present(self, tone, rows, result='', event=None):
        self.cue = event
        self.tone, self.rows, self.result = tone, rows, result
        self.measure(self.layout_width)
        self.setAccessibleName('；'.join([f'{title}，{detail}' for _, title, detail, _ in rows] + [result]))
        self.started = time.monotonic()
        self._tick()

    def measure(self, width):
        self.layout_width = max(120, width)
        self.title_size = 15 if width < 420 else 16
        self.titles = [wrap(title, width-82, 4, self.title_size, W.DemiBold) for _,title,_,_ in self.rows]
        self.row_height = 62+22*max((len(lines)-1 for lines in self.titles),default=0)
        self.paragraph = wrap(self.result,width-38,64)
        return self.row_height*len(self.rows)+(18+21*len(self.paragraph) if self.result else 0)

    def showEvent(self, e):
        self.started = time.monotonic()
        self._tick()

    def hideEvent(self, e):
        self.timer.stop()

    def _tick(self):
        if not self.isVisible():
            return
        self.update()
        if self.animated() and time.monotonic()-self.started < .72:
            self.timer.start(25)
        elif any(row[3] for row in self.rows):
            self.timer.start(1000)
        else:
            self.timer.stop()

    def paintEvent(self, e):
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            r = Rect(self.rect()).adjusted(1,1,-1,-1)
            path = QtGui.QPainterPath()
            path.addRoundedRect(r, 17, 17)
            p.setClipPath(path)
            color = theme.status(self.tone)
            p.fillPath(path, theme.card(1.2))
            pool(p, QtCore.QPointF(16, 0), min(265, r.width()*.78), color, .14)
            p.strokePath(path, QtGui.QPen(alpha(color,.24), 1.4))
            phase = min(1., (time.monotonic()-self.started)/.68) if self.animated() else 1.
            t = ease_out(phase)
            h = self.row_height if self.result else r.height()/max(1,len(self.rows))
            for j, (glyph, title, detail, start) in enumerate(self.rows):
                cy = r.y()+h*(j+.5)
                if j:
                    p.fillRect(Rect(16, cy-h/2, r.width()-32, 1), theme.stroke())
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(alpha(color, .135))
                p.drawEllipse(QtCore.QPointF(33, cy), 18., 18.)
                p.setPen(QtGui.QPen(alpha(color,.63),1.45))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawArc(Rect(15, cy-18, 36, 36), 90*16, -round(t*5760))
                p.setFont(icon_font(17))
                p.setPen(color)
                if self.cue:
                    signal_mark(p,self.cue,QtCore.QPointF(33,cy),phase,color)
                else:
                    if phase < 1.:
                        pool(p,QtCore.QPointF(33,cy),12+20*phase,color,.35*(1.-phase))
                    p.drawText(Rect(15,cy-18,36,36), Qt.AlignmentFlag.AlignCenter, glyph)
                text_width = max(32,int(r.width()-80))
                p.setFont(ui_font(self.title_size,W.DemiBold))
                p.setPen(theme.text())
                lines = self.titles[j]
                top = cy-20-11*(len(lines)-1)
                for n, line in enumerate(lines):
                    p.drawText(Rect(63,top+22*n,text_width,22),Qt.AlignmentFlag.AlignVCenter,line)
                if start:
                    detail += '   ·   '+_duration(time.time()-start)
                p.setFont(ui_font(11,W.Medium))
                p.setPen(color)
                p.drawText(Rect(63,top+22*len(lines)+1,text_width,17), Qt.AlignmentFlag.AlignVCenter,
                           ui_metrics(11,W.Medium).elidedText(detail,Qt.TextElideMode.ElideRight,text_width))
            if self.result:
                p.fillRect(Rect(17,h,r.width()-34,1),theme.stroke())
                p.setFont(ui_font(13,W.Medium))
                p.setPen(theme.text(.94))
                for j, line in enumerate(self.paragraph):
                    p.drawText(Rect(18,h+8+j*21,r.width()-36,21),Qt.AlignmentFlag.AlignVCenter,line)


class NoticePage(Page):
    height = 218
    item_key = None
    target = ''
    action_text = ''
    tone = 'info'
    rich = False

    def __init__(self, ctx):
        super().__init__(ctx)
        close = IconButton(G.CLOSE, 30, 12, '收起这条提醒')
        close.clicked.connect(self.dismiss)
        self.bar = Heading(self.title, '', close)
        if self.rich:
            card = self.body = SignalBody()
        else:
            self.head = Label('', 18, W.DemiBold)
            self.lines = [Label('', 12, level=2, wrap=True) for _ in range(3)]
            card = Card(radius=16)
            card.setLayout(vbox(self.head, *self.lines, spacing=3, margins=(16, 8, 16, 8)))
        self.action = PillButton(self.action_text, G.OPEN, height=29, primary=True)
        self.action.clicked.connect(self.open_target)
        self.foot = Label('', 11, level=2)
        self.actions = hbox((self.foot, 1), self.action, spacing=6)
        self.setLayout(vbox(self.bar, (card, 1), self.actions, spacing=7, margins=(5, 0, 5, 6)))
        theme.changed.connect(self._style)
        self._style()

    def reading_text(self):
        if self.rich:
            return self.body.result or self.body.accessibleName()
        return ' '.join(line.text() for line in self.lines if not line.isHidden())

    def adapt_width(self, width):
        if self.rich:
            # 给滚动条留出余量，长结果由现有页面视口滚动，不裁掉末段。
            self.height = 103+self.body.measure(width-20)
        else:
            self.height = 153+sum(20*len(wrap(line.text(),width-60,5,12)) for line in self.lines if not line.isHidden())

    def _style(self):
        if self.rich:
            self.body.update()
        else:
            self.head.set_color(theme.status(self.tone))
        self.bar.hint.set_color(theme.status(self.tone))

    def present(self, title, subtitle, details, note):
        self.bar.hint.setText(subtitle)
        self.head.setText(title)
        self.foot.setText(note)
        for widget, text in zip(self.lines, details):
            widget.setText(' '.join(str(text).split()))
            widget.setVisible(bool(text))
        for widget in [self.head, *self.lines, self.foot]:
            widget.setToolTip(widget.text())
        self._style()

    def on_show(self):
        super().on_show()
        self.action.setVisible(bool(self.island and self.target in self.island.nav.keys()))

    def open_target(self):
        if self.island and self.target in self.island.nav.keys():
            self.island.follow(self.target, self.item_key)

    def dismiss(self):
        if self.island:
            self.island._finish_notice(self.key)

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.dismiss()


class PrivacyNoticePage(NoticePage):
    key, glyph, title = 'privacy_notice', G.LIVE, '隐私活动'
    target, action_text, tone = 'settings', '访问记录', 'warning'
    rich = True
    devices = {'mic': ('麦克风', G.LIVE, 'microphone'), 'cam': ('摄像头', '\uE722', 'webcam'),
               'screen': ('屏幕捕获', G.MONITOR, 'graphicsCaptureProgrammatic')}

    def __init__(self, ctx):
        super().__init__(ctx)
        self.permissions = PillButton('系统权限', height=29)
        self.permissions.clicked.connect(self._permissions)
        self.actions.insertWidget(1, self.permissions)
        self._uri = 'ms-settings:privacy'

    def set_items(self, items):
        groups = {}
        for row in items or []:
            key = row.get('kind') or 'other'
            key = 'cam' if key == 'webcam' else key
            groups.setdefault(key, []).append(row)
        rows = []
        for key, group in groups.items():
            device, glyph, _ = self.devices.get(key, ('隐私设备', G.EYE, ''))
            apps = list(dict.fromkeys(friendly_app(row.get('app')) for row in group))
            when = group[0].get('started') if len(group) == 1 else None
            title = f'{device}   ·   {"、".join(apps)}'
            detail = '正在使用'
            if when:
                detail = time.strftime('%H:%M:%S 开始', time.localtime(when))
            elif len(apps) > 1:
                detail = f'{len(apps)} 个应用正在使用'
            rows.append((glyph, title, detail, when))
        self.tone = 'error' if 'cam' in groups or 'screen' in groups else 'warning'
        self.bar.hint.setText(f'{len(groups)} 类设备正在使用' if rows else '使用已结束')
        self.foot.setText('仅监测，未拦截' if rows else '设备已释放')
        self.permissions.setVisible(bool(rows))
        key = next(iter(groups), '')
        suffix = self.devices.get(key, ('','',''))[2] if len(groups)==1 else ''
        self._uri = 'ms-settings:privacy'+('-'+suffix if suffix else '')
        self.body.present(self.tone, rows or [(G.CHECK, '设备已释放', '当前未检测到占用', None)])
        self.set_height(103+self.body.row_height*len(self.body.rows))
        self._style()

    def _permissions(self):
        if QtGui.QDesktopServices.openUrl(QtCore.QUrl(self._uri)):
            self.dismiss()
        else:
            self.foot.setText('请打开 Windows 隐私设置')

    def open_target(self):
        page = self.ctx.pages['settings']
        page.set_tab(page.tab_index('隐私'))
        super().open_target()
        QtCore.QTimer.singleShot(0, lambda: page._stack.currentWidget().ensureWidgetVisible(page.privacy_history))


class ProxyNoticePage(NoticePage):
    key, glyph, title = 'proxy_notice', G.GLOBE, '网络变化'
    target, action_text = 'net', '查看网络'

    def set_state(self, active, d):
        info = d.get('generic') or d
        proxy = info.get('system_proxy', d.get('sysproxy'))
        endpoint = str(info.get('proxy_server') or '已开启') if proxy else '关闭'
        if proxy and info.get('proxy_listening') is False:
            endpoint += ' · 端口未监听'
        adapters = '、'.join(a.get('name') or '' for a in info.get('tun_adapters') or [] if isinstance(a, dict))
        tun = (adapters or '已接管') if info.get('tun') else '关闭'
        other = f"WinHTTP {'开' if info.get('winhttp') else '关'}   ·   PAC {'开' if info.get('pac') else '关'}"
        if d.get('ok'):
            other += f"   ·   {d.get('mode') or ''}   {d.get('node') or ''}"
        self.present('代理已启用' if active else '代理已关闭', '系统连接',
                     ['系统代理   /   ' + endpoint, 'TUN   /   ' + tun, other], '只读检测，未修改网络')


class MailNoticePage(NoticePage):
    rich, height = True, 208
    key, glyph, title = 'mail_notice', G.MAIL, '邮件提醒'
    tone, target, action_text = 'warning', 'mail_accounts', '管理邮箱'

    @staticmethod
    def webmail_url(account):
        domain = account.rsplit('@', 1)[-1].lower().strip()
        return {'163.com': 'https://mail.163.com/', '126.com': 'https://mail.126.com/',
                'yeah.net': 'https://mail.yeah.net/', 'qq.com': 'https://mail.qq.com/',
                'foxmail.com': 'https://mail.qq.com/', 'gmail.com': 'https://mail.google.com/',
                'outlook.com': 'https://outlook.live.com/mail/', 'hotmail.com': 'https://outlook.live.com/mail/',
                'live.com': 'https://outlook.live.com/mail/', 'icloud.com': 'https://www.icloud.com/mail/'}.get(domain)

    def set_item(self, item):
        account = item.get('account') or ''
        self.url = self.webmail_url(account)
        self.action.set_text('打开网页版' if self.url else self.action_text)
        if self.active:
            self.action.setVisible(bool(self.url or self.island and self.target in self.island.nav.keys()))
        self.bar.hint.setText(f"{item.get('count') or 1} 封新邮件")
        self.foot.setText('只读邮件头，不标记已读')
        self.body.present(self.tone, [(G.MAIL, item.get('from') or '未知发件人', account, None)],
                          ' '.join(str(item.get('subject') or '无主题').split())[:900], event='mail')

    def on_show(self):
        super().on_show()
        if self.url:
            self.action.show()

    def open_target(self):
        if not self.url:
            super().open_target()
        elif QtGui.QDesktopServices.openUrl(QtCore.QUrl(self.url)):
            self.dismiss()
        else:
            self.foot.setText('无法打开浏览器')


class AgentNoticePage(NoticePage):
    key, glyph, title = 'agent_notice', G.CHAT, '任务回执'
    target, action_text = 'agents', '查看结果'
    rich, height = True, 230

    def set_state(self, kind, info):
        from ..workfeed import task_key
        self.item_key = task_key(info)
        need = kind == 'need'
        self.tone = 'warning' if need else 'success'
        provider = info.get('provider') or '本机'
        self.bar.hint.setText(f"{provider}  ·  {'等待你处理' if need else '已完成'}")
        self.action.set_text('查看任务' if need else '查看结果')
        when = info.get('updated') or time.time()
        detail = time.strftime('%H:%M:%S', time.localtime(when))
        if need:
            detail += f"   ·   待处理 {info.get('pending') or 1} 项"
        elif info.get('duration_ms') is not None:
            detail += '   ·   耗时 '+_duration(info['duration_ms']/1000.)
        if info.get('last_turn'):
            detail += f"   ·   第 {info['last_turn']} 轮"
        preview = cfg.get('agents.preview', True)
        title, result = agent_copy(info, need, preview)
        if not preview:
            result = '已隐藏结果预览，可在任务页查看。'
        self.body.present(self.tone, [(G.CHAT if need else G.CHECK, title, detail, None)], result, event='need' if need else 'done')
        self.foot.setText('等待你的操作' if need else '本地结果摘要' if preview else '预览已关闭')
        self._style()
