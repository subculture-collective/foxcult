// A disposable Qt 6 window around one EmbedLite tab session. It reports state on
// stdout for check.py. It is a feasibility probe for #85, not Foxcult's browser view.
#include <QFile>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLoggingCategory>
#include <QOpenGLContext>
#include <QOpenGLFunctions>
#include <QQmlApplicationEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QSGSimpleTextureNode>
#include <QTimer>

#include <EGL/egl.h>
#include <EGL/eglext.h>

#include <atomic>
#include <clocale>
#include <cstdio>
#include <memory>

#include "EmbedQtKeyUtils.h"
#include "mozilla/embedlite/EmbedLiteApp.h"
#include "mozilla/embedlite/EmbedLiteChromeContentSession.h"
#include "mozilla/embedlite/EmbedLiteChromeInputSession.h"
#include "mozilla/embedlite/EmbedLiteChromeSession.h"
#include "mozilla/embedlite/EmbedLiteChromeTabSession.h"
#include "mozilla/embedlite/EmbedLiteWindow.h"
#include "runtime/qmozruntime_p.h"

using namespace mozilla::embedlite;

Q_LOGGING_CATEGORY(lcEmbedLiteExt, "foxcult.gecko")

static void report(const QString &line)
{
    std::puts(qUtf8Printable(line));
    std::fflush(stdout);
}

// Frames arrive on Gecko's render thread and are acquired on Qt's. Each frame stays
// leased until a newer one replaces it and a fence covers Qt's last read.
class FrameNode : public QSGSimpleTextureNode
{
public:
    explicit FrameNode(EmbedLiteWindow *window) : m_window(window)
    {
        setFiltering(QSGTexture::Linear);
        setOwnsTexture(false);
        setTextureCoordinatesTransform(MirrorVertically); // GL frames start at the bottom.
    }

    ~FrameNode() override { release(); }

    bool acquire(quint64 epoch, QQuickWindow *quick)
    {
        GLuint texture = 0;
        PlatformFrameToken token{0, 0};
        auto fence = PlatformFrameFenceHandleType::NoHandle;
        QSize size;
        auto *gl = QOpenGLContext::currentContext()->functions();
        const bool acquired = m_window->AcquireLatestPlatformFrame(
            epoch, [&](const PlatformFrameDescriptor &frame) {
                if (frame.image.handleType != PlatformImageHandleType::EGLImage
                    || frame.image.textureTarget != PlatformImageTextureTarget::Texture2D)
                    return false;
                static const auto import = reinterpret_cast<PFNGLEGLIMAGETARGETTEXTURE2DOESPROC>(
                    eglGetProcAddress("glEGLImageTargetTexture2DOES"));
                while (gl->glGetError() != GL_NO_ERROR) { }
                gl->glGenTextures(1, &texture);
                gl->glBindTexture(GL_TEXTURE_2D, texture);
                import(GL_TEXTURE_2D, frame.image.handle);
                gl->glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_LINEAR);
                gl->glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR);
                const GLenum error = gl->glGetError();
                gl->glBindTexture(GL_TEXTURE_2D, 0);
                if (error != GL_NO_ERROR) {
                    gl->glDeleteTextures(1, &texture);
                    return false;
                }
                token = frame.token;
                fence = frame.releaseFenceHandleType;
                size = QSize(frame.image.width, frame.image.height);
                return true;
            });
        if (!acquired)
            return false;
        std::unique_ptr<QSGTexture> wrapped(QNativeInterface::QSGOpenGLTexture::fromNative(
            texture, quick, size, QQuickWindow::TextureHasAlphaChannel));
        setTexture(wrapped.get());
        release();
        m_wrapped = std::move(wrapped);
        m_texture = texture;
        m_token = token;
        m_fence = fence;
        return true;
    }

    QSize frameSize() const { return m_wrapped ? m_wrapped->textureSize() : QSize(); }

