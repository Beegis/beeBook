# -*- coding: utf-8 -*-
"""beeBook page model: graphics scene, items, PDF/SVG export."""
import json
import math
import os
import shutil

from qgis.PyQt.QtCore import Qt, QRectF, QPointF, QSize, QMarginsF, QTimer
from qgis.PyQt.QtGui import (QColor, QFont, QPen, QPainter, QPainterPath,
                             QPainterPathStroker, QPixmap, QImageReader,
                             QPageSize, QPageLayout, QPolygonF)
from qgis.PyQt.QtWidgets import (QGraphicsScene, QGraphicsItem, QGraphicsPathItem,
                                 QGraphicsPixmapItem, QGraphicsTextItem,
                                 QGraphicsEllipseItem)
from qgis.PyQt.QtPrintSupport import QPrinter
from qgis.PyQt.QtSvg import QSvgGenerator

PAGE_W = 794            # A4 at 96 dpi
PAGE_H = 1123
DOT_STEP = 18.897       # 5 mm

PALETTE = [
    "#000000", "#4d4d4d", "#808080", "#bfbfbf", "#ffffff", "#7f1d1d",
    "#e11d48", "#ef4444", "#f97316", "#f59e0b", "#facc15", "#a3e635",
    "#22c55e", "#15803d", "#14b8a6", "#06b6d4", "#0ea5e9", "#2563eb",
    "#1e3a8a", "#6366f1", "#8b5cf6", "#d946ef", "#ec4899", "#92400e",
]


def pt_to_px(pt):
    return max(1, int(round(pt * 96.0 / 72.0)))


def default_page_data(created, lat=None, lon=None):
    """Data of a new page: header with creation date and WGS84 coordinates."""
    lines = ["Date: " + created.strftime("%Y-%m-%d %H:%M")]
    if lat is not None and lon is not None:
        lines.append("Lat %.6f  Lon %.6f (WGS84)" % (lat, lon))
    w = 300
    return {
        "version": 1,
        "created": created.isoformat(timespec="seconds"),
        "lat": lat, "lon": lon,
        "items": [{"type": "text", "x": PAGE_W - w - 36, "y": 28, "w": w,
                   "text": "\n".join(lines), "pt": 9, "align": "right",
                   "header": True}],
    }


def load_pixmap(path):
    reader = QImageReader(path)
    reader.setAutoTransform(True)
    img = reader.read()
    if img.isNull():
        return None
    if img.width() > 2400:
        img = img.scaledToWidth(2400, Qt.SmoothTransformation)
    return QPixmap.fromImage(img)


def make_printer(path, title):
    pr = QPrinter(QPrinter.HighResolution)
    pr.setOutputFormat(QPrinter.PdfFormat)
    pr.setOutputFileName(path)
    pr.setPageSize(QPageSize(QPageSize.A4))
    pr.setPageMargins(0, 0, 0, 0, QPrinter.Millimeter)
    pr.setFullPage(True)
    pr.setDocName(title)
    pr.setCreator("beeBook (QGIS)")
    return pr


def printer_rect(pr):
    return QRectF(pr.pageLayout().fullRectPixels(pr.resolution()))


def page_topic(data):
    """Main topic of a page: first line of the topmost text (header excluded)."""
    items = data.get("items", [])
    texts = [d for d in items if d.get("type") == "text" and not d.get("header")
             and d.get("text", "").strip()]
    if texts:
        texts.sort(key=lambda d: (d.get("y", 0), d.get("x", 0)))
        for line in texts[0]["text"].splitlines():
            if line.strip():
                return line.strip()
    has_img = any(d.get("type") == "image" for d in items)
    has_dr = any(d.get("type") == "stroke" for d in items)
    if has_img and has_dr:
        return "(images and drawing)"
    if has_img:
        return "(images)"
    if has_dr:
        return "(drawing)"
    return "(empty page)"


