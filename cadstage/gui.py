import math
from pathlib import Path

from PySide6 import QtCore, QtGui, QtWidgets

from .api import dispatch
from .document import Document, TYPES
from .sketch_gui import SketchDialog
from .topology import choices


LABELS = {"rectangle": "Прямоугольник", "circle": "Окружность", "sketch": "Эскиз",
          "sketch_on_face": "Эскиз на грани", "extrude": "Выдавливание", "cut": "Вырез",
          "extrude_through": "Выдавить через тело", "cut_through": "Вырез насквозь",
          "revolve": "Вращение", "fuse": "Объединить", "subtract": "Вычесть",
          "intersect": "Пересечь", "fillet": "Скругление", "chamfer": "Фаска",
          "x": "X", "y": "Y", "width": "Ширина", "height": "Высота",
          "diameter": "Диаметр", "depth": "Глубина", "reverse": "Обратное направление",
          "angle": "Угол", "axis_x": "Начало оси X", "axis_y": "Начало оси Y",
          "axis_z": "Начало оси Z", "dir_x": "Направление X", "dir_y": "Направление Y",
          "dir_z": "Направление Z", "radius": "Радиус", "size": "Размер фаски"}
ICONS = {"open": "↗", "save": "↓", "export": "↑", "undo": "↶", "redo": "↷",
         "rectangle": "□", "circle": "○", "sketch": "∠", "sketch_on_face": "▱",
         "extrude": "◇", "cut": "⊖", "extrude_through": "⇧", "cut_through": "⇩",
         "revolve": "⟳", "fuse": "⊕", "subtract": "⊟", "intersect": "∩",
         "fillet": "◜", "chamfer": "◩", "fit": "⊙"}


