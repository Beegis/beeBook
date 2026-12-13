# -*- coding: utf-8 -*-
"""beeBook - main plugin for QGIS 3.40."""
import json
import math
import os
import uuid
from datetime import datetime

from qgis.PyQt.QtCore import Qt, QVariant, QSettings
from qgis.PyQt.QtGui import QIcon, QPainter, QCursor
from qgis.PyQt.QtWidgets import (QAction, QMessageBox, QFileDialog, QDialog, QVBoxLayout,
                                 QLineEdit, QCheckBox, QDialogButtonBox, QLabel,
                                 QApplication, QStyle)
from qgis.core import (QgsProject, QgsVectorLayer, QgsField, QgsFeature, QgsGeometry,
                       QgsPointXY, QgsRectangle, QgsFeatureRequest, QgsVectorFileWriter,
                       QgsCoordinateTransform, QgsCoordinateReferenceSystem, QgsMarkerSymbol,
                       QgsApplication)
from qgis.gui import QgsMapToolEmitPoint

from .note_editor import NoteEditor
from .page_scene import (BeePageScene, default_page_data, make_printer, printer_rect, draw_cover,
                         draw_index, draw_page_number, page_topic)

LAYER_NAME = "beeBook"
WGS84 = "EPSG:4326"


class ExportDialog(QDialog):
    def __init__(self, parent, default_title):
        super().__init__(parent)
        self.setWindowTitle("beeBook – single PDF")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Document title:"))
        self.title = QLineEdit(default_title)
        lay.addWidget(self.title)
        lay.addWidget(QLabel("Author (optional):"))
        self.author = QLineEdit(QSettings().value("beeBook/author", "", type=str))
        self.author.setPlaceholderText("First and last name")
        lay.addWidget(self.author)
        self.cover = QCheckBox("Add a cover page with the title")
        self.cover.setChecked(True)
        lay.addWidget(self.cover)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class BeeBookPlugin:
    def __init__(self, iface):
        self.iface = iface
        self.canvas = iface.mapCanvas()
        self.editor = None
        self.ctx = None
        self.actions = []
        self.toolbar = None
        self._last_err = ""
        self._scan_count = 0

    # ------------------------------------------------------------ GUI
    def _icon(self, name, fallback):
        ic = QgsApplication.getThemeIcon(name)
        if ic.isNull():
            ic = self.iface.mainWindow().style().standardIcon(fallback)
        return ic

    def initGui(self):
        style = self.iface.mainWindow().style()
        here = os.path.dirname(__file__)
        self.act_layer = QAction(QIcon(os.path.join(here, "icon_layer.svg")), "Create / load beeBook layer",
                                 self.iface.mainWindow())
        self.act_layer.triggered.connect(lambda: self.get_layer())

        self.act_point = QAction(QIcon(os.path.join(here, "icon.svg")),
                                 "beeBook: add point / open page", self.iface.mainWindow())
        self.act_point.setCheckable(True)
        self.act_point.setToolTip("Click on the map: new point with a notes page.\n"
                                  "Click on an existing point: opens its page.")
        self.tool = QgsMapToolEmitPoint(self.canvas)
        self.tool.setAction(self.act_point)
        self.tool.canvasClicked.connect(self.on_canvas_click)
        self.act_point.triggered.connect(lambda: self.canvas.setMapTool(self.tool))

        self.act_erase = QAction(QIcon(os.path.join(here, "icon_eraser.svg")),
                                 "beeBook: eraser (delete a point)", self.iface.mainWindow())
        self.act_erase.setCheckable(True)
        self.act_erase.setToolTip("Eraser: click a beeBook point to delete it")
        self.erase_tool = QgsMapToolEmitPoint(self.canvas)
        self.erase_tool.setAction(self.act_erase)
        pm = QIcon(os.path.join(here, "icon_eraser.svg")).pixmap(32, 32)
        self.erase_tool.setCursor(QCursor(pm, 16, 16))
        self.erase_tool.canvasClicked.connect(self.on_erase_click)
        self.act_erase.triggered.connect(lambda: self.canvas.setMapTool(self.erase_tool))

        self.act_export = QAction(self._icon("/mActionSaveAsPDF.svg", QStyle.SP_FileIcon),
                                  "beeBook: collect all pages into a single PDF", self.iface.mainWindow())
        self.act_export.triggered.connect(self.export_all)

        self.actions = [self.act_layer, self.act_point, self.act_erase, self.act_export]
        self.toolbar = self.iface.addToolBar("beeBook")
        self.toolbar.setObjectName("beeBookToolbar")
        for a in self.actions:
            self.toolbar.addAction(a)
            self.iface.addPluginToMenu("&beeBook", a)

    def unload(self):
        if self.editor is not None:
            self.editor.force_close()
            self.editor = None
        for t in (self.tool, self.erase_tool):
            if self.canvas.mapTool() is t:
                self.canvas.unsetMapTool(t)
        for a in self.actions:
            self.iface.removePluginMenu("&beeBook", a)
        if self.toolbar is not None:
            del self.toolbar
            self.toolbar = None

    def _msg(self, text, level=0):
        self.iface.messageBar().pushMessage("beeBook", text, level=level, duration=6)

    # ------------------------------------------------------------ layer
    def find_layer(self):
        cands = [l for l in QgsProject.instance().mapLayersByName(LAYER_NAME)
                 if isinstance(l, QgsVectorLayer) and l.geometryType() == 0]
        if not cands:
            return None
        act = self.iface.activeLayer()
        for l in cands:
            if l is act:
                return l
        for l in cands:
            if l.fields().indexOf("page_id") >= 0:
                return l
        return cands[0]

    def get_layer(self):
        lyr = self.find_layer()
        if lyr is not None:
            if lyr.fields().indexOf("page_id") < 0:
                QMessageBox.warning(self.iface.mainWindow(), "beeBook",
                                    "The existing 'beeBook' layer has no 'page_id' field.")
                return None
            return lyr
        prj = QgsProject.instance()
        start_dir = prj.homePath() if prj.fileName() else os.path.expanduser("~")
        path, _ = QFileDialog.getSaveFileName(
            self.iface.mainWindow(), "beeBook – choose where to save the layer (GeoPackage)",
            os.path.join(start_dir, "beeBook.gpkg"), "GeoPackage (*.gpkg)")
        if not path:
            return None
        if not path.lower().endswith(".gpkg"):
            path += ".gpkg"
        lyr = self._open_or_create(path)
        if lyr is None:
            return None
        sym = QgsMarkerSymbol.createSimple({"name": "circle", "color": "#f5b301",
                                            "outline_color": "#222222", "size": "4"})
        lyr.renderer().setSymbol(sym)
        prj.addMapLayer(lyr)
        self._msg("beeBook layer ready: %s" % path)
        return lyr

    def _open_or_create(self, path):
        uri = "%s|layername=%s" % (path, LAYER_NAME)
        if os.path.exists(path):
            lyr = QgsVectorLayer(uri, LAYER_NAME, "ogr")
            if lyr.isValid() and lyr.fields().indexOf("page_id") >= 0:
                return lyr
        mem = QgsVectorLayer("Point?crs=" + WGS84, LAYER_NAME, "memory")
        mem.dataProvider().addAttributes([QgsField("page_id", QVariant.String),
                                          QgsField("created", QVariant.String),
                                          QgsField("modified", QVariant.String)])
        mem.updateFields()
        opts = QgsVectorFileWriter.SaveVectorOptions()
        opts.driverName = "GPKG"
        opts.layerName = LAYER_NAME
        opts.fileEncoding = "UTF-8"
        if os.path.exists(path):
            opts.actionOnExistingFile = QgsVectorFileWriter.CreateOrOverwriteLayer
        res = QgsVectorFileWriter.writeAsVectorFormatV3(
            mem, path, QgsProject.instance().transformContext(), opts)
        if res[0] != QgsVectorFileWriter.NoError:
            QMessageBox.critical(self.iface.mainWindow(), "beeBook",
                                 "Could not create the layer:\n%s" % res[1])
            return None
        lyr = QgsVectorLayer(uri, LAYER_NAME, "ogr")
        if not lyr.isValid():
            QMessageBox.critical(self.iface.mainWindow(), "beeBook", "Invalid layer: " + uri)
            return None
        return lyr

    def _edit_layer(self, layer, fn):
        """Run fn(layer) in the edit buffer and commit (unless the layer was already in edit mode)."""
        self._last_err = ""
        was_editable = layer.isEditable()
        if not was_editable and not layer.startEditing():
            self._last_err = "could not start editing the layer"
            return False
        ok = bool(fn(layer))
        if not was_editable:
            if ok:
                ok = layer.commitChanges()
            if not ok:
                self._last_err = "; ".join(layer.commitErrors())
                layer.rollBack()
        return ok

    def pages_dir(self, layer):
        src = layer.source().split("|")[0]
        if not src or not os.path.exists(src):
            src = os.path.join(os.path.expanduser("~"), "beeBook")
        base = os.path.splitext(src)[0]
        old = base + "_pagine"          # folder name used by earlier (Italian) versions
        d = old if os.path.isdir(old) else base + "_pages"
        os.makedirs(d, exist_ok=True)
        return d

    # ------------------------------------------------------------ mappa
    def _xf(self, src, dst):
        return QgsCoordinateTransform(src, dst, QgsProject.instance())

    def _find_feature(self, layer, pt, radius_px=14):
        """Layer point closest to the click (distance in screen pixels, max radius_px)."""
        self._scan_count = 0
        try:
            xf = self._xf(layer.crs(), self.canvas.mapSettings().destinationCrs())
        except Exception:
            xf = None
        m2p = self.canvas.getCoordinateTransform()
        click = m2p.transform(pt)
        best, bd = None, None
        for f in layer.getFeatures():
            self._scan_count += 1
            g = f.geometry()
            if g is None or g.isNull() or g.isEmpty():
                continue
            try:
                q = g.asPoint()
                if xf is not None:
                    q = xf.transform(q)
                px = m2p.transform(q)
            except Exception:
                continue
            d = math.hypot(px.x() - click.x(), px.y() - click.y())
            if d <= radius_px and (bd is None or d < bd):
                best, bd = f, d
        return best

    def on_canvas_click(self, point, button):
        if button != Qt.LeftButton:
            return
        if self.editor is not None:
            self.editor.raise_()
            self.editor.activateWindow()
            self._msg("Close the open page first (Save or Cancel).", 1)
            return
        layer = self.get_layer()
        if layer is None:
            return
        pages_dir = self.pages_dir(layer)
        crs_c = self.canvas.mapSettings().destinationCrs()
        feat = self._find_feature(layer, point)
        if feat is not None:
            page_id = feat["page_id"]
            data = self._read_json(pages_dir, page_id)
            if data is None:
                lat = lon = None
                try:
                    g = feat.geometry().asPoint()
                    w = self._xf(layer.crs(), QgsCoordinateReferenceSystem(WGS84)).transform(g)
                    lat, lon = w.y(), w.x()
                except Exception:
                    pass
                try:
                    created = datetime.fromisoformat(feat["created"])
                except Exception:
                    created = datetime.now()
                data = default_page_data(created, lat, lon)
            layer.selectByIds([feat.id()])
            self.ctx = {"layer": layer, "is_new": False, "fid": feat.id(), "page_id": page_id}
        else:
            lat = lon = None
            try:
                w = self._xf(crs_c, QgsCoordinateReferenceSystem(WGS84)).transform(point)
                lat, lon = w.y(), w.x()
            except Exception:
                pass
            try:
                pt_l = self._xf(crs_c, layer.crs()).transform(point)
            except Exception:
                self._msg("Coordinate transformation failed.", 2)
                return
            now = datetime.now()
            page_id = now.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:4]
            data = default_page_data(now, lat, lon)
            self.ctx = {"layer": layer, "is_new": True, "page_id": page_id, "pt": pt_l,
                        "created": data["created"]}
        self.editor = NoteEditor(page_id, pages_dir, data, self.ctx["is_new"], self.iface.mainWindow())
        self.editor.finished.connect(self._on_editor_finished)
        self.editor.show()

    def on_erase_click(self, point, button):
        if button != Qt.LeftButton:
            return
        layer = self.find_layer()
        if layer is None:
            self._msg("The beeBook layer does not exist yet.", 1)
            return
        feat = self._find_feature(layer, point)
        if feat is None:
            self._msg("No beeBook point under the cursor (layer '%s', %d points in the layer). "
                      "Click on the point symbol." % (layer.name(), self._scan_count), 1)
            return
        page_id = feat["page_id"]
        if self.editor is not None and self.ctx and self.ctx.get("page_id") == page_id:
            self._msg("The page of this point is open: close it first (Save or Cancel).", 1)
            return
        layer.selectByIds([feat.id()])
        box = QMessageBox(self.iface.mainWindow())
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("beeBook – eraser")
        box.setText("Delete the selected point?")
        box.setInformativeText("You can also delete the associated page (PDF, SVG, data and copied images). "
                               "This cannot be undone.")
        b_both = box.addButton("Delete point and page", QMessageBox.DestructiveRole)
        b_pt = box.addButton("Delete point only", QMessageBox.ActionRole)
        box.addButton("Cancel", QMessageBox.RejectRole)
        box.exec_()
        clicked = box.clickedButton()
        layer.removeSelection()
        if clicked not in (b_both, b_pt):
            return
        fid = feat.id()
        ok = self._edit_layer(layer, lambda l: l.deleteFeature(fid))
        if not ok:
            self._msg("Could not delete the point. %s" % self._last_err, 2)
            return
        removed = 0
        if clicked is b_both and page_id:
            pages_dir = self.pages_dir(layer)
            for fn in os.listdir(pages_dir):
                if fn.startswith(page_id + ".") or fn.startswith(page_id + "_img"):
                    try:
                        os.remove(os.path.join(pages_dir, fn))
                        removed += 1
                    except OSError:
                        pass
        layer.triggerRepaint()
        self.canvas.refresh()
        self._msg("Point deleted" + (" together with its page." if clicked is b_both else "."))

    def _read_json(self, pages_dir, page_id):
        p = os.path.join(pages_dir, page_id + ".json")
        if not os.path.exists(p):
            return None
        try:
            with open(p, "r", encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return None

    # ------------------------------------------------------------ editor
    def _on_editor_finished(self, _result):
        ed, ctx = self.editor, self.ctx
        self.editor, self.ctx = None, None
        if ed is None:
            return
        if ed.saved_ok and ctx:
            layer = ctx["layer"]
            if ctx["is_new"]:
                f = QgsFeature(layer.fields())
                f.setGeometry(QgsGeometry.fromPointXY(ctx["pt"]))
                f["page_id"] = ctx["page_id"]
                f["created"] = ctx["created"]
                f["modified"] = ed.modified_iso
                if not self._edit_layer(layer, lambda l: l.addFeature(f)):
                    self._msg("Page saved, but the point could not be added to the layer. %s"
                              % self._last_err, 2)
            else:
                idx = layer.fields().indexOf("modified")
                fid = ctx["fid"]
                if idx >= 0:
                    self._edit_layer(layer, lambda l: l.changeAttributeValue(fid, idx, ed.modified_iso))
            layer.triggerRepaint()
            self.canvas.refresh()
            self._msg("Page saved.")
        elif ctx and not ctx["is_new"]:
            ctx["layer"].removeSelection()
        ed.deleteLater()

    # ------------------------------------------------------------ PDF unico
    def export_all(self):
        layer = self.find_layer()
        if layer is None:
            self._msg("The beeBook layer does not exist yet.", 1)
            return
        pages_dir = self.pages_dir(layer)
        feats = sorted(layer.getFeatures(), key=lambda f: (str(f["created"]), f.id()))
        pages = []
        for f in feats:
            d = self._read_json(pages_dir, f["page_id"])
            if d is not None:
                pages.append(d)
        if not pages:
            self._msg("No saved pages to export.", 1)
            return
        dlg = ExportDialog(self.iface.mainWindow(), "beeBook")
        if dlg.exec_() != QDialog.Accepted:
            return
        title = dlg.title.text().strip() or "beeBook"
        author = dlg.author.text().strip()
        QSettings().setValue("beeBook/author", author)
        safe = "".join(c if c not in '\\/:*?"<>|' else "_" for c in title)
        path, _ = QFileDialog.getSaveFileName(
            self.iface.mainWindow(), "Save single PDF",
            os.path.join(os.path.dirname(pages_dir), safe + ".pdf"), "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            pr = make_printer(path, title)
            painter = QPainter(pr)
            rect = printer_rect(pr)
            started = False
            if dlg.cover.isChecked():
                draw_cover(painter, rect, title,
                           "%s  ·  %d page%s" % (datetime.now().strftime("%Y-%m-%d"), len(pages),
                                       "" if len(pages) == 1 else "s"),
                           author)
                started = True
            draw_index(painter, pr, rect, [page_topic(d) for d in pages], started)
            for n, d in enumerate(pages, 1):
                pr.newPage()
                sc = BeePageScene()
                sc.load(d, pages_dir)
                sc.render_to(painter, rect)
                draw_page_number(painter, rect, n)
            painter.end()
        except Exception as ex:  # noqa
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self.iface.mainWindow(), "beeBook", "Export error:\n%s" % ex)
            return
        QApplication.restoreOverrideCursor()
        self._msg("PDF created: %s" % path)
