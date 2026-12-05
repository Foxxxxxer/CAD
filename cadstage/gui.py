import math
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .api import dispatch
from .document import Document, TYPES
from .sketch_gui import SketchDialog


LABELS = {"rectangle": "Прямоугольник", "circle": "Окружность", "sketch": "Эскиз",
          "extrude": "Выдавливание", "cut": "Вырез",
          "x": "X", "y": "Y", "width": "Ширина", "height": "Высота",
          "diameter": "Диаметр", "depth": "Глубина"}


class Viewport(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 300)
        self.yaw, self.pitch, self.zoom = -0.65, 0.9, 1
        self.vertices, self.triangles = [], []
        self.drag = None

    def set_shape(self, shape):
        self.vertices, self.triangles = shape.tessellate(0.035) if shape is not None else ([], [])
        self.update()

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.drag = event.position()

    def mouseReleaseEvent(self, event):
        self.drag = None

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            delta = event.position() - self.drag
            self.yaw += delta.x() * 0.01
            self.pitch += delta.y() * 0.01
            self.drag = event.position()
            self.update()

    def wheelEvent(self, event):
        self.zoom = min(20, max(0.08, self.zoom * 1.15 ** (event.angleDelta().y() / 120)))
        self.update()

    def fit(self):
        self.zoom = 1
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor("#eaf0f6"))
        if not self.vertices:
            painter.setPen(QtGui.QColor("#364a60"))
            painter.drawText(self.rect(), QtCore.Qt.AlignmentFlag.AlignCenter,
                             "Создай профиль и выдавливание")
            return
        cs, sn = math.cos(self.yaw), math.sin(self.yaw)
        ct, st = math.cos(self.pitch), math.sin(self.pitch)
        points = []
        for vertex in self.vertices:
            x = vertex.x * cs - vertex.y * sn
            y = vertex.x * sn + vertex.y * cs
            points.append((x, ct * y - st * vertex.z, st * y + ct * vertex.z))
        low_x, high_x = min(p[0] for p in points), max(p[0] for p in points)
        low_y, high_y = min(p[1] for p in points), max(p[1] for p in points)
        scale = 0.78 * self.zoom * min(self.width() / max(high_x - low_x, 1e-8),
                                        self.height() / max(high_y - low_y, 1e-8))
        center_x, center_y = (low_x + high_x) / 2, (low_y + high_y) / 2
        screen = [QtCore.QPointF(self.width() / 2 + scale * (x - center_x),
                                 self.height() / 2 - scale * (y - center_y)) for x, y, _ in points]
        for a, b, c in sorted(self.triangles, key=lambda tri: sum(points[i][2] for i in tri)):
            u, v = self.vertices[b] - self.vertices[a], self.vertices[c] - self.vertices[a]
            normal = u.cross(v)
            shade = 0.65 + 0.33 * abs(normal.z) / max(normal.Length, 1e-10)
            color = QtGui.QColor.fromRgbF(0.38 * shade, 0.59 * shade, 0.77 * shade)
            painter.setBrush(color)
            painter.setPen(QtGui.QPen(color, 0))
            painter.drawPolygon(QtGui.QPolygonF([screen[a], screen[b], screen[c]]))


