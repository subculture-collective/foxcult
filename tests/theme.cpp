// Prints the colors, corners and text size that Foxcult takes from the desktop, at first and after
// every change.
#include "theme.h"

#include <cstdio>

#include <QFont>
#include <QGuiApplication>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMetaProperty>
#include <QPalette>

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    Theme theme(&app);
    const auto print = [&theme] {
        QJsonObject found{{"font", QGuiApplication::font().pixelSize()}};
        for (int i = theme.metaObject()->propertyOffset(); i < theme.metaObject()->propertyCount(); ++i) {
            const QMetaProperty property = theme.metaObject()->property(i);
            found[property.name()] = QJsonValue::fromVariant(property.read(&theme));
        }
        const auto roles = QMetaEnum::fromType<QPalette::ColorRole>();
        for (int i = 0; i < roles.keyCount(); ++i) {
            const auto role = QPalette::ColorRole(roles.value(i));
            if (role < QPalette::NColorRoles && role != QPalette::NoRole)
                found[roles.key(i)] = QGuiApplication::palette().color(role).name();
        }
        std::puts(QJsonDocument(found).toJson(QJsonDocument::Compact).constData());
        std::fflush(stdout);
    };
    QObject::connect(&theme, &Theme::changed, print);
    print();
    return app.exec();
}
