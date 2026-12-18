// Run against the actual nested display in tests/launcher.sh.
#include <wayland-client.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>

static wl_seat *seat;
static wl_data_device_manager *manager;
static wl_data_offer *selection;
static int cancellations;

static void check(bool ok, const char *message)
{
    if (!ok) {
        std::fprintf(stderr, "clipboard: %s\n", message);
        std::exit(1);
    }
}

static void bind(void *, wl_registry *registry, uint32_t name, const char *type, uint32_t)
{
    if (!std::strcmp(type, "wl_seat"))
        seat = static_cast<wl_seat *>(wl_registry_bind(registry, name, &wl_seat_interface, 1));
    if (!std::strcmp(type, "wl_data_device_manager")) {
        check(!manager, "multiple data device managers");
        manager = static_cast<wl_data_device_manager *>(
            wl_registry_bind(registry, name, &wl_data_device_manager_interface, 1));
    }
}

int main()
{
    auto *display = wl_display_connect(nullptr);
    check(display, "cannot connect");
    auto *registry = wl_display_get_registry(display);
    const wl_registry_listener globals = {bind, [](void *, wl_registry *, uint32_t) {}};
    wl_registry_add_listener(registry, &globals, nullptr);
    auto sync = [display] { check(wl_display_roundtrip(display) >= 0, "connection lost"); };
    sync();
    check(seat && manager, "missing seat or manager");

    auto *device = wl_data_device_manager_get_data_device(manager, seat);
    const wl_data_device_listener events = {
        [](void *, wl_data_device *, wl_data_offer *) {},
        nullptr, nullptr, nullptr, nullptr,
        [](void *, wl_data_device *, wl_data_offer *offer) {
            if (selection)
                wl_data_offer_destroy(selection);
            selection = offer;
        }
    };
    wl_data_device_add_listener(device, &events, nullptr);
    const wl_data_source_listener callbacks = {
        nullptr,
        [](void *, wl_data_source *, const char *type, int fd) {
            check(!std::strcmp(type, "text/plain"), "wrong format");
            check(write(fd, "fox", 3) == 3, "send failed");
            close(fd);
        },
        [](void *, wl_data_source *) { ++cancellations; },
        nullptr, nullptr, nullptr
    };
    auto *source = wl_data_device_manager_create_data_source(manager);
    wl_data_source_add_listener(source, &callbacks, nullptr);
    wl_data_source_offer(source, "text/plain");
    wl_data_device_set_selection(device, source, 1);
    wl_data_source_offer(source, "SAVE_TARGETS");
    wl_data_device_set_selection(device, source, 1);
    sync();
    check(selection && !cancellations, "reselecting the same source lost the clipboard");

    int pipefd[2];
    check(pipe(pipefd) == 0, "pipe failed");
    wl_data_offer_receive(selection, "text/plain", pipefd[1]);
    close(pipefd[1]);
    sync();
    char bytes[3];
    check(read(pipefd[0], bytes, 3) == 3 && !std::memcmp(bytes, "fox", 3), "paste failed");
    close(pipefd[0]);

    wl_data_device_set_selection(device, nullptr, 2);
    sync();
    check(!selection && cancellations == 1, "clearing the selection failed");
    wl_data_source_destroy(source);
    wl_data_device_destroy(device);
    wl_data_device_manager_destroy(manager);
    wl_seat_destroy(seat);
    wl_registry_destroy(registry);
    wl_display_disconnect(display);
}
