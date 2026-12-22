// Named arrangements of a Space's tabs, kept with the Space in session.json.
#include "geckoview.h"

#include <utility>

#include <QJsonObject>
#include <QUrl>
#include <QUuid>

#include "mozilla/embedlite/EmbedLiteChromeSession.h"

using namespace Qt::StringLiterals;

// What session.json holds of one Space's layouts, without whatever is damaged or not ours.
QVariantList GeckoView::layoutsFrom(const QJsonValue &saved)
{
    QVariantList layouts;
    QSet<QString> names;
    for (const QJsonValue item : saved.toArray()) {
        const QString name = item["name"].toString().trimmed();
        QVariantList tabs, groups, splits;
        for (const QJsonValue tab : item["tabs"].toArray()) {
            if (tabs.size() < 255 && !tab["url"].toString().isEmpty())
                tabs.append(QVariantMap{
                    {"key", tab["key"].toString()}, {"url", tab["url"].toString()},
                    {"title", tab["title"].toString()}, {"pinned", tab["pinned"].toBool()},
                    {"essential", tab["essential"].toString()},
                    {"group", tab["group"].toString()}});
        }
        if (name.isEmpty() || names.contains(name) || tabs.isEmpty())
            continue;
        names.insert(name);
        for (const QJsonValue group : item["groups"].toArray()) {
            if (!group["id"].toString().isEmpty() && !group["name"].toString().isEmpty())
                groups.append(QVariantMap{{"id", group["id"].toString()},
                                          {"name", group["name"].toString()},
                                          {"collapsed", group["collapsed"].toBool()}});
        }
        QSet<int> paired;
        for (const QJsonValue split : item["splits"].toArray()) {
            const int left = split["left"].toInt(-1);
            const int right = split["right"].toInt(-1);
            if (left >= 0 && left < tabs.size() && right >= 0 && right < tabs.size()
                && left != right && !paired.contains(left) && !paired.contains(right)) {
                paired += {left, right};
                splits.append(QVariantMap{{"left", left}, {"right", right},
                                          {"ratio", split["ratio"].toDouble(0.5)}});
            }
        }
        layouts.append(QVariantMap{{"name", name}, {"tabs", tabs}, {"groups", groups},
                                   {"splits", splits}, {"active", item["active"].toInt(-1)}});
    }
    return layouts;
}

// A tab's address and title as they are saved for the next launch.
std::pair<QString, QString> GeckoView::pageOf(const QVariantMap &tab) const
{
    const QJsonObject saved = savedTab(tab);
    if (saved.isEmpty())
        return {tab["url"].toString(), tab["title"].toString()};
    const QJsonValue entry = saved["history"][saved["index"].toInt()];
    return {entry["url"].toString(), entry["title"].toString()};
}

static qsizetype layoutAt(const QVariantList &layouts, const QString &name)
{
    for (qsizetype i = 0; i < layouts.size(); ++i) {
        if (layouts[i].toMap()["name"] == name)
            return i;
    }
    return -1;
}

