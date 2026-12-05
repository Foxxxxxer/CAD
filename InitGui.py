import FreeCAD
import FreeCADGui


class CadWorkbench(Workbench):
    MenuText = "CAD"
    ToolTip = "Эскизы и детали с программным управлением"

    def Initialize(self):
        from cadworkbench.commands import register

        modeling, automation = register(FreeCAD, FreeCADGui)
        self.appendToolbar("Моделирование", modeling)
        self.appendToolbar("Автоматизация", automation)
        self.appendMenu("Моделирование", modeling)
        self.appendMenu("Автоматизация", automation)

    def GetClassName(self):
        return "Gui::PythonWorkbench"


FreeCADGui.addWorkbench(CadWorkbench())
