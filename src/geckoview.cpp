#include "geckoview.h"

#include "address.h"

#include <cstring>

#include <vector>

#include <QClipboard>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QFontDatabase>
#include <QGuiApplication>
#include <QImage>
#include <QJsonDocument>
#include <QJsonObject>
#include <QKeySequence>
#include <QLoggingCategory>
#include <QMimeData>
#include <QSaveFile>
#include <QScreen>
#include <QUrl>
#include <QUuid>

#include "awake.h"
#include "EmbedQtKeyUtils.h"
#include "framenode.h"
#include "programs.h"
#include "mozilla/embedlite/EmbedLiteChromeInputSession.h"
#include "mozilla/embedlite/EmbedLiteChromeSession.h"
#include "runtime/qmozruntime_p.h"

using namespace mozilla::embedlite;
using namespace Qt::StringLiterals;

Q_LOGGING_CATEGORY(lcEmbedLiteExt, "foxcult.gecko")

GeckoView::GeckoView()
{
    setFlag(ItemHasContents);
    setFlag(ItemIsFocusScope);
    setAcceptedMouseButtons(Qt::AllButtons);
    setAcceptHoverEvents(true);
    // Save at most every 15 seconds, as Firefox does, and when the window closes.
    m_saving.setSingleShot(true);
    m_saving.setInterval(15000);
    connect(&m_saving, &QTimer::timeout, this, &GeckoView::saveSession);
    connect(this, &GeckoView::splitsChanged, this, &GeckoView::chooseNext);
    connect(this, &GeckoView::splitsChanged, this, [this] {
        if (!m_saving.isActive() && !m_stopping)
            m_saving.start();
    });
}

// Icons come from extensions/Tabs.sys.mjs as this. Qt would load any other address.
constexpr auto ICON = "data:image/png;base64,"_L1;

static bool sameSite(const QVariant &one, const QVariant &other)
{
    return QUrl(one.toString()).authority() == QUrl(other.toString()).authority();
}

void GeckoView::start(const QByteArray &engine, const QByteArray &profile)
{
    if (m_stopping)
        return;
    m_sessionPath = QString::fromUtf8(profile) + "/session.json";
    QFile session(m_sessionPath);
    if (session.open(QIODevice::ReadOnly))
        m_launched = QJsonDocument::fromJson(session.readAll()).object();
    m_reopen = m_launched.value("reopen").toBool(true);
    Q_EMIT reopenChanged();
    m_startPage = m_launched.value("startPage").toBool(true);
    Q_EMIT startPageChanged();
    m_suggestHistory = m_launched.value("suggestHistory").toBool(true);
    Q_EMIT suggestHistoryChanged();
    m_sidebar = m_launched.value("sidebar").toBool(true);
    Q_EMIT sidebarChanged();
    m_agentAccess = m_launched.value("agentAccess").toBool();
    Q_EMIT agentAccessChanged();
    // One key does one thing, whatever the file says.
    QSet<QString> used;
    const QJsonObject shortcuts = m_launched.value("shortcuts").toObject();
    for (auto action = shortcuts.begin(); action != shortcuts.end(); ++action) {
        QStringList keys;
        for (const QJsonValue key : action.value().toArray()) {
            const QString name = QKeySequence(key.toString()).toString();
            if (!name.isEmpty() && !used.contains(name)) {
                keys.append(name);
                used.insert(name);
            }
        }
        m_shortcuts.insert(action.key(), keys);
    }
    Q_EMIT shortcutsChanged();
    for (const QJsonValue item : m_launched.value("rules").toArray()) {
        const QString host = item["host"].toString();
        if (item.toObject().size() == 2 && ruleAt(host) < 0)
            keepRule(host, item["container"].toInt(-1));
    }
    Q_EMIT rulesChanged();
    const QJsonValue spaces = m_launched.value("spaces");
    if (spaces.isArray()) {
        for (const QJsonValue item : spaces.toArray()) {
            const int container = item["container"].toInt();
            if (container <= 0 || spaceAt(container) >= 0)
                continue;
            QVariantMap space{{"container", container},
                              {"name", item["name"].toString()},
                              {"color", item["color"].toString()},
                              {"missing", item["missing"].toBool()},
                              {"archived", item["archived"].toBool()}};
            if (const QVariantList layouts = layoutsFrom(item["layouts"]); !layouts.isEmpty())
                space["layouts"] = layouts;
            m_spaces.append(space);
        }
    } else {
        // Gecko's own Work and Personal containers, which Foxcult used before Spaces had names.
        m_spaces = {QVariantMap{{"container", 2}, {"name", "Work"}, {"color", "orange"},
                                {"missing", false}, {"archived", false}},
                    QVariantMap{{"container", 1}, {"name", "Personal"}, {"color", "blue"},
                                {"missing", false}, {"archived", false}}};
    }
    for (const QJsonValue item : m_launched.value("essentials").toArray()) {
        const QString id = item["id"].toString();
        const QString icon = item["icon"].toString();
        const QByteArray url = webAddress(item["url"].toString());
        if (!id.isEmpty() && essentialAt(id) < 0 && !url.isEmpty())
            m_essentials.append(QVariantMap{
                {"id", id}, {"name", item["name"].toString()}, {"url", QString::fromUtf8(url)},
                {"icon", icon.startsWith(ICON) ? icon : QString()},
                {"container", qMax(-1, item["container"].toInt(-1))}});
    }
    Q_EMIT essentialsChanged();
    for (const QJsonValue item : m_launched.value("groups").toArray()) {
        const QString id = item["id"].toString();
        if (!id.isEmpty() && groupAt(id) < 0)
            m_groups.append(QVariantMap{{"id", id}, {"name", item["name"].toString()},
                                        {"container", item["container"].toInt()},
                                        {"collapsed", item["collapsed"].toBool()}});
    }
    Q_EMIT groupsChanged();
    m_runtime = new QMozRuntime(this, qApp);
    auto *app = m_runtime->embedLiteApp();
    app->SetProfilePath(profile.constData());
    for (const char *manifest : {"/components/EmbedLiteJSComponents.manifest",
                                 "/chrome/EmbedLiteJSScripts.manifest",
                                 "/chrome/EmbedLiteOverrides.manifest"})
        app->AddManifestLocation((engine + manifest).constData());
    m_runtime->start();
}

// Shutdown is ordered: frames, then the window, then the engine.
bool GeckoView::stop()
{
    if (!m_runtime)
        QMetaObject::invokeMethod(qApp, &QCoreApplication::quit, Qt::QueuedConnection);
    // Unfinished downloads are removed while Gecko still runs, so that none looks complete. A
    // download that does not stop is left after five seconds.
    const bool unfinished = std::any_of(m_downloads.cbegin(), m_downloads.cend(),
        [](const QVariant &download) {
            const QString state = download.toMap()["state"].toString();
            return state != "done" && state != "failed";
        });
    if (!m_stopping && unfinished && m_window) {
        if (!m_removingDownloads) {
            m_removingDownloads = true;
            commandAddOns({{"command", "removeUnfinished"}});
            QTimer::singleShot(5000, this, [this] {
                m_downloads.clear();
                stop();
            });
        }
        return false;
    }
    if (!m_stopping) {
        // The tabs close while Gecko stops, so save them first.
        m_saving.stop();
        saveSession();
        m_stopping = true;
        if (m_window && m_delivering)
            update(); // Continues in stopDelivery() once Qt has released its frame.
        else if (m_window)
            m_runtime->embedLiteApp()->DestroyWindow(m_window);
        else if (m_runtime)
            m_runtime->stop();
    }
    return m_stopped || !m_runtime;
}

void GeckoView::stopDelivery()
{
    // Gecko refuses this while a frame is still acquired.
    if (!m_delivering)
        return;
    m_delivering = false;
    if (!m_window->SetPlatformFrameDeliveryEnabled(false))
        qWarning("Gecko did not stop drawing");
}

