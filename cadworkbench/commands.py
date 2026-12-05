from .api import dispatch


MODELING_COMMANDS = ("PartDesign_Body", "PartDesign_NewSketch", "PartDesign_Pad",
                     "PartDesign_Pocket", "PartDesign_Revolution", "PartDesign_Fillet",
                     "PartDesign_Chamfer", "PartDesign_Mirrored", "PartDesign_LinearPattern",
                     "PartDesign_PolarPattern")


def register(app, gui):
    import PartDesignGui  # Registers the native Part Design commands.

    gui.addCommand("CAD_Platform", PlatformCommand(app, gui))
    return list(MODELING_COMMANDS), ["CAD_Platform"]


class PlatformCommand:
    def __init__(self, app, gui):
        self.app, self.gui = app, gui

    def GetResources(self):
        return {"MenuText": "Создать Т-платформу",
                "ToolTip": "Пример параметрической детали, созданной через API CAD"}

    def Activated(self):
        doc = self.app.ActiveDocument or self.app.newDocument("CAD")
        dispatch(doc, "example.t_platform")
        view = self.gui.activeDocument().activeView()
        view.viewAxonometric()
        view.fitAll()