class Window(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.doc, self.path, self.saved = Document(), None, None
        self.resize(1060, 680)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabel("Дерево построения")
        self.tree.currentItemChanged.connect(self.show_properties)
        self.properties = QtWidgets.QFormLayout()
        box = QtWidgets.QWidget()
        box.setLayout(self.properties)
        left = QtWidgets.QSplitter(QtCore.Qt.Orientation.Vertical)
        left.addWidget(self.tree)
        left.addWidget(box)
        splitter = QtWidgets.QSplitter()
        splitter.addWidget(left)
        self.view = Viewport()
        splitter.addWidget(self.view)
        splitter.setSizes([280, 780])
        splitter.setStretchFactor(1, 1)
        self.setCentralWidget(splitter)
        toolbar = self.addToolBar("Моделирование")
        toolbar.setMovable(False)
        toolbar.setToolButtonStyle(QtCore.Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        file_menu = self.menuBar().addMenu("Файл")
        edit_menu = self.menuBar().addMenu("Правка")
        operations = self.menuBar().addMenu("Операции")
        self.add_action(toolbar, file_menu, "Открыть", self.open_dialog, "Ctrl+O", "open")
        self.add_action(toolbar, file_menu, "Сохранить", self.save, "Ctrl+S", "save")
        self.add_action(toolbar, file_menu, "Экспорт", self.export_dialog, None, "export")
        toolbar.addSeparator()
        self.undo = self.add_action(toolbar, edit_menu, "Отменить", lambda: self.history(False),
                                    "Ctrl+Z", "undo")
        self.redo = self.add_action(toolbar, edit_menu, "Повторить", lambda: self.history(True),
                                    "Ctrl+Y", "redo")
        toolbar.addSeparator()
        for kind in TYPES:
            self.add_action(toolbar, operations, LABELS[kind], lambda kind=kind: self.add_feature(kind),
                            None, kind)
        self.add_action(toolbar, edit_menu, "Вписать", self.view.fit, "F", "fit")
        self.saved = self.doc.data
        self.refresh()

    def add_action(self, toolbar, menu, name, callback, shortcut, icon):
        action = QtGui.QAction(tool_icon(icon), name, self)
        action.triggered.connect(lambda: callback())
        if shortcut:
            action.setShortcut(QtGui.QKeySequence(shortcut))
        menu.addAction(action)
        toolbar.addAction(action)
        return action

    def refresh(self, selected=None):
        self.tree.clear()
        current = None
        for feature in self.doc.data["features"]:
            item = QtWidgets.QTreeWidgetItem([feature["name"]])
            item.setData(0, QtCore.Qt.ItemDataRole.UserRole, feature["id"])
            self.tree.addTopLevelItem(item)
            if selected == feature["id"]:
                current = item
        self.tree.setCurrentItem(current or self.tree.topLevelItem(0))
        self.view.set_shape(self.doc.body)
        self.undo.setEnabled(bool(self.doc.history))
        self.redo.setEnabled(bool(self.doc.future))
        name = self.path.name if self.path else "Новая деталь"
        mark = " *" if self.doc.data != self.saved else ""
        self.setWindowTitle(f"{name}{mark} — CAD")
        volume = f"  ·  Объём {self.doc.body.Volume:.3f} мм³" if self.doc.body is not None else ""
        self.statusBar().showMessage("мм  ·  ЛКМ — вращение  ·  Колесо — масштаб" + volume)

    def show_properties(self, item, previous=None):
        while self.properties.rowCount():
            self.properties.removeRow(0)
        if item is None:
            return
        key = item.data(0, QtCore.Qt.ItemDataRole.UserRole)
        feature = next(feature for feature in self.doc.data["features"] if feature["id"] == key)
        if feature["type"] == "sketch":
            button = QtWidgets.QPushButton("Редактировать эскиз")
            button.clicked.connect(lambda: self.edit_sketch(feature))
            self.properties.addRow("Плоскость", QtWidgets.QLabel(feature["parameters"]["plane"]))
            self.properties.addRow(button)
            return
        fields = self.dimension_fields(self.properties, feature["parameters"])
        button = QtWidgets.QPushButton("Применить")
        button.clicked.connect(lambda: self.apply_dimensions(key, fields))
        self.properties.addRow(button)

    @staticmethod
    def dimension_fields(layout, parameters):
        fields = {}
        for name, value in parameters.items():
            field = QtWidgets.QDoubleSpinBox()
            field.setObjectName(name)
            field.setDecimals(8)
            field.setRange(-1e9, 1e9)
            field.setValue(value)
            field.setSuffix(" мм")
            layout.addRow(LABELS[name], field)
            fields[name] = field
        return fields

    def apply_dimensions(self, key, fields):
        self.apply_dimensions_data(key, {name: field.value() for name, field in fields.items()})

    def add_feature(self, kind):
        if kind == "sketch":
            self.edit_sketch()
            return
        spec = TYPES[kind]
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(LABELS[kind])
        form = QtWidgets.QFormLayout(dialog)
        fields = self.dimension_fields(form, {name: 10 if positive else 0
                                               for name, positive in spec.parameters.items()})
        inputs = []
        for role in spec.inputs:
            choice = QtWidgets.QComboBox()
            for feature in self.doc.data["features"]:
                key = feature["id"]
                if self.doc.results[key][0] == role:
                    choice.addItem(feature["name"], key)
            if not choice.count():
                QtWidgets.QMessageBox.information(self, LABELS[kind],
                                                  "Сначала создай профиль или исходное тело.")
                return
            form.addRow("Профиль" if role == "profile" else "Тело", choice)
            inputs.append(choice)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                             QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        buttons.rejected.connect(dialog.reject)

        def create():
            args = {"type": kind, "name": LABELS[kind],
                    "parameters": {name: field.value() for name, field in fields.items()},
                    "inputs": [choice.currentData() for choice in inputs]}
            result = self.perform(lambda: dispatch(self.doc, "feature.create", args))
            if result:
                dialog.accept()
                self.refresh(result["ids"][0])

        buttons.accepted.connect(create)
        dialog.exec()

    def edit_sketch(self, feature=None):
        def commit(parameters):
            if feature:
                return self.apply_dimensions_data(feature["id"], parameters)
            result = self.perform(lambda: dispatch(
                self.doc, "feature.create",
                {"type": "sketch", "name": LABELS["sketch"], "parameters": parameters}))
            if result:
                self.refresh(result["ids"][0])
            return bool(result)

        dialog = SketchDialog(self, feature["parameters"] if feature else None, commit)
        dialog.exec()

    def apply_dimensions_data(self, key, parameters):
        if self.perform(lambda: dispatch(self.doc, "feature.update",
                                         {"id": key, "parameters": parameters})):
            self.refresh(key)
            return True
        return False

    def perform(self, fn):
        try:
            result = fn()
            return result if result is not None else True
        except (ValueError, OSError, RuntimeError) as error:
            QtWidgets.QMessageBox.warning(self, "Ошибка", str(error))
            return None

    def history(self, redo):
        item = self.tree.currentItem()
        key = item.data(0, QtCore.Qt.ItemDataRole.UserRole) if item else None
        if self.perform(lambda: self.doc.move_history(redo)):
            self.refresh(key)

    def confirm_discard(self):
        if self.doc.data == self.saved:
            return True
        choice = QtWidgets.QMessageBox.question(self, "Несохранённые изменения",
                                               "Сохранить изменения?",
                                               QtWidgets.QMessageBox.StandardButton.Save |
                                               QtWidgets.QMessageBox.StandardButton.Discard |
                                               QtWidgets.QMessageBox.StandardButton.Cancel)
        if choice == QtWidgets.QMessageBox.StandardButton.Save:
            return self.save()
        return choice == QtWidgets.QMessageBox.StandardButton.Discard

    def open_dialog(self):
        if self.confirm_discard():
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Открыть", "", "Деталь (*.json)")
            if path:
                self.open_part(path)

    def open_part(self, path):
        if self.perform(lambda: self.doc.open(path)):
            self.path, self.saved = Path(path), self.doc.data
            self.view.fit()
            self.refresh()
            return True
        return False

    def save(self):
        path = self.path
        if path is None:
            value, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Сохранить", "", "Деталь (*.json)")
            if not value:
                return False
            path = Path(value)
            if not path.suffix:
                path = path.with_suffix(".json")
        if self.perform(lambda: self.doc.save(path)):
            self.path, self.saved = path, self.doc.data
            self.refresh()
            return True
        return False

    def export_dialog(self):
        path, selected = QtWidgets.QFileDialog.getSaveFileName(self, "Экспорт", "", "STEP (*.step);;STL (*.stl)")
        if path:
            target = Path(path)
            if not target.suffix:
                target = target.with_suffix(".stl" if selected.startswith("STL") else ".step")
            if self.perform(lambda: self.doc.export(target)):
                self.statusBar().showMessage(f"Экспортировано {target.name}", 5000)

    def closeEvent(self, event):
        event.setAccepted(self.confirm_discard())


def tool_icon(name):
    marks = {"open": "↗", "save": "↓", "export": "↑", "undo": "↶", "redo": "↷",
             "rectangle": "□", "circle": "○", "sketch": "∠", "extrude": "◇", "cut": "⊖", "fit": "⊙"}
    image = QtGui.QPixmap(32, 32)
    image.fill(QtCore.Qt.GlobalColor.transparent)
    painter = QtGui.QPainter(image)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QColor("#e1efff" if name in TYPES else "#edf1f5"))
    painter.drawRoundedRect(2, 2, 28, 28, 6, 6)
    painter.setPen(QtGui.QColor("#155aa2" if name in TYPES else "#344e67"))
    font = painter.font()
    font.setPixelSize(22)
    painter.setFont(font)
    painter.drawText(image.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, marks[name])
    painter.end()
    return QtGui.QIcon(image)


def launch(path):
    app = QtWidgets.QApplication([])
    window = Window()
    if path and not window.open_part(path):
        return 1
    window.show()
    return app.exec()
