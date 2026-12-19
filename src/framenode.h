#pragma once

#include <QOpenGLContext>
#include <QOpenGLFunctions>
#include <QQuickWindow>
#include <QSGSimpleTextureNode>

#include <EGL/egl.h>
#include <EGL/eglext.h>

#include <memory>

#include "mozilla/embedlite/EmbedLiteWindow.h"

// Frames arrive on Gecko's render thread and are acquired on Qt's. Each frame stays
// leased until a newer one replaces it and a fence covers Qt's last read.
class FrameNode : public QSGSimpleTextureNode
{
    using EmbedLiteWindow = mozilla::embedlite::EmbedLiteWindow;
    using PlatformFrameDescriptor = mozilla::embedlite::PlatformFrameDescriptor;
    using PlatformFrameFenceHandleType = mozilla::embedlite::PlatformFrameFenceHandleType;
    using PlatformFrameToken = mozilla::embedlite::PlatformFrameToken;
    using PlatformImageHandleType = mozilla::embedlite::PlatformImageHandleType;
    using PlatformImageTextureTarget = mozilla::embedlite::PlatformImageTextureTarget;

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
            qWarning("Gecko did not take back a frame");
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