void GeckoView::openAddress(const QByteArray &address, bool external, bool behind, int container)
{
    ++m_persistent;
    if (address != "about:blank")
        m_addressed.insert(m_persistent);
    m_window->GetChromeTabSession()->NewTab(address.constData(), m_persistent, external, behind,
                                            container);
}

void GeckoView::newTab(int container, const QString &address)
{
    if (m_ready && m_window && opens(container))
        openAddress(address.toUtf8(), false, false, container);
}

void GeckoView::addLink(const QString &address)
{
    m_links.append(address);
    if (m_links.size() == 1)
        Q_EMIT linkChanged();
}

void GeckoView::dropLink()
{
    if (m_links.isEmpty())
        return;
    m_links.removeFirst();
    Q_EMIT linkChanged();
}

void GeckoView::openLink(int container)
{
    const QByteArray address = webAddress(link());
    if (m_ready && m_window && opens(container) && !address.isEmpty())
        openAddress(address, true, false, container);
}

// Far more than anyone makes by hand.
constexpr qsizetype MOST_RULES = 500;

qsizetype GeckoView::ruleAt(const QString &host) const
{
    for (qsizetype i = 0; i < m_rules.size(); ++i) {
        if (m_rules[i].toMap()["host"].toString() == host)
            return i;
    }
    return -1;
}

// Keeps a rule only for a host in the form that links are matched in.
bool GeckoView::keepRule(const QString &host, int container)
{
    const qsizetype at = ruleAt(host);
    if (host.isEmpty() || linkHost("http://" + host) != host || container < 0
        || (at < 0 && m_rules.size() >= MOST_RULES))
        return false;
    const QVariantMap rule{{"host", host}, {"container", container}};
    if (at < 0)
        m_rules.append(rule);
    else
        m_rules[at] = rule;
    return true;
}

void GeckoView::setRule(const QString &host, int container)
{
    if (!keepRule(host, container))
        return;
    Q_EMIT rulesChanged();
    saveSession();
}

void GeckoView::removeRule(const QString &host)
{
    const qsizetype at = ruleAt(host);
    if (at < 0)
        return;
    m_rules.removeAt(at);
    Q_EMIT rulesChanged();
    saveSession();
}

void GeckoView::selectTab(quint64 tab)
{
    if (m_selected)
        m_window->GetChromeTabSession()->SelectTab(tab);
}

void GeckoView::closeTab(quint64 tab)
{
    if (m_selected)
        m_window->GetChromeTabSession()->CloseTab(tab);
}

void GeckoView::reopenTab(int container)
{
    if (!m_selected || !opens(container))
        return;
    for (qsizetype i = m_closed.size() - 1; i >= 0; --i) {
        if (m_closed[i]["container"].toInt() != container)
            continue;
        QJsonObject tab = m_closed.takeAt(i);
        // Its Essential may be gone by now, or have another tab here.
        const QString essential = tab["essential"].toString();
        if (essentialAt(essential) < 0 || essentialTab(essential, container))
            tab.remove("essential");
        addTab(tab);
        return;
    }
}

// Opens a tab with its history in its Space.
bool GeckoView::addTab(const QJsonObject &tab)
{
    // A blank tab that is alone in the Space, as after its last tab closed, makes way.
    const int container = tab["container"].toInt();
    const quint64 alone = container != m_container || lastUsed(container, m_selected) ? 0
                                                                                      : m_selected;
    const qsizetype at = tabAt(alone);
    const bool blank = at >= 0 && m_tabs[at].toMap()["url"].toString() == "about:blank";
    if (!restoreTabs({tab}, 0))
        return false;
    if (blank)
        closeTab(alone);
    return true;
}

bool GeckoView::hasClosed(int container) const
{
    return std::any_of(m_closed.begin(), m_closed.end(), [container](const QJsonObject &tab) {
        return tab["container"].toInt() == container;
    });
}

void GeckoView::duplicateTab(quint64 id)
{
    const qsizetype at = tabAt(id);
    if (!m_selected || at < 0)
        return;
    QVariantMap tab = m_tabs[at].toMap();
    tab["pinned"] = false;
    tab.remove("essential");
    const int container = tab["container"].toInt();
    if (!opens(container))
        return;
    if (QJsonObject saved = savedTab(tab); !saved.isEmpty()) {
        saved.remove("key"); // It is another tab.
        restoreTabs({saved}, 0);
    } else
        newTab(container);
}

static bool pinned(const QVariant &tab)
{
    return tab.toMap()["pinned"].toBool();
}

void GeckoView::moveTab(quint64 tab, quint64 before, const QString &group)
{
    const qsizetype from = tabAt(tab);
    const qsizetype to = before ? tabAt(before) : m_tabs.size();
    if (from < 0 || to < 0
        || (before && m_tabs[from].toMap()["container"] != m_tabs[to].toMap()["container"]))
        return;
    m_tabs.move(from, to > from ? to - 1 : to);
    groupTab(tab, groupAt(group) < 0 ? QString() : group);
}

// Pinned tabs come first, and the tabs of a group follow its first one.
void GeckoView::arrange()
{
    std::stable_partition(m_tabs.begin(), m_tabs.end(), pinned);
    QVariantList arranged;
    QSet<QString> done;
    for (const QVariant &tab : std::as_const(m_tabs)) {
        const QString group = tab.toMap()["group"].toString();
        if (group.isEmpty()) {
            arranged.append(tab);
        } else if (!done.contains(group)) {
            done.insert(group);
            std::copy_if(m_tabs.cbegin(), m_tabs.cend(), std::back_inserter(arranged),
                         [&group](const QVariant &tab) { return tab.toMap()["group"] == group; });
        }
    }
    m_tabs = arranged;
    // A group goes away with its last tab.
    const auto empty = [&done](const QVariant &group) {
        return !done.contains(group.toMap()["id"].toString());
    };
    if (!m_tabs.isEmpty() && m_groups.removeIf(empty))
        Q_EMIT groupsChanged();
}

qsizetype GeckoView::groupAt(const QString &id) const
{
    for (qsizetype i = 0; i < m_groups.size(); ++i) {
        if (m_groups[i].toMap()["id"].toString() == id)
            return i;
    }
    return -1;
}

void GeckoView::setGroup(quint64 id, const QString &group)
{
    QVariantMap tab = m_tabs[tabAt(id)].toMap();
    tab["group"] = group;
    m_tabs[tabAt(id)] = tab;
    if (group.isEmpty())
        m_grouped.remove(id);
    else
        m_grouped[id] = group;
}

void GeckoView::groupTab(quint64 tab, const QString &group)
{
    const qsizetype at = tabAt(tab);
    const qsizetype to = groupAt(group);
    if (at < 0 || (!group.isEmpty()
                   && (to < 0 || pinned(m_tabs[at])
                       || m_groups[to].toMap()["container"] != m_tabs[at].toMap()["container"])))
        return;
    setGroup(tab, group);
    arrange();
    Q_EMIT tabsChanged();
    saveSession();
}

static bool inSplit(const QVariant &split, quint64 tab)
{
    return split.toMap()["left"] == tab || split.toMap()["right"] == tab;
}

void GeckoView::splitTab(quint64 tab)
{
    if (!m_selected || tab == m_selected || tabAt(tab) < 0)
        return;
    m_splits.removeIf([&](const QVariant &split) {
        return inSplit(split, m_selected) || inSplit(split, tab);
    });
    m_splits.append(QVariantMap{{"left", m_selected}, {"right", tab}, {"ratio", 0.5}});
    selectTab(tab);
    Q_EMIT splitsChanged();
}

void GeckoView::resizeSplit(quint64 tab, double ratio)
{
    for (QVariant &item : m_splits) {
        if (!inSplit(item, tab))
            continue;
        QVariantMap split = item.toMap();
        split["ratio"] = qBound(0.2, ratio, 0.8);
        item = split;
        Q_EMIT splitsChanged();
        return;
    }
}

