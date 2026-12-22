// Each Space is a Firefox container. The host keeps which containers are Spaces and in what
// order. Gecko keeps their names and colours, and this module tells the host whenever a
// container appears, changes or disappears.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { ContextualIdentityService } from "resource://gre/modules/ContextualIdentityService.sys.mjs";

function report() {
  tell("containers", {
    containers: ContextualIdentityService.getPublicIdentities().map(({ userContextId, color }) => ({
      container: userContextId,
      name: ContextualIdentityService.getUserContextLabel(userContextId),
      color,
    })),
  });
}

// `after` is the highest container ID any Space has used. Gecko numbers containers from its own
// file, and starts again if that file is lost. A new Space must never get a missing Space's ID,
// or it would take over that Space's site data.
commands.createSpace = async ({ name, color, after }) => {
  ContextualIdentityService.ensureDataReady();
  ContextualIdentityService._lastUserContextId = Math.max(
    ContextualIdentityService._lastUserContextId, after);
  const { userContextId } = ContextualIdentityService.create(name, "circle", color);
  tell("spaceCreated", { container: userContextId, name, color });
};

// Renaming changes only the name and colour. The container, and so the logins, stay.
commands.editSpace = async ({ container, name, color }) => {
  const identity = ContextualIdentityService.getPublicIdentityFromId(container);
  if (identity?.userContextId) {
    ContextualIdentityService.update(container, name, identity.icon, color);
  }
};

// Makes a missing Space's container again under its own number, unless it is back already, as when
// containers.json was restored. createSpace never gives that number to another Space and add-ons
// cannot make containers, so its tabs and any site data left under it are still this Space's.
commands.repairSpace = async ({ container, name, color }) => {
  const service = ContextualIdentityService;
  service.ensureDataReady();
  const known = service._identities.find(identity => identity.userContextId === container);
  if (known && !known.public) {
    throw new Error(`Gecko uses container ${container} itself`);
  }
  if (!known) {
    const identity = { userContextId: container, public: true, icon: "circle", color, name };
    service._identities.push(identity);
    service._lastUserContextId = Math.max(service._lastUserContextId, container);
    service.saveSoon();
  }
  tell("spaceRepaired", { container });
  report();
};

for (const topic of ["contextual-identity-created", "contextual-identity-updated",
                     "contextual-identity-deleted"]) {
  Services.obs.addObserver(report, topic);
}
report();
