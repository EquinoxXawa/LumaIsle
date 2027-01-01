"""布局、主题、规则、组件和首次引导。仅允许白名单主题字段。"""
from __future__ import annotations
import json, re
from pathlib import Path
from PySide6 import QtCore, QtWidgets, QtGui
from .portal import button, combo, choose_file
from .base import Page
from ..theme import G, W, theme, THEME_NAMES, PALETTES, _palette, relative_luminance, ui_font
from ..widgets import Label, LineEdit, Segmented, ToggleSwitch, ScrollArea, Card, hbox, vbox
from ..horizon import Cape
from ..anim import Motion
from ...core.config import cfg
from ...core.voyage import ordered, CARDS, HOME, PERSONAS, SCENES, TRIGGERS, WIDGETS, match

Qt = QtCore.Qt
FIELDS = {'base':'玻璃', 'deep':'阴影', 'accent':'强调', 'glow':'环境光', 'text':'正文', 'pet':'小脸', 'lyric':'歌词', 'notify':'通知'}
START = {'base':'#183047', 'deep':'#0c1526', 'accent':'#78e3d0', 'glow':'#74a0ff', 'text':'#f3f8ff', 'pet':'#f3f8ff', 'lyric':'#92eee1', 'notify':'#87deff', 'radius':26, 'opacity':94, 'font':'', 'motion':2}


def skin(raw):
    if not isinstance(raw, dict) or set(raw) != set(START):
        raise ValueError('主题字段不完整或包含未许可的字段')
    for key in FIELDS:
        if not isinstance(raw[key], str) or not re.fullmatch('#[0-9a-fA-F]{6}', raw[key]):
            raise ValueError('需要六位十六进制颜色')
    for key, a, b in [('radius', 12, 34), ('opacity', 35, 100), ('motion', 0, 2)]:
        if type(raw[key]) is not int or not a <= raw[key] <= b:
            raise ValueError('主题数值超出允许范围')
    if not isinstance(raw['font'], str) or len(raw['font']) > 64 or any(ord(c) < 32 for c in raw['font']):
        raise ValueError('字体名称无效')
    ink = relative_luminance(QtGui.QColor(raw['text']))
    for k in ('base', 'deep'):
        bg = relative_luminance(QtGui.QColor(raw[k]))
        if (max(ink, bg)+.05)/(min(ink, bg)+.05) < 4.5:
            raise ValueError('正文与背景对比度不足 4.5，请调整颜色')
    return dict(raw)


def install_skin(raw):
    from .. import theme as mod
    from .. import lyric_flow
    d = skin(raw)
    dark = relative_luminance(QtGui.QColor(d['base'])) < .25
    PALETTES['atelier'] = _palette(dark, d['base'], d['deep'], d['accent'], d['glow'], d['text'])
    if not any(key == 'atelier' for key, _ in THEME_NAMES):
        THEME_NAMES.append(('atelier', '我的光屿'))
    mod.custom = d
    mod._ui_font_cached.cache_clear()
    mod.ui_metrics.cache_clear()
    for key in ('width', '_timeline'):
        fn = getattr(lyric_flow, key, None)
        if hasattr(fn, 'cache_clear'):
            fn.cache_clear()


def row(title, *controls):
    w = QtWidgets.QWidget()
    w.setLayout(hbox(Label(title, 12, W.Medium), None, *controls, spacing=7, margins=(8, 3, 6, 3)))
    return w


def toggle(key, title, default=False):
    b = ToggleSwitch(title)
    b.setChecked(bool(cfg.get('hub.'+key, default)))
    b.clicked.connect(lambda v:cfg.set('hub.'+key, bool(v)))
    return row(title, b)


def group(*rows):
    w = ScrollArea()
    w.inner.setLayout(vbox(*rows, None, spacing=7, margins=(2, 2, 5, 2)))
    return w