void GeckoView::saveLayout(int container, const QString &name)
{
    const qsizetype space = spaceAt(container);
    if (!m_listed || space < 0 || name.trimmed().isEmpty())
        return;
    QVariantList tabs, groups, splits;
    QList<quint64> ids;
    QSet<QString> grouped;
    for (const QVariant &item : std::as_const(m_tabs)) {
        const QVariantMap tab = item.toMap();
        const auto [url, title] = pageOf(tab);
        // A blank tab is no page to bring back.
        if (tab["container"].toInt() != container || url.isEmpty() || url == "about:blank")
            continue;
        const quint64 id = tab["id"].toULongLong();
        const QString group = tab["group"].toString();
        ids.append(id);
        tabs.append(QVariantMap{{"key", m_keys.value(id)}, {"url", url}, {"title", title},
                                {"pinned", tab["pinned"].toBool()},
                                {"essential", tab["essential"]}, {"group", group}});
        if (const qsizetype at = groupAt(group); at >= 0 && !grouped.contains(group)) {
            grouped.insert(group);
            const QVariantMap saved = m_groups[at].toMap();
            groups.append(QVariantMap{{"id", group}, {"name", saved["name"]},
                                      {"collapsed", saved["collapsed"]}});
        }
    }
    if (tabs.isEmpty())
        return;
    for (const QVariant &item : std::as_const(m_splits)) {
        const QVariantMap split = item.toMap();
        const qsizetype left = ids.indexOf(split["left"].toULongLong());
        const qsizetype right = ids.indexOf(split["right"].toULongLong());
        if (left >= 0 && right >= 0)
            splits.append(QVariantMap{{"left", left}, {"right", right},
                                      {"ratio", split["ratio"]}});
    }
    const QVariantMap layout{{"name", name.trimmed()}, {"tabs", tabs}, {"groups", groups},
                             {"splits", splits},
                             {"active", ids.indexOf(lastUsed(container))}};
    QVariantList layouts = m_spaces[space].toMap()["layouts"].toList();
    if (const qsizetype at = layoutAt(layouts, name.trimmed()); at >= 0)
        layouts[at] = layout;
    else
        layouts.append(layout);
    changeSpace(space, "layouts", layouts);
}

void GeckoView::deleteLayout(int container, const QString &name)
{
    const qsizetype space = spaceAt(container);
    if (space < 0)
        return;
    QVariantList layouts = m_spaces[space].toMap()["layouts"].toList();
    if (const qsizetype at = layoutAt(layouts, name); at >= 0) {
        layouts.removeAt(at);
        QVariantMap changed = m_spaces[space].toMap();
        if (layouts.isEmpty())
            changed.remove("layouts");
        else
            changed["layouts"] = layouts;
        m_spaces[space] = changed;
        Q_EMIT spacesChanged();
        saveSession();
    }
}

// Finds the open tabs of a layout and opens the pages that are missing. Gecko lists those later,
// and arrangeLayout() then does the rest.
void GeckoView::restoreLayout(int container, const QString &name)
{
    const qsizetype space = spaceAt(container);
    if (!m_listed || !m_restoring.layout.isEmpty() || space < 0 || !opens(container))
        return;
    const QVariantList layouts = m_spaces[space].toMap()["layouts"].toList();
    const qsizetype at = layoutAt(layouts, name);
    if (at < 0)
        return;
    const QVariantList wanted = layouts[at].toMap()["tabs"].toList();
    QList<quint64> ids(wanted.size(), 0);
    QList<std::pair<quint64, QString>> open; // The Space's tabs and their addresses.
    for (const QVariant &item : std::as_const(m_tabs)) {
        const QVariantMap tab = item.toMap();
        if (tab["container"].toInt() == container)
            open.append({tab["id"].toULongLong(), pageOf(tab).first});
    }
    // By key first, so that two tabs with one address keep their places, and then what is left by
    // address. A tab that has gone elsewhere since is not this page: it stays as it is, and the
    // page opens beside it, so nothing typed or read there is lost.
    for (const bool byKey : {true, false}) {
        for (qsizetype i = 0; i < wanted.size(); ++i) {
            const QVariantMap tab = wanted[i].toMap();
            for (const auto &[id, url] : std::as_const(open)) {
                if (!ids[i] && !ids.contains(id) && url == tab["url"]
                    && (!byKey || m_keys.value(id) == tab["key"].toString()))
                    ids[i] = id;
            }
        }
    }
    m_restoring = {container, layouts[at].toMap(), ids, {}, {}, 0};
    QList<QJsonObject> missing;
    QList<qsizetype> places;
    for (qsizetype i = 0; i < wanted.size(); ++i) {
        if (ids[i])
            continue;
        const QVariantMap tab = wanted[i].toMap();
        // Its key too, unless another tab has it by now.
        const QString key = tab["key"].toString();
        const QJsonObject page = reopenable(QJsonObject{
            {"container", container}, {"index", 0},
            {"key", m_keys.key(key) ? QString() : key},
            {"essential", tab["essential"].toString()},
            {"history", QJsonArray{QJsonObject{{"url", tab["url"].toString()},
                                               {"title", tab["title"].toString()}}}}});
        if (page.isEmpty()) {
            const QString title = tab["title"].toString();
            m_restoring.failed.append(title.isEmpty() ? tab["url"].toString() : title);
        } else {
            missing.append(page);
            places.append(i);
        }
    }
    if (!missing.isEmpty()) {
        // Gecko selects, and so loads, one of the tabs that it adds. A blank one takes that, so
        // that the others stay unloaded until selected.
        const quint64 before = m_persistent;
        missing.append(QJsonObject{{"container", container}, {"index", 0},
                                   {"history", QJsonArray{QJsonObject{{"url", "about:blank"}}}}});
        if (restoreTabs(missing, missing.size() - 1)) {
            for (qsizetype i = 0; i < places.size(); ++i)
                m_restoring.opening.insert(before + 1 + i, places[i]);
            m_restoring.blank = before + 1 + places.size();
            return;
        }
        for (const qsizetype i : std::as_const(places))
            m_restoring.failed.append(wanted[i].toMap()["title"].toString());
    }
    arrangeLayout();
}