private:
    void release()
    {
        if (!m_token.IsValid())
            return;
        auto *gl = QOpenGLContext::currentContext()->functions();
        void *fence = nullptr;
        if (m_fence == PlatformFrameFenceHandleType::EGLSync) {
            static const auto create = reinterpret_cast<PFNEGLCREATESYNCKHRPROC>(
                eglGetProcAddress("eglCreateSyncKHR"));
            fence = create(eglGetCurrentDisplay(), EGL_SYNC_FENCE_KHR, nullptr);
            gl->glFlush();
        } else {
            gl->glFinish();
        }
        if (!m_window->ReleasePlatformFrame({m_token, m_fence, fence}))
            report("error release");
        m_wrapped.reset();
        gl->glDeleteTextures(1, &m_texture);
        m_token = {0, 0};
    }

    EmbedLiteWindow *m_window;
    std::unique_ptr<QSGTexture> m_wrapped;
    GLuint m_texture = 0;
    PlatformFrameToken m_token{0, 0};
    PlatformFrameFenceHandleType m_fence = PlatformFrameFenceHandleType::NoHandle;
};

struct Page { quint32 container; QByteArray url; };

class GeckoView : public QQuickItem,
                  public EmbedLiteAppListener,
                  public EmbedLiteWindowListener,
                  public EmbedLitePlatformFrameListener,
                  public EmbedLiteChromeTabSessionListener
{
    Q_OBJECT
    Q_PROPERTY(QString title MEMBER m_title NOTIFY changed)
    Q_PROPERTY(bool canGoBack MEMBER m_canGoBack NOTIFY changed)
    Q_PROPERTY(QVariantMap actions MEMBER m_actions NOTIFY changed)

public:
    GeckoView()
    {
        setFlag(ItemHasContents);
        setFlag(ItemIsFocusScope);
        setAcceptedMouseButtons(Qt::AllButtons);
        setAcceptHoverEvents(true);
        setFocus(true);
    }

    // Show one page in a second window of the engine that another view runs.
    void join(GeckoView *owner, const Page &page)
    {
        m_name = "pane ";
        m_pages = {page};
        m_pending = 0;
        owner->m_others.append(this);
    }

    void start(const QByteArray &engine, const QByteArray &profile, const QList<Page> &pages,
               const QStringList &addons)
    {
        m_pages = pages;
        m_addons = addons;
        m_runtime = new QMozRuntime(this, qApp);
        m_runtime->embedLiteApp()->SetProfilePath(profile.constData());
        for (const char *manifest : {"/components/EmbedLiteJSComponents.manifest",
                                     "/chrome/EmbedLiteJSScripts.manifest",
                                     "/chrome/EmbedLiteOverrides.manifest",
                                     "/chrome/foxcult/foxcult.manifest"})
            m_runtime->embedLiteApp()->AddManifestLocation(
                (engine + manifest).constData());
        m_runtime->start();
    }

    Q_INVOKABLE void back()
    {
        if (m_window && m_canGoBack)
            m_window->GetChromeSession()->GoBack(false, true);
    }

    Q_INVOKABLE void reload()
    {
        if (m_window)
            m_window->GetChromeSession()->Reload(false);
    }
    Q_INVOKABLE void pressAction(const QString &id)
    {
        extensions({{"command", "action"}, {"id", id}});
    }

    // Returns true once Gecko has stopped. Shutdown is asynchronous and ordered:
    // frames, then the window, then the engine.
    bool stop()
    {
        if (!m_stopping) {
            m_stopping = true;
            if (m_window && m_delivering)
                update(); // Continues in stopDelivery() once Qt has released its frame.
            else if (m_window)
                m_runtime->embedLiteApp()->DestroyWindow(m_window);
            else if (m_others.isEmpty())
                m_runtime->stop();
            for (GeckoView *other : m_others)
                other->stop();
        }
        return m_stopped;
    }

    // App listener, main thread.
    void Initialized() override
    {
        report("engine ready");
        m_runtime->embedLiteApp()->AddObserver("foxcult:extensions-event");
        createWindow();
        for (GeckoView *other : m_others) {
            other->m_runtime = m_runtime;
            other->createWindow();
        }
    }
    void createWindow()
    {
        m_window = m_runtime->embedLiteApp()->CreateChromeTabWindow(
            pixels().width(), pixels().height(), this);
        m_window->SetPlatformFrameListener(this);
        m_window->GetChromeTabSession()->SetTabListener(this);
    }
    void OnObserve(const char *, const char16_t *data) override
    {
        const QByteArray json = QString::fromUtf16(data).toUtf8();
        const QJsonObject event = QJsonDocument::fromJson(json).object();
        const QString type = event["type"].toString();
        report("extensions " + QString::fromUtf8(json));
        // Leave Gecko's observer call before asking it for anything.
        QMetaObject::invokeMethod(this, [this, type, event] {
            if (!m_window || m_stopping)
                return;
            auto *tabs = m_window->GetChromeTabSession();
            if (type == "action")
                m_actions[event["id"].toString()] = event.toVariantMap();
            else if (type == "open")
                tabs->NewTab(event["url"].toString("about:blank").toUtf8().constData(),
                             ++m_persistent, false, !event["active"].toBool(),
                             event["container"].toInt());
            else if (type == "select")
                tabs->SelectTab(event["tab"].toInteger());
            else if (type == "close")
                tabs->CloseTab(event["tab"].toInteger());
            else if (type == "installed" || type == "ready")
                prepare();
            Q_EMIT changed();
        }, Qt::QueuedConnection);
    }
    void LastWindowDestroyed() override { m_runtime->stop(); }
    void Destroyed() override
    {
        m_stopped = true;
        report("engine stopped");
        m_runtime->detachListener();
        m_runtime->backendDestroyed();
        QMetaObject::invokeMethod(qApp, &QCoreApplication::quit, Qt::QueuedConnection);
    }

    // Window listener, main thread.
    void WindowInitialized() override
    {
        m_ready = true;
        const qreal scale = window()->effectiveDevicePixelRatio();
        m_window->GetChromeContentSession()->SetScreenProperties(32, scale, 96 * scale);
        resize();
        m_window->GetChromeSession()->SetActive(true);
        m_window->GetChromeSession()->SetFocused(hasActiveFocus());
        m_delivering = m_window->SetPlatformFrameDeliveryEnabled(true);
        if (!m_delivering)
            report("error frame delivery");
        prepare();
    }
    void WindowDestroyed() override { m_window = nullptr; }

    // Frame listener, Gecko render thread.
    void PlatformFrameReady(const PlatformFrameToken &token) override
    {
        m_epoch = token.epoch;
        QMetaObject::invokeMethod(this, &QQuickItem::update, Qt::QueuedConnection);
    }
    void PlatformFrameDeliveryStopped() override
    {
        QMetaObject::invokeMethod(this, [this] {
            m_runtime->embedLiteApp()->DestroyWindow(m_window);
        }, Qt::QueuedConnection);
    }

    // Tab listener, main thread.
    void OnTabsChanged(uint64_t, uint64_t selected, const EmbedLiteChromeTabSnapshot *tabs,
                       uint32_t count) override
    {
        for (uint32_t i = 0; i < count; ++i) {
            if (tabs[i].id != selected)
                continue;
            m_tab = selected;
            m_title = QString::fromUtf16(tabs[i].title);
            m_canGoBack = tabs[i].canGoBack;
            const QString line = m_name + QStringLiteral("tab %1 back=%2 %3 %4")
                .arg(tabs[i].loading ? "loading" : "loaded").arg(m_canGoBack)
                .arg(QString::fromUtf8(tabs[i].location), m_title);
            if (line != m_last)
                report(m_last = line);
            Q_EMIT changed();
            if (!tabs[i].loading && tabs[i].persistentId == m_awaited && !m_title.isEmpty())
                QMetaObject::invokeMethod(this, [this, done = m_awaited] {
                    if (m_awaited == done)
                        openNext();
                }, Qt::QueuedConnection);
        }
    }
    void OnBeforeUnloadPrompt(const EmbedLiteChromeBeforeUnloadPrompt &prompt) override
    {
        m_window->GetChromeTabSession()->ResolveBeforeUnloadPrompt(
            prompt.requestId, prompt.tabId, false);
    }
    void ChromeTabSessionDestroyed() override { m_tab = 0; }

Q_SIGNALS:
    void changed();

protected:
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override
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
        if (node->frameSize() != m_frame) {
            m_frame = node->frameSize();
            report(m_name + QStringLiteral("frame %1x%2").arg(m_frame.width()).arg(m_frame.height()));
        }
        node->setRect(boundingRect());
        return node;
    }

    void geometryChange(const QRectF &now, const QRectF &before) override
    {
        QQuickItem::geometryChange(now, before);
        resize();
    }
    void itemChange(ItemChange change, const ItemChangeData &data) override
    {
        QQuickItem::itemChange(change, data);
        if (change == ItemActiveFocusHasChanged && m_ready && m_window)
            m_window->GetChromeSession()->SetFocused(data.boolValue);
    }

    void keyPressEvent(QKeyEvent *event) override { key(event, true); }
    void keyReleaseEvent(QKeyEvent *event) override { key(event, false); }
    void mousePressEvent(QMouseEvent *event) override
    {
        forceActiveFocus();
        mouse(event, EmbedLiteChromeMouseType::Down, 1);
    }
    void mouseReleaseEvent(QMouseEvent *event) override
    {
        mouse(event, EmbedLiteChromeMouseType::Up, 1);
    }
    void mouseMoveEvent(QMouseEvent *event) override
    {
        mouse(event, EmbedLiteChromeMouseType::Move, 0);
    }
    void hoverMoveEvent(QHoverEvent *event) override
    {
        if (!m_tab)
            return;
        const QPoint at = scaled(event->position());
        m_window->GetChromeContentSession()->SendMouseEvent(
            m_tab, EmbedLiteChromeMouseType::Move, at.x(), at.y(), event->timestamp(), 0, 0,
            MozKey::QtModifierToDOMModifier(event->modifiers()), 0);
    }
    void wheelEvent(QWheelEvent *event) override
    {
        if (!m_tab)
            return;
        const QPoint at = scaled(event->position());
        const QPointF delta = event->pixelDelta().isNull() ? QPointF(event->angleDelta()) / 2
                                                           : QPointF(event->pixelDelta());
        m_window->GetChromeContentSession()->SendWheelEvent(
            m_tab, at.x(), at.y(), event->timestamp(), -delta.x(), -delta.y(), 0,
            MozKey::QtModifierToDOMModifier(event->modifiers()));
    }

