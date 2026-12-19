#pragma once

#include <memory>

#include <QLockFile>
#include <QString>
#include <QTemporaryDir>

// The profile stays locked, and a disposable one exists, for as long as this does.
struct Profile
{
    QString path;
    QString problem;
    QString recovery;
    std::unique_ptr<QLockFile> lock;
    std::unique_ptr<QTemporaryDir> disposable;
};

Profile openProfile(bool disposable);