// Puts the tabs of m_restoring as its layout has them, ahead of the Space's other tabs.
void GeckoView::arrangeLayout()
{
    const Restoring restoring = std::exchange(m_restoring, {});
    if (restoring.layout.isEmpty() || !m_window)
        return;
    const int container = restoring.container;
    const QVariantList wanted = restoring.layout["tabs"].toList();
    QList<quint64> ids = restoring.ids;
    quint64 blank = 0;
    for (const QVariant &item : std::as_const(m_tabs)) {
        const quint64 persistent = item.toMap()["persistent"].toULongLong();
        const quint64 id = item.toMap()["id"].toULongLong();
        if (restoring.opening.contains(persistent))
            ids[restoring.opening[persistent]] = id;
        if (persistent == restoring.blank)
            blank = id;
    }
    for (quint64 &id : ids) {
        if (tabAt(id) < 0)
            id = 0; // Closed meanwhile.
    }

    // Each group of the layout, by its ID there.
    QHash<QString, QString> groups;
    for (const QVariant &item : restoring.layout["groups"].toList()) {
        QVariantMap group = item.toMap();
        const QString saved = group["id"].toString();
        qsizetype at = groupAt(saved);
        if (at >= 0 && m_groups[at].toMap()["container"].toInt() != container) {
            group["id"] = QUuid::createUuid().toString(QUuid::WithoutBraces);
            at = -1;
        }
        group["container"] = container;
        groups[saved] = group["id"].toString();
        if (at < 0)
            m_groups.append(group);
        else
            m_groups[at] = group;
    }

    for (qsizetype i = 0; i < wanted.size(); ++i) {
        if (!ids[i])
            continue;
        const bool pin = wanted[i].toMap()["pinned"].toBool();
        QVariantMap tab = m_tabs[tabAt(ids[i])].toMap();
        tab["pinned"] = pin;
        m_tabs[tabAt(ids[i])] = tab;
        if (pin)
            m_pinned.insert(ids[i]);
        else
            m_pinned.remove(ids[i]);
        setGroup(ids[i], pin ? QString() : groups.value(wanted[i].toMap()["group"].toString()));
    }

    // The layout's tabs first, then the Space's other ones. Other Spaces keep their places.
    QList<qsizetype> places;
    QVariantList arranged, others;
    for (qsizetype i = 0; i < m_tabs.size(); ++i) {
        const QVariantMap tab = m_tabs[i].toMap();
        if (tab["container"].toInt() != container)
            continue;
        places.append(i);
        if (!ids.contains(tab["id"].toULongLong()))
            others.append(tab);
    }
    for (const quint64 id : std::as_const(ids)) {
        if (id)
            arranged.append(m_tabs[tabAt(id)]);
    }
    arranged.append(others);
    for (qsizetype i = 0; i < places.size(); ++i)
        m_tabs[places[i]] = arranged[i];
    arrange();

    m_splits.removeIf([&ids](const QVariant &split) {
        return ids.contains(split.toMap()["left"].toULongLong())
            || ids.contains(split.toMap()["right"].toULongLong());
    });
    for (const QVariant &item : restoring.layout["splits"].toList()) {
        const QVariantMap split = item.toMap();
        const quint64 left = ids[split["left"].toInt()];
        const quint64 right = ids[split["right"].toInt()];
        if (left && right)
            addSplit(left, right, split["ratio"].toDouble());
    }
    Q_EMIT groupsChanged();
    Q_EMIT tabsChanged();
    Q_EMIT splitsChanged();

    quint64 active = ids.value(restoring.layout["active"].toInt());
    for (qsizetype i = 0; !active && i < ids.size(); ++i)
        active = ids[i];
    if (active) {
        loadBeside(active);
        m_window->GetChromeTabSession()->SelectTab(active);
    }
    if (blank && active)
        m_window->GetChromeTabSession()->CloseTab(blank);
    saveSession();
    if (!restoring.failed.isEmpty())
        Q_EMIT pagesNotRestored(restoring.failed);
}

