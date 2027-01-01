# -*- coding: utf-8 -*-
"""剪贴板历史与日语翻译。"""
from __future__ import annotations

import os
import time

from PySide6 import QtCore, QtGui, QtWidgets

from ...core.config import cfg
from ..anim import clamp
from ..theme import G, W, icon_font, theme, ui_font
from ..widgets import (Segmented, Card, Hoverable, IconButton, Label, LineEdit, PillButton, ScrollArea, TextEdit, Themed,
                       hbox, painter, vbox)
from ..horizon import Stream
from .base import Page

Qt = QtCore.Qt


class ClipboardPage(Page):
    """用一条本地时间流承接文本和图片；暂存、笔记不混入历史搜索。"""
    key, glyph, title, height = "clip", G.CLIP, "剪贴板", 368

    def __init__(self, ctx):
        super().__init__(ctx)
        self._tab = 0
        self._items = []
        self.tabs = Segmented(["剪贴板", "文件暂存", "中转箱"], height=32)
        self.tabs.setMinimumWidth(180)
        self.tabs.changed.connect(self._switch)
        self.clear_btn = PillButton("清空", G.TRASH, height=28)
        self.clear_btn.clicked.connect(self._clear_active)
        self.search = LineEdit("搜索已复制的文字")
        self.search.setClearButtonEnabled(True)
        self.search.focus_wanted.connect(self.want_focus)
        self.search.textChanged.connect(lambda *_: self.refresh(reset=True))
        self.types = Segmented(["全部", "文字", "图片", "置顶"])
        self.types.setMinimumWidth(180)
        self.types.changed.connect(lambda *_: self.refresh(reset=True))
        self.feed = Stream("剪贴板历史，单击或按回车复制")
        self.feed.currentRowChanged.connect(self._selection)
        self.feed.itemClicked.connect(self._copy)
        self.feed.installEventFilter(self)
        self.empty = Label("", 13, level=2, wrap=True, align=Qt.AlignmentFlag.AlignCenter)
        self.pin = PillButton("置顶", G.PIN, height=28)
        self.delete = PillButton("删除", G.TRASH, height=28)
        self.convert = PillButton('二维码',G.IMAGE,height=28)
        self.convert.clicked.connect(self._convert)
        self.pin.clicked.connect(self._pin)
        self.delete.clicked.connect(self._remove)
        self.feedback = Label("", 11, level=2)
        self._reset = QtCore.QTimer(self, singleShot=True, interval=1800, timeout=self._hint)
        self._filters = hbox((self.search, 1), (self.types, 1))
        clips = QtWidgets.QWidget()
        clips.setLayout(vbox(self._filters, (self.feed, 1), (self.empty, 1),
                             hbox((self.feedback, 1),self.convert,self.pin,self.delete)))
        self.stack = QtWidgets.QStackedWidget()
        self.file_panel = FileStashPanel(ctx)
        self.inbox_panel = InboxPanel(ctx)
        self.inbox_panel.input.focus_wanted.connect(self.want_focus)
        for panel in (clips, self.file_panel, self.inbox_panel):
            self.stack.addWidget(panel)
        self.setLayout(vbox(hbox((self.tabs, 1), self.clear_btn), (self.stack, 1), margins=(4, 2, 4, 4)))
        ctx.clipboard.changed.connect(self._changed)
        ctx.stash.changed.connect(self._update_clear)

    def adapt_width(self, width):
        self._filters.setDirection(QtWidgets.QBoxLayout.Direction.TopToBottom if width < 460
                                   else QtWidgets.QBoxLayout.Direction.LeftToRight)

    def visit_item(self,key):
        self.tabs.set_index({'files':1,'notes':2}.get(key,0))
        self._switch(self.tabs.index)

    def _switch(self, index):
        self._tab = index
        self.stack.setCurrentIndex(index)
        self.refresh()

    def _update_clear(self):
        if self._tab == 0:
            # 搜索或筛选时不允许误把其它分类的记录一起清空。
            allowed = not self.search.text().strip() and self.types.index == 0 and any(
                not it.get("pinned") for it in self._items)
        else:
            allowed = bool(self.ctx.stash.files if self._tab == 1 else self.ctx.stash.notes)
        self.clear_btn.setEnabled(allowed)

    def _clear_active(self):
        if self._tab == 0:
            message = "清空所有未置顶的剪贴板历史？置顶记录会保留。"
            clear = self.ctx.clipboard.clear
        elif self._tab == 1:
            message = "移除所有暂存文件的引用？不会删除磁盘上的原文件。"
            clear = self.ctx.stash.clear_files
        else:
            message = "清空中转箱的全部文字和待办？此操作无法撤销。"
            clear = self.ctx.stash.clear_notes
        if self.confirm("确认清空", message):
            clear()

    def _changed(self):
        if self.active and self._tab == 0:
            self.refresh()

    def _hint(self):
        self.feedback.setText(f"{len(self._items)} 条  ·  单击复制" if self._items else "")

    def refresh(self, reset=False):
        if self._tab != 0:
            self._update_clear()
            return
        q = self.search.text().casefold().strip()
        group = self.types.index
        self._items = []
        rows = []
        for it in self.ctx.clipboard.items():
            image, pinned = it.get("kind") == "image", bool(it.get("pinned"))
            text = it.get("text") or ""
            if q and q not in text.casefold() or not (True, not image, image, pinned)[group]:
                continue
            self._items.append(it)
            stamp = time.strftime("%m/%d  %H:%M", time.localtime(it.get("time") or 0))
            label = "图片" if image else f"文字  ·  {len(text)} 字"
            rows.append((it["id"], G.IMAGE if image else G.CLIP, "图片" if image else text[:280],
                         ("已置顶   /   " if pinned else "") + label, stamp, "info" if pinned else "", it.get("thumb")))
        self.feed.populate(rows, reset=reset)
        empty = '复制文字或图片后，记录会出现在这里'
        if not cfg.get('access.clipboard') or cfg.get('public.pause'):empty='剪贴板记录未开启 · 请到模块中心授权'
        elif cfg.get('clipboard.session'):empty='仅本次运行 · 复制文字后会出现在这里'
        self.empty.setText("没有匹配记录，试试其他分类或关键词" if q or group else empty)
        self.empty.setVisible(not rows)
        self.feed.setVisible(bool(rows))
        self._selection(self.feed.currentRow())
        self._update_clear()

    def _selected(self):
        j = self.feed.currentRow()
        return self._items[j] if 0 <= j < len(self._items) else None

    def _selection(self, _):
        self._reset.stop()
        self._hint()
        item = self._selected()
        self.convert.setVisible(bool(item))
        self.convert.set_text('识别并复制' if item and item.get('kind')=='image' else '复制二维码')
        self.pin.setVisible(bool(item))
        self.delete.setVisible(bool(item))
        self.pin.set_text("取消置顶" if item and item.get("pinned") else "置顶")

    def _convert(self):
        from ...core.bg import run_bg
        from ...services.local_ocr import recognize
        from ...services.clipboard import CLIPS_DIR
        from ...services.short_qr import render
        item = self._selected()
        if not item:
            return
        def feedback(message):
            self.feedback.setText(message)
            self._reset.start()
            if self.island:
                self.island.activity(dict(orbit='stash',glyph=G.IMAGE,title='剪贴板',body=message,target='clip'),3.)
        if item['kind']=='image':
            self.convert.setEnabled(False)
            self.feedback.setText('正在本地识别…')
            import ctypes
            initial=ctypes.windll.user32.GetClipboardSequenceNumber()
            def done(text):
                self.convert.setEnabled(True)
                if not self.ctx.clipboard.get(item['id']):
                    feedback('原记录已移除，已取消复制')
                elif text is None:
                    feedback('识别失败，请检查系统 OCR 语言包')
                elif not text:
                    feedback('未发现文字')
                elif ctypes.windll.user32.GetClipboardSequenceNumber()!=initial:
                    feedback('剪贴板已变化，未覆盖')
                else:
                    QtWidgets.QApplication.clipboard().setText(text)
                    feedback(f'已识别并复制 {len(text)} 字')
            run_bg(recognize,item.get('image_path') or '',CLIPS_DIR,on_done=done,on_error=lambda _:done(None))
        else:
            try:
                image=render(item.get('text') or '')
            except ValueError as err:
                feedback(str(err))
                return
            QtWidgets.QApplication.clipboard().setImage(image)
            feedback('二维码已复制')

    def _pin(self):
        it = self._selected()
        if it:
            adding = not it.get('pinned')
            self.ctx.clipboard.pin(it["id"], adding)
            if self.island:
                self.island.activity(dict(orbit='stash',glyph=G.PIN,target='clip',title='剪贴板',
                                          body='已置顶' if adding else '已取消置顶'),2.)

    def _remove(self):
        it = self._selected()
        if it and self.confirm("删除记录", "从本机剪贴板历史中移除这条记录？"):
            self.ctx.clipboard.remove(it["id"])

    def eventFilter(self, obj, event):
        if obj is self.feed and event.type() == QtCore.QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
            if self.feed.currentItem() and not event.isAutoRepeat():
                self._copy(self.feed.currentItem())
            return True
        return super().eventFilter(obj, event)

    def _copy(self, item):
        j = self.feed.row(item)
        if 0 <= j < len(self._items):
            ok = self.ctx.clipboard.copy(self._items[j]["id"])
            self.feedback.setText("已复制" if ok else "复制失败，记录不可用")
            self._reset.start()

    def on_show(self):
        super().on_show()
        self.refresh()


