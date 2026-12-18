cmake_minimum_required(VERSION 3.21)
project(omafoxx LANGUAGES CXX)

find_package(Qt6 6.5 REQUIRED COMPONENTS Quick WaylandCompositor Test)
find_package(PkgConfig REQUIRED)
pkg_check_modules(WaylandServer REQUIRED IMPORTED_TARGET wayland-server)
qt_standard_project_setup()

qt_add_executable(omafoxx-helper src/helper.cpp)
target_link_libraries(omafoxx-helper PRIVATE Qt6::Core)

qt_add_executable(omafoxx src/main.cpp src/titlebridge.cpp)
add_dependencies(omafoxx omafoxx-helper)
target_link_libraries(omafoxx PRIVATE Qt6::Quick Qt6::WaylandCompositor PkgConfig::WaylandServer)
qt_add_resources(omafoxx host PREFIX "/" FILES src/Host.qml tests/input.html)

enable_testing()
add_test(NAME missing-firefox COMMAND omafoxx)
set_tests_properties(missing-firefox PROPERTIES
    ENVIRONMENT "PATH=${CMAKE_CURRENT_BINARY_DIR}/empty-path"
    PASS_REGULAR_EXPRESSION "Firefox not found on PATH")

add_test(NAME launcher COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/launcher.sh" $<TARGET_FILE:omafoxx>)
set_tests_properties(launcher PROPERTIES TIMEOUT 10)

qt_add_executable(bridge-test tests/bridge.cpp src/titlebridge.cpp)
target_include_directories(bridge-test PRIVATE src)
target_link_libraries(bridge-test PRIVATE Qt6::Test)
add_dependencies(bridge-test omafoxx-helper)
add_test(NAME bridge COMMAND bridge-test)
set_tests_properties(bridge PROPERTIES TIMEOUT 30)

find_program(NODE_EXECUTABLE node)
if(NODE_EXECUTABLE)
    add_test(NAME extension COMMAND "${NODE_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/extension.cjs")
endif()
