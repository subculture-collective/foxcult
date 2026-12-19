cmake_minimum_required(VERSION 3.21)
project(omafoxx LANGUAGES CXX)

find_package(Qt6 6.5 REQUIRED COMPONENTS Quick WaylandCompositor Network Test)
find_package(PkgConfig REQUIRED)
pkg_check_modules(WaylandServer REQUIRED IMPORTED_TARGET wayland-server)
qt_standard_project_setup()

qt_add_executable(omafoxx-helper src/helper.cpp)
target_link_libraries(omafoxx-helper PRIVATE Qt6::Core)

qt_add_executable(omafoxx src/main.cpp src/titlebridge.cpp src/startup.cpp)
add_dependencies(omafoxx omafoxx-helper)
target_link_libraries(omafoxx PRIVATE Qt6::Quick Qt6::WaylandCompositor Qt6::Network PkgConfig::WaylandServer)
qt_add_resources(omafoxx host PREFIX "/" FILES src/Host.qml src/userChrome.css tests/input.html
    extension/manifest.json extension/title.js)

target_sources(omafoxx PRIVATE src/clipboard.cpp)

enable_testing()
add_test(NAME missing-firefox COMMAND omafoxx)
set_tests_properties(missing-firefox PROPERTIES
    ENVIRONMENT "PATH=${CMAKE_CURRENT_BINARY_DIR}/empty-path"
    PASS_REGULAR_EXPRESSION "Firefox not found on PATH")

pkg_check_modules(WaylandClient REQUIRED IMPORTED_TARGET wayland-client)
add_executable(clipboard-test tests/clipboard.cpp)
target_link_libraries(clipboard-test PRIVATE PkgConfig::WaylandClient)

add_test(NAME launcher COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/launcher.sh" $<TARGET_FILE:omafoxx> $<TARGET_FILE:clipboard-test>)
set_tests_properties(launcher PROPERTIES TIMEOUT 10)

find_package(Python3 COMPONENTS Interpreter)
if(Python3_Interpreter_FOUND)
    add_test(NAME startup COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/startup.py" $<TARGET_FILE:omafoxx>)
    set_tests_properties(startup PROPERTIES TIMEOUT 15)
endif()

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
