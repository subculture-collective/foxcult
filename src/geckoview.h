#pragma once

#include <atomic>

#include <utility>

#include <QElapsedTimer>
#include <QHash>
#include <QJsonArray>
#include <QJsonObject>
#include <QQuickItem>
#include <QSet>
#include <QTimer>
#include <QVariantList>

#include "mozilla/embedlite/EmbedLiteApp.h"
#include "mozilla/embedlite/EmbedLiteChromeContentSession.h"
#include "mozilla/embedlite/EmbedLiteChromeTabSession.h"
#include "mozilla/embedlite/EmbedLiteWindow.h"

class QMozRuntime;

// Runs the embedded engine and shows its selected tab. Gecko owns the tabs: every
// command is a request, and the tab list changes only when Gecko reports it.
class GeckoView : public QQuickItem,
                  public mozilla::embedlite::EmbedLiteAppListener,
                  public mozilla::embedlite::EmbedLiteWindowListener,
                  public mozilla::embedlite::EmbedLitePlatformFrameListener,
                  public mozilla::embedlite::EmbedLiteChromeTabSessionListener
{
    Q_OBJECT
    Q_PROPERTY(QVariantList tabs MEMBER m_tabs NOTIFY tabsChanged)
    // Installed add-ons and the questions about them, from extensions/Extensions.sys.mjs.
    Q_PROPERTY(QVariantMap addOns MEMBER m_addOns NOTIFY addOnsChanged)
    // Each add-on's toolbar button by the add-on's ID, and the one whose popup is open.
    Q_PROPERTY(QVariantMap buttons MEMBER m_buttons NOTIFY buttonsChanged)
    Q_PROPERTY(QString popup MEMBER m_popup NOTIFY popupChanged)
    Q_PROPERTY(QVariantMap leavePrompt MEMBER m_leavePrompt NOTIFY leavePromptChanged)
    // What pages ask: a permission, a link to another program or what to do with a stuck script.
    Q_PROPERTY(QVariantList questions MEMBER m_questions NOTIFY questionsChanged)
    // The drop-down list or picker that a page has open, from extensions/Choices.sys.mjs: its
    // number, tab, kind, place in the page area and what it offers. The number is 0 without one.
    Q_PROPERTY(QVariantMap choice MEMBER m_choice NOTIFY choiceChanged)
    // What pages show and wait for, from extensions/Dialogs.sys.mjs.
    Q_PROPERTY(QVariantList dialogs MEMBER m_dialogs NOTIFY dialogsChanged)
    // This launch's downloads, from extensions/Downloads.sys.mjs. One that is asking waits for
    // the user to say where to save it.
    Q_PROPERTY(QVariantList downloads MEMBER m_downloads NOTIFY downloadsChanged)
    // Whether the next launch reopens the tabs. Saved in the profile with the tabs.
    Q_PROPERTY(bool reopen READ reopen WRITE setReopen NOTIFY reopenChanged)
    // Whether a blank tab shows the start page. Saved in the same place.
    Q_PROPERTY(bool startPage READ startPage WRITE setStartPage NOTIFY startPageChanged)
    // Whether the address field offers pages from the history. Saved in the same place.
    Q_PROPERTY(bool suggestHistory READ suggestHistory WRITE setSuggestHistory NOTIFY
                   suggestHistoryChanged)
    // Whether the sidebar shows. Saved in the same place.
    Q_PROPERTY(bool sidebar READ sidebar WRITE setSidebar NOTIFY sidebarChanged)
    // Whether programs may ask for tabs, see agents.h. Saved in the same place.
    Q_PROPERTY(bool agentAccess READ agentAccess WRITE setAgentAccess NOTIFY agentAccessChanged)
    // The keys that the user gave to actions of the host, by action. See Shortcuts.qml.
    Q_PROPERTY(QVariantMap shortcuts READ shortcuts WRITE setShortcuts NOTIFY shortcutsChanged)
    // The Spaces in order, each a container with its name and colour. A Space whose container
    // disappeared stays missing until it is repaired, and gets no new tabs. An archived one is hidden.
    Q_PROPERTY(QVariantList spaces MEMBER m_spaces NOTIFY spacesChanged)
    // The Essentials in order, each a site with an ID, a name, an address, maybe an icon, and the
    // container of the Space it always opens in, or -1 if it opens in the current one.
    Q_PROPERTY(QVariantList essentials MEMBER m_essentials NOTIFY essentialsChanged)
    // Tab groups, each with an ID, a name, its Space's container and whether it is collapsed.
    Q_PROPERTY(QVariantList groups MEMBER m_groups NOTIFY groupsChanged)
    // Tabs that show side by side while one of them is selected: the left and the right tab's ID,
    // and the left one's part of the width. A tab is in one of these at most.
    Q_PROPERTY(QVariantList splits MEMBER m_splits NOTIFY splitsChanged)
    // The tab whose page fills the screen, and its site. Empty without one.
    Q_PROPERTY(QVariantMap fullscreen MEMBER m_fullscreen NOTIFY fullscreenChanged)
    // The address that Foxcult was started with, until the user picks a Space for it or cancels.
    Q_PROPERTY(QString link READ link NOTIFY linkChanged)
    // Links from other programs to a rule's host open in its Space without asking. Each rule has a
    // host, as linkHost() gives it, and a container.
    Q_PROPERTY(QVariantList rules READ rules NOTIFY rulesChanged)
    // Whether Gecko has said which Spaces' containers are gone.
    Q_PROPERTY(bool containersKnown READ containersKnown NOTIFY spacesChanged)

public:
    GeckoView();

    // An http or https address in the form that Gecko loads, or nothing if it is not one.
    Q_INVOKABLE static QByteArray webAddress(const QString &address);
    // The host that Gecko loads for an address, which rules match exactly and the user sees.
    Q_INVOKABLE static QString linkHost(const QString &address);
    // A pressed key as a shortcut's name, such as Ctrl+Shift+T, or nothing for a modifier alone.
    Q_INVOKABLE static QString shortcutName(int key, int modifiers);
    // For the file chooser.
    Q_INVOKABLE static bool isFile(const QString &path);
    Q_INVOKABLE static bool isFolder(const QString &path);
    // What a folder holds, folders first and each ending in /. Hidden files are left out.
    Q_INVOKABLE static QStringList entries(const QString &folder);
    // Shows a downloaded file in its folder, without opening it.
    Q_INVOKABLE static void showInFolder(const QString &path);

    void start(const QByteArray &engine, const QByteArray &profile);
    // Returns true once Gecko has stopped. Until then it stops step by step and
    // quits the application at the end.
    bool stop();

    Q_INVOKABLE void newTab(int container, const QString &address = "about:blank");
    Q_INVOKABLE void openLink(int container); // The first address that waits.
    Q_INVOKABLE void dropLink();
    void addLink(const QString &address); // Queues an address for the picker.
    // Far more than anyone opens at once, so that nothing can fill the memory with them.
    bool hasRoom() const { return m_links.size() < 100; }
    QString link() const { return m_links.value(0); }
    QVariantList rules() const { return m_rules; }
    bool containersKnown() const { return m_containersKnown; }
    // The host has one rule at most, so this replaces it.
    Q_INVOKABLE void setRule(const QString &host, int container);
    Q_INVOKABLE void removeRule(const QString &host);
    Q_INVOKABLE void selectTab(quint64 tab);
    Q_INVOKABLE void closeTab(quint64 tab);
    // The tab last used in a Space, or 0. Container 0 is Unassigned.
    Q_INVOKABLE quint64 lastUsed(int container, quint64 except = 0) const;
    // These refuse a tab that is no longer selected, so they never act on another one.
    Q_INVOKABLE bool load(quint64 tab, const QString &address);
    Q_INVOKABLE void back(quint64 tab);
    Q_INVOKABLE void forward(quint64 tab);
    Q_INVOKABLE void reload(quint64 tab);
    Q_INVOKABLE void answerLeavePrompt(bool leave);
    // Whether a key was pressed in a page in the last two seconds.
    Q_INVOKABLE bool typing() const;
    Q_INVOKABLE void commandAddOns(const QVariantMap &command);
    Q_INVOKABLE void createSpace(const QString &name, const QString &color);
    Q_INVOKABLE void editSpace(int container, const QString &name, const QString &color);
    // Moves a Space one place up (-1) or down (1), past any archived ones.
    Q_INVOKABLE void moveSpace(int container, int step);
    Q_INVOKABLE void archiveSpace(int container, bool archived);
    Q_INVOKABLE void repairSpace(int container);
    // Opens the tab last closed in a container again, with its history.
    Q_INVOKABLE void reopenTab(int container);
    Q_INVOKABLE bool hasClosed(int container) const;
    Q_INVOKABLE void duplicateTab(quint64 tab);
    // Puts a tab before another one in the same Space, or last if that is 0, and in this group.
    Q_INVOKABLE void moveTab(quint64 tab, quint64 before, const QString &group);
    // Shows a tab at the right of the selected one, and goes to it.
    Q_INVOKABLE void splitTab(quint64 tab);
    Q_INVOKABLE void resizeSplit(quint64 tab, double ratio);
    // Both tabs stay open.
    Q_INVOKABLE void endSplit(quint64 tab);
    Q_INVOKABLE void leaveFullscreen();
    // A layout is how one Space's tabs are arranged, under a name. The same name replaces it.
    Q_INVOKABLE void saveLayout(int container, const QString &name);
    // Arranges the Space's tabs like that again, and opens the pages that are missing.
    Q_INVOKABLE void restoreLayout(int container, const QString &name);
    Q_INVOKABLE void deleteLayout(int container, const QString &name);
    // Puts a tab in a group of its Space, or in none.
    Q_INVOKABLE void groupTab(quint64 tab, const QString &group);
    Q_INVOKABLE void createGroup(const QString &name, quint64 tab);
    Q_INVOKABLE void renameGroup(const QString &id, const QString &name);
    Q_INVOKABLE void collapseGroup(const QString &id, bool collapsed);
    // Its tabs stay open. A group also goes away with its last tab.
    Q_INVOKABLE void dissolveGroup(const QString &id);
    Q_INVOKABLE void pinTab(quint64 tab, bool pinned);
    Q_INVOKABLE void muteTab(quint64 tab, bool muted);
    // Makes a site an Essential, and this tab the one that it opens in the tab's Space.
    Q_INVOKABLE void addEssential(const QString &name, const QString &address, int container,
                                  quint64 tab);
    Q_INVOKABLE void editEssential(const QString &id, const QString &name, const QString &address,
                                   int container);
    // Moves an Essential one place left (-1) or right (1).
    Q_INVOKABLE void moveEssential(const QString &id, int step);
    // Its tabs stay open.
    Q_INVOKABLE void removeEssential(const QString &id);
    // Goes to the Essential's tab in this container, or in its own one if it has one. Opens a tab
    // there if need be. Returns false if that Space is archived or its container is missing.
    Q_INVOKABLE bool openEssential(const QString &id, int container);
    bool reopen() const { return m_reopen; }
    void setReopen(bool reopen);
    bool startPage() const { return m_startPage; }
    void setStartPage(bool startPage);
    bool suggestHistory() const { return m_suggestHistory; }
    void setSuggestHistory(bool suggestHistory);
    bool sidebar() const { return m_sidebar; }
    void setSidebar(bool sidebar);
    bool agentAccess() const { return m_agentAccess; }
    void setAgentAccess(bool agentAccess);
    QVariantMap shortcuts() const { return m_shortcuts; }
    void setShortcuts(const QVariantMap &shortcuts);

Q_SIGNALS:
    void tabsChanged();
    void leavePromptChanged();
    void addOnsChanged();
    void buttonsChanged();
    void popupChanged();
    void questionsChanged();
    void choiceChanged();
    void dialogsChanged();
    void downloadsChanged();
    // A right click in a page: what was clicked and the entries of add-ons, from
    // extensions/Menu.sys.mjs.
    void pageMenu(const QVariantMap &clicked);
    void pageNote(const QVariantMap &note);
    void reopenChanged();
    void startPageChanged();
    void suggestHistoryChanged();
    void sidebarChanged();
    void agentAccessChanged();
    void shortcutsChanged();
    void linkChanged();
    void rulesChanged();
    void spacesChanged();
    void essentialsChanged();
    void groupsChanged();
    void splitsChanged();
    void fullscreenChanged();
    // A Space the user asked for is ready for its first tab.
    void spaceCreated(int container);
    // What a resolveAddress command found: the tab, the text and its web address, if any.
    void addressResolved(const QVariantMap &address);
    // What a searchHistory command found: the text and its pages.
    void historyFound(const QVariantMap &result);
    // What a find command found: the tab, the text, and which of how many matches is selected.
    void found(const QVariantMap &result);
    // What extensions/Agents.sys.mjs did for a program, see agents.h.
    void agentDone(const QVariantMap &reply);
    // The answers that a site keeps, for a listAnswers command.
    void answersListed(const QVariantMap &answers);
    // The titles of a restored layout's pages that could not be opened.
    void pagesNotRestored(const QStringList &titles);

protected:
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override;
    void geometryChange(const QRectF &now, const QRectF &before) override;
    void itemChange(ItemChange change, const ItemChangeData &data) override;
    void keyPressEvent(QKeyEvent *event) override { key(event, true); }
    void keyReleaseEvent(QKeyEvent *event) override { key(event, false); }
    void mousePressEvent(QMouseEvent *event) override;
    void mouseReleaseEvent(QMouseEvent *event) override;
    void mouseMoveEvent(QMouseEvent *event) override;
    void hoverEnterEvent(QHoverEvent *event) override;
    void hoverMoveEvent(QHoverEvent *event) override;
    void hoverLeaveEvent(QHoverEvent *event) override;
    void wheelEvent(QWheelEvent *event) override;

private:
    void Initialized() override;
    void OnObserve(const char *topic, const char16_t *data) override;
    void LastWindowDestroyed() override;
    void Destroyed() override;
    void WindowInitialized() override;
    void WindowDestroyed() override { m_window = nullptr; }
    void PlatformFrameReady(const mozilla::embedlite::PlatformFrameToken &token) override;
    void PlatformFrameDeliveryStopped() override;
    void OnTabsChanged(uint64_t revision, uint64_t selected,
                       const mozilla::embedlite::EmbedLiteChromeTabSnapshot *tabs,
                       uint32_t count) override;
    void OnBeforeUnloadPrompt(
        const mozilla::embedlite::EmbedLiteChromeBeforeUnloadPrompt &prompt) override;
    void ChromeTabSessionDestroyed() override { m_selected = 0; }

    void addOnEvent(const QVariantMap &event);
    void openAddress(const QByteArray &address, bool external, bool behind, int container);
    qsizetype tabAt(quint64 tab) const;
    void markTab(quint64 tab, const QVariantMap &marks);
    qsizetype spaceAt(int container) const;
    qsizetype ruleAt(const QString &host) const;
    bool keepRule(const QString &host, int container);
    qsizetype groupAt(const QString &id) const;
    void setGroup(quint64 tab, const QString &group);
    void changeGroup(const QString &id, const QString &key, const QVariant &value);
    void arrange();
    static QVariantList layoutsFrom(const QJsonValue &saved);
    std::pair<QString, QString> pageOf(const QVariantMap &tab) const;
    void arrangeLayout();
    void addSplit(quint64 left, quint64 right, double ratio);
    bool loadBeside(quint64 tab);
    bool restoreSplits();
    QJsonArray savedSplits() const;
    qsizetype essentialAt(const QString &id) const;
    quint64 essentialTab(const QString &id, int container) const;
    void setEssentialTab(quint64 tab, const QString &id);
    bool addTab(const QJsonObject &tab);
    bool opens(int container) const;
    bool archived(int container) const;
    void changeSpace(qsizetype at, const QString &key, const QVariant &value);
    void chooseNext();
    QJsonObject reopenable(const QJsonObject &tab) const;
    QJsonObject savedTab(const QVariantMap &tab) const;
    bool restoreTabs(const QList<QJsonObject> &tabs, int selected);
    bool restoreSession();
    void saveSession();
    void stopDelivery();
    void updateScreen();
    void resize();
    QSize pixels() const;
    QPoint scaled(const QPointF &point) const;
    void key(QKeyEvent *event, bool press);
    void mouse(QMouseEvent *event, mozilla::embedlite::EmbedLiteChromeMouseType type, int clicks);

    QMozRuntime *m_runtime = nullptr;
    mozilla::embedlite::EmbedLiteWindow *m_window = nullptr;
    std::atomic<quint64> m_epoch = 0;
    QVariantList m_tabs; // In the host's own order, pinned ones first and each group together.
    QSet<quint64> m_pinned;
    // Each tab's icon and sound by tab ID, from extensions/Tabs.sys.mjs, and why its secure
    // connection failed, from extensions/Certificates.sys.mjs.
    QHash<quint64, QVariantMap> m_marks;
    QVariantMap m_leavePrompt;
    QVariantMap m_addOns;
    QVariantMap m_buttons;
    QVariantList m_questions;
    QVariantMap m_choice;
    QVariantList m_dialogs;
    QVariantList m_downloads;
    QSet<int> m_declined; // Questions answered for the user, by number.
    QString m_popup;
    quint64 m_selected = 0;
    QElapsedTimer m_typed; // Since the last key in a page.
    quint64 m_persistent = 0;
    QSet<quint64> m_addressed; // New tabs, by their persistent IDs, that have a page to go to.
    // The session file, what it held at launch and what was last written to it.
    QString m_sessionPath;
    QJsonObject m_launched;
    QByteArray m_saved;
    QTimer m_saving;
    QStringList m_links; // Addresses that wait for a Space, first come first.
    QVariantList m_rules;
    bool m_containersKnown = false;
    bool m_reopen = true;
    bool m_startPage = true;
    bool m_suggestHistory = true;
    bool m_sidebar = true;
    bool m_agentAccess = false;
    QVariantMap m_shortcuts;
    bool m_listed = false; // Gecko has listed its tabs.
    bool m_removingDownloads = false; // Unfinished ones, before Gecko stops.
    // Each tab's history by tab ID, from extensions/Session.sys.mjs, and the history of each tab
    // that was restored but has not loaded yet, by its persistent ID.
    QHash<quint64, QJsonObject> m_history;
    QHash<quint64, QJsonObject> m_restored;
    QList<QJsonObject> m_closed; // Tabs closed since the launch, the last one at the end.
    QVariantList m_spaces;
    QVariantList m_groups;
    QVariantList m_splits;
    QVariantMap m_fullscreen;
    QHash<quint64, QString> m_grouped; // Each grouped tab's group, by tab ID.
    // Each tab's key by tab ID. It stays the tab's own across launches.
    QHash<quint64, QString> m_keys;
    QJsonArray m_savedSplits; // Of the last launch, until Gecko lists their tabs.
    // The layout that is being restored, until Gecko lists the pages that it opened.
    struct Restoring {
        int container = 0;
        QVariantMap layout;
        QList<quint64> ids; // Each of its tabs' ID, or 0.
        QHash<quint64, qsizetype> opening; // Where each new tab goes, by its persistent ID.
        QStringList failed;
        quint64 blank = 0; // The persistent ID of the tab that Gecko loads in their stead.
    };
    Restoring m_restoring;
    QVariantList m_essentials;
    QHash<quint64, QString> m_essentialTabs; // The Essential that a tab belongs to, by tab ID.
    bool m_openingEssential = false; // Until Gecko lists the new tab.
    // When each tab was last selected, by tab ID, on a clock that ticks once per selection.
    QHash<quint64, double> m_used;
    double m_clock = 0;
    int m_container = 0;
    bool m_ready = false;
    bool m_delivering = false;
    bool m_stopping = false;
    bool m_stopped = false;
};