class FileDropList(QtWidgets.QListWidget, Themed):
    """支持接收拖入文件，也能把条目拖出到别的应用。"""
    files_dropped = QtCore.Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setDragEnabled(True)
        self.setDragDropMode(QtWidgets.QAbstractItemView.DragDropMode.DragDrop)
        self.setDefaultDropAction(QtCore.Qt.DropAction.CopyAction)
        self.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        theme.changed.connect(self._style)
        self._style()

    def _style(self):
        self.setStyleSheet(
            f"QListWidget{{background:{theme.qss_color(theme.card(0.72))};border:1px solid "
            f"{theme.qss_color(theme.stroke())};border-radius:12px;padding:6px;"
            f"color:{theme.qss_color(theme.text())}}}"
            f"QListWidget::item{{padding:7px 8px;border-radius:8px;color:{theme.qss_color(theme.text())}}}"
            f"QListWidget::item:selected{{background:{theme.qss_color(theme.active_pill())};"
            f"color:{theme.qss_color(theme.pill_text())}}}"
            f"QListWidget::item:hover:!selected{{background:{theme.qss_color(theme.hover())}}}"
        )

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.files_dropped.emit(paths)
            e.acceptProposedAction()
        else:
            super().dropEvent(e)

    def mimeData(self, items):
        md = QtCore.QMimeData()
        urls = []
        for it in items:
            p = it.data(QtCore.Qt.ItemDataRole.UserRole)
            if p and os.path.exists(p):
                urls.append(QtCore.QUrl.fromLocalFile(p))
        md.setUrls(urls)
        return md

    def startDrag(self, actions):
        it = self.currentItem()
        if it is None:
            return
        p = it.data(QtCore.Qt.ItemDataRole.UserRole)
        if not p or not os.path.exists(p):
            return
        md = QtCore.QMimeData()
        md.setUrls([QtCore.QUrl.fromLocalFile(p)])
        drag = QtGui.QDrag(self)
        drag.setMimeData(md)
        drag.exec(QtCore.Qt.DropAction.CopyAction)