void GeckoView::endSplit(quint64 tab)
{
    if (m_splits.removeIf([tab](const QVariant &split) { return inSplit(split, tab); }))
        Q_EMIT splitsChanged();
}

// The controls come back at once, whether or not the page answers.
void GeckoView::leaveFullscreen()
{
    if (m_fullscreen.isEmpty())
        return;
    m_fullscreen.clear();
    Q_EMIT fullscreenChanged();
    commandAddOns({{"command", "leaveFullscreen"}});
}

void GeckoView::createGroup(const QString &name, quint64 tab)
{
    const qsizetype at = tabAt(tab);
    if (at < 0 || pinned(m_tabs[at]) || name.trimmed().isEmpty())
        return;
    const QString id = QUuid::createUuid().toString(QUuid::WithoutBraces);
    m_groups.append(QVariantMap{{"id", id}, {"name", name.trimmed()}, {"collapsed", false},
                                {"container", m_tabs[at].toMap()["container"].toInt()}});
    Q_EMIT groupsChanged();
    groupTab(tab, id);
}

void GeckoView::changeGroup(const QString &id, const QString &key, const QVariant &value)
{
    const qsizetype at = groupAt(id);
    if (at < 0)
        return;
    QVariantMap group = m_groups[at].toMap();
    group[key] = value;
    m_groups[at] = group;
    Q_EMIT groupsChanged();
    saveSession();
}

void GeckoView::renameGroup(const QString &id, const QString &name)
{
    if (!name.trimmed().isEmpty())
        changeGroup(id, "name", name.trimmed());
}

void GeckoView::collapseGroup(const QString &id, bool collapsed)
{
    changeGroup(id, "collapsed", collapsed);
}

void GeckoView::dissolveGroup(const QString &id)
{
    for (const quint64 tab : m_grouped.keys(id))
        setGroup(tab, {});
    arrange();
    Q_EMIT tabsChanged();
    saveSession();
}

void GeckoView::pinTab(quint64 id, bool pin)
{
    const qsizetype at = tabAt(id);
    if (at < 0)
        return;
    QVariantMap tab = m_tabs[at].toMap();
    tab["pinned"] = pin;
    m_tabs[at] = tab;
    if (pin)
        m_pinned.insert(id);
    else
        m_pinned.remove(id);
    setGroup(id, {});
    arrange();
    Q_EMIT tabsChanged();
    saveSession();
}

void GeckoView::muteTab(quint64 tab, bool muted)
{
    commandAddOns({{"command", "mute"}, {"tab", tab}, {"on", muted}});
}

void GeckoView::markTab(quint64 id, const QVariantMap &marks)
{
    m_marks[id].insert(marks); // Also for a tab that Gecko has not listed yet.
    const qsizetype at = tabAt(id);
    if (at < 0)
        return;
    QVariantMap tab = m_tabs[at].toMap();
    tab.insert(marks);
    m_tabs[at] = tab;
    Q_EMIT tabsChanged();
    // An Essential shows the icon that its site last had.
    const qsizetype essential = essentialAt(tab["essential"].toString());
    const QString icon = marks["icon"].toString();
    if (essential < 0 || icon.isEmpty())
        return;
    QVariantMap site = m_essentials[essential].toMap();
    if (site["icon"] == icon || !sameSite(site["url"], marks["iconPage"]))
        return;
    site["icon"] = icon;
    m_essentials[essential] = site;
    Q_EMIT essentialsChanged();
    saveSession();
}

qsizetype GeckoView::essentialAt(const QString &id) const
{
    for (qsizetype i = 0; i < m_essentials.size(); ++i) {
        if (m_essentials[i].toMap()["id"].toString() == id)
            return i;
    }
    return -1;
}

// The tab that an Essential opened in a container, or 0.
quint64 GeckoView::essentialTab(const QString &id, int container) const
{
    for (const QVariant &item : m_tabs) {
        const QVariantMap tab = item.toMap();
        if (tab["essential"].toString() == id && tab["container"].toInt() == container)
            return tab["id"].toULongLong();
    }
    return 0;
}

void GeckoView::setEssentialTab(quint64 id, const QString &essential)
{
    const qsizetype at = tabAt(id);
    if (at < 0)
        return;
    QVariantMap tab = m_tabs[at].toMap();
    tab["essential"] = essential;
    m_tabs[at] = tab;
    m_essentialTabs[id] = essential;
    Q_EMIT tabsChanged();
}

void GeckoView::addEssential(const QString &name, const QString &address, int container,
                             quint64 tab)
{
    const QByteArray url = webAddress(address.trimmed());
    if (name.trimmed().isEmpty() || url.isEmpty())
        return;
    const QString id = QUuid::createUuid().toString(QUuid::WithoutBraces);
    const QVariantMap marks = m_marks.value(tab);
    const bool same = sameSite(url, marks["iconPage"]);
    m_essentials.append(QVariantMap{{"id", id}, {"name", name.trimmed()},
                                    {"url", QString::fromUtf8(url)},
                                    {"icon", same ? marks["icon"].toString() : QString()},
                                    {"container", container}});
    Q_EMIT essentialsChanged();
    setEssentialTab(tab, id);
    saveSession();
}

void GeckoView::editEssential(const QString &id, const QString &name, const QString &address,
                              int container)
{
    const qsizetype at = essentialAt(id);
    const QByteArray url = webAddress(address.trimmed());
    if (at < 0 || name.trimmed().isEmpty() || url.isEmpty())
        return;
    QVariantMap essential = m_essentials[at].toMap();
    if (!sameSite(essential["url"], url))
        essential["icon"] = QString();
    essential["name"] = name.trimmed();
    essential["url"] = QString::fromUtf8(url);
    essential["container"] = container;
    m_essentials[at] = essential;
    Q_EMIT essentialsChanged();
    saveSession();
}

void GeckoView::moveEssential(const QString &id, int step)
{
    const qsizetype from = essentialAt(id);
    const qsizetype to = from + step;
    if (from < 0 || to < 0 || to >= m_essentials.size())
        return;
    m_essentials.move(from, to);
    Q_EMIT essentialsChanged();
    saveSession();
}

void GeckoView::removeEssential(const QString &id)
{
    const qsizetype at = essentialAt(id);
    if (at < 0)
        return;
    m_essentials.removeAt(at);
    Q_EMIT essentialsChanged();
    for (const quint64 tab : m_essentialTabs.keys(id))
        setEssentialTab(tab, {});
    saveSession();
}

bool GeckoView::openEssential(const QString &id, int container)
{
    const qsizetype at = essentialAt(id);
    if (!m_selected || at < 0 || m_openingEssential)
        return true;
    const QVariantMap essential = m_essentials[at].toMap();
    if (const int own = essential["container"].toInt(); own >= 0)
        container = own;
    if (!opens(container) || archived(container))
        return false;
    if (const quint64 tab = essentialTab(id, container))
        selectTab(tab);
    else
        m_openingEssential = addTab(
            {{"container", container}, {"index", 0}, {"essential", id},
             {"history", QJsonArray{QJsonObject{{"url", essential["url"].toString()},
                                                {"title", essential["name"].toString()}}}}});
    return true;
}

qsizetype GeckoView::tabAt(quint64 id) const
{
    for (qsizetype i = 0; i < m_tabs.size(); ++i) {
        if (m_tabs[i].toMap()["id"].toULongLong() == id)
            return i;
    }
    return -1;
}

QByteArray GeckoView::webAddress(const QString &address)
{
    return loadable(address);
}

QString GeckoView::linkHost(const QString &address)
{
    return hostOf(address);
}

