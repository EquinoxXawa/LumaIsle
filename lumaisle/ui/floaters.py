"""有意触发的桌面操作：窗口分离、拖入和截图操作。无剪贴板内容上传。"""
from __future__ import annotations
import ctypes
from pathlib import Path
import time
from PySide6 import QtCore, QtGui, QtWidgets
from ..core.config import cfg, DATA_DIR
from ..core.bg import run_bg
from ..core.voyage import WIDGETS
from .atmosphere import Living, music_art, paint_plot, weather_layer, label, R, V, Qt
from .theme import G, W, theme
from .lyric_flow import pool, alpha
from .signal_flow import protected
from .anim import Motion
from .glass import exclude_from_capture


class Floating(Living):

    def __init__(self, hub, key):
        super().__init__()
        self.hub = hub
        self.key = key
        self.origin = None
        self.moved = False
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(WIDGETS[key])
        self.setFixedSize(398 if key == 'lyrics' else 294, 110 if key == 'sys' else 90)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setToolTip('拖回光屿收纳 · 单击查看 · 右键关闭')
        self.fade = QtCore.QPropertyAnimation(self, b'windowOpacity', self)
        self.fade.setDuration(210)
        self.fade.setStartValue(0.)
        self.fade.setEndValue(1.)

    def showEvent(self, e):
        super().showEvent(e)
        exclude_from_capture(int(self.winId()), not self.hub.i.capture_visible())
        if not Motion.reduced:
            self.fade.start()

    def closeEvent(self, e):
        self.beat.stop()
        self.hub.widgets.pop(self.key, None)
        super().closeEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.RightButton:
            self.close()
            return
        self.origin = e.globalPosition().toPoint()-self.pos()
        self.moved = False

    def mouseMoveEvent(self, e):
        if self.origin is not None:
            pos = e.globalPosition().toPoint()-self.origin
            if self.moved or (pos-self.pos()).manhattanLength() > 5:
                self.moved = True
                self.move(pos)

    def mouseReleaseEvent(self, e):
        if self.origin is None:
            return
        self.origin = None
        i = self.hub.i
        if i._inside(e.globalPosition().toPoint()):
            self.close()
            return
        if not self.moved:
            i.follow('home', 'tasks') if self.key == 'timer' else i.follow(self.key)

    def paintEvent(self, e):
        i = self.hub.i
        c = i.compact
        w, h = self.width(), self.height()
        key = self.key
        t = self.spin(c.fx.level > 0 and not c.fx.saving() and (key == 'music' and c.playing() and cfg.get('hub.player') != 'pure' or key == 'weather' and cfg.get('hub.environment', True) and c.fx.on('weather')))
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            r = R(self.rect()).adjusted(2, 2, -2, -2)
            path = QtGui.QPainterPath()
            path.addRoundedRect(r, 22, 22)
            p.fillPath(path, alpha(theme.tint(), .97))
            p.strokePath(path, QtGui.QPen(theme.rim_top(), 1))
            p.setClipPath(path)
            pool(p, V(w*.86, h), w*.72, theme.accent, .13)
            if key == 'music':
                music_art(p, R(15, 15, 60, 60), c, t, cfg.get('hub.player'))
                title = c.media.get('title') or '未在播放'
                detail = c.media.get('artist') or '点击打开播放器'
                x = 90
            elif key == 'lyrics':
                _, line, tr = c.lyric_now()
                title = line or c.media.get('title') or '等待播放'
                detail = (tr if c.lyric_translation else '') or c.media.get('artist') or '桌面歌词'
                x = 18
            elif key == 'weather':
                weather_layer(p, r, c.weather_code, t)
                d = self.hub.ctx.weather.last or {}
                title = str(d.get('name') or '天气')+'  '+str(d.get('temp', '—'))+'°'
                detail = d.get('desc') or '打开天气查看'
                x = 18
            elif key == 'agents':
                jobs = [j for j in i.work.jobs if j.page == 'agents']
                title = f'Agent  /  {len(jobs)} 项任务'
                detail = jobs[0].title if jobs and cfg.get('agents.preview', True) and not protected(c.privacy) else '无进行中任务' if not jobs else '内容已保护'
                x = 18
            elif key == 'timer':
                title = next((j.chip for j in i.work.jobs if j.page == 'home'), '未计时')
                detail = '已暂停' if i.work.paused else '倒计时'
                x = 18
            else:
                title = '系统脉冲'
                x = 18
                def pct(key):
                    v=c.monitor.get(key)
                    return f'{v:.1f}%' if isinstance(v,(int,float)) else '—'
                detail = f"CPU {pct('cpu')}   /   内存 {pct('mem_pct')}"
                paint_plot(p, R(18, 66, w-36, 32), c.monitor.get('history', {}).get('cpu', [])[-60:], theme.accent_text())
            label(p, R(x, 16, w-x-14, 29), title, 17, None, W.DemiBold)
            label(p, R(x, 45, w-x-14, 22), detail, 12, theme.text2())
            f = i.work.timer_fraction() if key == 'timer' else c.media_pos()/c.media['duration'] if key in ('music', 'lyrics') and c.media.get('duration') else 0
            if f:
                p.fillRect(R(x, h-12, (w-x-20)*min(1, max(0, f)), 2), theme.accent_text())


