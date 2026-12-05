cmake_minimum_required(VERSION 3.20)
project(CADStage LANGUAGES NONE)

find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
execute_process(
    COMMAND "${Python3_EXECUTABLE}" -c "import FreeCAD, Part, Mesh, MeshPart, Sketcher; from PySide6 import QtWidgets"
    RESULT_VARIABLE dependencies_status
)
if(NOT dependencies_status STREQUAL "0")
    message(FATAL_ERROR "Use -DPython3_EXECUTABLE=<Python with FreeCAD bindings and PySide6>")
endif()

enable_testing()
add_test(NAME cad_smoke COMMAND "${Python3_EXECUTABLE}" -m unittest discover -s tests -v)
set_tests_properties(cad_smoke PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    ENVIRONMENT "QT_QPA_PLATFORM=offscreen"
)