QString GeckoView::shortcutName(int key, int modifiers)
{
    if ((key >= Qt::Key_Shift && key <= Qt::Key_ScrollLock)
        || (key >= Qt::Key_Super_L && key <= Qt::Key_Hyper_R) || key == Qt::Key_AltGr
        || (key >= Qt::Key_Dead_Grave && key <= Qt::Key_Dead_Longsolidusoverlay))
        return {};
    auto held = Qt::KeyboardModifiers(modifiers)
        & (Qt::ShiftModifier | Qt::ControlModifier | Qt::AltModifier | Qt::MetaModifier);
    if (key == Qt::Key_Backtab)
        key = Qt::Key_Tab; // With Shift.
    // Shift already made the character, such as + from =.
    if (key > Qt::Key_Space && key < Qt::Key_Escape && !QChar::isLetter(char32_t(key)))
        held.setFlag(Qt::ShiftModifier, false);
    return QKeySequence(QKeyCombination(held, Qt::Key(key))).toString();
}

bool GeckoView::isFile(const QString &path)
{
    return QFileInfo(path).isFile();
}

bool GeckoView::isFolder(const QString &path)
{
    return QDir::isAbsolutePath(path) && QFileInfo(path).isDir();
}

QStringList GeckoView::entries(const QString &folder)
{
    QStringList names;
    for (const QFileInfo &entry : QDir(folder).entryInfoList(
             QDir::AllEntries | QDir::NoDotAndDotDot, QDir::DirsFirst | QDir::IgnoreCase))
        names << entry.fileName() + (entry.isDir() ? QStringLiteral("/") : QString());
    return names;
}

void GeckoView::showInFolder(const QString &path)
{
    showFile(path);
}

bool GeckoView::load(quint64 tab, const QString &address)
{
    const QByteArray url = webAddress(address);
    if (!tab || tab != m_selected || url.isEmpty())
        return false;
    return m_window->GetChromeSession()->LoadURL(url.constData(), false);
}

void GeckoView::back(quint64 tab)
{
    if (tab && tab == m_selected)
        m_window->GetChromeSession()->GoBack(false, true);
}

void GeckoView::forward(quint64 tab)
{
    if (tab && tab == m_selected)
        m_window->GetChromeSession()->GoForward(false, true);
}

void GeckoView::reload(quint64 tab)
{
    if (tab && tab == m_selected)
        m_window->GetChromeSession()->Reload(false);
}

void GeckoView::answerLeavePrompt(bool leave)
{
    if (m_leavePrompt.isEmpty())
        return;
    if (m_window)
        m_window->GetChromeTabSession()->ResolveBeforeUnloadPrompt(
            m_leavePrompt["request"].toULongLong(), m_leavePrompt["tab"].toULongLong(), leave);
    m_leavePrompt.clear();
    Q_EMIT leavePromptChanged();
}

void GeckoView::commandAddOns(const QVariantMap &command)
{
    if (m_window)
        m_runtime->embedLiteApp()->SendObserve("foxcult:extensions-command",
            QString::fromUtf8(QJsonDocument(QJsonObject::fromVariantMap(command))
                                  .toJson(QJsonDocument::Compact)).toStdU16String().c_str());
}

void GeckoView::createSpace(const QString &name, const QString &color)
{
    int after = 0;
    for (const QVariant &space : std::as_const(m_spaces))
        after = qMax(after, space.toMap()["container"].toInt());
    if (!name.trimmed().isEmpty())
        commandAddOns({{"command", "createSpace"}, {"name", name.trimmed()}, {"color", color},
                       {"after", after}});
}

void GeckoView::editSpace(int container, const QString &name, const QString &color)
{
    if (container && opens(container) && !name.trimmed().isEmpty())
        commandAddOns({{"command", "editSpace"}, {"container", container},
                       {"name", name.trimmed()}, {"color", color}});
}

void GeckoView::moveSpace(int container, int step)
{
    const qsizetype from = spaceAt(container);
    qsizetype to = from + step;
    while (to >= 0 && to < m_spaces.size() && m_spaces[to].toMap()["archived"].toBool())
        to += step;
    if (from < 0 || to < 0 || to >= m_spaces.size())
        return;
    m_spaces.move(from, to);
    Q_EMIT spacesChanged();
    saveSession();
}

void GeckoView::archiveSpace(int container, bool archived)
{
    const qsizetype at = spaceAt(container);
    if (at < 0)
        return;
    changeSpace(at, "archived", archived);
    if (!archived || m_container != container)
        return;
    // Leave the Space for the tab last used in one that still shows.
    quint64 next = lastUsed(0);
    for (const QVariant &item : std::as_const(m_spaces)) {
        const QVariantMap space = item.toMap();
        const quint64 last = lastUsed(space["container"].toInt());
        if (last && !space["archived"].toBool() && (!next || m_used[last] > m_used[next]))
            next = last;
    }
    if (next)
        selectTab(next);
    else
        newTab(0);
}

void GeckoView::repairSpace(int container)
{
    const qsizetype at = spaceAt(container);
    if (at >= 0 && m_spaces[at].toMap()["missing"].toBool()) {
        QVariantMap command = m_spaces[at].toMap();
        command.remove("layouts");
        command["command"] = "repairSpace";
        commandAddOns(command);
    }
}

void GeckoView::changeSpace(qsizetype at, const QString &key, const QVariant &value)
{
    QVariantMap space = m_spaces[at].toMap();
    space[key] = value;
    m_spaces[at] = space;
    Q_EMIT spacesChanged();
    chooseNext();
    saveSession();
}

bool GeckoView::archived(int container) const
{
    const qsizetype at = spaceAt(container);
    return at >= 0 && m_spaces[at].toMap()["archived"].toBool();
}

qsizetype GeckoView::spaceAt(int container) const
{
    for (qsizetype i = 0; i < m_spaces.size(); ++i) {
        if (m_spaces[i].toMap()["container"].toInt() == container)
            return i;
    }
    return -1;
}

// Whether new tabs can open in this container: no container, or a Space's that still exists.
bool GeckoView::opens(int container) const
{
    const qsizetype at = spaceAt(container);
    return !container || (at >= 0 && !m_spaces[at].toMap()["missing"].toBool());
}

quint64 GeckoView::lastUsed(int container, quint64 except) const
{
    quint64 last = 0;
    for (const QVariant &item : m_tabs) {
        const QVariantMap tab = item.toMap();
        const quint64 id = tab["id"].toULongLong();
        const int own = tab["container"].toInt();
        if (id != except && (spaceAt(own) < 0 ? 0 : own) == container
            && (!last || m_used.value(id) > m_used.value(last)))
            last = id;
    }
    return last;
}

// Tells Gecko what follows the selected tab when it closes: the tab used before it in the same
// Space, or else a blank one there. A page can close its own tab, so Gecko has to know beforehand.
void GeckoView::chooseNext()
{
    if (!m_selected)
        return;
    const int space = spaceAt(m_container) < 0 ? 0 : m_container;
    quint64 next = lastUsed(space, m_selected);
    // A window that a page opened gives way to that page, wherever the user went meanwhile.
    if (const quint64 opener = m_marks.value(m_selected)["opener"].toULongLong(); tabAt(opener) >= 0)
        next = opener;
    // The other half of a split takes the whole width.
    for (const QVariant &item : std::as_const(m_splits)) {
        const QVariantMap split = item.toMap();
        if (inSplit(item, m_selected))
            next = split[split["left"] == m_selected ? "right" : "left"].toULongLong();
    }
    m_window->GetChromeTabSession()->SetNextTab(next, opens(space) ? space : 0);
}

