cmake_minimum_required(VERSION 3.21)
project(foxcult LANGUAGES C CXX)

find_package(Qt6 6.9 REQUIRED COMPONENTS Network Quick QuickControls2)
find_package(PkgConfig REQUIRED)
qt_standard_project_setup()
enable_testing()

# The stock Firefox prototype, kept for comparison.
option(FOXCULT_FIREFOX_HOST "Build the stock Firefox comparison window" OFF)
if(FOXCULT_FIREFOX_HOST)
    add_subdirectory(firefox-host)
endif()

# What Foxcult's windows are drawn with, in the colors of the desktop's theme.
file(GLOB look CONFIGURE_DEPENDS src/look/*)
function(add_look name)
    target_sources(${name} PRIVATE src/theme.cpp)
    target_link_libraries(${name} PRIVATE Qt6::Network Qt6::QuickControls2)
    qt_add_resources(${name} look PREFIX "/qt/qml/Foxcult/Look" BASE src/look FILES ${look})
endfunction()

add_executable(theme-test tests/theme.cpp)
target_include_directories(theme-test PRIVATE src)
add_look(theme-test)
add_test(NAME theme COMMAND python3 "${CMAKE_CURRENT_SOURCE_DIR}/tests/theme.py" $<TARGET_FILE:theme-test>)
set_tests_properties(theme PROPERTIES TIMEOUT 60)

# The launcher reports problems with the engine. Test it against a stand-in engine.
function(add_launcher name engine engine_build)
    qt_add_executable(${name} src/launcher.cpp src/problem.cpp)
    add_look(${name})
    target_compile_definitions(${name} PRIVATE FOXCULT_ENGINE="${engine}"
        FOXCULT_ENGINE_BUILD="${engine_build}" FOXCULT_BUILD="${CMAKE_BINARY_DIR}")
    qt_add_resources(${name} problem PREFIX "/" FILES src/Problem.qml)
endfunction()
add_launcher(launcher-test "${CMAKE_CURRENT_BINARY_DIR}/test/fake/engine" 20260102030405)
set_target_properties(launcher-test PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${CMAKE_CURRENT_BINARY_DIR}/test")
add_test(NAME launcher COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/launcher.sh" $<TARGET_FILE:launcher-test>)
set_tests_properties(launcher PROPERTIES TIMEOUT 30)

add_executable(profile-test tests/profile.cpp src/instance.cpp src/profile.cpp)
target_include_directories(profile-test PRIVATE src)
target_link_libraries(profile-test PRIVATE Qt6::Core)
add_test(NAME profile COMMAND sh "${CMAKE_CURRENT_SOURCE_DIR}/tests/profile.sh" $<TARGET_FILE:profile-test>)
set_tests_properties(profile PROPERTIES TIMEOUT 60)

# Asks a running Foxcult for the tabs that the user grants.
add_executable(foxcultctl src/foxcultctl.cpp src/mcp.cpp)
target_link_libraries(foxcultctl PRIVATE Qt6::Network)
add_executable(agents-test tests/agents.cpp src/agents.cpp)
target_include_directories(agents-test PRIVATE src)
target_link_libraries(agents-test PRIVATE Qt6::Network)
add_test(NAME agents COMMAND python3 "${CMAKE_CURRENT_SOURCE_DIR}/tests/agents.py"
    $<TARGET_FILE:agents-test> $<TARGET_FILE:foxcultctl>)
set_tests_properties(agents PROPERTIES TIMEOUT 60)
add_test(NAME mcp COMMAND python3 "${CMAKE_CURRENT_SOURCE_DIR}/tests/mcp.py"
    $<TARGET_FILE:agents-test> $<TARGET_FILE:foxcultctl>)
set_tests_properties(mcp PROPERTIES TIMEOUT 60)

# See tests/gecko/README.md for how to prepare and build the engine.
set(FOXCULT_GECKO "" CACHE PATH "Directory where tests/gecko/window/build.sh built the engine")
if(NOT FOXCULT_GECKO)
    message(WARNING "FOXCULT_GECKO is not set, so only the tests are built, not Foxcult.")
    return()
endif()
file(STRINGS "${FOXCULT_GECKO}/engine/platform.ini" engine_build REGEX "^BuildID=")
string(REPLACE "BuildID=" "" engine_build "${engine_build}")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${FOXCULT_GECKO}/engine/platform.ini")
add_launcher(foxcult "${FOXCULT_GECKO}/engine" "${engine_build}")

find_package(Qt6 REQUIRED COMPONENTS GuiPrivate WaylandClient)
pkg_check_modules(EngineLibraries REQUIRED IMPORTED_TARGET nspr egl gio-2.0)
qt_add_executable(foxcult-browser src/main.cpp src/geckoview.cpp src/layouts.cpp src/instance.cpp
    src/problem.cpp src/profile.cpp src/programs.cpp src/awake.cpp src/agents.cpp
    "${FOXCULT_GECKO}/view/src/qmessagepump.h" "${FOXCULT_GECKO}/view/src/qmessagepump.cpp"
    "${FOXCULT_GECKO}/view/src/EmbedQtKeyUtils.cpp"
    "${FOXCULT_GECKO}/view/src/runtime/qmozruntime_p.cpp")
add_dependencies(foxcult foxcult-browser)
add_look(foxcult-browser)
pkg_get_variable(protocols wayland-protocols pkgdatadir)
qt_generate_wayland_protocol_client_sources(foxcult-browser PRIVATE_CODE
    FILES "${protocols}/unstable/idle-inhibit/idle-inhibit-unstable-v1.xml")
qt_add_resources(foxcult-browser browser PREFIX "/" FILES src/Browser.qml src/Chooser.qml
    src/Choices.qml src/PageDialog.qml src/Problem.qml src/Shortcuts.qml src/Notes.qml
    src/CommandPalette.qml)
target_compile_features(foxcult-browser PRIVATE cxx_std_20)
target_compile_options(foxcult-browser PRIVATE -include mozilla-config.h)
target_compile_definitions(foxcult-browser PRIVATE FOXCULT_ENGINE="${FOXCULT_GECKO}/engine"
    XPCOM_GLUE=1 XPCOM_GLUE_USE_NSPR=1 MOZ_GLUE_IN_PROGRAM=1 QT_NO_DEBUG)
target_include_directories(foxcult-browser PRIVATE "${FOXCULT_GECKO}/view/src")
target_include_directories(foxcult-browser SYSTEM PRIVATE "${FOXCULT_GECKO}/obj/dist/include")
# libxul resolves mozglue from the executable, so link all of it and export it.
set_target_properties(foxcult-browser PROPERTIES ENABLE_EXPORTS ON BUILD_RPATH "${FOXCULT_GECKO}/engine")
# libxul finds its own libraries through this executable, which only the older RPATH allows.
target_link_options(foxcult-browser PRIVATE -Wl,--disable-new-dtags)
target_link_directories(foxcult-browser PRIVATE "${FOXCULT_GECKO}/obj/dist/sdk/lib" "${FOXCULT_GECKO}/engine")
target_link_libraries(foxcult-browser PRIVATE Qt6::GuiPrivate Qt6::WaylandClient PkgConfig::EngineLibraries
    -Wl,--whole-archive mozglue -Wl,--no-whole-archive xul xpcomglue ${CMAKE_DL_LIBS})

# `cmake --install build --prefix ~/.local` gives one user a Foxcult that needs no build folder:
# its programs beside their own copy of the engine, two commands, a desktop entry and an icon.
# The launcher knows an installed Foxcult by the lib/foxcult folder.
install(TARGETS foxcult foxcult-browser foxcultctl RUNTIME DESTINATION lib/foxcult)
set_target_properties(foxcult-browser PROPERTIES INSTALL_RPATH "$ORIGIN/engine")
# Files of an older engine must not stay, and a running Foxcult keeps the ones it has open.
install(CODE [[file(REMOVE_RECURSE "$ENV{DESTDIR}${CMAKE_INSTALL_PREFIX}/lib/foxcult/engine")]])
# Without the programs that only build and test the engine.
install(DIRECTORY "${FOXCULT_GECKO}/engine/" DESTINATION lib/foxcult/engine
    USE_SOURCE_PERMISSIONS REGEX "/(xpcshell|nsinstall|rapl)$" EXCLUDE)
install(FILES src/foxcult.svg DESTINATION share/icons/hicolor/scalable/apps)
install(SCRIPT src/install.cmake)