class Viewport(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(420, 300)
        self.yaw, self.pitch, self.zoom = -0.65, 0.9, 1
        self.vertices, self.triangles = [], []
        self.overlays = []
        self.drag = None

    def set_shape(self, shape):
        self.vertices, self.triangles = shape.tessellate(0.035) if shape is not None else ([], [])
        self.overlays.clear()
        self.update()

    def highlight(self, elements):
        self.overlays = [edge.discretize(Number=32) for element in elements for edge in element.Edges]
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
        def camera(vertex):
            x = vertex.x * cs - vertex.y * sn
            y = vertex.x * sn + vertex.y * cs
            return x, ct * y - st * vertex.z, st * y + ct * vertex.z

        points = [camera(vertex) for vertex in self.vertices]
        low_x, high_x = min(p[0] for p in points), max(p[0] for p in points)
        low_y, high_y = min(p[1] for p in points), max(p[1] for p in points)
        scale = 0.78 * self.zoom * min(self.width() / max(high_x - low_x, 1e-8),
                                        self.height() / max(high_y - low_y, 1e-8))
        center_x, center_y = (low_x + high_x) / 2, (low_y + high_y) / 2
        def screen_point(point):
            x, y, _ = point
            return QtCore.QPointF(self.width() / 2 + scale * (x - center_x),
                                  self.height() / 2 - scale * (y - center_y))

        screen = [screen_point(point) for point in points]
        for a, b, c in sorted(self.triangles, key=lambda tri: sum(points[i][2] for i in tri)):
            u, v = self.vertices[b] - self.vertices[a], self.vertices[c] - self.vertices[a]
            normal = u.cross(v)
            shade = 0.65 + 0.33 * abs(normal.z) / max(normal.Length, 1e-10)
            color = QtGui.QColor.fromRgbF(0.38 * shade, 0.59 * shade, 0.77 * shade)
            painter.setBrush(color)
            painter.setPen(QtGui.QPen(color, 0))
            painter.drawPolygon(QtGui.QPolygonF([screen[a], screen[b], screen[c]]))
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        painter.setPen(QtGui.QPen(QtGui.QColor("#db5d16"), 3))
        for line in self.overlays:
            painter.drawPolyline(QtGui.QPolygonF([screen_point(camera(vertex)) for vertex in line]))


class ElementPicker(QtWidgets.QDialog):
    def __init__(self, parent, body, kind, current=()):
        super().__init__(parent)
        self.setWindowTitle("Выбрать плоскую грань" if kind == "face" else "Выбрать рёбра")
        self.elements = list(choices(body, kind))
        self.view = Viewport()
        self.view.set_shape(body)
        self.items = QtWidgets.QListWidget()
        if kind == "edge":
            self.items.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.ExtendedSelection)
        for label, _, _ in self.elements:
            self.items.addItem(label)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                            QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        def update_selection():
            self.view.highlight([item[2] for item in self.selected()])
            buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setEnabled(bool(self.selected()))

        self.items.itemSelectionChanged.connect(update_selection)
        body_layout = QtWidgets.QHBoxLayout()
        body_layout.addWidget(self.items, 1)
        body_layout.addWidget(self.view, 2)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(body_layout)
        layout.addWidget(buttons)
        if kind == "face" and self.elements and not current:
            self.items.setCurrentRow(0)
        for row, (_, reference, _) in enumerate(self.elements):
            if reference in current:
                self.items.item(row).setSelected(True)
        update_selection()

    def selected(self):
        return [self.elements[self.items.row(item)] for item in self.items.selectedItems()]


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
            primary = toolbar if kind in ("sketch", "sketch_on_face", "extrude", "cut",
                                          "cut_through", "revolve", "fillet", "chamfer") else None
            self.add_action(primary, operations, LABELS[kind], lambda kind=kind: self.add_feature(kind),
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
        if toolbar is not None:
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
        if feature["type"] in ("sketch", "sketch_on_face"):
            button = QtWidgets.QPushButton("Редактировать эскиз")
            button.clicked.connect(lambda: self.edit_sketch(feature))
            self.properties.addRow("Плоскость", QtWidgets.QLabel(feature["parameters"].get("plane", "Грань")))
            self.properties.addRow(button)
            return
        spec = TYPES[feature["type"]]
        fields = self.dimension_fields(self.properties, {**spec.defaults, **feature["parameters"]})
        if fields:
            button = QtWidgets.QPushButton("Применить")
            button.clicked.connect(lambda: self.apply_dimensions(key, fields))
            self.properties.addRow(button)
        if "edges" in feature["parameters"]:
            button = QtWidgets.QPushButton("Выбрать рёбра")
            button.clicked.connect(lambda: self.edit_edges(feature))
            self.properties.addRow(button)

    @staticmethod
    def dimension_fields(layout, parameters):
        fields = {}
        for name, value in parameters.items():
            if isinstance(value, bool):
                field = QtWidgets.QCheckBox()
                field.setChecked(value)
                layout.addRow(LABELS[name], field)
                fields[name] = field
                continue
            if not isinstance(value, (int, float)):
                continue
            field = QtWidgets.QDoubleSpinBox()
            field.setObjectName(name)
            field.setDecimals(8)
            field.setRange(-1e9, 1e9)
            field.setValue(value)
            field.setSuffix(" °" if name == "angle" else "" if name.startswith("dir_") else " мм")
            layout.addRow(LABELS[name], field)
            fields[name] = field
        return fields

    def apply_dimensions(self, key, fields):
        self.apply_dimensions_data(key, field_values(fields))

    def add_feature(self, kind):
        if kind == "sketch":
            self.edit_sketch()
            return
        if kind == "sketch_on_face":
            self.new_face_sketch()
            return
        spec = TYPES[kind]
        dialog = QtWidgets.QDialog(self)
        dialog.setWindowTitle(LABELS[kind])
        form = QtWidgets.QFormLayout(dialog)
        defaults = {name: spec.defaults.get(name, 360 if name == "angle" else 10 if rule else 0)
                    for name, rule in spec.parameters.items() if rule in (True, False, bool)}
        fields = self.dimension_fields(form, defaults)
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
            item = self.tree.currentItem()
            if item is not None:
                selected = choice.findData(item.data(0, QtCore.Qt.ItemDataRole.UserRole))
                if selected >= 0:
                    choice.setCurrentIndex(selected)
            if inputs and role == "solid" and choice.count() > 1 and choice.currentData() == inputs[0].currentData():
                choice.setCurrentIndex((choice.currentIndex() + 1) % choice.count())
            form.addRow("Профиль" if role == "profile" else f"Тело {len(inputs) + 1}", choice)
            inputs.append(choice)
        buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                             QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        form.addRow(buttons)
        buttons.rejected.connect(dialog.reject)

        selected_edges = []
        selected_body = None

        def create():
            nonlocal selected_edges, selected_body
            keys = [choice.currentData() for choice in inputs]
            parameters = field_values(fields)
            if "edges" in spec.parameters:
                owner = keys[0]
                dialog_picker = ElementPicker(dialog, self.doc.results[owner][1], "edge",
                                              selected_edges if owner == selected_body else ())
                if not dialog_picker.exec():
                    return
                selected_edges = [ref for _, ref, _ in dialog_picker.selected()]
                selected_body = owner
                parameters["edges"] = selected_edges
            args = {"type": kind, "name": LABELS[kind],
                    "parameters": parameters, "inputs": keys}
            result = self.perform(lambda: dispatch(self.doc, "feature.create", args))
            if result:
                dialog.accept()
                self.refresh(result["ids"][0])

        buttons.accepted.connect(create)
        dialog.exec()

    def new_face_sketch(self):
        bodies = [feature for feature in self.doc.data["features"]
                  if self.doc.results[feature["id"]][0] == "solid"]
        if not bodies:
            QtWidgets.QMessageBox.information(self, LABELS["sketch_on_face"], "Сначала создай тело.")
            return
        labels = [f"{i}. {item['name']}" for i, item in enumerate(bodies, 1)]
        selected = self.tree.currentItem()
        key = selected.data(0, QtCore.Qt.ItemDataRole.UserRole) if selected else None
        index = next((i for i, item in enumerate(bodies) if item["id"] == key), len(bodies) - 1)
        label, ok = QtWidgets.QInputDialog.getItem(self, LABELS["sketch_on_face"], "Тело",
                                                  labels, index, False)
        if not ok:
            return
        owner = bodies[labels.index(label)]["id"]
        picker = ElementPicker(self, self.doc.results[owner][1], "face")
        if picker.exec():
            self.edit_sketch(support=(owner, picker.selected()[0][1]))

    def edit_edges(self, feature):
        owner = feature["inputs"][0]
        picker = ElementPicker(self, self.doc.results[owner][1], "edge", feature["parameters"]["edges"])
        if picker.exec():
            self.apply_dimensions_data(feature["id"], {"edges": [ref for _, ref, _ in picker.selected()]})

    def edit_sketch(self, feature=None, support=None):
        kind = "sketch_on_face" if support else "sketch"

        def commit(parameters):
            if feature:
                return self.apply_dimensions_data(feature["id"], parameters)
            result = self.perform(lambda: dispatch(
                self.doc, "feature.create",
                {"type": kind, "name": LABELS[kind], "parameters": parameters,
                 "inputs": [support[0]] if support else []}))
            if result:
                self.refresh(result["ids"][0])
            return bool(result)

        parameters = feature["parameters"] if feature else (
            {"face": support[1], "entities": [], "constraints": []} if support else None)
        dialog = SketchDialog(self, parameters, commit)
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


def field_values(fields):
    return {name: field.isChecked() if isinstance(field, QtWidgets.QCheckBox) else field.value()
            for name, field in fields.items()}


def tool_icon(name):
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
    painter.drawText(image.rect(), QtCore.Qt.AlignmentFlag.AlignCenter, ICONS[name])
    painter.end()
    return QtGui.QIcon(image)


def launch(path):
    app = QtWidgets.QApplication([])
    window = Window()
    if path and not window.open_part(path):
        return 1
    window.show()
    return app.exec()