// Gecko's clipboard sends text here to copy, and asks here for text to paste.
static bool clipboard(QMozRuntime *runtime, const char *topic, const char16_t *data)
{
    QClipboard *board = QGuiApplication::clipboard();
    if (!strcmp(topic, "clipboard:getdata")) {
        // Gecko waits for the answer, so it goes straight back.
        runtime->embedLiteApp()->SendObserve("embedui:clipboard",
                                             board->text().toStdU16String().c_str());
        return true;
    }
    if (strcmp(topic, "clipboard:setdata"))
        return false;
    const auto copied = QJsonDocument::fromJson(QString::fromUtf16(data).toUtf8()).object();
    const QString text = copied["data"].toString();
    if (text.isEmpty()) {
        // Gecko empties only its own copy; another program's stays.
        if (board->ownsClipboard())
            board->clear();
        return true;
    }
    auto *mime = new QMimeData;
    mime->setText(text);
    // Clipboard histories, Omarchy's among them, leave out text marked like this.
    if (copied["private"].toBool())
        mime->setData("x-kde-passwordManagerHint", "secret");
    board->setMimeData(mime);
    return true;
}

// App, window and tab listeners run on the main thread.
void GeckoView::OnObserve(const char *topic, const char16_t *data)
{
    if (clipboard(m_runtime, topic, data))
        return;
    const auto event = QJsonDocument::fromJson(QString::fromUtf16(data).toUtf8())
                           .object().toVariantMap();
    // Leave Gecko's observer call before asking it for anything.
    QMetaObject::invokeMethod(this, [this, event] { addOnEvent(event); }, Qt::QueuedConnection);
}

void GeckoView::addOnEvent(const QVariantMap &event)
{
    if (!m_window || m_stopping)
        return;
    const QString type = event["type"].toString();
    auto *tabs = m_window->GetChromeTabSession();
    if (type == "addons") {
        m_addOns = event;
        Q_EMIT addOnsChanged();
    } else if (type == "action") {
        m_buttons[event["id"].toString()] = event;
        Q_EMIT buttonsChanged();
    } else if (type == "popup") {
        m_popup = event["id"].toString();
        Q_EMIT popupChanged();
    } else if (type == "choice") {
        m_choice = event;
        Q_EMIT choiceChanged();
    } else if (type == "fieldMessage" || type == "tooltip") {
        Q_EMIT pageNote(event);
    } else if (type == "menu") {
        Q_EMIT pageMenu(event);
    } else if (type == "open") {
        openAddress(event.value("url", "about:blank").toString().toUtf8(), false,
                    !event["active"].toBool(), event["container"].toInt());
    } else if (type == "copyImage") {
        const QByteArray png = event["data"].toString().section(u',', 1).toLatin1();
        const QImage image = QImage::fromData(QByteArray::fromBase64(png), "PNG");
        if (!image.isNull())
            QGuiApplication::clipboard()->setImage(image);
    } else if (type == "opener") {
        markTab(event["tab"].toULongLong(), {{"opener", event["opener"]}});
        chooseNext();
    } else if (type == "raise") {
        // Not over a tab that the user has gone to.
        const quint64 tab = event["tab"].toULongLong();
        if (m_marks.value(tab)["opener"].toULongLong() == m_selected)
            tabs->SelectTab(tab);
    } else if (type == "select") {
        tabs->SelectTab(event["tab"].toULongLong());
    } else if (type == "close") {
        tabs->CloseTab(event["tab"].toULongLong());
    } else if (type == "questions") {
        m_questions.clear();
        for (const QVariant &item : event["questions"].toList()) {
            auto question = item.toMap();
            if (question["kind"] == "program") {
                const int number = question["number"].toInt();
                if (!m_declined.contains(number))
                    question["program"] = programFor(question["url"].toString());
                if (question["program"].toString().isEmpty()) {
                    // Nothing on this computer opens such links, so there is nothing to ask.
                    if (!m_declined.contains(number)) {
                        m_declined.insert(number);
                        commandAddOns({{"command", "answerQuestion"}, {"number", number}});
                    }
                    continue;
                }
            }
            m_questions.append(question);
        }
        Q_EMIT questionsChanged();
    } else if (type == "dialogs") {
        m_dialogs = event["dialogs"].toList();
        Q_EMIT dialogsChanged();
    } else if (type == "downloads") {
        m_downloads = event["downloads"].toList();
        Q_EMIT downloadsChanged();
    } else if (type == "downloadsRemoved") {
        m_downloads.clear();
        if (m_removingDownloads)
            stop();
    } else if (type == "history") {
        m_history[event["tab"].toULongLong()] = QJsonObject::fromVariantMap(event);
        if (!m_saving.isActive())
            m_saving.start();
    } else if (type == "containers") {
        QHash<int, QVariantMap> containers;
        for (const QVariant &item : event["containers"].toList())
            containers[item.toMap()["container"].toInt()] = item.toMap();
        for (QVariant &item : m_spaces) {
            QVariantMap space = item.toMap();
            // Missing until the user repairs it, even if a container with its number appears again.
            if (space["missing"].toBool())
                continue;
            const QVariantMap container = containers.value(space["container"].toInt());
            if (container.isEmpty()) {
                space["missing"] = true;
            } else {
                space["name"] = container["name"];
                space["color"] = container["color"];
            }
            item = space;
        }
        m_containersKnown = true;
        Q_EMIT spacesChanged();
        chooseNext();
        saveSession();
    } else if (type == "spaceCreated") {
        const int container = event["container"].toInt();
        if (container <= 0 || spaceAt(container) >= 0)
            return;
        m_spaces.append(QVariantMap{{"container", container}, {"name", event["name"]},
                                    {"color", event["color"]}, {"missing", false},
                                    {"archived", false}});
        Q_EMIT spacesChanged();
        saveSession();
        Q_EMIT spaceCreated(container);
    } else if (type == "spaceRepaired") {
        if (const qsizetype at = spaceAt(event["container"].toInt()); at >= 0)
            changeSpace(at, "missing", false);
    } else if (type == "icon") {
        markTab(event["tab"].toULongLong(), {{"icon", event["icon"]}, {"iconPage", event["page"]}});
    } else if (type == "sound") {
        markTab(event["tab"].toULongLong(), {{"playing", event["playing"]}});
    } else if (type == "muted") {
        markTab(event["tab"].toULongLong(), {{"muted", event["muted"]}});
    } else if (type == "unsafe") {
        markTab(event["tab"].toULongLong(), {{"unsafe", event["failure"]}});
    } else if (type == "agent") {
        Q_EMIT agentDone(event);
    } else if (type == "address") {
        Q_EMIT addressResolved(event);
    } else if (type == "historyFound") {
        Q_EMIT historyFound(event);
    } else if (type == "found") {
        Q_EMIT found(event);
    } else if (type == "answers") {
        Q_EMIT answersListed(event);
    } else if (type == "fullscreen") {
        m_fullscreen = event;
        m_fullscreen.remove("type");
        Q_EMIT fullscreenChanged();
    } else if (type == "awake") {
        keepAwake(window(), event["on"].toBool());
    } else if (type == "splitShown") {
        m_window->GetChromeSession()->SetActive(true);
    } else if (type == "zoom") {
        markTab(event["tab"].toULongLong(), {{"zoom", event["zoom"]}});
    } else if (type == "launch") {
        openWithProgram(event["url"].toString());
    } else if (type == "error") {
        qWarning("Add-on %s failed: %s", qUtf8Printable(event["command"].toString()),
                 qUtf8Printable(event["message"].toString()));
    }
}

void GeckoView::Initialized()
{
    if (m_stopping) {
        m_runtime->stop();
        return;
    }
    m_runtime->embedLiteApp()->AddObserver("foxcult:extensions-event");
    m_runtime->embedLiteApp()->AddObserver("clipboard:setdata");
    m_runtime->embedLiteApp()->AddObserver("clipboard:getdata");
    m_window = m_runtime->embedLiteApp()->CreateChromeTabWindow(
        pixels().width(), pixels().height(), this);
    m_window->SetPlatformFrameListener(this);
    m_window->GetChromeTabSession()->SetTabListener(this);
}