class FileStashPanel(QtWidgets.QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.hint = Label("把文件拖到这里暂存；再把列表里的文件拖到微信、邮件或浏览器窗口。", 11.5, level=2, wrap=True)
        self.list = FileDropList()
        self.list.files_dropped.connect(ctx.stash.add_files)
        self.list.itemDoubleClicked.connect(self._open)
        from ...services.file_copy import FileCopy
        self.copy_job = FileCopy(self)
        self.copy_job.progress.connect(self._progress)
        self.copy_job.completed.connect(self._copied)
        self.copy_to = PillButton('复制到…',G.COPY,height=26)
        self.copy_to.clicked.connect(self._choose_target)
        rm = PillButton("移除所选", G.CLOSE, height=26)
        rm.clicked.connect(self._remove)
        self.setLayout(vbox(self.hint, (self.list, 1), hbox(None,self.copy_to,rm), spacing=6))
        ctx.stash.changed.connect(self.reload)
        self.reload()

    def reload(self):
        self.list.clear()
        for p in self.ctx.stash.files:
            name = os.path.basename(p) or p
            it = QtWidgets.QListWidgetItem(f"📄 {name}    ·    {os.path.dirname(p)}")
            it.setToolTip(p)
            it.setData(QtCore.Qt.ItemDataRole.UserRole, p)
            self.list.addItem(it)
        if not self.ctx.stash.files:
            it = QtWidgets.QListWidgetItem("暂无暂存文件，拖入文件即可开始")
            it.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)

    def _choose_target(self):
        item=self.list.currentItem()
        source=item.data(Qt.ItemDataRole.UserRole) if item else None
        if not source:
            self.hint.setText('请先选择要复制的文件。')
            return
        island=self.ctx.island
        if island:
            island.locks.add('dialog')
        try:
            folder=QtWidgets.QFileDialog.getExistingDirectory(self,'复制到此文件夹 · 同名文件不会覆盖')
        finally:
            if island:
                island.locks.discard('dialog')
        if folder and self.copy_job.start(source,folder):
            self.copy_name=os.path.basename(source)
            self.copy_to.setEnabled(False)
            self.hint.setText('正在复制 · '+self.copy_name)
            if island:
                island.collapse()

    def _progress(self,counts):
        from ..widgets import fmt_bytes
        done,total,rate=counts
        status=f'{done/total:.0%} · {fmt_bytes(rate,True)}'
        self.hint.setText('正在复制 · '+status)
        if self.ctx.island and not self.ctx.island.expanded:
            self.ctx.island.activity(dict(glyph=G.COPY,orbit='filecopy',title=status,body=self.copy_name,
                                          target='clip',item='files',gauge=done/total),3.)

    def _copied(self,path,ok,reason):
        self.copy_to.setEnabled(True)
        self.hint.setText(reason)
        island=self.ctx.island
        if island:
            island.orbit.discard('filecopy')
            island.activity(dict(glyph=G.COPY,orbit='stash',title='复制完成' if ok else '未能复制',
                                 tone='success' if ok else 'error',target='clip',item='files',
                                 body=os.path.basename(path)+' · '+reason,payload=path,
                                 actions=(('打开目录','folder'),) if ok else ()),4.)

    def _remove(self):
        it = self.list.currentItem()
        if it is not None:
            p = it.data(QtCore.Qt.ItemDataRole.UserRole)
            if p:
                self.ctx.stash.remove_file(p)

    def _open(self, it):
        p = it.data(QtCore.Qt.ItemDataRole.UserRole)
        if p:
            try:
                os.startfile(p)  # noqa: S606
            except Exception:
                pass


