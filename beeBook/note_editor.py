# -*- coding: utf-8 -*-
"""Editing window for a beeBook notes page."""
import json
import os
from datetime import datetime

from qgis.PyQt.QtCore import Qt, QRectF
from qgis.PyQt.QtCore import QSize
from qgis.PyQt.QtGui import QColor, QPainter, QIcon
from qgis.PyQt.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QWidget,
                                 QToolButton, QPushButton, QSpinBox, QSlider, QLabel,
                                 QButtonGroup, QGraphicsView, QFileDialog, QMessageBox)

ICON_DIR = os.path.join(os.path.dirname(__file__), "icons")


def _icon(name):
    return QIcon(os.path.join(ICON_DIR, name))


from .page_scene import (BeePageScene, TextBox, StrokeItem, PALETTE, PAGE_W, PAGE_H)


class PaletteWidget(QWidget):
    """24-colour palette on two rows (2 x 12)."""

    def __init__(self, on_change, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(2)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons = {}
        for i, col in enumerate(PALETTE):
            b = QToolButton()
            b.setCheckable(True)
            b.setFixedSize(22, 22)
            b.setFocusPolicy(Qt.NoFocus)
            b.setToolTip(col)
            b.setStyleSheet("QToolButton{background:%s;border:1px solid #666;}"
                            "QToolButton:checked{border:3px solid #2a7fff;}" % col)
            b.clicked.connect(lambda _=False, c=col: on_change(c))
            self.group.addButton(b)
            self.buttons[col] = b
            grid.addWidget(b, i // 12, i % 12)
        self.buttons[PALETTE[0]].setChecked(True)

    def set_color(self, hexcol):
        """Highlight the colour (without emitting signals); none if it is not in the palette."""
        b = self.buttons.get(QColor(hexcol).name())
        if b is not None:
            b.setChecked(True)
        else:
            self.group.setExclusive(False)
            for x in self.buttons.values():
                x.setChecked(False)
            self.group.setExclusive(True)


class PageView(QGraphicsView):
    def __init__(self, scene):
        super().__init__(scene)
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform |
                            QPainter.TextAntialiasing)
        self.setDragMode(QGraphicsView.NoDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self._zoomed = False
        self.setMouseTracking(True)

    def fit_width(self):
        self.resetTransform()
        s = min(1.25, max(0.2, (self.viewport().width() - 10) / float(PAGE_W + 30)))
        self.scale(s, s)
        self.centerOn(PAGE_W / 2.0, self.mapToScene(0, 0).y() + self.viewport().height() / (2 * s))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self._zoomed:
            self.fit_width()
            self.verticalScrollBar().setValue(0)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            f = 1.15 if e.angleDelta().y() > 0 else 1 / 1.15
            self.scale(f, f)
            self._zoomed = True
            e.accept()
        else:
            super().wheelEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Delete:
            fi = self.scene().focusItem()
            if not (isinstance(fi, TextBox) and fi.is_editing()):
                self.scene().delete_selected()
                e.accept()
                return
        super().keyPressEvent(e)


class NoteEditor(QDialog):
    def __init__(self, page_id, pages_dir, data, is_new, parent=None):
        super().__init__(parent)
        self.page_id = page_id
        self.pages_dir = pages_dir
        self.is_new = is_new
        self.meta = {k: data.get(k) for k in ("created", "lat", "lon")}
        self.saved_ok = False
        self._closing = False
        self.setWindowTitle("beeBook – %s %s" % ("new note" if is_new else "edit note", page_id))
        self.setModal(False)
        self.resize(1100, 900)

        self.scene = BeePageScene(self)
        self.scene.load(data, pages_dir)
        self.view = PageView(self.scene)

        lay = QVBoxLayout(self)

        # --- row 1: main icons + colour palette beside them (two rows)
        row1 = QHBoxLayout()
        self.tool_group = QButtonGroup(self)
        self.tool_group.setExclusive(True)
        self.tool_btns = {}
        for mode, icon, tip in (
                ("select", "tool_select.svg", "Select / move: move items; double-click a text to edit it"),
                ("text", "tool_text.svg", "Text: click on the page to write a new text"),
                ("pen", "tool_pen.svg", "Pencil: freehand drawing (thin, opaque)"),
                ("brush", "tool_brush.svg", "Brush: wide, semi-transparent stroke"),
                ("erase", "../icon_eraser.svg", "Eraser: drag over strokes to erase parts of them")):
            b = self._icon_button(icon, tip, checkable=True)
            self.tool_group.addButton(b)
            b.clicked.connect(lambda _=False, m=mode: self._set_mode(m))
            self.tool_btns[mode] = b
            row1.addWidget(b)
        self.tool_btns["select"].setChecked(True)
        row1.addSpacing(10)
        b_img = self._icon_button("tool_image.svg", "Insert image (JPEG or PNG)")
        b_img.clicked.connect(self.insert_image)
        row1.addWidget(b_img)
        b_plus = QPushButton("+")
        b_plus.setToolTip("Enlarge the selected item (image or text width)")
        b_plus.setFixedSize(34, 42)
        b_plus.setFocusPolicy(Qt.NoFocus)
        b_plus.clicked.connect(lambda: self.scene.resize_selected(1.1))
        b_minus = QPushButton("−")
        b_minus.setToolTip("Shrink the selected item")
        b_minus.setFixedSize(34, 42)
        b_minus.setFocusPolicy(Qt.NoFocus)
        b_minus.clicked.connect(lambda: self.scene.resize_selected(1 / 1.1))
        b_del = self._icon_button("tool_delete.svg", "Delete the selected items (Del key)")
        b_del.clicked.connect(self.scene.delete_selected)
        for w in (b_plus, b_minus, b_del):
            row1.addWidget(w)
        row1.addSpacing(18)
        self.palette = PaletteWidget(lambda c: self._edit("color", c))
        row1.addWidget(self.palette)
        row1.addStretch(1)
        lay.addLayout(row1)

        # --- row 2: text (size, bold, italic), line width, transparency
        row2 = QHBoxLayout()
        self.lb_pt = QLabel("Text:")
        row2.addWidget(self.lb_pt)
        self.sp_pt = QSpinBox()
        self.sp_pt.setRange(6, 72)
        self.sp_pt.setSuffix(" pt")
        self.sp_pt.valueChanged.connect(lambda v: self._edit("pt", v))
        row2.addWidget(self.sp_pt)
        self.btn_bold = QToolButton()
        self.btn_bold.setText("B")
        fb = self.btn_bold.font()
        fb.setBold(True)
        self.btn_bold.setFont(fb)
        self.btn_italic = QToolButton()
        self.btn_italic.setText("I")
        fi = self.btn_italic.font()
        fi.setItalic(True)
        self.btn_italic.setFont(fi)
        for btn, tip, key in ((self.btn_bold, "Bold", "bold"), (self.btn_italic, "Italic", "italic")):
            btn.setCheckable(True)
            btn.setFixedSize(30, 28)
            btn.setToolTip(tip)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.toggled.connect(lambda v, k=key: self._edit(k, v))
            row2.addWidget(btn)
        row2.addSpacing(18)
        self.lb_w = QLabel("Width:")
        row2.addWidget(self.lb_w)
        self.sp_width = QSpinBox()
        self.sp_width.setRange(1, 100)
        self.sp_width.setSuffix(" px")
        self.sp_width.valueChanged.connect(lambda v: self._edit("width", v))
        row2.addWidget(self.sp_width)
        row2.addSpacing(18)
        self.lb_tr_t = QLabel("Transparency:")
        row2.addWidget(self.lb_tr_t)
        self.sl_tr = QSlider(Qt.Horizontal)
        self.sl_tr.setRange(0, 95)
        self.sl_tr.setFixedWidth(150)
        self.sl_tr.setFocusPolicy(Qt.NoFocus)
        self.lb_tr = QLabel("0 %")
        self.lb_tr.setMinimumWidth(40)
        self.sl_tr.valueChanged.connect(self._transp_changed)
        row2.addWidget(self.sl_tr)
        row2.addWidget(self.lb_tr)
        row2.addStretch(1)
        lay.addLayout(row2)

        lay.addWidget(self.view, 1)

        # --- final buttons
        row3 = QHBoxLayout()
        row3.addStretch(1)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_save = QPushButton("Save")
        for b in (self.btn_cancel, self.btn_save):
            b.setAutoDefault(False)
            b.setDefault(False)
            b.setMinimumWidth(100)
            row3.addWidget(b)
        self.btn_cancel.clicked.connect(self.cancel)
        self.btn_save.clicked.connect(self.save)
        lay.addLayout(row3)

        init = dict(self.scene.styles["pen"])
        t = self.scene.styles["text"]
        init.update(pt=t["pt"], bold=t["bold"], italic=t["italic"])
        self._load_widgets(init)
        self._update_enabled("select")
        self.scene.selectionChanged.connect(self._on_selection)

        self._initial = self._snapshot()

    def _icon_button(self, icon, tip, checkable=False):
        b = QToolButton()
        b.setIcon(_icon(icon))
        b.setIconSize(QSize(28, 28))
        b.setFixedSize(42, 42)
        b.setToolTip(tip)
        b.setCheckable(checkable)
        b.setFocusPolicy(Qt.NoFocus)
        b.setToolButtonStyle(Qt.ToolButtonIconOnly)
        return b

    # ------------------------------------------------------------ tools and styles
    def _set_mode(self, mode):
        self.scene.set_mode(mode)
        cur = {"select": Qt.ArrowCursor, "text": Qt.IBeamCursor}.get(mode, Qt.CrossCursor)
        self.view.viewport().setCursor(cur)
        st = self.scene.styles.get(mode)
        if st:
            self._load_widgets(st)
        self._update_enabled(mode)

    def _update_enabled(self, mode):
        txt = mode in ("select", "text")
        drw = mode in ("select", "pen", "brush", "erase")
        col = mode != "erase"
        for w in (self.lb_pt, self.sp_pt, self.btn_bold, self.btn_italic):
            w.setEnabled(txt)
        for w in (self.lb_w, self.sp_width):
            w.setEnabled(drw)
        for w in (self.lb_tr_t, self.sl_tr, self.lb_tr, self.palette):
            w.setEnabled(col)
        self.lb_w.setText("Eraser:" if mode == "erase" else "Width:")
        self.sp_width.setToolTip("Eraser size in px" if mode == "erase"
                                 else "Line width in px")

    def _load_widgets(self, d):
        """Load the values of d into the controls without re-applying them."""
        widgets = (self.sp_pt, self.sp_width, self.sl_tr, self.btn_bold, self.btn_italic)
        for w in widgets:
            w.blockSignals(True)
        if "pt" in d:
            self.sp_pt.setValue(int(d["pt"]))
        if "width" in d:
            self.sp_width.setValue(int(d["width"]))
        if "transp" in d:
            self.sl_tr.setValue(int(d["transp"]))
            self.lb_tr.setText("%d %%" % int(d["transp"]))
        if "bold" in d:
            self.btn_bold.setChecked(bool(d["bold"]))
        if "italic" in d:
            self.btn_italic.setChecked(bool(d["italic"]))
        if "color" in d:
            self.palette.set_color(d["color"])
        for w in widgets:
            w.blockSignals(False)

    def _transp_changed(self, v):
        self.lb_tr.setText("%d %%" % v)
        self._edit("transp", v)

    def _edit(self, key, value):
        st = self.scene.styles.get(self.scene.mode)
        if st is not None and key in st:
            st[key] = value
        self.scene.restyle(key, value)

    def _on_selection(self):
        try:
            sel = self.scene.selectedItems()
        except RuntimeError:
            return
        if len(sel) != 1:
            return
        it = sel[0]
        if isinstance(it, StrokeItem):
            self._load_widgets({"color": it.color.name(), "width": it.width,
                                "transp": int(round((1.0 - it.alpha) * 100))})
        elif isinstance(it, TextBox):
            self._load_widgets({"color": it.color.name(), "pt": it.pt, "bold": it.bold,
                                "italic": it.italic,
                                "transp": int(round((1.0 - it.alpha) * 100))})

    # ------------------------------------------------------------ actions
    def insert_image(self):
        start = os.path.expanduser("~")
        files, _ = QFileDialog.getOpenFileNames(
            self, "Insert image", start,
            "Images (*.jpg *.jpeg *.png *.JPG *.JPEG *.PNG)")
        added = False
        for f in files:
            if self.scene.add_image(f) is None:
                QMessageBox.warning(self, "beeBook", "Could not read the image:\n%s" % f)
            else:
                added = True
        if added:
            self.tool_btns["select"].setChecked(True)
            self._set_mode("select")

    def _snapshot(self):
        return json.dumps(self.scene.to_dict(), sort_keys=True)

    def is_modified(self):
        return self._snapshot() != self._initial

    def save(self):
        try:
            os.makedirs(self.pages_dir, exist_ok=True)
            self.scene.prepare_for_export()
            self.scene.finalize_images(self.pages_dir, self.page_id)
            out = dict(self.meta)
            out["version"] = 1
            out["modified"] = datetime.now().isoformat(timespec="seconds")
            out.update(self.scene.to_dict())
            base = os.path.join(self.pages_dir, self.page_id)
            with open(base + ".json", "w", encoding="utf-8") as fh:
                json.dump(out, fh, ensure_ascii=False, indent=1)
            self.scene.export_svg(base + ".svg")
            self.scene.export_pdf(base + ".pdf", "beeBook %s" % self.page_id)
            # delete images that are no longer used
            keep = self.scene.referenced_images()
            for fn in os.listdir(self.pages_dir):
                if fn.startswith(self.page_id + "_img") and fn not in keep:
                    try:
                        os.remove(os.path.join(self.pages_dir, fn))
                    except OSError:
                        pass
        except Exception as ex:  # noqa
            QMessageBox.critical(self, "beeBook", "Save error:\n%s" % ex)
            return False
        self.saved_ok = True
        self.modified_iso = out["modified"]
        self._closing = True
        self.accept()
        return True

    def cancel(self):
        if self.is_modified():
            r = QMessageBox.question(self, "beeBook", "Discard the changes you made?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return
        self._closing = True
        super().reject()

    def reject(self):  # Esc or window close
        if self._closing:
            super().reject()
        else:
            self.cancel()

    def force_close(self):
        self._closing = True
        super().reject()