// EmbedLite refuses longer addresses, and more tabs than these and the blank one that
// restoreSession() can add.
constexpr qsizetype MOST_TABS = 255;
constexpr qsizetype LONGEST_ADDRESS = 1024 * 1024;
constexpr qsizetype MOST_CLOSED = 100;

// The part of a tab's history that can be reopened: http and https pages, in a Space or in no
// container. Empty if the tab's current page cannot be reopened.
QJsonObject GeckoView::reopenable(const QJsonObject &tab) const
{
    const int container = tab["container"].toInt(-1);
    if (container && spaceAt(container) < 0)
        return {};
    const QJsonArray entries = tab["history"].toArray();
    QJsonArray kept;
    int index = -1;
    for (qsizetype i = 0; i < entries.size(); ++i) {
        const QString address = entries[i]["url"].toString();
        const QUrl url(address);
        if ((url.scheme() != "http" && url.scheme() != "https") || url.host().isEmpty()
            || address.toUtf8().size() > LONGEST_ADDRESS)
            continue;
        if (i == tab["index"].toInt(-1))
            index = kept.size();
        kept.append(QJsonObject{{"url", address}, {"title", entries[i]["title"].toString()}});
    }
    if (index < 0)
        return {};
    return {{"container", container}, {"index", index}, {"history", kept},
            {"used", tab["used"].toDouble()}, {"pinned", tab["pinned"].toBool()},
            {"essential", tab["essential"].toString()}, {"group", tab["group"].toString()},
            {"key", tab["key"].toString()}};
}

// What it takes to reopen a listed tab. Empty if its page cannot be reopened.
QJsonObject GeckoView::savedTab(const QVariantMap &tab) const
{
    const QString url = tab["url"].toString();
    QJsonObject history = m_history.value(tab["id"].toULongLong());
    if (history.isEmpty()) {
        // A restored tab has no history of its own until it loads and Gecko tells it,
        // unless it has moved on since.
        const QJsonObject restored = m_restored.value(tab["persistent"].toULongLong());
        const QString current = restored["history"][restored["index"].toInt()]["url"].toString();
        if (!restored.isEmpty()
            && (tab["discarded"].toBool() || url == current || !url.startsWith("http")))
            history = restored;
        else
            history = {{"index", 0}, {"history", QJsonArray{QJsonObject{
                           {"url", url}, {"title", tab["title"].toString()}}}}};
    } else if (QJsonArray entries = history["history"].toArray(); url.startsWith("http")
               && entries.at(history["index"].toInt())["url"].toString() != url) {
        // Gecko tells the history a moment after the tab's new address.
        while (entries.size() > history["index"].toInt() + 1)
            entries.removeLast();
        history["index"] = int(entries.size());
        entries.append(QJsonObject{{"url", url}, {"title", tab["title"].toString()}});
        history["history"] = entries;
    }
    history["container"] = tab["container"].toInt();
    history["used"] = m_used.value(tab["id"].toULongLong());
    history["pinned"] = tab["pinned"].toBool();
    history["essential"] = tab["essential"].toString();
    history["group"] = tab["group"].toString();
    history["key"] = m_keys.value(tab["id"].toULongLong());
    return reopenable(history);
}

// Adds tabs with their history and selects one. Gecko loads each one when it is first selected.
bool GeckoView::restoreTabs(const QList<QJsonObject> &tabs, int selected)
{
    // EmbedLite borrows these strings until RestoreTabs() returns.
    QList<QByteArray> urls;
    QList<QString> titles;
    for (const QJsonObject &tab : tabs) {
        for (const QJsonValue entry : tab["history"].toArray()) {
            urls.append(entry["url"].toString().toUtf8());
            titles.append(entry["title"].toString());
        }
    }
    std::vector<EmbedLiteChromeHistoryEntry> entries;
    for (qsizetype i = 0; i < urls.size(); ++i)
        entries.push_back({std::as_const(urls)[i].constData(),
                           reinterpret_cast<const char16_t *>(std::as_const(titles)[i].utf16())});
    std::vector<EmbedLiteChromeRestoredTab> restored;
    const quint64 before = m_persistent;
    size_t first = 0;
    for (const QJsonObject &tab : tabs) {
        const auto count = static_cast<uint32_t>(tab["history"].toArray().size());
        restored.push_back({++m_persistent, &entries[first], count, tab["index"].toInt(),
                            static_cast<uint32_t>(tab["container"].toInt())});
        m_restored[m_persistent] = tab;
        first += count;
    }
    // Once the window is ready, Gecko checks the tabs straight away and can refuse them.
    if (m_window->GetChromeTabSession()->RestoreTabs(restored.data(), restored.size(), selected))
        return true;
    m_restored.removeIf([before](auto item) { return item.key() > before; });
    return false;
}

// Reopens the tabs saved at the last launch.
bool GeckoView::restoreSession()
{
    QList<QJsonObject> tabs;
    int selected = 0;
    m_savedSplits = m_launched["splits"].toArray();
    const QJsonArray saved = m_launched["tabs"].toArray();
    for (qsizetype i = 0; i < saved.size() && tabs.size() < MOST_TABS; ++i) {
        const QJsonObject tab = reopenable(saved[i].toObject());
        if (tab.isEmpty())
            continue;
        tabs.append(tab);
        m_clock = qMax(m_clock, tab["used"].toDouble());
        const auto rank = [this](const QJsonObject &tab) {
            return std::pair(!archived(tab["container"].toInt()), tab["used"].toDouble());
        };
        if (rank(tab) > rank(tabs[selected]))
            selected = tabs.size() - 1;
    }
    if (tabs.isEmpty())
        return false;
    if (archived(tabs[selected]["container"].toInt())) {
        // Every saved tab is in an archived Space. Selecting one would load it.
        selected = tabs.size();
        tabs.append(QJsonObject{{"container", 0}, {"index", 0},
                                {"history", QJsonArray{QJsonObject{{"url", "about:blank"}}}}});
    }
    if (restoreTabs(tabs, selected))
        return true;
    qWarning("Gecko refused the saved tabs in %s", qUtf8Printable(m_sessionPath));
    return false;
}

// Saves the tabs in order, each with its Space and the part of its history that can be reopened.
void GeckoView::saveSession()
{
    // Gecko empties the tab list as it stops.
    if (m_stopping)
        return;
    QJsonObject session = m_launched; // Until Gecko lists the tabs, keep the saved ones.
    if (m_listed) {
        QJsonArray tabs;
        for (const QVariant &item : std::as_const(m_tabs)) {
            if (tabs.size() == MOST_TABS)
                break;
            const QJsonObject tab = savedTab(item.toMap());
            if (!tab.isEmpty())
                tabs.append(tab);
        }
        session = {{"tabs", tabs}, {"splits", savedSplits()}};
    }
    session["reopen"] = m_reopen;
    session["startPage"] = m_startPage;
    session["suggestHistory"] = m_suggestHistory;
    session["sidebar"] = m_sidebar;
    session["agentAccess"] = m_agentAccess;
    session["shortcuts"] = QJsonObject::fromVariantMap(m_shortcuts);
    session["rules"] = QJsonArray::fromVariantList(m_rules);
    session["spaces"] = QJsonArray::fromVariantList(m_spaces);
    session["groups"] = QJsonArray::fromVariantList(m_groups);
    session["essentials"] = QJsonArray::fromVariantList(m_essentials);
    const QByteArray json = QJsonDocument(session).toJson();
    if (json == m_saved)
        return;
    QSaveFile file(m_sessionPath);
    if (file.open(QIODevice::WriteOnly) && file.write(json) == json.size() && file.commit())
        m_saved = json;
    else
        qWarning("Could not save the tabs in %s", qUtf8Printable(m_sessionPath));
}

void GeckoView::setReopen(bool reopen)
{
    if (reopen == m_reopen)
        return;
    m_reopen = reopen;
    Q_EMIT reopenChanged();
    saveSession();
}

