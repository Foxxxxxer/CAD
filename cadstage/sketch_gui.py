import copy
import math
from uuid import uuid4

from PySide6 import QtCore, QtGui, QtWidgets

from . import sketch


TOOLS = {"line": ("Отрезок", 2), "polyline": ("Ломаная", 0), "rectangle": ("Прямоугольник", 2),
         "arc": ("Дуга по 3 точкам", 3), "circle": ("Окружность", 2)}
POINT_LABELS = {"start": "начало", "end": "конец", "center": "центр"}


class Canvas(QtWidgets.QWidget):
    clicked = QtCore.Signal(object)
    finished = QtCore.Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(570, 415)
        self.setMouseTracking(True)
        self.scale = 5
        self.edges = []
        self.pending = []
        self.cursor = None

    def screen(self, x, y):
        return QtCore.QPointF(self.width() / 2 + x * self.scale, self.height() / 2 - y * self.scale)

    def pick(self, position):
        origin = self.screen(0, 0)
        x, y = (position.x() - origin.x()) / self.scale, (origin.y() - position.y()) / self.scale
        nearby = [self.screen(0, 0)]
        nearby.extend(self.screen(v.Point.x, v.Point.y) for edge in self.edges for v in edge.Vertexes)
        nearby.extend(self.screen(edge.Curve.Center.x, edge.Curve.Center.y)
                      for edge in self.edges if hasattr(edge.Curve, "Center"))
        nearby.extend(self.screen(*point) for point in self.pending)
        best = min(nearby, key=lambda point: (point - position).manhattanLength())
        if (best - position).manhattanLength() <= 10:
            return [(best.x() - origin.x()) / self.scale, (origin.y() - best.y()) / self.scale]
        return [round(x), round(y)]

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.clicked.emit(self.pick(event.position()))
        elif event.button() == QtCore.Qt.MouseButton.RightButton:
            self.finished.emit()

    def mouseMoveEvent(self, event):
        self.cursor = self.pick(event.position())
        self.update()

    def wheelEvent(self, event):
        self.scale = min(100, max(0.1, self.scale * 1.18 ** (event.angleDelta().y() / 120)))
        self.update()

    def paintEvent(self, event):
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor("#f2f6fa"))
        painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        origin = self.screen(0, 0)
        spacing = max(10, math.ceil(22 / self.scale) * 5)
        painter.setPen(QtGui.QColor("#e0e8f0"))
        columns = int(self.width() / (2 * self.scale * spacing))
        rows = int(self.height() / (2 * self.scale * spacing))
        for column in range(-columns, columns + 1):
            x = self.screen(column * spacing, 0).x()
            painter.drawLine(QtCore.QPointF(x, 0), QtCore.QPointF(x, self.height()))
        for row in range(-rows, rows + 1):
            y = self.screen(0, row * spacing).y()
            painter.drawLine(QtCore.QPointF(0, y), QtCore.QPointF(self.width(), y))
        painter.setPen(QtGui.QColor("#8da2b7"))
        painter.drawLine(QtCore.QPointF(0, origin.y()), QtCore.QPointF(self.width(), origin.y()))
        painter.drawLine(QtCore.QPointF(origin.x(), 0), QtCore.QPointF(origin.x(), self.height()))
        painter.setPen(QtGui.QPen(QtGui.QColor("#155aa2"), 2))
        for index, edge in enumerate(self.edges):
            points = edge.discretize(Number=56)
            painter.drawPolyline(QtGui.QPolygonF([self.screen(p.x, p.y) for p in points]))
            middle = points[len(points) // 2]
            painter.drawText(self.screen(middle.x, middle.y) + QtCore.QPointF(6, -7), str(index + 1))
            for vertex in edge.Vertexes:
                painter.drawEllipse(self.screen(vertex.Point.x, vertex.Point.y), 3, 3)
        if self.cursor is not None:
            painter.setPen(QtGui.QPen(QtGui.QColor("#b75a1b"), 1, QtCore.Qt.PenStyle.DashLine))
            cursor = self.screen(*self.cursor)
            if self.pending:
                painter.drawPolyline(QtGui.QPolygonF([self.screen(*p) for p in self.pending] + [cursor]))
            painter.drawEllipse(cursor, 4, 4)


class SketchDialog(QtWidgets.QDialog):
    def __init__(self, parent, parameters=None, commit=None):
        super().__init__(parent)
        self.setWindowTitle("Эскиз")
        self.parameters = copy.deepcopy(parameters) if parameters is not None else {
            "plane": "XY", "entities": [], "constraints": []}
        self.commit = commit
        self.canvas = Canvas()
        self.canvas.clicked.connect(self.draw_point)
        self.canvas.finished.connect(self.finish_polyline)
        self.plane = QtWidgets.QComboBox()
        self.plane.addItems(sketch.PLANES)
        if "face" in self.parameters:
            self.plane.addItem("Плоская грань")
            self.plane.setCurrentIndex(self.plane.count() - 1)
            self.plane.setEnabled(False)
        else:
            self.plane.setCurrentText(self.parameters["plane"])
        self.plane.currentTextChanged.connect(lambda value: self.parameters.update(plane=value))
        self.tool = QtWidgets.QComboBox()
        for key, (label, _) in TOOLS.items():
            self.tool.addItem(label, key)
        self.tool.currentIndexChanged.connect(self.clear_points)
        self.entities = QtWidgets.QListWidget()
        self.constraints = QtWidgets.QListWidget()
        self.status = QtWidgets.QLabel()
        self.status.setWordWrap(True)
        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                                    QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.apply_to_document)
        self.buttons.rejected.connect(self.reject)
        header = QtWidgets.QHBoxLayout()
        header.addWidget(QtWidgets.QLabel("Плоскость"))
        header.addWidget(self.plane)
        header.addWidget(self.tool, 1)
        body = QtWidgets.QHBoxLayout()
        sidebar = QtWidgets.QVBoxLayout()
        sidebar.addWidget(QtWidgets.QLabel("Кривые"))
        sidebar.addWidget(self.entities)
        sidebar.addWidget(QtWidgets.QLabel("Ограничения"))
        sidebar.addWidget(self.constraints)
        for title, action in [("Добавить ограничение", self.add_constraint),
                              ("Изменить размер", self.edit_dimension),
                              ("Удалить ограничение", self.delete_constraint),
                              ("Удалить кривую", self.delete_entity)]:
            button = QtWidgets.QPushButton(title)
            button.clicked.connect(action)
            sidebar.addWidget(button)
        body.addWidget(self.canvas, 1)
        body.addLayout(sidebar)
        layout = QtWidgets.QVBoxLayout(self)
        layout.addLayout(header)
        layout.addLayout(body)
        layout.addWidget(self.status)
        layout.addWidget(self.buttons)
        self.refresh()

    def apply_to_document(self):
        if self.canvas.pending:
            self.status.setText("Заверши текущий инструмент правой кнопкой мыши")
            return
        if self.commit is None or self.commit(self.parameters):
            self.accept()

    def clear_points(self):
        self.canvas.pending.clear()
        self.canvas.update()

    def draw_point(self, point):
        pending = self.canvas.pending
        if pending and pending[-1] == point:
            return
        pending.append(point)
        self.canvas.update()
        kind = self.tool.currentData()
        if kind == "polyline":
            if len(pending) > 2 and point == pending[0]:
                self.finish_polyline()
            return
        if len(pending) < TOOLS[kind][1]:
            return
        points = pending.copy()
        self.clear_points()
        if kind == "rectangle":
            (x1, y1), (x2, y2) = points
            if x1 == x2 or y1 == y2:
                self.status.setText("У прямоугольника должна быть ненулевая ширина и высота")
                return
            self.add_chain([[x1, y1], [x2, y1], [x2, y2], [x1, y2], [x1, y1]], rectangle=True)
        elif kind == "line":
            self.add_chain(points)
        elif kind == "circle":
            self.add_entities([{"type": kind, "id": uuid4().hex, "center": points[0],
                                "radius": math.dist(*points)}], [])
        else:
            self.add_entities([{"type": kind, "id": uuid4().hex, "start": points[0],
                                "through": points[1], "end": points[2]}], [])

    def finish_polyline(self):
        if self.tool.currentData() == "polyline" and len(self.canvas.pending) >= 2:
            points = self.canvas.pending.copy()
            self.clear_points()
            self.add_chain(points)
        else:
            self.clear_points()

    def add_chain(self, points, rectangle=False):
        entities = [{"type": "line", "id": uuid4().hex, "start": a, "end": b}
                    for a, b in zip(points, points[1:])]
        pairs = list(zip(entities, entities[1:]))
        if len(entities) > 2 and points[0] == points[-1]:
            pairs.append((entities[-1], entities[0]))
        constraints = [sketch.new_constraint("coincident", [{"entity": a["id"], "point": "end"},
                                                            {"entity": b["id"], "point": "start"}])
                       for a, b in pairs]
        if rectangle:
            constraints.extend(sketch.new_constraint("horizontal" if index % 2 == 0 else "vertical",
                                                     [{"entity": entity["id"]}])
                               for index, entity in enumerate(entities))
        self.add_entities(entities, constraints)

    def add_entities(self, entities, constraints):
        candidate = copy.deepcopy(self.parameters)
        candidate["entities"].extend(entities)
        candidate["constraints"].extend(constraints)
        self.apply(candidate)

    def apply(self, candidate):
        if candidate["entities"]:
            try:
                sketch.solve(candidate)
            except Exception as error:
                self.status.setText(str(error))
                return False
        self.parameters = candidate
        self.refresh()
        return True

    def refresh(self):
        self.entities.clear()
        self.constraints.clear()
        entities = self.parameters["entities"]
        for index, entity in enumerate(entities, 1):
            self.entities.addItem(f'{index}. {TOOLS[entity["type"]][0]}')
        for item in self.parameters["constraints"]:
            label = sketch.CONSTRAINTS[item["type"]][-1]
            if "value" in item:
                label += f' = {item["value"]:g}'
            self.constraints.addItem(label)
        self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setEnabled(bool(entities))
        self.canvas.edges = []
        if entities:
            self.canvas.edges, dof = sketch.solve(self.parameters)
            _, issue = sketch.profile(self.canvas.edges)
            contour = {"open_profile": "Контур открыт", "invalid_profile": "Контур недопустим",
                       None: "Контур замкнут"}[issue]
            state = "Эскиз полностью определён" if dof == 0 else f"Степеней свободы: {dof}"
            self.status.setText(f"{state} · {contour} · ПКМ завершает ломаную")
        else:
            self.status.setText("Укажи точки мышью. Колесо меняет масштаб.")
        self.canvas.update()

    def add_constraint(self):
        if not self.parameters["entities"]:
            return
        dialog = ConstraintDialog(self, self.parameters["entities"])
        if dialog.exec():
            self.add_entities([], [dialog.constraint()])

    def edit_dimension(self):
        row = self.constraints.currentRow()
        if row < 0:
            return
        candidate = copy.deepcopy(self.parameters)
        item = candidate["constraints"][row]
        if "value" not in item:
            return
        value, ok = QtWidgets.QInputDialog.getDouble(self, "Размер", "Значение", item["value"],
                                                     -1e9, 1e9, 8)
        if ok:
            item["value"] = value
            self.apply(candidate)

    def delete_constraint(self):
        row = self.constraints.currentRow()
        if row >= 0:
            candidate = copy.deepcopy(self.parameters)
            candidate["constraints"].pop(row)
            self.apply(candidate)

    def delete_entity(self):
        row = self.entities.currentRow()
        if row >= 0:
            candidate = copy.deepcopy(self.parameters)
            entity_id = candidate["entities"].pop(row)["id"]
            candidate["constraints"] = [item for item in candidate["constraints"]
                                        if all(ref.get("entity") != entity_id for ref in item["refs"])]
            self.apply(candidate)