void GeckoView::addSplit(quint64 left, quint64 right, double ratio)
{
    m_splits.append(QVariantMap{{"left", left}, {"right", right},
                                {"ratio", qBound(0.2, ratio, 0.8)}});
}

// Gecko loads a restored tab when it is selected, not when it only shows beside the selected one.
// So select the other half of a split for a moment. The caller selects the tab again.
bool GeckoView::loadBeside(quint64 tab)
{
    for (const QVariant &item : std::as_const(m_splits)) {
        const QVariantMap split = item.toMap();
        if (split["left"] != tab && split["right"] != tab)
            continue;
        const quint64 other = split[split["left"] == tab ? "right" : "left"].toULongLong();
        const qsizetype at = tabAt(other);
        if (at < 0 || !m_tabs[at].toMap()["discarded"].toBool())
            return false;
        m_window->GetChromeTabSession()->SelectTab(other);
        return true;
    }
    return false;
}

// Pairs up the tabs that showed side by side at the last launch, once Gecko has listed both.
bool GeckoView::restoreSplits()
{
    const qsizetype before = m_splits.size();
    for (qsizetype i = m_savedSplits.size() - 1; i >= 0; --i) {
        const QJsonValue split = m_savedSplits[i];
        const quint64 left = m_keys.key(split["left"].toString());
        const quint64 right = m_keys.key(split["right"].toString());
        const qsizetype one = tabAt(left);
        const qsizetype two = tabAt(right);
        if (one < 0 || two < 0)
            continue;
        const auto taken = [&](const QVariant &other) {
            const QVariantMap pair = other.toMap();
            return pair["left"] == left || pair["right"] == left || pair["left"] == right
                || pair["right"] == right;
        };
        if (left != right && m_tabs[one].toMap()["container"] == m_tabs[two].toMap()["container"]
            && std::none_of(m_splits.cbegin(), m_splits.cend(), taken))
            addSplit(left, right, split["ratio"].toDouble(0.5));
        m_savedSplits.removeAt(i);
    }
    return m_splits.size() != before;
}

// The splits by the tabs' keys, which the next launch knows them by.
QJsonArray GeckoView::savedSplits() const
{
    QJsonArray splits;
    for (const QVariant &item : m_splits) {
        const QVariantMap split = item.toMap();
        splits.append(QJsonObject{
            {"left", m_keys.value(split["left"].toULongLong())},
            {"right", m_keys.value(split["right"].toULongLong())},
            {"ratio", split["ratio"].toDouble()}});
    }
    return splits;
}