void GeckoView::setStartPage(bool startPage)
{
    if (startPage == m_startPage)
        return;
    m_startPage = startPage;
    Q_EMIT startPageChanged();
    saveSession();
}

void GeckoView::setSuggestHistory(bool suggestHistory)
{
    if (suggestHistory == m_suggestHistory)
        return;
    m_suggestHistory = suggestHistory;
    Q_EMIT suggestHistoryChanged();
    saveSession();
}

void GeckoView::setSidebar(bool sidebar)
{
    if (sidebar == m_sidebar)
        return;
    m_sidebar = sidebar;
    Q_EMIT sidebarChanged();
    saveSession();
}

void GeckoView::setAgentAccess(bool agentAccess)
{
    if (agentAccess == m_agentAccess)
        return;
    m_agentAccess = agentAccess;
    Q_EMIT agentAccessChanged();
    saveSession();
}

void GeckoView::setShortcuts(const QVariantMap &shortcuts)
{
    if (shortcuts == m_shortcuts)
        return;
    m_shortcuts = shortcuts;
    Q_EMIT shortcutsChanged();
    saveSession();
}

void GeckoView::LastWindowDestroyed()
{
    m_runtime->stop();
}

void GeckoView::Destroyed()
{
    m_stopped = true;
    m_runtime->detachListener();
    m_runtime->backendDestroyed();
    QMetaObject::invokeMethod(qApp, &QCoreApplication::quit, Qt::QueuedConnection);
}

void GeckoView::WindowInitialized()
{
    if (m_stopping)
        return;
    m_ready = true;
    updateScreen();
    m_window->GetChromeSession()->SetActive(true);
    m_window->GetChromeSession()->SetFocused(hasActiveFocus());
    m_delivering = m_window->SetPlatformFrameDeliveryEnabled(true);
    if (!m_delivering)
        qWarning("Gecko did not start drawing");
    // The desktop's own, which Theme replaces only for the window.
    const QFont font = QFontDatabase::systemFont(QFontDatabase::GeneralFont);
    commandAddOns({{"command", "usePageFont"}, {"family", font.family()},
                   {"size", font.pixelSize() > 0 ? font.pixelSize() : font.pointSizeF()
                        * QGuiApplication::primaryScreen()->logicalDotsPerInch() / 72}});
    if (!m_reopen || !restoreSession())
        newTab(0);
}

void GeckoView::OnTabsChanged(uint64_t, uint64_t selected, const EmbedLiteChromeTabSnapshot *tabs,
                              uint32_t count)
{
    m_openingEssential = false;
    const bool switched = selected != m_selected;
    m_selected = selected;
    const QVariantList before = std::exchange(m_tabs, {});
    QList<quint64> order;
    for (const QVariant &tab : before)
        order.append(tab.toMap()["id"].toULongLong());
    QHash<quint64, QVariantMap> open;
    bool prompting = false;
    for (uint32_t i = 0; i < count; ++i) {
        const bool active = tabs[i].id == selected;
        if (active)
            m_container = tabs[i].userContextId;
        prompting |= tabs[i].id == m_leavePrompt["tab"].toULongLong();
        if (!order.contains(tabs[i].id)) {
            const QJsonObject restored = m_restored.value(tabs[i].persistentId);
            m_used[tabs[i].id] = restored["used"].toDouble();
            // Only one tab has a key.
            QString key = restored["key"].toString();
            if (key.isEmpty() || m_keys.key(key))
                key = QUuid::createUuid().toString(QUuid::WithoutBraces);
            m_keys[tabs[i].id] = key;
            // By a page, or for an address. It is blank only until its page comes.
            if (m_addressed.remove(tabs[i].persistentId) || tabs[i].openerId)
                m_marks[tabs[i].id]["opened"] = true;
            if (restored["pinned"].toBool())
                m_pinned.insert(tabs[i].id);
            // Only one tab in each Space can be the Essential's.
            if (const QString id = restored["essential"].toString(); essentialAt(id) >= 0
                && std::none_of(open.begin(), open.end(), [&](const QVariantMap &tab) {
                       return tab["essential"] == id
                           && tab["container"].toUInt() == tabs[i].userContextId;
                   }))
                m_essentialTabs[tabs[i].id] = id;
            // After the tab that opened it, or else last.
            const qsizetype opener = order.indexOf(tabs[i].openerId);
            const QString group = restored.contains("group") ? restored["group"].toString()
                                                             : m_grouped.value(tabs[i].openerId);
            if (const qsizetype at = groupAt(group); at >= 0 && !m_pinned.contains(tabs[i].id)
                && m_groups[at].toMap()["container"].toUInt() == tabs[i].userContextId)
                m_grouped[tabs[i].id] = group;
            order.insert(opener < 0 ? order.size() : opener + 1, tabs[i].id);
        }
        open[tabs[i].id] = QVariantMap{
            {"id", QVariant::fromValue<quint64>(tabs[i].id)},
            {"persistent", QVariant::fromValue<quint64>(tabs[i].persistentId)},
            {"discarded", tabs[i].discarded},
            {"crashed", tabs[i].crashed},
            {"title", QString::fromUtf16(tabs[i].title)},
            {"url", QString::fromUtf8(tabs[i].location)},
            {"container", tabs[i].userContextId}, {"active", active},
            {"pinned", m_pinned.contains(tabs[i].id)}, {"loading", tabs[i].loading},
            {"essential", m_essentialTabs.value(tabs[i].id)}, {"group", m_grouped.value(tabs[i].id)},
            {"canGoBack", tabs[i].canGoBack}, {"canGoForward", tabs[i].canGoForward}};
        if (const auto marks = m_marks.find(tabs[i].id); marks != m_marks.end()) {
            // Keep the icon while the tab stays on the site. The next page may have none.
            if (!sameSite(marks->value("iconPage"), open[tabs[i].id]["url"]))
                marks->remove("icon");
            open[tabs[i].id].insert(*marks);
        }
    }
    for (const quint64 id : std::as_const(order)) {
        if (open.contains(id))
            m_tabs.append(open[id]);
    }
    arrange();
    for (const QVariant &item : before) {
        const QVariantMap tab = item.toMap();
        // Gecko empties the tab list as it stops.
        if (m_stopping || open.contains(tab["id"].toULongLong()))
            continue;
        if (const QJsonObject saved = savedTab(tab); !saved.isEmpty())
            m_closed.append(saved);
        if (m_closed.size() > MOST_CLOSED)
            m_closed.removeFirst();
    }
    const auto closed = [&open](auto item) { return !open.contains(item.key()); };
    m_history.removeIf(closed);
    m_used.removeIf(closed);
    m_marks.removeIf(closed);
    m_essentialTabs.removeIf(closed);
    m_grouped.removeIf(closed);
    m_keys.removeIf(closed);
    m_pinned.removeIf([&open](quint64 id) { return !open.contains(id); });
    if (switched && selected)
        m_used[selected] = ++m_clock;
    const bool ended = m_splits.removeIf([&open](const QVariant &split) {
        return !open.contains(split.toMap()["left"].toULongLong())
            || !open.contains(split.toMap()["right"].toULongLong());
    });
    const bool paired = restoreSplits();
    Q_EMIT tabsChanged();
    if (ended || paired)
        Q_EMIT splitsChanged();
    chooseNext();
    if ((switched || paired) && loadBeside(selected))
        m_window->GetChromeTabSession()->SelectTab(selected);
    // Leave Gecko's call before asking it for anything more.
    if (!m_restoring.layout.isEmpty() && std::any_of(m_tabs.cbegin(), m_tabs.cend(),
            [this](const QVariant &tab) {
                return tab.toMap()["persistent"].toULongLong() == m_restoring.blank;
            }))
        QMetaObject::invokeMethod(this, &GeckoView::arrangeLayout, Qt::QueuedConnection);
    m_listed |= count > 0;
    if (!m_saving.isActive() && !m_stopping)
        m_saving.start();
    if (!prompting && !m_leavePrompt.isEmpty()) {
        m_leavePrompt.clear();
        Q_EMIT leavePromptChanged();
    }
    // Closing the last tab leaves a blank one in the same container, if it can have new tabs.
    if (!count && !m_stopping)
        QMetaObject::invokeMethod(this, [this] {
            if (m_tabs.isEmpty() && !m_stopping)
                newTab(opens(m_container) ? m_container : 0);
        }, Qt::QueuedConnection);
}

