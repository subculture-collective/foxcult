cmake_minimum_required(VERSION 3.21)
project(foxcult LANGUAGES CXX)

find_package(Qt6 6.5 REQUIRED COMPONENTS Quick WaylandCompositor)
find_package(PkgConfig REQUIRED)
pkg_check_modules(WaylandServer REQUIRED IMPORTED_TARGET wayland-server)
qt_standard_project_setup()

qt_add_executable(foxcult src/main.cpp)
target_link_libraries(foxcult PRIVATE Qt6::Quick Qt6::WaylandCompositor PkgConfig::WaylandServer)
qt_add_resources(foxcult host PREFIX "/" FILES src/Host.qml tests/input.html)

target_sources(foxcult PRIVATE src/clipboard.cpp)

enable_testing()
add_test(NAME missing-firefox COMMAND foxcult)
set_tests_properties(missing-firefox PROPERTIES
    ENVIRONMENT "PATH=${CMAKE_CURRENT_BINARY_DIR}/empty-path"
    PASS_REGULAR_EXPRESSION "Firefox not found on PATH")

pkg_check_modules(WaylandClient REQUIRED IMPORTED_TARGET wayland-client)
add_executable(clipboard-test tests/clipboard.cpp)
target_link_libraries(clipboard-test PRIVATE PkgConfig::WaylandClient)

add_test(NAME launcher COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/launcher.sh" $<TARGET_FILE:foxcult> $<TARGET_FILE:clipboard-test>)
set_tests_properties(launcher PROPERTIES TIMEOUT 10)