class InboxPanel(QtWidgets.QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.input = TextEdit()
        self.input.setPlaceholderText("输入一段文字、链接或待办，收进工作中转箱…")
        self.input.setFixedHeight(58)
        add = PillButton("收进中转箱", G.ADD, height=28)
        add.clicked.connect(self._add)
        self.hint = Label("点击条目可复制到剪贴板；中转箱内容保存在本地 data/stash.json。", 11, level=3)
        self.list = FileDropList()
        self.list.setDragEnabled(False)
        self.list.itemClicked.connect(self._copy)
        rm = PillButton("移除所选", G.CLOSE, height=26)
        rm.clicked.connect(self._remove)
        self.setLayout(vbox(hbox((self.input, 1), add, spacing=8), self.hint, (self.list, 1), hbox(None, rm), spacing=6))
        ctx.stash.changed.connect(self.reload)
        self.reload()

    def reload(self):
        self.list.clear()
        for n in self.ctx.stash.notes:
            txt = " ".join((n.get("text") or "").split())
            it = QtWidgets.QListWidgetItem(f"{time.strftime('%m-%d %H:%M', time.localtime(n.get('time', 0)))}    {txt}")
            it.setToolTip(n.get("text") or "")
            it.setData(QtCore.Qt.ItemDataRole.UserRole, n.get("id"))
            it.setData(QtCore.Qt.ItemDataRole.UserRole + 1, n.get("text") or "")
            self.list.addItem(it)
        if not self.ctx.stash.notes:
            it = QtWidgets.QListWidgetItem("暂无内容，先收一条试试")
            it.setFlags(QtCore.Qt.ItemFlag.NoItemFlags)
            self.list.addItem(it)

    def _add(self):
        if self.ctx.stash.add_note(self.input.toPlainText()):
            self.input.clear()

    def _copy(self, it):
        txt = it.data(QtCore.Qt.ItemDataRole.UserRole + 1)
        if txt:
            QtGui.QGuiApplication.clipboard().setText(txt)
            if self.ctx.island:
                self.ctx.island.activity({"glyph": G.COPY, "title": "已复制中转内容", "orbit":"stash", "target":"clip", "item":"notes"}, 2.2)

    def _remove(self):
        it = self.list.currentItem()
        if it is not None:
            iid = it.data(QtCore.Qt.ItemDataRole.UserRole)
            if iid:
                self.ctx.stash.remove_note(iid)


class LiveView(QtWidgets.QWidget):
    """实时字幕：日语小字（可点词查词）+ 中文大字，最新的在最下面；正在说的一句（草稿）实时更新。"""
    MAX = 80
    word_clicked = QtCore.Signal(object, dict)      # (Token, 所在字幕行)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.rows: list[dict] = []          # {sid, jp, zh, final}
        self.partial = ""
        self.partial_zh = ""
        self.hint = ""
        self.tokens_fn = None               # text -> list[Token]（学习服务提供）
        self._hits: list[tuple[QtCore.QRectF, object, dict]] = []
        self._hover = None
        self.scroll = 0.0                   # 距离底部（最新一行）的滚动距离，0 = 跟随最新
        self._content_h = 0.0
        self._flow_cache: dict = {}
        self._latest_btn: QtCore.QRectF | None = None
        self.setMouseTracking(True)
        theme.changed.connect(self.update)

    def _find(self, sid):
        for r in reversed(self.rows):
            if r["sid"] == sid:
                return r
        return None

    def _row(self, sid):
        r = self._find(sid)
        if r is not None:
            return r
        r = {"sid": sid, "jp": "", "zh": "", "final": False}
        self.rows.append(r)
        del self.rows[:-self.MAX]
        return r

    def on_segment(self, sid, jp):
        before = self._content_h
        r = self._row(sid)
        r["jp"] = jp
        if not r["zh"] and self.partial_zh:
            r["zh"] = self.partial_zh          # 草稿译文先挂到这一句，等最终译文覆盖
        self.partial, self.partial_zh = "", ""
        self._grow(before)
        self.update()

    def on_live(self, sid, zh):
        r = self._find(sid)
        if r is None:
            self.partial_zh = zh               # 句子还没定稿：译文跟着草稿行显示，不单独成行
        elif not r["final"]:
            r["zh"] = zh
        self.update()

    def on_final(self, sid, zh):
        before = self._content_h
        r = self._row(sid)
        r["zh"], r["final"] = zh, True
        self._grow(before)
        self.update()

    def on_partial(self, jp):
        self.partial = jp
        self.update()

    def clear(self):
        self.rows, self.partial, self.partial_zh = [], "", ""
        self.scroll = 0.0
        self._flow_cache.clear()
        self.update()

    # ---------- 滚动：滚轮上翻看历史；有新内容时停在原处，点「回到最新」或滚到底恢复跟随 ----------
    def _max_scroll(self) -> float:
        return max(0.0, self._content_h - self.height() + 8)

    def wheelEvent(self, e):
        d = e.angleDelta().y() or e.pixelDelta().y()
        if not d:
            e.ignore()
            return
        self.scroll = clamp(self.scroll + d / 120.0 * 52.0, 0.0, self._max_scroll())
        self.update()
        e.accept()

    def _grow(self, before: float):
        """内容变高时：如果正在看历史，就把滚动量加上增量，保持画面不动。"""
        if self.scroll > 0:
            self._measure()
            self.scroll = clamp(self.scroll + (self._content_h - before), 0.0, self._max_scroll())

    # ---------- 日语行：按词排版（可点击） ----------
    def _flow(self, text: str, w: float, fm: QtGui.QFontMetrics, clickable: bool):
        """返回 [(x, line_index, width, Token|None, piece)] 与行数（按文本 / 宽度缓存，分词只做一次）。"""
        key = (text, int(w), clickable)
        hit = self._flow_cache.get(key)
        if hit is not None:
            return hit
        res = self._flow_raw(text, w, fm, clickable)
        if len(self._flow_cache) > 400:
            self._flow_cache.clear()
        self._flow_cache[key] = res
        return res

    def _flow_raw(self, text: str, w: float, fm: QtGui.QFontMetrics, clickable: bool):
        toks = self.tokens_fn(text) if (clickable and self.tokens_fn) else []
        pieces = [(t.surface, t) for t in toks] if toks else [(ch, None) for ch in text]
        out, x, line = [], 0.0, 0
        for piece, tok in pieces:
            pw = fm.horizontalAdvance(piece)
            if x > 0 and x + pw > w:
                x, line = 0.0, line + 1
            out.append((x, line, pw, tok, piece))
            x += pw
        return out, line + 1

    def paintEvent(self, e):
        p = painter(self)
        w = self.width() - 8
        self._measure()
        self.scroll = clamp(self.scroll, 0.0, self._max_scroll())
        y = self.height() - 4 + self.scroll
        fj, fz = ui_font(12.5), ui_font(16, W.Medium)
        fmj, fmz = QtGui.QFontMetrics(fj), QtGui.QFontMetrics(fz)
        lh = fmj.height() + 1
        flags = int(Qt.AlignmentFlag.AlignLeft) | int(Qt.TextFlag.TextWordWrap)
        items = list(self.rows)
        if self.partial or self.partial_zh:
            items.append({"jp": self.partial, "zh": self.partial_zh, "final": False, "draft": True})
        self._hits = []
        if not items:
            p.setFont(ui_font(13))
            p.setPen(theme.text3())
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.hint)
            return
        for it in reversed(items):
            zh = it.get("zh", "")
            hz = fmz.boundingRect(QtCore.QRect(0, 0, w, 10000), flags, zh).height() if zh else 0
            draft = bool(it.get("draft"))
            flow, nlines = self._flow(it.get("jp", ""), w, fmj, not draft)
            hj = nlines * lh
            if y - hz - hj - 2 > self.height():          # 整条都在可见区下方（正在看历史）：跳过
                y -= hz + hj + 2 + 12
                continue
            y -= hz
            if zh:
                p.setFont(fz)
                p.setPen(theme.text(1.0 if it.get("final") else 0.8))
                p.drawText(QtCore.QRect(4, int(y), w, hz), flags, zh)
            y -= hj + 2
            p.setFont(fj)
            for x, line, pw, tok, piece in flow:
                r = QtCore.QRectF(4 + x, y + line * lh, pw, lh)
                hot = tok is not None and tok.clickable and self._hover is not None \
                    and self._hover[0] == it.get("sid") and self._hover[1] == (line, round(x))
                if hot:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(theme.hover())
                    p.drawRoundedRect(r.adjusted(-2, 0, 2, 0), 5, 5)
                p.setPen(theme.text3() if draft else (theme.text() if hot else theme.text2()))
                p.drawText(r, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, piece)
                if tok is not None and tok.clickable and not draft and r.bottom() > 0:
                    self._hits.append((r, tok, it, (line, round(x))))
            y -= 12
            if y < 0:
                break
        # 正在看历史：右下角「回到最新」
        self._latest_btn = None
        if self.scroll > 1:
            f = ui_font(11.5, W.Medium)
            txt = "↓ 回到最新"
            bw = QtGui.QFontMetrics(f).horizontalAdvance(txt) + 22
            br = QtCore.QRectF(self.width() - bw - 6, self.height() - 30, bw, 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.card(1.8))
            p.drawRoundedRect(br, 12, 12)
            p.setFont(f)
            p.setPen(theme.text())
            p.drawText(br, Qt.AlignmentFlag.AlignCenter, txt)
            self._latest_btn = br

    def _measure(self):
        """全部字幕的总高度（用于滚动范围）。"""
        w = self.width() - 8
        fj, fz = ui_font(12.5), ui_font(16, W.Medium)
        fmj, fmz = QtGui.QFontMetrics(fj), QtGui.QFontMetrics(fz)
        lh = fmj.height() + 1
        flags = int(Qt.AlignmentFlag.AlignLeft) | int(Qt.TextFlag.TextWordWrap)
        items = list(self.rows)
        if self.partial or self.partial_zh:
            items.append({"jp": self.partial, "zh": self.partial_zh, "draft": True})
        total = 4.0
        for it in items:
            zh = it.get("zh", "")
            hz = fmz.boundingRect(QtCore.QRect(0, 0, w, 10000), flags, zh).height() if zh else 0
            _, nlines = self._flow(it.get("jp", ""), w, fmj, not it.get("draft"))
            total += hz + nlines * lh + 2 + 12
        self._content_h = total

    def _hit(self, pos):
        for r, tok, row, key in self._hits:
            if r.contains(pos):
                return r, tok, row, key
        return None

    def mouseMoveEvent(self, e):
        h = self._hit(e.position())
        new = (h[2].get("sid"), h[3]) if h else None
        if new != self._hover:
            self._hover = new
            self.setCursor(Qt.CursorShape.PointingHandCursor if h else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, e):
        if self._hover is not None:
            self._hover = None
            self.update()

    def mouseReleaseEvent(self, e):
        if self._latest_btn is not None and self._latest_btn.contains(e.position()):
            self.scroll = 0.0
            self.update()
            return
        h = self._hit(e.position())
        if h and e.button() == Qt.MouseButton.LeftButton:
            self.word_clicked.emit(h[1], h[2])