private:
    QSize pixels() const
    {
        const qreal scale = window() ? window()->effectiveDevicePixelRatio() : 1;
        return (size() * scale).toSize().expandedTo(QSize(1, 1));
    }
    QPoint scaled(const QPointF &point) const
    {
        return (point * window()->effectiveDevicePixelRatio()).toPoint();
    }
    // Runs after the window, the add-on manager and each install are ready.
    void prepare()
    {
        if (m_pending && --m_pending)
            return;
        if (m_addons.isEmpty())
            openNext();
        else
            extensions({{"command", "install"}, {"path", m_addons.takeFirst()}});
    }
    void openNext()
    {
        if (m_opened == quint64(m_pages.size()))
            return;
        const Page page = m_pages[m_opened++];
        m_awaited = ++m_persistent;
        m_window->GetChromeTabSession()->NewTab(page.url.constData(), m_awaited, false, false,
                                                page.container);
    }
    void extensions(const QJsonObject &command)
    {
        m_runtime->embedLiteApp()->SendObserve("foxcult:extensions-command",
            QString::fromUtf8(QJsonDocument(command).toJson(QJsonDocument::Compact))
                .toStdU16String().c_str());
    }
    void stopDelivery()
    {
        // Gecko refuses this while a frame is still acquired.
        if (!m_delivering)
            return;
        m_delivering = false;
        if (!m_window->SetPlatformFrameDeliveryEnabled(false))
            report("error stop delivery");
    }
    void resize()
    {
        if (m_ready && m_window && !m_stopping)
            m_window->SetSize(pixels().width(), pixels().height());
    }
    void key(QKeyEvent *event, bool press)
    {
        if (!m_tab)
            return;
        const int modifiers = MozKey::QtModifierToDOMModifier(event->modifiers());
        const int code = MozKey::QtKeyCodeToDOMKeyCode(event->key(), event->modifiers());
        const QString text = event->text();
        const int character = !text.isEmpty() && text[0].isPrint() ? text[0].unicode() : 0;
        auto *input = m_window->GetChromeInputSession();
        if (press)
            input->SendKeyPress(code, modifiers, character);
        else
            input->SendKeyRelease(code, modifiers, character);
    }
    void mouse(QMouseEvent *event, EmbedLiteChromeMouseType type, int clicks)
    {
        if (!m_tab)
            return;
        const QPoint at = scaled(event->position());
        const int button = event->button() == Qt::MiddleButton ? 1
                         : event->button() == Qt::RightButton ? 2 : 0;
        m_window->GetChromeContentSession()->SendMouseEvent(
            m_tab, type, at.x(), at.y(), event->timestamp(), button, event->buttons().toInt(),
            MozKey::QtModifierToDOMModifier(event->modifiers()), clicks);
    }

    QMozRuntime *m_runtime = nullptr;
    EmbedLiteWindow *m_window = nullptr;
    std::atomic<quint64> m_epoch = 0;
    quint64 m_tab = 0;
    QList<Page> m_pages;
    quint64 m_opened = 0, m_persistent = 0, m_awaited = 0;
    QStringList m_addons;
    int m_pending = 2; // The window and the add-on manager.
    QVariantMap m_actions;
    QList<GeckoView *> m_others;
    QString m_name, m_title, m_last;
    QSize m_frame;
    bool m_canGoBack = false;
    bool m_ready = false;
    bool m_delivering = false;
    bool m_stopping = false;
    bool m_stopped = false;
};