class Studio(Page):
    key, glyph, title, height = 'studio', G.SLIDERS, '工作室', 480

    def __init__(self, ctx):
        super().__init__(ctx)
        self.note = Label('调整后立即预览，主题需手动保存。', 11, level=2)
        self.tabs = Segmented(['主页', '主题', '场景', '组件', '偏好'])
        self.tabs.setMinimumWidth(0)
        self.stack = QtWidgets.QStackedWidget()
        self.tabs.changed.connect(self.stack.setCurrentIndex)
        self.undo = []
        self.draft = {**START, **(cfg.get('hub.custom_theme') or {})}
        try:
            self.draft = skin(self.draft)
        except ValueError:
            self.draft = START.copy()
        for make in (self.layout_tab, self.theme_tab, self.rules_tab, self.widgets_tab, self.options_tab):
            self.stack.addWidget(make())
        self.setLayout(vbox(self.tabs, (self.stack, 1), self.note, spacing=6))

    def visit_item(self, key):
        if type(key) is int and 0 <= key < 5:
            self.tabs.set_index(key)
            self.stack.setCurrentIndex(key)

    def on_show(self):
        super().on_show()
        self.order_list()
        self.rules_list()
        self.update_skin()

    def layout_tab(self):
        self.preset = combo(zip(HOME, ['陪伴', '开发', '沉浸', '效率']), '主页预设')
        self.preset.setCurrentIndex(max(0, self.preset.findData(cfg.get('hub.layout'))))
        self.cols = combo([(2, '双列'), (1, '单列')], '布局列数')
        self.cols.setCurrentIndex(int(cfg.get('hub.columns') == 1))
        self.cards = QtWidgets.QListWidget()
        self.cards.setFixedHeight(222)
        self.cards.setAccessibleName('主页排序，拖动或用按钮排列')
        self.cards.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.InternalMove)
        self.cards.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.cards.model().rowsMoved.connect(lambda *_:self.save_order())
        self.cards.setStyleSheet('QListWidget{background:transparent;border:0} QListWidget::item{height:32px;border-radius:8px;padding-left:12px} QListWidget::item:selected{background:rgba(100,176,194,0.22)}')
        self.cols.activated.connect(lambda _:self.save_order())
        self.preset.activated.connect(lambda _:self.use_preset())
        return group(row('主页预设', self.preset, self.cols, button('恢复默认', self.restore)), self.cards,
          hbox(*(button(t, lambda n=k:self.modify(n)) for t, k in [('上移', -1), ('下移', 1), ('大小', 'large'), ('显示 / 隐藏', 'hidden')])),
          row('导航栏', button('调整常驻页面', lambda:self.island.follow('settings', 'pages'))),
          Label('导航栏右键收藏，Shift 拖动排序；小屏自动单列。', 11, level=2))

    def order_list(self):
        self.cards.clear()
        self.cards.setStyleSheet(self.cards.styleSheet().split('/*tone*/')[0]+'/*tone*/QListWidget{color:'+theme.text().name()+'}')
        for key in ordered(cfg.get('hub.order'), HOME.get(cfg.get('hub.layout'), HOME['companion'])):
            name = CARDS[key]
            hidden = key in cfg.get('hub.hidden', [])
            big = key in cfg.get('hub.large', [])
            item = QtWidgets.QListWidgetItem(f'  ≡     {name}      /      '+('隐藏' if hidden else '加大' if big else '标准'), self.cards)
            item.setData(Qt.ItemDataRole.UserRole, key)
        self.cards.setCurrentRow(0)

    def use_preset(self):
        key = self.preset.currentData()
        cfg.set('hub.layout', key, False)
        cfg.set('hub.order', list(HOME[key]), False)
        cfg.set('hub.hidden', {'music':['pulse', 'today'], 'companion':[], 'tools':[], 'work':[]}[key], False)
        cfg.set('hub.large', ['player'] if key == 'music' else [])
        self.order_list()
        self.save_order()

    def restore(self):
        self.preset.setCurrentIndex(0)
        self.cols.setCurrentIndex(0)
        cfg.set('hub.nav', [], False)
        cfg.set('hub.favorites', [], False)
        self.use_preset()

    def save_order(self):
        keys = [self.cards.item(j).data(Qt.ItemDataRole.UserRole) for j in range(self.cards.count())]
        if set(keys) != set(CARDS):
            return
        cfg.set('hub.columns', self.cols.currentData(), False)
        cfg.set('hub.order', keys)
        self.ctx.pages['home'].reflow()
        self.note.setText('布局已保存 · 返回主页查看')

    def modify(self, op):
        j = self.cards.currentRow()
        if j < 0:
            return
        key = self.cards.item(j).data(Qt.ItemDataRole.UserRole)
        if isinstance(op, int):
            n = max(0, min(j+op, self.cards.count()-1))
            self.cards.insertItem(n, self.cards.takeItem(j))
            self.cards.setCurrentRow(n)
        else:
            if op == 'hidden' and key == 'hero' or op == 'large' and key in ('actions', 'launcher'):
                self.note.setText('此模块保留固定布局')
                return
            vals = list(cfg.get('hub.'+op, []))
            vals.remove(key) if key in vals else vals.append(key)
            cfg.set('hub.'+op, vals, False)
            self.order_list()
            self.cards.setCurrentRow(j)
        self.save_order()

    def theme_tab(self):
        self.sample = Cape(76)
        self.sample.setLayout(hbox(Label('岛屿色谱   /   预览', 14, W.DemiBold), None, margins=(16, 0, 0, 0)))
        swatches = []
        self.swatches = {}
        for key, name in FIELDS.items():
            b = QtWidgets.QPushButton(name)
            b.setFixedHeight(33)
            b.clicked.connect(lambda _, k=key:self.color(k))
            self.swatches[key] = b
            swatches.append(b)
        self.radius = QtWidgets.QSpinBox()
        self.radius.setRange(12, 34)
        self.radius.setSuffix(' px')
        self.opacity = QtWidgets.QSpinBox()
        self.opacity.setRange(35, 100)
        self.opacity.setSuffix(' %')
        self.font = combo([(s, s or '默认字体') for s in ['', 'Microsoft YaHei UI', 'Segoe UI', 'DengXian', 'SimHei']], '字体')
        self.level = combo([(0, '静谧'), (1, '灵动'), (2, '沉浸')], '光效强度')
        for s in (self.radius, self.opacity):
            s.setFixedHeight(28)
            s.editingFinished.connect(self.apply_numbers)
        for s in (self.font, self.level):
            s.activated.connect(self.apply_numbers)
        return group(self.sample, hbox(*swatches[:4]), hbox(*swatches[4:]), row('圆角 / 透明度', self.radius, self.opacity, button('预览', self.apply_numbers)), row('字体 / 强度', self.font, self.level),
          hbox(button('撤销', self.revert), button('保存', self.save_skin), button('导入', self.load_skin), button('导出', self.export_skin)),
          Label('只分享颜色与外观，不含路径、账户或脚本。离开本页会撤回未保存的预览。', 11, level=2, wrap=True))

    def apply_numbers(self, *_):
        self.change(dict(radius=self.radius.value(), opacity=self.opacity.value(), font=self.font.currentData(), motion=self.level.currentData()))

    def update_skin(self):
        for k, b in self.swatches.items():
            c = self.draft[k]
            fg = '#0b1625' if relative_luminance(QtGui.QColor(c)) > .24 else '#ffffff'
            b.setStyleSheet(f'QPushButton{{background:{c};color:{fg};border-radius:9px;border:1px solid rgba(127,127,127,.32)}}')
        self.radius.setValue(self.draft['radius'])
        self.opacity.setValue(self.draft['opacity'])
        self.level.setCurrentIndex(self.draft['motion'])
        self.font.setCurrentIndex(max(0, self.font.findData(self.draft['font'])))
        for field in (self.trans_size, self.opacity, self.radius):
            field.setStyleSheet('QSpinBox{color:'+theme.text().name()+';background:'+theme.qss_color(theme.card())+';border-radius:7px;padding:4px 7px;}')
            field.setMinimumWidth(76)
        self.sample._key = None
        self.sample.update()

    def color(self, key):
        self.island.locks.add('dialog')
        try:
            col = QtWidgets.QColorDialog.getColor(QtGui.QColor(self.draft[key]), self, FIELDS[key])
        finally:
            self.island.locks.discard('dialog')
        if col.isValid():
            self.change({key:col.name()})

    def change(self, values):
        try:
            d = skin({**self.draft, **values})
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        self.undo = (self.undo+[self.draft])[-20:]
        self.draft = d
        self.preview()

    def preview(self):
        self.previewing = True
        install_skin(self.draft)
        self.island.compact.fx.level = self.draft['motion']
        theme.set_mode('atelier')
        theme.changed.emit()
        self.update_skin()
        self.note.setText('正在预览 · 保存后生效')

    def revert(self):
        if self.undo:
            self.draft = self.undo.pop()
            self.preview()

    def save_skin(self):
        install_skin(self.draft)
        cfg.set('hub.custom_theme', self.draft.copy(), False)
        cfg.set('island.theme', 'atelier', False)
        cfg.set('island.glass_opacity', self.draft['opacity']/100., False)
        cfg.set('effects.level', self.draft['motion'])
        self.island.compact.fx.reload()
        theme.set_mode('atelier')
        theme.changed.emit()
        self.undo = []
        self.note.setText('已保存到「我的光屿」')

    def on_hide(self):
        if self.undo or theme.mode == 'atelier' or getattr(self, 'previewing', False):
            saved = cfg.get('hub.custom_theme', {})
            if saved:
                try:
                    install_skin(saved)
                except ValueError:
                    pass
            else:
                PALETTES.pop('atelier', None)
                THEME_NAMES[:] = [pair for pair in THEME_NAMES if pair[0] != 'atelier']
            self.previewing = False
            self.island.compact.fx.reload()
            self.ctx.hub.last_scene = None
            theme.set_mode(cfg.get('island.theme'))
            theme.changed.emit()
        super().on_hide()

    def load_skin(self):
        path = choose_file(self, False, '导入纯外观主题', '光屿主题 (*.lumaisle-theme *.json)')
        if path:
            try:
                if Path(path).stat().st_size > 8192:
                    raise ValueError('主题文件过大')
                self.change(skin(json.loads(Path(path).read_text(encoding='utf-8-sig'))))
            except (ValueError, OSError):
                self.note.setText('无效主题或对比度不足，未加载。')

    def export_skin(self):
        path = choose_file(self, True, '导出纯外观主题', '光屿主题 (*.lumaisle-theme *.json)')
        if path:
            if not Path(path).suffix:
                path+='.lumaisle-theme'
                if Path(path).exists():
                    self.note.setText('目标文件已存在，请另选名称。');return
            try:
                Path(path).write_text(json.dumps(skin(self.draft), ensure_ascii=False, indent=2), encoding='utf8')
                self.note.setText('主题已导出')
            except (ValueError, OSError):
                self.note.setText('导出失败')

    def rules_tab(self):
        self.scene = combo([('', '跟随自动规则'), *SCENES.items()], '手动场景')
        self.scene.setCurrentIndex(max(0, self.scene.findData(cfg.get('hub.scene'))))
        self.scene.activated.connect(lambda _:cfg.set('hub.scene', self.scene.currentData()))
        self.trigger = combo(TRIGGERS.items(), '条件')
        self.dest = combo(SCENES.items(), '执行场景')
        self.condition = LineEdit('应用.exe 或 23-7')
        self.condition.focus_wanted.connect(self.want_focus)
        self.rules = QtWidgets.QListWidget()
        self.rules.setFixedHeight(145)
        self.rules.setAccessibleName('场景优先级')
        return group(row('手动覆盖', self.scene), toggle('automatic', '启用自动场景 · 关掉后恢复日常'),
            hbox(self.trigger, (self.condition, 1), self.dest, button('添加', self.add_rule)), self.rules,
            hbox(button('上移', lambda:self.rule_action(-1)), button('下移', lambda:self.rule_action(1)), button('移除', lambda:self.rule_action(0)), button('试算', self.try_scene)),
            Label('从上到下首条命中生效，普通场景稳定 2 秒才切换。手动覆盖优先。会议保护不替代系统权限。', 11, level=2, wrap=True))

    def rules_list(self):
        self.rules.clear()
        self.rules.setStyleSheet('QListWidget{background:transparent;border:none;color:'+theme.text().name()+'} QListWidget::item{height:30px} QListWidget::item:selected{background:rgba(80,160,190,.3)}')
        for r in cfg.get('hub.rules', []):
            self.rules.addItem(f"{TRIGGERS.get(r['when'], '条件')} {r.get('value', '')}   →   {SCENES[r['scene']]}")

    def add_rule(self):
        val = self.condition.text().strip()
        kind = self.trigger.currentData()
        rules = list(cfg.get('hub.rules', []))
        if kind == 'app' and not re.fullmatch(r'[^/\\:]{1,80}\.exe', val, re.I) or kind == 'night' and not re.fullmatch(r'(?:[01]?\d|2[0-3])-(?:[01]?\d|2[0-3])', val):
            self.note.setText('请输入程序文件名或 24 小时区间（示例 23-7）')
            return
        val = val if kind in ('app', 'night') else ''
        if kind == 'night' and len(set(map(int, val.split('-')))) == 1:
            self.note.setText('开始时间和结束时间不能相同')
            return
        if any(x['when'] == kind and str(x.get('value', '')).casefold() == val.casefold() for x in rules):
            self.note.setText('已有相同条件，请调整顺序或移除后重新添加')
            return
        cfg.set('hub.rules', rules+[dict(when=kind, scene=self.dest.currentData(), value=val)])
        self.rules_list()

    def rule_action(self, d):
        j = self.rules.currentRow()
        rules = list(cfg.get('hub.rules', []))
        if j < 0:
            return
        v = rules.pop(j)
        idx = max(0, min(len(rules), j+d))
        if d:
            rules.insert(idx, v)
        cfg.set('hub.rules', rules)
        self.rules_list()
        self.rules.setCurrentRow(idx)

    def try_scene(self):
        c = self.ctx.hub.context()
        hits = [r for r in cfg.get('hub.rules', []) if match(r, c)]
        self.note.setText(f'当前命中 {len(hits)} 条 · 首选 '+(SCENES[hits[0]['scene']] if hits else '日常'))

    def widgets_tab(self):
        return group(Label('拖出播放器封面或点击下方按钮。拖回主岛可收回，右键关闭。', 12, level=2, wrap=True),
           *(row(name, button('显示 / 收回', lambda key=k:self.ctx.hub.detach(key), G.OPEN)) for k, name in WIDGETS.items()),
           button('收回全部', lambda:self.ctx.hub.close_widgets()))

    def options_tab(self):
        persona = combo(PERSONAS.items(), '小脸性格')
        persona.setCurrentIndex(max(0, persona.findData(cfg.get('hub.persona'))))
        persona.activated.connect(lambda _:cfg.set('hub.persona', persona.currentData()))
        keep = combo([(0, '仅本次运行'), (1, '一天'), (3, '三天'), (7, '一周')], '历史保留')
        keep.setCurrentIndex(max(0, keep.findData(cfg.get('hub.days'))))
        keep.activated.connect(lambda _:self.ctx.hub.retention(keep.currentData()))
        self.trans_size = QtWidgets.QSpinBox()
        self.trans_size.setRange(8, 24)
        self.trans_size.setSpecialValueText('自动')
        self.trans_size.setValue(cfg.get('hub.translation_px', 0) or 8)
        self.trans_size.valueChanged.connect(lambda n:(cfg.set('hub.translation_px', n if n > 8 else 0), self.island.compact._sync_lyric_width()))
        return group(row('功能与权限',button('模块中心',lambda:self.island.follow('modules'),G.SLIDERS)),row('小脸性格', persona), toggle('environment', '昼夜与天气联动', True), toggle('labels', '导航显示当前页面名', True),
          toggle('overview', '每日首次打开今日概览'), toggle('capture_prompt', '截图后询问图片操作', True), toggle('image_prompt', '其他剪贴板图片也询问'), toggle('clip_search', '允许光寻检索剪贴板'),
          toggle('swap', '翻译在上、原文在下'), row('翻译字号 · 原文字号在歌词设置内', self.trans_size), row('回响 · 元数据保留', keep, button('清空', self.clear_history)),
          row('维护', button('运行诊断', lambda:self.island.follow('health')), button('重看引导', lambda:self.island.follow('welcome'))))

    def clear_history(self):
        if self.confirm('清空回响', '只清除时间线元数据，不删除源文件或原消息。'):
            t = self.ctx.hub.timeline
            t.events = []
            t.dirty = True
            t.flush()
            self.note.setText('已清空回响')