def draw_cover(painter, rect, title, subtitle, author=""):
    painter.save()
    painter.setPen(QColor(20, 20, 20))
    f = QFont()
    f.setPointSize(34)
    f.setBold(True)
    painter.setFont(f)
    painter.drawText(QRectF(rect.left() + rect.width() * 0.1, rect.top() + rect.height() * 0.28,
                            rect.width() * 0.8, rect.height() * 0.2),
                     Qt.AlignCenter | Qt.TextWordWrap, title)
    y = rect.top() + rect.height() * 0.50
    if author:
        fa = QFont()
        fa.setPointSize(18)
        painter.setFont(fa)
        painter.setPen(QColor(40, 40, 40))
        painter.drawText(QRectF(rect.left() + rect.width() * 0.1, y, rect.width() * 0.8,
                                rect.height() * 0.06),
                         Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, author)
        y += rect.height() * 0.08
    f2 = QFont()
    f2.setPointSize(13)
    painter.setFont(f2)
    painter.setPen(QColor(90, 90, 90))
    painter.drawText(QRectF(rect.left() + rect.width() * 0.1, y, rect.width() * 0.8,
                            rect.height() * 0.1),
                     Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, subtitle)
    painter.restore()


def draw_index(painter, pr, rect, topics, need_new_page):
    """Page index (one or more pages). topics: list of topics, numbered from 1."""
    left = rect.left() + rect.width() * 0.12
    right = rect.right() - rect.width() * 0.12
    bottom = rect.bottom() - rect.height() * 0.09
    idx = 0
    page = 0
    while True:
        if page > 0 or need_new_page:
            pr.newPage()
        painter.save()
        ft = QFont()
        ft.setPointSize(26)
        ft.setBold(True)
        painter.setFont(ft)
        painter.setPen(QColor(20, 20, 20))
        head = "Index" if page == 0 else "Index (cont.)"
        top = rect.top() + rect.height() * 0.09
        painter.drawText(QRectF(left, top, right - left, rect.height() * 0.06),
                         Qt.AlignLeft | Qt.AlignVCenter, head)
        y = top + rect.height() * 0.09
        painter.setPen(QPen(QColor(120, 120, 120), max(1.0, rect.height() / 1200.0)))
        painter.drawLine(int(left), int(y - rect.height() * 0.015), int(right), int(y - rect.height() * 0.015))
        fr = QFont()
        fr.setPointSize(12)
        painter.setFont(fr)
        fm = painter.fontMetrics()
        row_h = fm.height() * 1.9
        gap = fm.horizontalAdvance("0") * 1.5
        while idx < len(topics) and y + row_h <= bottom:
            num = str(idx + 1)
            num_w = fm.horizontalAdvance(num)
            avail = (right - left) - num_w - gap * 2
            text = fm.elidedText(topics[idx], Qt.ElideRight, int(avail))
            painter.setPen(QColor(20, 20, 20))
            painter.drawText(QRectF(left, y, avail, row_h), Qt.AlignLeft | Qt.AlignVCenter, text)
            painter.drawText(QRectF(right - num_w - 2, y, num_w + 2, row_h),
                             Qt.AlignRight | Qt.AlignVCenter, num)
            tw = fm.horizontalAdvance(text)
            painter.setPen(QPen(QColor(150, 150, 150), max(1.0, fm.height() / 14.0), Qt.DotLine))
            ly = y + row_h * 0.68
            if left + tw + gap < right - num_w - gap:
                painter.drawLine(int(left + tw + gap), int(ly), int(right - num_w - gap), int(ly))
            y += row_h
            idx += 1
        painter.restore()
        page += 1
        if idx >= len(topics):
            break


def draw_page_number(painter, rect, n):
    painter.save()
    f = QFont()
    f.setPointSize(10)
    painter.setFont(f)
    painter.setPen(QColor(60, 60, 60))
    painter.drawText(QRectF(rect.center().x() - rect.width() * 0.1,
                            rect.bottom() - rect.height() * 0.05,
                            rect.width() * 0.2, rect.height() * 0.035),
                     Qt.AlignCenter, str(n))
    painter.restore()


def _dist(a, b):
    return math.hypot(a.x() - b.x(), a.y() - b.y())


def _seg_dist(a, b, p):
    dx, dy = b.x() - a.x(), b.y() - a.y()
    l2 = dx * dx + dy * dy
    if l2 == 0:
        return _dist(a, p)
    t = max(0.0, min(1.0, ((p.x() - a.x()) * dx + (p.y() - a.y()) * dy) / l2))
    return _dist(QPointF(a.x() + t * dx, a.y() + t * dy), p)


