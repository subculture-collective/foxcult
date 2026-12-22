# The parts of an installation that name the folder chosen with --prefix.
get_filename_component(prefix "${CMAKE_INSTALL_PREFIX}" ABSOLUTE)
set(root "$ENV{DESTDIR}${prefix}")

file(MAKE_DIRECTORY "${root}/bin")
foreach(command foxcult foxcultctl)
    file(CREATE_LINK ../lib/foxcult/${command} "${root}/bin/${command}" SYMBOLIC)
endforeach()

# By its whole path, because a desktop may not search ~/.local/bin.
set(command "${prefix}/bin/foxcult")
if(command MATCHES " ")
    set(command "\"${command}\"")
endif()
# No MimeType: a desktop without a default browser would then open links in Foxcult just because
# it is installed. Opting in names this entry, which needs none.
file(WRITE "${root}/share/applications/foxcult.desktop"
"[Desktop Entry]
Type=Application
Name=Foxcult
GenericName=Web Browser
Comment=Browse the web in Spaces
Exec=${command} %u
Icon=foxcult
Terminal=false
Categories=Network;WebBrowser;
StartupNotify=true
StartupWMClass=foxcult
")
message(STATUS "Installing: ${root}/bin/foxcult, ${root}/bin/foxcultctl and ${root}/share/applications/foxcult.desktop")
