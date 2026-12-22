#include "profile.h"

#include <unistd.h>

#include <QDir>
#include <QFileInfo>
#include <QStandardPaths>

static bool privateDirectory(const QString &path)
{
    const QFileInfo info(path);
    return info.isDir() && info.canonicalFilePath() == path && info.ownerId() == geteuid()
        && !(info.permissions() & (QFile::ReadGroup | QFile::WriteGroup | QFile::ExeGroup
                                   | QFile::ReadOther | QFile::WriteOther | QFile::ExeOther));
}

static Profile unusable(const QString &path, const QString &reason)
{
    Profile result;
    result.problem = "Foxcult cannot use its profile directory: " + path;
    result.recovery = reason;
    return result;
}

Profile openProfile(bool disposable)
{
    Profile result;
    if (disposable) {
        const auto runtime = QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation);
        result.disposable = std::make_unique<QTemporaryDir>(runtime + "/foxcult-XXXXXX");
        if (!result.disposable->isValid())
            return unusable(runtime, result.disposable->errorString());
        result.path = result.disposable->path();
        return result;
    }

    const QString configured = qEnvironmentVariable("XDG_DATA_HOME");
    const QString data = QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation);
    if ((!configured.isEmpty() && !QDir::isAbsolutePath(configured)) || !QDir::isAbsolutePath(data))
        return unusable(configured, "Set XDG_DATA_HOME to an absolute path, or unset it.");
    const QString root = data + "/foxcult";
    const QString path = root + "/profile";

    // Check existing parents before mkpath can create anything through a link.
    QFileInfo parent(data);
    while (!parent.exists() && !parent.isSymLink())
        parent.setFile(parent.absolutePath());
    if (parent.canonicalFilePath() != parent.filePath() || !QDir().mkpath(data)
        || QFileInfo(data).canonicalFilePath() != data)
        return unusable(path, "Its parent directories must be writable and must not be links.");

    const auto mode = QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner;
    const QString privacy = "It must be a real directory that only you can open. Check its owner, "
                            "then run:\n\nchmod 700 \"%1\"";
    QDir().mkdir(root, mode);
    if (!privateDirectory(root))
        return unusable(root, privacy.arg(root));

    result.root = root;

    // Lock before touching Gecko's files, even on first launch.
    result.lock = std::make_unique<QLockFile>(root + "/profile.lock");
    result.lock->setStaleLockTime(0);
    if (!result.lock->tryLock()) {
        if (result.lock->error() != QLockFile::LockFailedError)
            return unusable(root, "Foxcult cannot write there. Check that the disk has room and "
                                  "that you may write to the directory.");
        result.running = true;
        result.problem = "Foxcult is already running.";
        result.recovery = "Switch to its window, or close it and try again.";
        return result;
    }
    QDir().mkdir(path, mode);
    if (!privateDirectory(path))
        return unusable(path, privacy.arg(path));
    // Gecko keeps its files in .mozilla. Anything else here belongs to another program,
    // such as the Firefox prototype that used the same path.
    if (!QFileInfo::exists(path + "/.mozilla")
        && !QDir(path).isEmpty(QDir::AllEntries | QDir::Hidden | QDir::NoDotAndDotDot))
        return unusable(path, "It holds files that Foxcult did not create. Move them away and try "
                              "again.");
    result.path = path;
    return result;
}