class PageBackground(QGraphicsItem):
    """Dotted paper (5 mm grid)."""

    def __init__(self):
        super().__init__()
        self.setZValue(-1000)
        self._dots = QPolygonF()
        cols = int(PAGE_W / DOT_STEP)
        rows = int(PAGE_H / DOT_STEP)
        ox = (PAGE_W - (cols - 1) * DOT_STEP) / 2.0
        oy = (PAGE_H - (rows - 1) * DOT_STEP) / 2.0
        for r in range(rows):
            for c in range(cols):
                self._dots.append(QPointF(ox + c * DOT_STEP, oy + r * DOT_STEP))

    def boundingRect(self):
        return QRectF(0, 0, PAGE_W, PAGE_H)

    def paint(self, p, opt, widget=None):
        p.fillRect(self.boundingRect(), Qt.white)
        p.setPen(QPen(QColor(140, 140, 140), 1.7, Qt.SolidLine, Qt.RoundCap))
        p.drawPoints(self._dots)


class TextBox(QGraphicsTextItem):
    def __init__(self, text="", pt=12, width=320, align="left", header=False,
                 bold=False, italic=False, color="#000000", alpha=1.0):
        super().__init__()
        self.header = header
        self.align = align
        self.pt = pt
        self.bold = bold
        self.italic = italic
        self.color = QColor(color)
        self.alpha = alpha
        self._apply_font()
        self._apply_color()
        self.setPlainText(text)
        self.setTextWidth(width)
        opt = self.document().defaultTextOption()
        opt.setAlignment(Qt.AlignRight if align == "right" else Qt.AlignLeft)
        self.document().setDefaultTextOption(opt)
        self.setTextInteractionFlags(Qt.NoTextInteraction)

    def _apply_font(self):
        f = QFont()
        f.setPixelSize(pt_to_px(self.pt))
        f.setBold(self.bold)
        f.setItalic(self.italic)
        self.setFont(f)

    def _apply_color(self):
        c = QColor(self.color)
        c.setAlphaF(self.alpha)
        self.setDefaultTextColor(c)

    def apply_style(self, pt=None, bold=None, italic=None, color=None, alpha=None):
        if pt is not None:
            self.pt = pt
        if bold is not None:
            self.bold = bool(bold)
        if italic is not None:
            self.italic = bool(italic)
        if pt is not None or bold is not None or italic is not None:
            self._apply_font()
        if color is not None:
            self.color = QColor(color)
        if alpha is not None:
            self.alpha = alpha
        if color is not None or alpha is not None:
            self._apply_color()

    def set_pt(self, pt):
        self.apply_style(pt=pt)

    def is_editing(self):
        return bool(self.textInteractionFlags() & Qt.TextEditable)

    def set_editing(self, on):
        if on:
            self.setTextInteractionFlags(Qt.TextEditorInteraction)
            self.setFocus(Qt.MouseFocusReason)
        else:
            self.setTextInteractionFlags(Qt.NoTextInteraction)
            c = self.textCursor()
            c.clearSelection()
            self.setTextCursor(c)

    def mouseDoubleClickEvent(self, e):
        self.set_editing(True)
        super().mouseDoubleClickEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.set_editing(False)


class ImageItem(QGraphicsPixmapItem):
    def __init__(self, file, pixmap, scale=1.0):
        super().__init__(pixmap)
        self.file = file          # relative name (saved) or absolute path (new)
        self.setTransformationMode(Qt.SmoothTransformation)
        self.setScale(scale)