class ConstraintDialog(QtWidgets.QDialog):
    def __init__(self, parent, entities):
        super().__init__(parent)
        self.setWindowTitle("Добавить ограничение")
        self.entities = entities
        self.kind = QtWidgets.QComboBox()
        for name, (_, _, _, label) in sketch.CONSTRAINTS.items():
            self.kind.addItem(label, name)
        self.refs = [QtWidgets.QComboBox(), QtWidgets.QComboBox()]
        self.value = QtWidgets.QDoubleSpinBox()
        self.value.setRange(-1e9, 1e9)
        self.value.setDecimals(8)
        self.value.setValue(10)
        self.buttons = QtWidgets.QDialogButtonBox(QtWidgets.QDialogButtonBox.StandardButton.Ok |
                                                    QtWidgets.QDialogButtonBox.StandardButton.Cancel)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.layout = QtWidgets.QFormLayout(self)
        self.layout.addRow("Тип", self.kind)
        for index, choice in enumerate(self.refs, 1):
            self.layout.addRow(f"Объект {index}", choice)
        self.layout.addRow("Размер", self.value)
        self.layout.addRow(self.buttons)
        self.kind.currentIndexChanged.connect(self.refresh)
        self.refresh()

    def refresh(self):
        kind = self.kind.currentData()
        _, signature, has_value, _ = sketch.CONSTRAINTS[kind]
        for index, choice in enumerate(self.refs):
            choice.clear()
            self.layout.setRowVisible(choice, index < len(signature))
            if index >= len(signature):
                continue
            point_mode = signature[index] == "P"
            for number, entity in enumerate(self.entities, 1):
                entity_type = entity["type"]
                if kind in sketch.LINE_ONLY and entity_type != "line":
                    continue
                if kind in ("diameter", "radius") and entity_type not in ("circle", "arc"):
                    continue
                if point_mode:
                    for point in sketch.POINTS[entity_type]:
                        choice.addItem(f"{number} · {POINT_LABELS[point]}",
                                       {"entity": entity["id"], "point": point})
                else:
                    choice.addItem(f'{number} · {TOOLS[entity_type][0]}', {"entity": entity["id"]})
            if point_mode:
                choice.addItem("Начало координат", {"point": "origin"})
        self.layout.setRowVisible(self.value, has_value)
        self.value.setSuffix(" °" if kind == "angle" else " мм")
        self.buttons.button(QtWidgets.QDialogButtonBox.StandardButton.Ok).setEnabled(
            all(choice.count() for choice in self.refs[:len(signature)]))

    def constraint(self):
        kind = self.kind.currentData()
        _, signature, has_value, _ = sketch.CONSTRAINTS[kind]
        return sketch.new_constraint(kind, [choice.currentData() for choice in self.refs[:len(signature)]],
                                     self.value.value() if has_value else None)
