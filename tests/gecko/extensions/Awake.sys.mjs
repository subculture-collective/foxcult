// Tells the host while a page that shows plays a video or holds a screen wake lock. Gecko counts a
// video without sound only if it is a call or another live stream.
import { tell } from "chrome://foxcult/content/Extensions.sys.mjs";

const held = new Set();
Cc["@mozilla.org/power/powermanagerservice;1"].getService(Ci.nsIPowerManagerService)
  .addWakeLockListener((topic, state) => {
    if (topic === "video-playing" || topic === "screen") {
      held[state === "locked-foreground" ? "add" : "delete"](topic);
      tell("awake", { on: held.size > 0 });
    }
  });