class StrokeItem(QGraphicsPathItem):
    def __init__(self, pts, color, width, alpha):
        super().__init__()
        self.pts = [QPointF(p) for p in pts]
        self.restyle(color, width, alpha)

    def restyle(self, color=None, width=None, alpha=None):
        if color is not None:
            self.color = QColor(color)
        if width is not None:
            self.width = width
        if alpha is not None:
            self.alpha = alpha
        c = QColor(self.color)
        c.setAlphaF(self.alpha)
        self.setPen(QPen(c, self.width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        self._rebuild()

    def add_point(self, p):
        self.pts.append(QPointF(p))
        self._rebuild()

    def _rebuild(self):
        pts = self.pts
        path = QPainterPath()
        path.moveTo(pts[0])
        if len(pts) == 1:
            path.lineTo(pts[0] + QPointF(0.01, 0))
        elif len(pts) == 2:
            path.lineTo(pts[1])
        else:
            for i in range(1, len(pts) - 1):
                mid = QPointF((pts[i].x() + pts[i + 1].x()) / 2.0,
                              (pts[i].y() + pts[i + 1].y()) / 2.0)
                path.quadTo(pts[i], mid)
            path.lineTo(pts[-1])
        self.prepareGeometryChange()
        self.setPath(path)

    def shape(self):
        s = QPainterPathStroker()
        s.setWidth(max(self.width, 10))
        s.setCapStyle(Qt.RoundCap)
        s.setJoinStyle(Qt.RoundJoin)
        return s.createStroke(self.path())


class BeePageScene(QGraphicsScene):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSceneRect(-20, -20, PAGE_W + 40, PAGE_H + 40)
        self.setBackgroundBrush(QColor(110, 110, 110))
        self.background = PageBackground()
        self.addItem(self.background)
        self._eraser_cursor = QGraphicsEllipseItem()
        self._eraser_cursor.setPen(QPen(QColor(70, 70, 70), 1.2, Qt.DashLine))
        self._eraser_cursor.setZValue(9999)
        self._eraser_cursor.setAcceptedMouseButtons(Qt.NoButton)
        self._eraser_cursor.setVisible(False)
        self.addItem(self._eraser_cursor)
        self.mode = "select"
        # current style of each tool (colour, width in px, transparency %)
        self.styles = {
            "pen": {"color": "#000000", "width": 3, "transp": 0},
            "brush": {"color": "#000000", "width": 15, "transp": 50},
            "text": {"color": "#000000", "pt": 12, "bold": False, "italic": False, "transp": 0},
            "erase": {"width": 20},
        }
        self.last_text = None
        self._stroke = None
        self._last_erase = None
        self._img_count = 0

    # ------------------------------------------------------------ modes
    def apply_flags(self, item):
        sel = self.mode == "select"
        item.setFlag(QGraphicsItem.ItemIsMovable, sel)
        item.setFlag(QGraphicsItem.ItemIsSelectable, sel)

    def content_items(self):
        skip = (self.background, self._eraser_cursor)
        return [i for i in self.items(Qt.AscendingOrder) if i not in skip]

    def cleanup_empty(self):
        for it in self.content_items():
            if isinstance(it, TextBox) and not it.header and not it.toPlainText().strip():
                self.removeItem(it)
        if self.last_text is not None and self.last_text.scene() is not self:
            self.last_text = None

    def set_mode(self, mode):
        self.cleanup_empty()
        self.clearFocus()
        self.mode = mode
        self.last_text = None
        for it in self.content_items():
            if isinstance(it, TextBox):
                it.set_editing(False)
            self.apply_flags(it)
        if mode != "select":
            self.clearSelection()
        self._eraser_cursor.setVisible(False)
        self._stroke = None
        self._last_erase = None

    # ------------------------------------------------------------ insertion
    def add_text_at(self, pos):
        self.cleanup_empty()
        st = self.styles["text"]
        tb = TextBox("", st["pt"], 320, bold=st["bold"], italic=st["italic"],
                     color=st["color"], alpha=1.0 - st["transp"] / 100.0)
        tb.setPos(pos)
        self.addItem(tb)
        self.apply_flags(tb)
        tb.set_editing(True)
        self.last_text = tb
        return tb

    def add_image(self, path):
        pm = load_pixmap(path)
        if pm is None:
            return None
        w, h = pm.width(), pm.height()
        s = min(1.0, 500.0 / w, 650.0 / h)
        it = ImageItem(path, pm, s)
        n = self._img_count % 8
        self._img_count += 1
        it.setPos(60 + n * 22, 100 + n * 22)
        self.addItem(it)
        self.apply_flags(it)
        return it

    # ------------------------------------------------------------ eraser
    def eraser_radius(self):
        return max(3.0, self.styles["erase"]["width"] / 2.0)

    def _text_at(self, pos):
        for it in self.items(pos):
            if isinstance(it, TextBox):
                return it
        return None

    def _erase_at(self, pos):
        """Erase the parts of strokes within the eraser radius (splitting the strokes)."""
        R = self.eraser_radius()
        area = QRectF(pos.x() - R - 2, pos.y() - R - 2, 2 * R + 4, 2 * R + 4)
        for it in self.items(area, Qt.IntersectsItemShape, Qt.DescendingOrder):
            if not isinstance(it, StrokeItem):
                continue
            off = it.pos()
            pts = [QPointF(p.x() + off.x(), p.y() + off.y()) for p in it.pts]
            keep = [_dist(p, pos) > R for p in pts]
            cut = [_seg_dist(pts[i], pts[i + 1], pos) <= R for i in range(len(pts) - 1)]
            if all(keep) and not any(cut):
                continue
            runs, cur = [], []
            for i, p in enumerate(pts):
                if keep[i]:
                    if cur and cut[i - 1]:
                        runs.append(cur)
                        cur = []
                    cur.append(p)
                else:
                    if cur:
                        runs.append(cur)
                        cur = []
            if cur:
                runs.append(cur)
            color, width, alpha = it.color, it.width, it.alpha
            self.removeItem(it)
            for run in runs:
                if len(run) >= 2:
                    n = StrokeItem(run, color, width, alpha)
                    self.addItem(n)
                    self.apply_flags(n)

    def _erase_line(self, a, b):
        R = self.eraser_radius()
        d = _dist(a, b)
        n = int(d / max(1.0, R * 0.6)) + 1
        for i in range(1, n + 1):
            t = i / float(n)
            self._erase_at(QPointF(a.x() + (b.x() - a.x()) * t, a.y() + (b.y() - a.y()) * t))

    def _move_eraser_cursor(self, p):
        R = self.eraser_radius()
        c = self._eraser_cursor
        c.setRect(p.x() - R, p.y() - R, 2 * R, 2 * R)
        c.setVisible(QRectF(-20, -20, PAGE_W + 40, PAGE_H + 40).contains(p))

    # ------------------------------------------------------------ mouse
    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            pos = e.scenePos()
            inpage = QRectF(0, 0, PAGE_W, PAGE_H).contains(pos)
            if self.mode in ("pen", "brush"):
                if inpage:
                    st = self.styles[self.mode]
                    self._stroke = StrokeItem([pos], st["color"], st["width"],
                                              1.0 - st["transp"] / 100.0)
                    self.addItem(self._stroke)
                    self.apply_flags(self._stroke)
                e.accept()
                return
            if self.mode == "erase":
                self._move_eraser_cursor(pos)
                self._erase_at(pos)
                self._last_erase = pos
                e.accept()
                return
            if self.mode == "text":
                it = self._text_at(pos)
                if it is not None:
                    it.set_editing(True)
                    self.last_text = it
                    super().mousePressEvent(e)
                    return
                if inpage:
                    self.add_text_at(pos)
                e.accept()
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.mode in ("pen", "brush") and self._stroke is not None:
            p = e.scenePos()
            last = self._stroke.pts[-1]
            if abs(p.x() - last.x()) + abs(p.y() - last.y()) >= 1.5:
                self._stroke.add_point(p)
            e.accept()
            return
        if self.mode == "erase":
            p = e.scenePos()
            self._move_eraser_cursor(p)
            if e.buttons() & Qt.LeftButton:
                self._erase_line(self._last_erase or p, p)
                self._last_erase = p
            e.accept()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._stroke is not None:
            self._stroke = None
            e.accept()
            return
        if self.mode == "erase":
            self._last_erase = None
            e.accept()
            return
        super().mouseReleaseEvent(e)

    # ------------------------------------------------------------ editing
    def delete_selected(self):
        for it in list(self.selectedItems()):
            self.removeItem(it)

    def resize_selected(self, factor):
        for it in self.selectedItems():
            if isinstance(it, ImageItem):
                it.setScale(max(0.05, it.scale() * factor))
            elif isinstance(it, TextBox):
                it.setTextWidth(max(60.0, it.textWidth() * factor))

    def restyle(self, key, value):
        """Apply a style change (color, width, transp, pt, bold, italic)
        to the selected items and, in text mode, to the last text written."""
        targets = list(self.selectedItems())
        lt = self.last_text
        if self.mode == "text" and lt is not None and lt.scene() is self and lt not in targets:
            targets.append(lt)
        for it in targets:
            if isinstance(it, StrokeItem):
                if key == "color":
                    it.restyle(color=value)
                elif key == "width":
                    it.restyle(width=value)
                elif key == "transp":
                    it.restyle(alpha=1.0 - value / 100.0)
            elif isinstance(it, TextBox):
                if key == "color":
                    it.apply_style(color=value)
                elif key == "transp":
                    it.apply_style(alpha=1.0 - value / 100.0)
                elif key in ("pt", "bold", "italic"):
                    it.apply_style(**{key: value})

    # ------------------------------------------------------------ persistence
    def to_dict(self):
        out = []
        for it in self.content_items():
            p = it.pos()
            if isinstance(it, TextBox):
                if not it.header and not it.toPlainText().strip():
                    continue
                out.append({"type": "text", "x": round(p.x(), 2), "y": round(p.y(), 2),
                            "w": round(it.textWidth(), 2), "text": it.toPlainText(),
                            "pt": it.pt, "align": it.align, "header": it.header,
                            "bold": it.bold, "italic": it.italic,
                            "color": it.color.name(), "alpha": round(it.alpha, 3)})
            elif isinstance(it, ImageItem):
                out.append({"type": "image", "file": it.file, "x": round(p.x(), 2),
                            "y": round(p.y(), 2), "scale": round(it.scale(), 4)})
            elif isinstance(it, StrokeItem):
                out.append({"type": "stroke", "color": it.color.name(), "width": it.width,
                            "alpha": round(it.alpha, 3),
                            "points": [[round(q.x() + p.x(), 1), round(q.y() + p.y(), 1)]
                                       for q in it.pts]})
        return {"items": out}

    def load(self, data, pages_dir):
        for d in data.get("items", []):
            t = d.get("type")
            it = None
            if t == "text":
                it = TextBox(d.get("text", ""), d.get("pt", 12), d.get("w", 320),
                             d.get("align", "left"), d.get("header", False),
                             d.get("bold", False), d.get("italic", False),
                             d.get("color", "#000000"), d.get("alpha", 1.0))
                it.setPos(d.get("x", 0), d.get("y", 0))
            elif t == "image":
                f = d.get("file", "")
                path = f if os.path.isabs(f) else os.path.join(pages_dir, f)
                pm = load_pixmap(path)
                if pm is None:
                    continue
                it = ImageItem(f, pm, d.get("scale", 1.0))
                it.setPos(d.get("x", 0), d.get("y", 0))
            elif t == "stroke":
                pts = [QPointF(x, y) for x, y in d.get("points", [])]
                if not pts:
                    continue
                it = StrokeItem(pts, d.get("color", "#000000"), d.get("width", 3), d.get("alpha", 1.0))
            if it is not None:
                self.addItem(it)
                self.apply_flags(it)

    def finalize_images(self, pages_dir, page_id):
        """Copy new images into the pages folder and update the references."""
        existing = set(os.listdir(pages_dir))
        n = 0
        for it in self.content_items():
            if isinstance(it, ImageItem) and os.path.isabs(it.file):
                ext = os.path.splitext(it.file)[1].lower() or ".png"
                while True:
                    n += 1
                    name = "%s_img%02d%s" % (page_id, n, ext)
                    if name not in existing:
                        break
                shutil.copy2(it.file, os.path.join(pages_dir, name))
                existing.add(name)
                it.file = name

    def referenced_images(self):
        return {it.file for it in self.content_items() if isinstance(it, ImageItem)}

    # ------------------------------------------------------------ export
    def prepare_for_export(self):
        self._eraser_cursor.setVisible(False)
        self.cleanup_empty()
        self.clearFocus()
        for it in self.content_items():
            if isinstance(it, TextBox):
                it.set_editing(False)
        self.clearSelection()

    def render_to(self, painter, target):
        self.prepare_for_export()
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.TextAntialiasing, True)
        self.render(painter, target, QRectF(0, 0, PAGE_W, PAGE_H), Qt.KeepAspectRatio)

    def export_pdf(self, path, title):
        pr = make_printer(path, title)
        painter = QPainter(pr)
        self.render_to(painter, printer_rect(pr))
        painter.end()

    def export_svg(self, path):
        """SVG containing only the freehand strokes (transparent background)."""
        strokes = [i for i in self.content_items() if isinstance(i, StrokeItem)]
        if not strokes:
            if os.path.exists(path):
                os.remove(path)
            return
        self.prepare_for_export()
        gen = QSvgGenerator()
        gen.setFileName(path)
        gen.setSize(QSize(PAGE_W, PAGE_H))
        gen.setViewBox(QRectF(0, 0, PAGE_W, PAGE_H))
        gen.setResolution(96)
        gen.setTitle("beeBook - freehand drawing")
        gen.setDescription("Strokes drawn on the beeBook page")
        hidden = []
        for it in self.items():
            if not isinstance(it, StrokeItem) and it.isVisible():
                it.hide()
                hidden.append(it)
        painter = QPainter(gen)
        painter.setRenderHint(QPainter.Antialiasing, True)
        self.render(painter, QRectF(0, 0, PAGE_W, PAGE_H), QRectF(0, 0, PAGE_W, PAGE_H))
        painter.end()
        for it in hidden:
            it.show()
