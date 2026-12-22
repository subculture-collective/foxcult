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
    QString root; // The profile's private parent directory. Empty for a disposable one.
    bool running = false; // Another Foxcult holds the lock.
    std::unique_ptr<QLockFile> lock;
    std::unique_ptr<QTemporaryDir> disposable;
};

Profile openProfile(bool disposable);
