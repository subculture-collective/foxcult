// Check the engine before the browser links to it, so a missing or rebuilt engine
// gives a recovery step instead of a dynamic loader error or a crash.
#include "problem.h"

#include <unistd.h>

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QProcessEnvironment>
#include <QSettings>

static QString engineProblem(const QString &engine)
{
    for (const char *name : {"libxul.so", "plugin-container", "platform.ini", "greprefs.js",
                             "components/EmbedLiteJSComponents.manifest",
                             "chrome/EmbedLiteJSScripts.manifest",
                             "chrome/EmbedLiteOverrides.manifest",
                             "chrome/foxcult/foxcult.manifest"}) {
        if (!QFileInfo(engine + '/' + name).isFile())
            return "Foxcult’s browser engine is missing or incomplete: " + engine + '/' + name;
    }
    if (!QFileInfo(engine + "/plugin-container").isExecutable())
        return "Foxcult cannot run the engine’s page process: " + engine + "/plugin-container";
    const auto build = QSettings(engine + "/platform.ini", QSettings::IniFormat)
                           .value("Build/BuildID").toString();
    if (build != FOXCULT_ENGINE_BUILD)
        return "Foxcult was built for engine " FOXCULT_ENGINE_BUILD ", but found "
            + (build.isEmpty() ? QString("an unknown one") : build) + " in " + engine;
    return {};
}

int main(int argc, char **argv)
{
    const QString folder = QFileInfo(QFile::symLinkTarget("/proc/self/exe")).absolutePath();
    const QString browser = folder + "/foxcult-browser";
    // An installed Foxcult has its own copy of the engine, so it needs no build folder.
    const bool installed = folder.endsWith("/lib/foxcult");
    const QString engine = installed ? folder + "/engine" : QStringLiteral(FOXCULT_ENGINE);
    QString problem = engineProblem(engine);
    if (problem.isEmpty() && !QFileInfo(browser).isExecutable())
        problem = "Part of Foxcult is missing: " + browser;
    if (!problem.isEmpty()) {
        QString install;
        if (installed)
            install = QStringLiteral("\ncmake --install \"%1\" --prefix \"%2\"")
                .arg(QStringLiteral(FOXCULT_BUILD), QDir::cleanPath(folder + "/../.."));
        return showProblem(argc, argv, problem, QStringLiteral(
            "From the Foxcult source directory, rebuild the engine and then Foxcult:\n\n"
            "tests/gecko/window/build.sh \"%1\"\ncmake --build \"%2\"%3\n\n"
            "Your tabs’ logins and history are kept. Firefox is not used or changed.")
            .arg(QFileInfo(QStringLiteral(FOXCULT_ENGINE)).path(), QStringLiteral(FOXCULT_BUILD),
                 install));
    }

    // Gecko honors these in any build. Browsing always keeps the sandbox.
    for (const auto &entry : QProcessEnvironment::systemEnvironment().keys()) {
        if (entry.startsWith("MOZ_DISABLE_") && entry.endsWith("_SANDBOX"))
            qunsetenv(qPrintable(entry));
    }
    qputenv("GRE_HOME", QFile::encodeName(engine));
    qputenv("BUILD_GRE_HOME", QFile::encodeName(engine));
    execv(QFile::encodeName(browser).constData(), argv);
    return showProblem(argc, argv, "Could not start " + browser, qt_error_string());
}