class LevelBar(QtWidgets.QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.v = 0.0
        self.setFixedSize(46, 8)

    def set_level(self, v):
        self.v = self.v * 0.6 + float(v) * 0.4
        self.update()

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect())
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.track())
        p.drawRoundedRect(r, 4, 4)
        p.setBrush(theme.on_color())
        p.drawRoundedRect(QtCore.QRectF(0, 0, max(8, r.width() * min(1.0, self.v * 1.6)), r.height()), 4, 4)


class WordRow(Hoverable):
    """单词本的一行：单词【读音】 释义；右侧同步状态与删除。"""
    delete_clicked = QtCore.Signal()

    def __init__(self, card, parent=None):
        super().__init__(parent)
        self.card = card
        self.setFixedHeight(50)
        self.setMouseTracking(True)
        self._hot = False

    def _del_rect(self):
        return QtCore.QRectF(self.width() - 32, (self.height() - 26) / 2, 26, 26)

    def mouseMoveEvent(self, e):
        hot = self._del_rect().contains(e.position())
        if hot != self._hot:
            self._hot = hot
            self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self._del_rect().contains(e.position()):
            self.delete_clicked.emit()
            return
        super().mouseReleaseEvent(e)

    def paintEvent(self, e):
        p = painter(self)
        r = QtCore.QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(theme.card(0.7 + 0.8 * self._hover.x))
        p.drawRoundedRect(r, 14, 14)
        c = self.card
        x = r.x() + 14
        p.setFont(ui_font(15, W.DemiBold))
        p.setPen(theme.text())
        fm = QtGui.QFontMetrics(p.font())
        p.drawText(QtCore.QRectF(x, r.y(), 200, r.height()), Qt.AlignmentFlag.AlignVCenter, c.word)
        x += fm.horizontalAdvance(c.word) + 6
        if c.reading and c.reading != c.word:
            p.setFont(ui_font(12))
            p.setPen(theme.on_color())
            rd = f"【{c.reading}】"
            p.drawText(QtCore.QRectF(x, r.y(), 200, r.height()), Qt.AlignmentFlag.AlignVCenter, rd)
            x += QtGui.QFontMetrics(p.font()).horizontalAdvance(rd) + 8
        status = {2: "Anki ✓", 1: "已导出"}.get(c.exported, "待同步")
        p.setFont(ui_font(11))
        sw = QtGui.QFontMetrics(p.font()).horizontalAdvance(status) + 4
        tw = r.right() - 44 - sw - x
        meaning = (c.meaning or "").splitlines()[0] if c.meaning else ""
        p.setFont(ui_font(12.5))
        p.setPen(theme.text2())
        p.drawText(QtCore.QRectF(x, r.y(), max(0, tw), r.height()), Qt.AlignmentFlag.AlignVCenter,
                   QtGui.QFontMetrics(p.font()).elidedText(meaning, Qt.TextElideMode.ElideRight, int(max(0, tw))))
        p.setFont(ui_font(11))
        p.setPen(theme.on_color() if c.exported >= 2 else theme.text3())
        p.drawText(QtCore.QRectF(r.right() - 40 - sw, r.y(), sw, r.height()),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, status)
        if self._hover.x > 0.05:
            dr = self._del_rect()
            if self._hot:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(theme.hover())
                p.drawEllipse(dr)
            p.setFont(icon_font(11))
            p.setPen(theme.text(0.9 if self._hot else 0.45))
            p.drawText(dr, Qt.AlignmentFlag.AlignCenter, G.CLOSE)


