#include <wayland-server.h>
#include <unistd.h>

#include <cstring>
#include <memory>
#include <string>
#include <vector>

// GTK adds SAVE_TARGETS and reselects the same source. Qt 6.12 cancels
// that source on the second request. Provide a v1 clipboard scoped to
// the requesting device. Firefox transfers the bytes through its own fd.
namespace {
struct Source {
    wl_resource *resource;
    std::vector<std::string> formats;
};
using Selection = std::shared_ptr<Source>;

Selection &selection(wl_resource *resource)
{
    return *static_cast<Selection *>(wl_resource_get_user_data(resource));
}

void release(wl_resource *resource)
{
    delete static_cast<Selection *>(wl_resource_get_user_data(resource));
}

void destroy(wl_client *, wl_resource *resource)
{
    wl_resource_destroy(resource);
}

void createSource(wl_client *client, wl_resource *, uint32_t id)
{
    static const struct wl_data_source_interface implementation = {
        [](wl_client *, wl_resource *source, const char *type) {
            selection(source)->formats.emplace_back(type);
        },
        destroy, nullptr
    };
    auto *source = wl_resource_create(client, &wl_data_source_interface, 1, id);
    if (!source)
        return wl_client_post_no_memory(client);
    auto data = std::make_shared<Source>();
    data->resource = source;
    wl_resource_set_implementation(source, &implementation, new Selection(data),
                                   [](wl_resource *resource) {
        selection(resource)->resource = nullptr;
        release(resource);
    });
}

void setSelection(wl_client *client, wl_resource *device, wl_resource *source, uint32_t)
{
    auto &current = selection(device);
    if (current && current->resource && current->resource != source) {
        wl_data_source_send_cancelled(current->resource);
        current->resource = nullptr;
    }
    current = source ? selection(source) : nullptr;
    if (!current)
        return wl_data_device_send_selection(device, nullptr);

    static const struct wl_data_offer_interface implementation = {
        [](wl_client *, wl_resource *, uint32_t, const char *) {},
        [](wl_client *, wl_resource *offer, const char *type, int32_t fd) {
            if (auto *source = selection(offer)->resource)
                wl_data_source_send_send(source, type, fd);
            close(fd);
        },
        destroy, nullptr, nullptr
    };
    auto *offer = wl_resource_create(client, &wl_data_offer_interface, 1, 0);
    if (!offer)
        return wl_client_post_no_memory(client);
    wl_resource_set_implementation(offer, &implementation, new Selection(current), release);
    wl_data_device_send_data_offer(device, offer);
    for (const auto &format : current->formats)
        wl_data_offer_send_offer(offer, format.c_str());
    wl_data_device_send_selection(device, offer);
}

void createDevice(wl_client *client, wl_resource *, uint32_t id, wl_resource *)
{
    static const struct wl_data_device_interface implementation = {
        [](wl_client *, wl_resource *, wl_resource *source, wl_resource *, wl_resource *, uint32_t) {
            if (source)
                wl_data_source_send_cancelled(source);
        },
        setSelection, nullptr
    };
    auto *device = wl_resource_create(client, &wl_data_device_interface, 1, id);
    if (!device)
        return wl_client_post_no_memory(client);
    wl_resource_set_implementation(device, &implementation, new Selection, release);
}

void bindManager(wl_client *client, void *, uint32_t, uint32_t id)
{
    static const struct wl_data_device_manager_interface implementation = {createSource, createDevice};
    auto *manager = wl_resource_create(client, &wl_data_device_manager_interface, 1, id);
    if (!manager)
        return wl_client_post_no_memory(client);
    wl_resource_set_implementation(manager, &implementation, nullptr, nullptr);
}
}

bool installClipboard(wl_display *display)
{
    auto *manager = wl_global_create(display, &wl_data_device_manager_interface, 1, nullptr, bindManager);
    if (!manager)
        return false;
    wl_display_set_global_filter(display, [](const wl_client *, const wl_global *global, void *ours) {
        return global == ours || std::strcmp(wl_global_get_interface(global)->name,
                                             wl_data_device_manager_interface.name) != 0;
    }, manager);
    return true;
}
