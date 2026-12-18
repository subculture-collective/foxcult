cmake_minimum_required(VERSION 3.21)
project(omafoxx LANGUAGES CXX)

find_package(Qt6 6.5 REQUIRED COMPONENTS Quick WaylandCompositor)
find_package(PkgConfig REQUIRED)
pkg_check_modules(WaylandServer REQUIRED IMPORTED_TARGET wayland-server)
qt_standard_project_setup()

qt_add_executable(omafoxx src/main.cpp)
target_link_libraries(omafoxx PRIVATE Qt6::Quick Qt6::WaylandCompositor PkgConfig::WaylandServer)
qt_add_resources(omafoxx host PREFIX "/" FILES src/Host.qml tests/input.html)

enable_testing()
add_test(NAME missing-firefox COMMAND omafoxx)
set_tests_properties(missing-firefox PROPERTIES
    ENVIRONMENT "PATH=${CMAKE_CURRENT_BINARY_DIR}/empty-path"
    PASS_REGULAR_EXPRESSION "Firefox not found on PATH")

add_test(NAME launcher COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/launcher.sh" $<TARGET_FILE:omafoxx>)
set_tests_properties(launcher PROPERTIES TIMEOUT 10)