class WordbookView(QtWidgets.QWidget):
    """单词本：搜索 / 查新词、同步到 Anki、导出 .apkg、自动同步开关。"""
    def __init__(self, ctx, lookup_cb, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.lookup_cb = lookup_cb
        self.search = LineEdit("搜索单词本 · 回车查词")
        self.search.textChanged.connect(lambda _: self.refresh())
        self.search.returnPressed.connect(lambda: self.lookup_cb(self.search.text().strip(), {}))
        self.sync_btn = PillButton("同步到 Anki", G.REFRESH, height=30, primary=True)
        self.sync_btn.clicked.connect(self._sync)
        self.export_btn = PillButton("导出 .apkg", G.OPEN, height=30)
        self.export_btn.clicked.connect(self._export)
        self.auto_btn = PillButton("", G.CHECK, height=30)
        self.auto_btn.clicked.connect(self._toggle_auto)
        self.count = Label("", 11.5, level=3)
        self.sc = ScrollArea()
        self.list = QtWidgets.QVBoxLayout(self.sc.inner)
        self.list.setContentsMargins(0, 0, 4, 0)
        self.list.setSpacing(6)
        self._toolbar = QtWidgets.QWidget()
        self._action_row = QtWidgets.QHBoxLayout(self._toolbar)
        self._action_row.setContentsMargins(0, 0, 0, 0)
        self._action_row.setSpacing(6)
        self._meta_row = QtWidgets.QHBoxLayout()
        self._meta_row.setContentsMargins(0, 0, 0, 0)
        self._meta_row.setSpacing(6)
        self._meta_host = QtWidgets.QWidget()
        self._meta_host.setLayout(self._meta_row)
        self._meta_host.hide()
        self._compact = False
        self._place_toolbar(False)
        self._root = vbox(hbox((self.search, 1), spacing=6), self._toolbar, self._meta_host,
                          (self.sc, 1), spacing=8)
        self.setLayout(self._root)
        ctx.learn.changed.connect(self._changed)
        self._dirty = True
        self._auto_label()

    def want_focus(self, cb):
        self.search.focus_wanted.connect(cb)

    def _auto_label(self):
        on = bool(cfg.get("learn.auto_sync", False))
        self.auto_btn.set_text("自动同步：开" if on else "自动同步：关")
        self.auto_btn.glyph = G.CHECK if on else G.CLOSE

    def _toggle_auto(self):
        cfg.set("learn.auto_sync", not bool(cfg.get("learn.auto_sync", False)))
        self._auto_label()
        self.ctx.learn.auto_sync()

    def _changed(self):
        self._dirty = True
        if self.isVisible():
            self.refresh()

    def showEvent(self, e):
        if self._dirty:
            self.refresh()

    def refresh(self):
        self._dirty = False
        while self.list.count():
            it = self.list.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        cards = self.ctx.learn.cards(self.search.text().strip())
        for c in cards[:200]:
            row = WordRow(c)
            row.clicked.connect(lambda c=c: self.lookup_cb(c.word, {"sentence": c.sentence, "sentence_zh": c.sentence_zh}))
            row.delete_clicked.connect(lambda cid=c.id: self.ctx.learn.delete([cid]))
            self.list.addWidget(row)
        if not cards:
            empty = QtWidgets.QWidget()
            empty_layout = QtWidgets.QVBoxLayout(empty)
            empty_layout.setContentsMargins(12, 28, 12, 24)
            empty_layout.setSpacing(6)
            empty_layout.addStretch(1)
            empty_layout.addWidget(Label("没有匹配的词" if self.search.text().strip() else "单词本还没有内容", 14, W.DemiBold,
                                         align=Qt.AlignmentFlag.AlignCenter))
            empty_layout.addWidget(Label("按回车查找这个词" if self.search.text().strip() else "实时字幕点词或搜索新词，即可添加。", 11.5,
                                         level=3, align=Qt.AlignmentFlag.AlignCenter, wrap=True))
            empty_layout.addStretch(1)
            empty.setMinimumHeight(140)
            self.list.addWidget(empty)
        self.list.addStretch(1)
        n_new = sum(1 for c in self.ctx.learn.cards() if c.exported < 2)
        self.count.setText(f"{len(cards)} 个词 · 待同步 {n_new}")

    def _place_toolbar(self, compact: bool):
        for layout in (self._action_row, self._meta_row):
            for widget in (self.sync_btn, self.export_btn, self.auto_btn, self.count):
                layout.removeWidget(widget)
        while self._action_row.count():
            item = self._action_row.takeAt(0)
            if item.spacerItem():
                del item
        while self._meta_row.count():
            item = self._meta_row.takeAt(0)
            if item.spacerItem():
                del item
        self._action_row.addWidget(self.sync_btn)
        self._action_row.addWidget(self.export_btn)
        if compact:
            self._action_row.addStretch(1)
            self._meta_row.addWidget(self.auto_btn)
            self._meta_row.addStretch(1)
            self._meta_row.addWidget(self.count)
            self._meta_host.show()
        else:
            self._action_row.addWidget(self.auto_btn)
            self._action_row.addStretch(1)
            self._action_row.addWidget(self.count)
            self._meta_host.hide()
        self._compact = compact
        self._toolbar.updateGeometry()
        self.updateGeometry()

    def adapt_width(self, width: int):
        compact = int(width) < 390
        if compact != self._compact:
            self._place_toolbar(compact)

    def _sync(self):
        ids = self.ctx.learn.unsynced_ids()
        if not ids:
            self.count.setText("没有待同步的词")
            return
        self.count.setText(f"同步中（{len(ids)}）…")
        self.ctx.learn.push_cards(ids)

    def _export(self):
        import time as _t
        from pathlib import Path
        default = Path.home() / "Desktop" / f"LumaIsle单词本_{_t.strftime('%Y%m%d_%H%M')}.apkg"
        isl = self.ctx.island
        if isl:
            isl.locks.add("dialog")
        try:
            path, _ = QtWidgets.QFileDialog.getSaveFileName(None, "导出 Anki 卡组", str(default), "Anki 卡组 (*.apkg)")
        finally:
            if isl:
                isl.locks.discard("dialog")
        if not path:
            return
        try:
            n = self.ctx.learn.export_apkg(path)
            self.count.setText(f"已导出 {n} 张")
        except Exception as e:  # noqa: BLE001
            self.count.setText(f"导出失败：{e}")


class TranslatePage(Page):
    progress = QtCore.Signal(int, int)
    key, glyph, title, height = "trans", G.TRANSLATE, "翻译", 330

    def __init__(self, ctx):
        super().__init__(ctx)
        self.req = -1
        self.input = TextEdit("输入要翻译的文字 · 在模块中心选择服务")
        self.input.setFixedHeight(86)
        self.input.focus_wanted.connect(self.want_focus)
        self.input.submit.connect(self.go)
        go = PillButton("翻译", G.TRANSLATE, height=30, primary=True)
        go.clicked.connect(self.go)
        clipb = PillButton("翻译剪贴板", G.CLIP, height=30)
        clipb.clicked.connect(lambda: ctx.actions.translate_clipboard(show_page=True))
        self.copy = IconButton(G.COPY, 30, 13, "复制译文")
        self.copy.setEnabled(False)
        self.copy.clicked.connect(self._copy)
        self.out_card = Card(radius=16)
        self.out = QtWidgets.QLabel()
        self.out.setTextFormat(Qt.TextFormat.PlainText)
        self.out.setWordWrap(True)
        self.out.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.out.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.out.setFont(ui_font(15, W.Medium))
        sc = ScrollArea()
        lay = QtWidgets.QVBoxLayout(sc.inner)
        lay.setContentsMargins(0, 0, 0, 0)
        self.out_empty = QtWidgets.QLabel("译文会显示在这里\n输入文字后点击「翻译」")
        self.out_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.out_empty.setMinimumHeight(80)
        self.out.hide()
        lay.addWidget(self.out_empty)
        lay.addWidget(self.out)
        lay.addStretch(1)
        self.state = Label("", 11, level=3)
        self.out_card.setLayout(vbox(hbox(self.state, None, self.copy),
                                     (sc, 1), spacing=2, margins=(14, 6, 8, 10)))
        text_w = QtWidgets.QWidget()
        service=PillButton('服务与语言',G.GEAR,height=30)
        service.clicked.connect(lambda:self.island.follow('modules',2))
        text_w.setLayout(vbox(self.input, hbox(go, clipb, None, service, spacing=6), (self.out_card, 1), spacing=8))

        # 实时字幕（移植自译声：系统声音 → 日语识别 → 翻译）
        self.live_btn = PillButton("开始聆听", G.LIVE, height=30, primary=True)
        self.live_btn.clicked.connect(lambda: ctx.live.toggle())
        self.live_status = Label("", 11.5, level=3)
        self.level = LevelBar()
        clear = IconButton(G.TRASH, 30, 12, "清空")
        self.view = LiveView()
        self.view.hint = "播放日语视频后点「开始聆听」" + (
            "" if ctx.live.available()[0] else "\n（第一次使用会先自动下载约 630MB 的识别模型）")
        clear.clicked.connect(self.view.clear)
        live_card = Card(radius=16)
        live_card.setLayout(vbox((self.view, 1), margins=(10, 8, 10, 8)))
        live_w = QtWidgets.QWidget()
        live_w.setLayout(vbox(hbox(self.live_btn, self.level, self.live_status, None, clear, spacing=8), (live_card, 1), spacing=8))

        # 查词与单词本（Anki）
        from ..lookup import LookupPopup
        self.popup = LookupPopup(ctx.learn)
        self.view.tokens_fn = ctx.learn.tokens
        self.view.word_clicked.connect(self._word_clicked)
        self.book = WordbookView(ctx, self.lookup)
        self.book.want_focus(self.want_focus)

        self.mode = Segmented(["文本", "实时字幕", "单词本"])
        self.mode.setFixedWidth(240)
        self.modes = QtWidgets.QStackedWidget()
        self.modes.addWidget(text_w)
        self.modes.addWidget(live_w)
        self.modes.addWidget(self.book)
        self.mode.changed.connect(self.modes.setCurrentIndex)
        self.setLayout(vbox(hbox(self.mode, None), (self.modes, 1), spacing=8))

        lv = ctx.live
        lv.segment.connect(self.view.on_segment)
        lv.live_zh.connect(self.view.on_live)
        lv.final_zh.connect(self.view.on_final)
        lv.partial.connect(self.view.on_partial)
        lv.level.connect(self.level.set_level)
        lv.status.connect(self.live_status.setText)
        lv.error.connect(lambda m: self.live_status.setText(m))
        lv.running_changed.connect(self._live_state)
        lv.downloading_changed.connect(self._dl_state)
        theme.changed.connect(self._style)
        self._style()
        ctx.translate.delta.connect(self._delta)
        ctx.translate.finished.connect(self._done)
        ctx.translate.failed.connect(self._fail)
        self._buf = ""
        # 输入框右上角的清空按钮（有内容时才出现）
        self.clear_btn = IconButton(G.CLOSE, 24, 10, "清空", self.input)
        self.clear_btn.clicked.connect(self._clear_all)
        self.clear_btn.hide()
        self.input.textChanged.connect(self._sync_clear)
        self.input.installEventFilter(self)

    def lookup(self, word: str, ctx: dict):
        if not word:
            return
        self.popup.island = self.island
        self.popup.show_for(word, sentence=ctx.get("sentence", ""), sentence_zh=ctx.get("sentence_zh", ""))

    def _word_clicked(self, tok, row):
        self.popup.island = self.island
        self.popup.show_for(tok.lemma or tok.surface, surface=tok.surface, reading=tok.reading, pos=tok.pos,
                            sentence=row.get("jp", ""), sentence_zh=row.get("zh", ""),
                            audio=self.ctx.live.clip(row.get("sid", "")))

    def _sync_clear(self):
        self.clear_btn.setVisible(bool(self.input.toPlainText().strip()))
        self._place_clear()

    def _place_clear(self):
        self.clear_btn.move(self.input.width() - self.clear_btn.width() - 8, 6)
        self.clear_btn.raise_()

    def eventFilter(self, obj, ev):
        if obj is self.input and ev.type() == QtCore.QEvent.Type.Resize:
            self._place_clear()
        return False

    def _clear_all(self):
        self.ctx.translate.cancel() if hasattr(self.ctx.translate, "cancel") else None
        self.progress.emit(self.req, -1)
        if self.island:
            self.island.orbit.discard('stream')
        self.req = -1
        self.input.clear()
        self._display_output("")
        self.state.setText("")

    def visit_item(self, key):
        if key == 'book':
            self.mode.set_index(2)
            self.modes.setCurrentIndex(2)
            return
        if key == 'live':
            self.show_live()
            return
        self.mode.set_index(0)
        self.modes.setCurrentIndex(0)

    def show_live(self):
        self.mode.set_index(1)
        self.modes.setCurrentIndex(1)

    def _dl_state(self, on: bool):
        self.live_btn.set_text("取消下载" if on else "开始聆听")
        self.live_btn.set_primary(not on)
        self.live_btn.update()

    def _live_state(self, on: bool):
        self.live_btn.set_text("停止聆听" if on else "开始聆听")
        self.live_btn.set_primary(not on)
        self.live_btn.update()
        if on:
            self.live_status.setText("正在聆听系统声音…")
        else:
            self.level.set_level(0)
            self.live_status.setText("")

    def _style(self):
        self.out.setStyleSheet(f"color:{theme.qss_color(theme.text())};background:transparent")
        self.out_empty.setStyleSheet(f"color:{theme.qss_color(theme.text3())};background:transparent")

    def go(self):
        txt = self.input.toPlainText().strip()
        if txt:
            self.ctx.actions.translate_text(txt, show_page=True)
        else:
            self.state.setText("请先输入要翻译的文字")
            self.want_focus()
            self.input.setFocus()

    def _display_output(self, text: str, copyable: bool = False):
        text = str(text or "")
        self.out.setText(text)
        self.out.setVisible(bool(text))
        self.out_empty.setVisible(not bool(text))
        self.copy.setEnabled(bool(text) and copyable)

    def adapt_width(self, width: int):
        width = max(190, int(width))
        self.mode.setFixedWidth(min(240, width))
        self.book.adapt_width(width)
        self.book.layout().invalidate()
        self.book.layout().activate()
        self.modes.layout().invalidate()
        self.modes.layout().activate()
        self.layout().invalidate()
        self.layout().activate()
        self.updateGeometry()

    def start(self, text: str, req: int):
        if self.input.toPlainText().strip() != text.strip():
            self.input.setPlainText(text)
        self.req = req
        self.progress.emit(req, 0)
        self._buf = ""
        self._display_output("")
        self.out_empty.hide()
        self.state.setText("翻译中…")

    def _delta(self, rid, piece):
        if rid == self.req:
            self._buf += piece
            self.progress.emit(rid, len(self._buf))
            self._display_output(self._buf, copyable=True)

    def _done(self, rid, text):
        if rid == self.req:
            self.progress.emit(rid, -1)
            self._display_output(text, copyable=bool(text))
            self.state.setText("" if text else "没有收到译文，请重试")

    def _fail(self, rid, err):
        if rid == self.req:
            self.progress.emit(rid, -1)
            self.state.setText("翻译未完成 · 可检查网络或 API 配置后重试")
            self._display_output(f"翻译失败：{err}")

    def _copy(self):
        text = self.out.text()
        if not self.copy.isEnabled() or not text:
            return
        QtGui.QGuiApplication.clipboard().setText(text)
        self.state.setText("已复制")
