// Tell the host each tab's icon and whether it plays sound, and mute tabs for it.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { getMozRemoteImageURL, SVG_DATA_URI_PREFIX }
  from "moz-src:///toolkit/modules/FaviconUtils.sys.mjs";

const SIZE = 32;
const BROWSER = "embedlite:browser";
const tabOf = browser => Number(browser?.getAttribute("embedlite-tab"));

// Draws an icon as a PNG of a fixed size, so that the host never handles a file from a site.
async function draw(window, { images, iconURL }) {
  let source, width, height;
  if (images) {
    images.sort((a, b) => a.displayWidth - b.displayWidth);
    const image = images.find(({ displayWidth }) => displayWidth >= SIZE) ?? images.at(-1);
    ({ displayWidth: width, displayHeight: height } = image);
    source = new window.VideoFrame(await image.blob.bytes(), {
      timestamp: 0, format: image.format, codedWidth: width, codedHeight: height,
    });
  } else if (iconURL?.startsWith(SVG_DATA_URI_PREFIX)) {
    source = new window.Image();
    source.src = getMozRemoteImageURL(iconURL, { size: SIZE }); // A page process draws it.
    await source.decode();
    width = height = SIZE;
  } else {
    return "";
  }
  const canvas = window.document.createElementNS("http://www.w3.org/1999/xhtml", "canvas");
  canvas.width = canvas.height = SIZE;
  const scale = SIZE / Math.max(width, height);
  canvas.getContext("2d").drawImage(source, (SIZE - width * scale) / 2,
                                    (SIZE - height * scale) / 2, width * scale, height * scale);
  return canvas.toDataURL();
}

// Firefox's LinkHandlerChild finds a page's icon, loads it in the page's own process and container
// and decodes it there.
export class LinkHandlerParent extends JSWindowActorParent {
  async receiveMessage({ name, data }) {
    const browser = this.browsingContext.top.embedderElement;
    const tab = tabOf(browser);
    if (!tab || data.isRichIcon || (name !== "Link:SetIcon" && name !== "Link:SetFailedIcon")) {
      return;
    }
    // Another icon can arrive while this one is drawn.
    const drawing = this.drawing = draw(browser.documentGlobal, data).catch(() => "");
    const icon = await drawing;
    if (drawing === this.drawing && this.manager?.isCurrentGlobal) {
      tell("icon", { tab, icon, page: this.manager.documentURI.spec });
    }
  }
}

ChromeUtils.registerWindowActor("LinkHandler", {
  parent: { esModuleURI: "chrome://foxcult/content/Tabs.sys.mjs" },
  child: {
    esModuleURI: "resource:///actors/LinkHandlerChild.sys.mjs",
    events: {
      DOMHeadElementParsed: {},
      DOMLinkAdded: {},
      DOMLinkChanged: {},
      pageshow: {},
      pagehide: { createActor: false },
    },
  },
  messageManagerGroups: ["browsers"],
});

const muted = new Set();

function sound({ type, target: browser }) {
  const tab = tabOf(browser);
  if (!tab) {
    return;
  }
  const playing = type === "DOMAudioPlaybackStarted";
  if (playing && muted.has(tab)) {
    browser.mute(); // Another site or process can give the tab a new browser.
  }
  tell("sound", { tab, playing });
}

commands.mute = async ({ tab, on }) => {
  const { document } = Services.wm.getMostRecentWindow(BROWSER);
  const browser = document.querySelector(`browser[embedlite-tab="${Number(tab)}"]`);
  if (!browser) {
    return;
  }
  if (on) {
    muted.add(tab);
    browser.mute();
  } else {
    muted.delete(tab);
    browser.unmute();
  }
  tell("muted", { tab, muted: on });
};

const windows = new WeakSet();
function start(window) {
  if (!window || windows.has(window)) {
    return;
  }
  windows.add(window);
  window.addEventListener("DOMAudioPlaybackStarted", sound);
  window.addEventListener("DOMAudioPlaybackStopped", sound);
}

// As in Session.sys.mjs, the window is still loading now and is announced again later.
Services.tm.dispatchToMainThread(() => start(Services.wm.getMostRecentWindow(BROWSER)));
Services.obs.addObserver(start, "browser-delayed-startup-finished");
