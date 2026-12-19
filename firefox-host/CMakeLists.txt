find_package(Qt6 REQUIRED COMPONENTS WaylandCompositor)
pkg_check_modules(WaylandServer REQUIRED IMPORTED_TARGET wayland-server)
pkg_check_modules(WaylandClient REQUIRED IMPORTED_TARGET wayland-client)

qt_add_executable(firefox-host main.cpp clipboard.cpp)
target_link_libraries(firefox-host PRIVATE Qt6::Quick Qt6::WaylandCompositor PkgConfig::WaylandServer)
qt_add_resources(firefox-host host PREFIX "/" FILES Host.qml input.html)

add_test(NAME missing-firefox COMMAND firefox-host)
set_tests_properties(missing-firefox PROPERTIES
    ENVIRONMENT "PATH=${CMAKE_CURRENT_BINARY_DIR}/empty-path"
    PASS_REGULAR_EXPRESSION "Firefox not found on PATH")

add_executable(clipboard-test clipboard-test.cpp)
target_link_libraries(clipboard-test PRIVATE PkgConfig::WaylandClient)
add_test(NAME firefox-host COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/launcher.sh" $<TARGET_FILE:firefox-host> $<TARGET_FILE:clipboard-test>)
set_tests_properties(firefox-host PROPERTIES TIMEOUT 10)