void GeckoView::OnBeforeUnloadPrompt(const EmbedLiteChromeBeforeUnloadPrompt &prompt)
{
    answerLeavePrompt(false);
    m_leavePrompt = {{"request", QVariant::fromValue<quint64>(prompt.requestId)},
                     {"tab", QVariant::fromValue<quint64>(prompt.tabId)},
                     {"text", QString::fromUtf16(prompt.text)},
                     {"leave", QString::fromUtf16(prompt.leaveLabel)},
                     {"stay", QString::fromUtf16(prompt.stayLabel)}};
    Q_EMIT leavePromptChanged();
}

// Frame listener, on Gecko's render thread.
void GeckoView::PlatformFrameReady(const PlatformFrameToken &token)
{
    m_epoch = token.epoch;
    QMetaObject::invokeMethod(this, &QQuickItem::update, Qt::QueuedConnection);
}

void GeckoView::PlatformFrameDeliveryStopped()
{
    QMetaObject::invokeMethod(this, [this] {
        m_runtime->embedLiteApp()->DestroyWindow(m_window);
    }, Qt::QueuedConnection);
}

QSGNode *GeckoView::updatePaintNode(QSGNode *old, UpdatePaintNodeData *)
{
    auto *node = static_cast<FrameNode *>(old);
    if (m_stopping || !m_window) {
        delete node;
        if (m_stopping)
            QMetaObject::invokeMethod(this, &GeckoView::stopDelivery, Qt::QueuedConnection);
        return nullptr;
    }
    const quint64 epoch = m_epoch;
    if (!epoch)
        return node;
    const bool fresh = !node;
    if (fresh)
        node = new FrameNode(m_window);
    if (!node->acquire(epoch, window()) && fresh) {
        delete node;
        return nullptr;
    }
    node->setRect(boundingRect());
    return node;
}

void GeckoView::geometryChange(const QRectF &now, const QRectF &before)
{
    QQuickItem::geometryChange(now, before);
    resize();
}

void GeckoView::itemChange(ItemChange change, const ItemChangeData &data)
{
    QQuickItem::itemChange(change, data);
    if (!m_ready || !m_window)
        return;
    if (change == ItemActiveFocusHasChanged)
        m_window->GetChromeSession()->SetFocused(data.boolValue);
    else if (change == ItemDevicePixelRatioHasChanged)
        updateScreen();
}

void GeckoView::updateScreen()
{
    const qreal scale = window()->effectiveDevicePixelRatio();
    m_window->GetChromeContentSession()->SetScreenProperties(32, scale, 96 * scale);
    resize();
}

void GeckoView::resize()
{
    if (m_ready && m_window && !m_stopping)
        m_window->SetSize(pixels().width(), pixels().height());
}

QSize GeckoView::pixels() const
{
    const qreal scale = window() ? window()->effectiveDevicePixelRatio() : 1;
    return (size() * scale).toSize().expandedTo(QSize(1, 1));
}

QPoint GeckoView::scaled(const QPointF &point) const
{
    return (point * window()->effectiveDevicePixelRatio()).toPoint();
}

// The engine takes the bits of mozilla::Modifiers (widget/BasicEvents.h). QtMozEmbed's own conversion
// gives those of nsIDOMWindowUtils, where Ctrl is what the engine reads as AltGr.
static int geckoModifiers(Qt::KeyboardModifiers modifiers)
{
    return (modifiers & Qt::AltModifier ? 0x1 : 0) | (modifiers & Qt::ControlModifier ? 0x8 : 0)
        | (modifiers & Qt::MetaModifier ? 0x40 : 0) | (modifiers & Qt::ShiftModifier ? 0x200 : 0);
}

bool GeckoView::typing() const
{
    return m_typed.isValid() && m_typed.elapsed() < 2000;
}

void GeckoView::key(QKeyEvent *event, bool press)
{
    if (!m_selected)
        return;
    const int modifiers = geckoModifiers(event->modifiers());
    const int code = MozKey::QtKeyCodeToDOMKeyCode(event->key(), event->modifiers());
    const QString text = event->text();
    int character = !text.isEmpty() && text[0].isPrint() ? text[0].unicode() : 0;
    // With Ctrl held, Qt's text is a control character. Pages and Gecko's shortcuts need the letter.
    if (!character && event->key() >= Qt::Key_Space && event->key() < Qt::Key_Escape) {
        const QChar letter(event->key());
        character = (event->modifiers() & Qt::ShiftModifier ? letter : letter.toLower()).unicode();
    }
    if (press)
        m_typed.start();
    auto *input = m_window->GetChromeInputSession();
    if (press)
        input->SendKeyPress(code, modifiers, character);
    else
        input->SendKeyRelease(code, modifiers, character);
}

void GeckoView::mouse(QMouseEvent *event, EmbedLiteChromeMouseType type, int clicks)
{
    if (!m_selected)
        return;
    const QPoint at = scaled(event->position());
    const int button = event->button() == Qt::MiddleButton ? 1
                     : event->button() == Qt::RightButton ? 2 : 0;
    m_window->GetChromeContentSession()->SendMouseEvent(
        m_selected, type, at.x(), at.y(), event->timestamp(), button, event->buttons().toInt(),
        geckoModifiers(event->modifiers()), clicks);
}

void GeckoView::mousePressEvent(QMouseEvent *event)
{
    forceActiveFocus();
    mouse(event, EmbedLiteChromeMouseType::Down, 1);
}

void GeckoView::mouseReleaseEvent(QMouseEvent *event)
{
    mouse(event, EmbedLiteChromeMouseType::Up, 1);
}

void GeckoView::mouseMoveEvent(QMouseEvent *event)
{
    mouse(event, EmbedLiteChromeMouseType::Move, 0);
}

void GeckoView::hoverEnterEvent(QHoverEvent *event)
{
    hoverMoveEvent(event);
}

void GeckoView::hoverMoveEvent(QHoverEvent *event)
{
    if (!m_selected)
        return;
    const QPoint at = scaled(event->position());
    m_window->GetChromeContentSession()->SendMouseEvent(
        m_selected, EmbedLiteChromeMouseType::Move, at.x(), at.y(), event->timestamp(), 0, 0,
        geckoModifiers(event->modifiers()), 0);
}

void GeckoView::hoverLeaveEvent(QHoverEvent *event)
{
    if (!m_selected)
        return;
    // Gecko has no such event here. A move to where no page is does the same.
    m_window->GetChromeContentSession()->SendMouseEvent(
        m_selected, EmbedLiteChromeMouseType::Move, -1, -1, event->timestamp(), 0, 0,
        geckoModifiers(event->modifiers()), 0);
}

void GeckoView::wheelEvent(QWheelEvent *event)
{
    if (!m_selected)
        return;
    const QPoint at = scaled(event->position());
    // A wheel step is 120 units and scrolls 60 pixels.
    const QPointF delta = (event->pixelDelta().isNull() ? QPointF(event->angleDelta()) / 2
                                                        : QPointF(event->pixelDelta()))
        * window()->effectiveDevicePixelRatio();
    m_window->GetChromeContentSession()->SendWheelEvent(
        m_selected, at.x(), at.y(), event->timestamp(), -delta.x(), -delta.y(), 0,
        geckoModifiers(event->modifiers()));
}