class ChoicePanel(QtWidgets.QDialog):

    def paintEvent(self, event):
        with QtGui.QPainter(self) as p:
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            r = R(self.rect()).adjusted(1, 1, -1, -1)
            path = QtGui.QPainterPath()
            path.addRoundedRect(r, 20, 20)
            p.fillPath(path, alpha(theme.tint(), .99))
            p.setClipPath(path)
            pool(p, V(28, 8), 170, theme.accent, .18)
            pool(p, r.bottomRight(), 160, QtGui.QColor(theme.pal['glow']), .14)
            p.strokePath(path, QtGui.QPen(theme.rim_top(), 1))


def offer(i, act, seconds):
    """正常收起态使用潮讯；面板打开时在原位询问，不折叠或打断当前页面。"""
    from .signal_flow import Badge
    from .widgets import animate_popup, hbox, vbox, Label, PillButton
    if protected(i.compact.privacy) or i._fs_hidden:
        return
    if i.orbit.available(i) and not i.quiet and not i.scene_silent and cfg.get('signals.enabled', True) and cfg.get('orbit.'+act['orbit'], True) and cfg.get('signals.'+('controls' if act['orbit'] == 'capture' else 'tools'), True):
        i.activity(act, seconds)
        return
    hub = i.hub
    if getattr(hub, 'prompt', None):
        hub.prompt.close()
    dialog = ChoicePanel(i, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
    dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    dialog.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    animate_popup(dialog)
    dialog.badge = Badge(act['glyph'], act['title'], '', ('clip', None), source=act['orbit'], actions=act['actions'], payload=act['payload'])
    dialog.caption = Label(act['body'], 12, level=2)
    dialog.buttons = []

    def run(key):
        if protected(i.compact.privacy) or hub.prompt is not dialog:
            return
        i._action_ticket += 1
        for button in dialog.buttons:
            button.setEnabled(False)
        dialog.caption.setText('处理中…')
        dialog.timeout.start(35000)
        i.signal_action.emit(key, dialog.badge)
    for name, key in act['actions']:
        glyph = {'ocr':G.SEARCH, 'keep_image':G.CLIP, 'keep':G.CLIP, 'copy_image':G.IMAGE, 'paths':G.OPEN, 'translate':G.TRANSLATE, 'note':G.CLIP, 'qr':G.APPS, 'lrc':G.MUSIC}.get(key, '')
        b = PillButton(name, glyph, height=32, primary=not dialog.buttons)
        b.clicked.connect(lambda k=key:run(k))
        dialog.buttons.append(b)
    close = PillButton('关闭', height=26)
    close.clicked.connect(dialog.close)
    dialog.setLayout(vbox(hbox(Label(act['title'], 15, W.DemiBold), None, close), dialog.caption, hbox(*dialog.buttons), margins=(16, 12, 16, 14)))

    def release():
        if hub.prompt is dialog:
            hub.prompt = None
    dialog.finished.connect(release)
    hub.prompt = dialog
    dialog.timeout = QtCore.QTimer(dialog, singleShot=True, timeout=dialog.close)
    dialog.timeout.start(11000)
    dialog.setFixedWidth(352)
    dialog.adjustSize()
    area = i.scr.availableGeometry()
    center = i.mapToGlobal(i.body.center().toPoint())
    bottom = i.mapToGlobal(i.body.bottomLeft().toPoint()).y()+6
    y = bottom if bottom+dialog.height() < area.bottom() else i.mapToGlobal(i.body.topLeft().toPoint()).y()-dialog.height()-6
    dialog.move(max(area.left(), min(area.right()-dialog.width(), center.x()-dialog.width()//2)), max(area.top(), y))
    dialog.show()
    exclude_from_capture(int(dialog.winId()), True)
    hub.record(act['orbit'], 'clip')


def image_actions(island, path, body, image=None):
    if protected(island.compact.privacy):
        return
    offer(island, dict(orbit='capture', title='图片操作', glyph=G.IMAGE, body=body, sub='如何处理这张图片？',
                         payload=path, image=image, target='clip', actions=(('识别文字', 'ocr'), ('暂存', 'keep_image'), ('复制图片', 'copy_image'))), 6.)


def image_command(island, action, badge):
    ticket = island._action_ticket

    def current():
        return island.action_current(badge) and island._action_ticket == ticket and not protected(island.compact.privacy)

    def report(ok, title, reason):
        island._action_result(badge, action, ticket, ok, title, reason)
    if not current():
        return

    def read_image():
        if isinstance(badge.payload, QtGui.QImage):
            return badge.payload
        path = Path(badge.payload)
        if path.suffix.lower() not in ('.jpg', '.jpeg', '.png', '.bmp', '.webp') or path.stat().st_size > 48*1024**2:
            raise ValueError
        reader = QtGui.QImageReader(str(path))
        size = reader.size()
        if not size.isValid() or size.width()*size.height() > 32_000_000:
            raise ValueError
        result = reader.read()
        if result.isNull():
            raise ValueError
        return result
    if action == 'keep_image':
        from uuid import uuid4

        def keep():
            target = DATA_DIR/'kept'
            target.mkdir(exist_ok=True)
            dest = target/(uuid4().hex+'.png')
            if not read_image().save(str(dest), 'PNG'):
                raise OSError
            return str(dest)

        def kept(dest):
            ctx = island.hub.ctx
            ctx.stash.add_files([dest])
            report(True, '已暂存', '')
        run_bg(keep, on_done=kept, on_error=lambda _:report(False, '', '图片已失效，请重新截图。'))
    else:
        from ..services.local_ocr import recognize
        seq = ctypes.windll.user32.GetClipboardSequenceNumber()

        def done(text):
            if not current():
                return
            if not text:
                report(False, '', '未识别到文字。')
                return
            if seq != ctypes.windll.user32.GetClipboardSequenceNumber():
                report(False, '', '剪贴板已变化，未覆盖。')
                return
            cb = QtGui.QGuiApplication.clipboard()
            cb.setText(text)
            report(cb.text() == text, '已复制', '剪贴板暂不可用。')

        def scan():
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as folder:
                source = Path(folder)/'capture.png'
                if not read_image().save(str(source), 'PNG'):
                    raise OSError
                return recognize(source, folder)
        run_bg(scan, on_done=done, on_error=lambda _:report(False, '', '请检查图片或系统 OCR 语言包。'))


def dropped(i, mime):
    if protected(i.compact.privacy):
        return False
    urls = mime.urls() if mime.hasUrls() else []
    paths = [u.toLocalFile() for u in urls if u.isLocalFile() and not u.host()]
    if len(paths) > 40 or any(not Path(p).is_absolute() or p.startswith(('\\', '//')) for p in paths):
        return False
    if paths:
        if len(paths) == 1 and Path(paths[0]).suffix.lower() in ('.png', '.jpg', '.jpeg', '.bmp', '.webp'):
            image_actions(i, paths[0], '已拖入图片 · 选择操作')
            return True
        actions = (('暂存文件', 'keep'), ('复制路径', 'paths'))
        if len(paths) == 1 and paths[0].lower().endswith(('.lrc', '.yrc', '.ttml', '.vtt', '.srt')):
            actions += (('绑定歌词', 'lrc'),)
        offer(i, dict(orbit='stash', glyph=G.CLIP, title='文件操作', body=f'{len(paths)} 项 · '+Path(paths[0]).name,
                        target='clip', item='files', actions=actions, payload=tuple(paths)), 6.)
        return True
    if urls:
        return False
    if mime.hasImage():
        data = mime.imageData()
        im = data.toImage() if isinstance(data, QtGui.QPixmap) else QtGui.QImage(data)
        if im.isNull():
            return False
        if im.width()*im.height() > 16_000_000:
            return False
        image_actions(i, im, '已拖入图片 · 选择操作')
        return True
    if mime.hasText() and mime.text().strip():
        text = mime.text().strip()
        if len(text) > 4000:
            return False
        actions = (('存为笔记', 'note'), ('翻译', 'translate'))
        if len(text.encode()) <= 105:
            actions += (('二维码', 'qr'),)
        offer(i, dict(orbit='stash', glyph=G.CLIP, title='文字操作', body=f'已接收 {len(text)} 字，选择操作', target='clip', actions=actions, payload=text), 6.)
        return True
    return False
