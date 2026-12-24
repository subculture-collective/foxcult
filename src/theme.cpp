#include "theme.h"

#include <algorithm>
#include <cmath>
#include <optional>

#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QFont>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPalette>
#include <QQuickStyle>
#include <QRegularExpression>
#include <QtQml>

// Omarchy replaces this folder for every new theme.
static QString themeFolder() { return QDir::homePath() + "/.local/state/omarchy/current/theme"; }

// As WCAG measures them.
static double luminance(const QColor &color)
{
    const auto part = [](double value) {
        return value <= 0.04045 ? value / 12.92 : std::pow((value + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * part(color.redF()) + 0.7152 * part(color.greenF())
        + 0.0722 * part(color.blueF());
}

static double contrast(const QColor &one, const QColor &other)
{
    const auto [dark, light] = std::minmax({luminance(one), luminance(other)});
    return (light + 0.05) / (dark + 0.05);
}

static QColor mix(const QColor &under, const QColor &over, double share)
{
    const auto part = [share](int a, int b) { return qRound(a + (b - a) * share); };
    return QColor(part(under.red(), over.red()), part(under.green(), over.green()),
                  part(under.blue(), over.blue()));
}

struct Colors {
    QColor background{0x1a, 0x1b, 0x26}, foreground{Qt::white}, accent{0x7a, 0xa2, 0xf7},
        red{0xf7, 0x76, 0x8e}, green{0x9e, 0xce, 0x6a}, yellow{0xe0, 0xaf, 0x68};

    // A color with enough of the text's to stand out this much.
    QColor readable(const QColor &color, double wanted, const QColor &under) const
    {
        QColor found = color;
        for (int tenths = 1; contrast(found, under) < wanted && tenths <= 10; ++tenths)
            found = mix(color, foreground, tenths / 10.0);
        return found;
    }
};

static std::optional<Colors> readColors(const QString &path)
{
    QFile file(path);
    if (!file.open(QIODevice::ReadOnly))
        return {};
    static const QRegularExpression line(
        R"(^\s*(\w+)\s*=\s*["']?(#[0-9a-fA-F]{6})\b)", QRegularExpression::MultilineOption);
    QHash<QString, QColor> named;
    for (const auto &match : line.globalMatch(QString::fromUtf8(file.read(1 << 16))))
        named.insert(match.captured(1), QColor(match.captured(2)));
    // Older themes have other names, which Omarchy's own omarchy-theme-color also takes.
    const auto first = [&](const QStringList &names, QColor &color) {
        const auto name = std::ranges::find_if(names, [&](auto &name) { return named.contains(name); });
        if (name == names.end())
            return false;
        color = named[*name];
        return true;
    };
    Colors colors;
    // The lowest contrast among Omarchy's themes is 6.7. A broken file often gives 1.
    if (!first({"background", "bg", "color0"}, colors.background)
        || !first({"foreground", "fg", "color7"}, colors.foreground)
        || contrast(colors.background, colors.foreground) < 3)
        return {};
    first({"accent", "blue", "color4"}, colors.accent);
    first({"red", "color1"}, colors.red);
    first({"green", "color2"}, colors.green);
    first({"yellow", "color3"}, colors.yellow);
    return colors;
}

static QPalette paletteOf(const Colors &colors, const QColor &accent, const QColor &chosen)
{
    const QColor &window = colors.background, &text = colors.foreground;
    const QColor field = mix(window, text, 0.05);
    const QColor line = mix(window, text, 0.25);
    QPalette palette(window);
    for (const auto &[role, color] : {std::pair{QPalette::Window, window},
                                      {QPalette::WindowText, text},
                                      {QPalette::Base, field},
                                      {QPalette::Text, text},
                                      {QPalette::Button, field},
                                      {QPalette::ButtonText, text},
                                      {QPalette::AlternateBase, mix(window, text, 0.1)}, // Hovered.
                                      {QPalette::Mid, line},
                                      {QPalette::Dark, text},
                                      {QPalette::PlaceholderText, colors.readable(mix(window, text, 0.65), 4.5, chosen)},
                                      {QPalette::Highlight, accent},
                                      {QPalette::Accent, accent},
                                      {QPalette::HighlightedText,
                                       luminance(accent) > 0.179 ? Qt::black : Qt::white},
                                      {QPalette::Link, colors.readable(accent, 4.5, window)},
                                      {QPalette::ToolTipBase, field},
                                      {QPalette::ToolTipText, text}})
        palette.setColor(role, color);
    for (const auto role : {QPalette::WindowText, QPalette::Text, QPalette::ButtonText})
        palette.setColor(QPalette::Disabled, role, mix(window, text, 0.45));
    return palette;
}

void Theme::follow(QGuiApplication *app)
{
    QQuickStyle::setStyle("Foxcult.Look");
    qmlRegisterSingletonInstance("Foxcult", 1, 0, "Theme", new Theme(app));
}

Theme::Theme(QObject *parent) : QObject(parent)
{
    // The size that `omarchy display text size` sets for the desktop, in pixels.
    int size = 0;
    for (const QString &path : {QDir::homePath() + "/.config/omarchy/shell.toml",
                                themeFolder() + "/shell.toml"}) {
        QFile file(path);
        static const QRegularExpression line(R"(^\s*base-size\s*=\s*(\d{1,3})\b)",
                                             QRegularExpression::MultilineOption);
        if (!size && file.open(QIODevice::ReadOnly))
            size = line.match(QString::fromUtf8(file.read(1 << 16))).captured(1).toInt();
    }
    m_scale = std::clamp(size ? size : 12, 8, 40) / 12.0;
    m_small = px(11);
    QFont font("monospace");
    font.setPixelSize(px(13));
    // Omarchy's font would join the signs of an address, such as ://, into one.
    font.setFeature("calt", 0);
    QGuiApplication::setFont(font);

    // A new theme makes several changes at once.
    m_pause.setSingleShot(true);
    m_pause.setInterval(80);
    connect(&m_pause, &QTimer::timeout, this, &Theme::read);
    connect(&m_watcher, &QFileSystemWatcher::directoryChanged, &m_pause, qOverload<>(&QTimer::start));
    connect(&m_watcher, &QFileSystemWatcher::fileChanged, &m_pause, qOverload<>(&QTimer::start));
    read();

    const QByteArray hyprland = qgetenv("HYPRLAND_INSTANCE_SIGNATURE");
    if (hyprland.isEmpty())
        return;
    connect(&m_hyprland, &QLocalSocket::readyRead, this, [this] {
        while (m_hyprland.canReadLine()) {
            if (m_hyprland.readLine().startsWith("configreloaded>>"))
                askRounding();
        }
    });
    const QString folder = qEnvironmentVariable("XDG_RUNTIME_DIR") + "/hypr/" + hyprland;
    m_hyprland.connectToServer(folder + "/.socket2.sock", QIODevice::ReadOnly);
    askRounding();
}

void Theme::read()
{
    // The watcher forgets what was replaced. The folder above sees a new theme come.
    const QString folder = themeFolder();
    m_watcher.addPaths({QFileInfo(folder).path(), folder, folder + "/colors.toml"});
    const Colors colors = readColors(folder + "/colors.toml").value_or(Colors());
    const QColor accent = colors.readable(colors.accent, 3, colors.background);
    m_chosen = mix(colors.background, accent, 0.2);
    m_bad = colors.readable(colors.red, 4.5, colors.background);
    m_good = colors.readable(colors.green, 4.5, colors.background);
    m_warning = colors.readable(colors.yellow, 4.5, colors.background);
    QGuiApplication::setPalette(paletteOf(colors, accent, m_chosen));
    Q_EMIT changed();
}

void Theme::askRounding()
{
    auto *hyprctl = new QLocalSocket(this);
    connect(hyprctl, &QLocalSocket::connected, hyprctl,
            [hyprctl] { hyprctl->write("j/getoption decoration:rounding"); });
    connect(hyprctl, &QLocalSocket::readyRead, this, [this, hyprctl] {
        const auto answer = QJsonDocument::fromJson(hyprctl->readAll()).object();
        m_radius = std::clamp(answer["int"].toInt(m_radius), 0, 20);
        Q_EMIT changed();
    });
    connect(hyprctl, &QLocalSocket::disconnected, hyprctl, &QObject::deleteLater);
    connect(hyprctl, &QLocalSocket::errorOccurred, hyprctl, &QObject::deleteLater);
    hyprctl->connectToServer(m_hyprland.serverName().replace(".socket2.", ".socket."));
}