class CloseFilter : public QObject
{
public:
    explicit CloseFilter(GeckoView *view) : QObject(view), m_view(view) { }
    bool eventFilter(QObject *, QEvent *event) override
    {
        if (event->type() != QEvent::Close || m_view->stop())
            return false;
        event->ignore();
        return true;
    }

private:
    GeckoView *m_view;
};

int main(int argc, char **argv)
{
    if (argc < 4) {
        std::fputs("Usage: gecko-window ENGINE_DIRECTORY PROFILE [+ADDON...] [CONTAINER=]URL...\n", stderr);
        return 2;
    }
    qputenv("GRE_HOME", argv[1]);
    qputenv("BUILD_GRE_HOME", argv[1]);
    QQuickWindow::setGraphicsApi(QSGRendererInterface::OpenGL);
    QGuiApplication app(argc, argv);
    app.setDesktopFileName("foxcult-gecko-test");
    app.setQuitOnLastWindowClosed(false);
    std::setlocale(LC_NUMERIC, "C");

    qmlRegisterType<GeckoView>("GeckoTest", 1, 0, "GeckoView");
    QQmlApplicationEngine engine;
    engine.load(QUrl::fromLocalFile(QStringLiteral(WINDOW_QML)));
    if (engine.rootObjects().isEmpty())
        return 1;
    auto *window = qobject_cast<QQuickWindow *>(engine.rootObjects().first());
    auto *view = window->findChild<GeckoView *>("main");
    window->installEventFilter(new CloseFilter(view));
    // Open each page in its own tab once the page before it has loaded.
    QList<Page> pages;
    QStringList addons;
    for (int i = 3; i < argc; ++i) {
        const QByteArray page(argv[i]);
        if (page.startsWith('+')) {
            addons.append(QFile::decodeName(page.sliced(1)));
            continue;
        }
        const qsizetype split = page.indexOf('=');
        bool numbered = false;
        const quint32 container = page.first(qMax(split, 0)).toUInt(&numbered);
        pages.append({container, numbered ? page.sliced(split + 1) : page});
    }
    if (qEnvironmentVariableIsSet("SPLIT") && pages.size() > 1) {
        window->setProperty("split", true);
        window->findChild<GeckoView *>("pane")->join(view, pages.takeLast());
    }
    QTimer::singleShot(0, view, [=] { view->start(argv[1], argv[2], pages, addons); });
    return app.exec();
}

#include "main.moc"
