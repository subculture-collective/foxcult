#include "colors.h"

#include <algorithm>
#include <cmath>

#include <QGuiApplication>
#include <QPalette>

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

static QPalette ownColors()
{
    const QColor window(0x1a, 0x1b, 0x26);
    QPalette palette(window);
    // Qt would take these from the theme, and make the text of disabled controls black.
    palette.setColor(QPalette::Highlight, QColor(0x7a, 0xa2, 0xf7));
    palette.setColor(QPalette::HighlightedText, window);
    palette.setColor(QPalette::ToolTipBase, window);
    palette.setColor(QPalette::ToolTipText, Qt::white);
    for (const auto text : {QPalette::WindowText, QPalette::Text, QPalette::ButtonText})
        palette.setColor(QPalette::Disabled, text, Qt::gray);
    return palette;
}

void useReadableColors()
{
    QGuiApplication::setPalette(QPalette()); // The theme's own.
    const QPalette palette = QGuiApplication::palette();
    for (const auto &[under, text] : {std::pair{QPalette::Window, QPalette::WindowText},
                                      {QPalette::Base, QPalette::Text},
                                      {QPalette::Button, QPalette::ButtonText},
                                      {QPalette::Highlight, QPalette::HighlightedText},
                                      {QPalette::ToolTipBase, QPalette::ToolTipText}}) {
        // The lowest among Omarchy's themes is 3.1. A broken file often gives 1.
        if (contrast(palette.color(under), palette.color(text)) < 2.5) {
            QGuiApplication::setPalette(ownColors());
            return;
        }
    }
}
