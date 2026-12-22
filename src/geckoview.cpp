#include "geckoview.h"

#include <cstring>

#include <QClipboard>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLoggingCategory>
#include <QMimeData>
#include <QUrl>

#include "EmbedQtKeyUtils.h"
#include "framenode.h"
#include "programs.h"
#include "mozilla/embedlite/EmbedLiteChromeInputSession.h"
#include "mozilla/embedlite/EmbedLiteChromeSession.h"
#include "runtime/qmozruntime_p.h"

using namespace mozilla::embedlite;

Q_LOGGING_CATEGORY(lcEmbedLiteExt, "foxcult.gecko")

GeckoView::GeckoView()
{
    setFlag(ItemHasContents);
    setFlag(ItemIsFocusScope);
    setAcceptedMouseButtons(Qt::AllButtons);
    setAcceptHoverEvents(true);
}

void GeckoView::start(const QByteArray &engine, const QByteArray &profile)
{
    if (m_stopping)
        return;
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
    if (!m_stopping) {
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

void GeckoView::newTab(int container, const QString &address)
{
    if (m_ready && m_window)
        m_window->GetChromeTabSession()->NewTab(address.toUtf8().constData(), ++m_persistent,
                                                false, false, container);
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

bool GeckoView::load(quint64 tab, const QString &address)
{
    // Gecko leaves characters such as | and { unescaped, which QUrl's strict mode refuses.
    const QUrl url(address, QUrl::TolerantMode);
    if (!tab || tab != m_selected || !url.isValid() || url.host().isEmpty()
        || (url.scheme() != "http" && url.scheme() != "https"))
        return false;
    return m_window->GetChromeSession()->LoadURL(url.toEncoded().constData(), false);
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
    } else if (type == "menu") {
        Q_EMIT addOnMenu(event["entries"].toList());
    } else if (type == "open") {
        tabs->NewTab(event.value("url", "about:blank").toString().toUtf8().constData(),
                     ++m_persistent, false, !event["active"].toBool(), event["container"].toInt());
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
    } else if (type == "address") {
        Q_EMIT addressResolved(event);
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
    newTab(0);
}

void GeckoView::OnTabsChanged(uint64_t, uint64_t selected, const EmbedLiteChromeTabSnapshot *tabs,
                              uint32_t count)
{
    m_selected = selected;
    m_tabs.clear();
    bool prompting = false;
    for (uint32_t i = 0; i < count; ++i) {
        const bool active = tabs[i].id == selected;
        if (active)
            m_container = tabs[i].userContextId;
        prompting |= tabs[i].id == m_leavePrompt["tab"].toULongLong();
        m_tabs.append(QVariantMap{
            {"id", QVariant::fromValue<quint64>(tabs[i].id)},
            {"title", QString::fromUtf16(tabs[i].title)},
            {"url", QString::fromUtf8(tabs[i].location)},
            {"container", tabs[i].userContextId}, {"active", active},
            {"canGoBack", tabs[i].canGoBack}, {"canGoForward", tabs[i].canGoForward}});
    }
    Q_EMIT tabsChanged();
    if (!prompting && !m_leavePrompt.isEmpty()) {
        m_leavePrompt.clear();
        Q_EMIT leavePromptChanged();
    }
    // Closing the last tab leaves a blank one in the same container.
    if (!count && !m_stopping)
        QMetaObject::invokeMethod(this, [this] {
            if (m_tabs.isEmpty() && !m_stopping)
                newTab(m_container);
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

void GeckoView::hoverMoveEvent(QHoverEvent *event)
{
    if (!m_selected)
        return;
    const QPoint at = scaled(event->position());
    m_window->GetChromeContentSession()->SendMouseEvent(
        m_selected, EmbedLiteChromeMouseType::Move, at.x(), at.y(), event->timestamp(), 0, 0,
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
