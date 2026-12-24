// The drop-down lists and pickers that a page leaves to the browser: of a <select>, of a field with a
// <datalist>, of date and time fields and of color fields. The host draws one at a time at its field
// and sends back the choice. Gecko's own parts in the page's process stay; these replace the parents,
// which open XUL popups that this embedding has no windows for.
import { commands, tell } from "chrome://foxcult/content/Extensions.sys.mjs";
import { selected } from "chrome://foxcult/content/Menu.sys.mjs";

// The list that is open, or nothing. Each has a number that its choice comes back with.
let open = null;
let last = 0;

// Takes the list away. dismiss tells the page's process, which otherwise still waits for it.
function close(dismiss = true) {
  const was = open;
  if (!was) {
    return;
  }
  open = null;
  tell("choice", { number: 0 });
  if (dismiss) {
    try {
      was.dismiss();
    } catch (error) {
      console.error(error); // The page has gone.
    }
  }
}

// The field's place in the chrome window, which the host's page area shows.
export function place(actor, rect) {
  const window = actor.browsingContext.topChromeWindow;
  return {
    x: rect.left - window.mozInnerScreenX, y: rect.top - window.mozInnerScreenY,
    width: rect.width, height: rect.height,
  };
}

// The one list that shows, in the order that Gecko's pages ask. Returns nothing if it must not.
async function show(actor, list) {
  const browser = actor.browsingContext.top.embedderElement;
  const tab = Number(browser?.getAttribute("embedlite-tab"));
  if (!tab) {
    return null;
  }
  close();
  const shown = open = { ...list, actor, number: ++last, tab };
  // A click in the other half of a split selects its tab, which can take until after this.
  await selected(browser);
  if (open !== shown) {
    return null;
  }
  send();
  return shown;
}

function send() {
  const { actor, dismiss, choose, ...list } = open;
  tell("choice", list);
}

export class SelectParent extends JSWindowActorParent {
  receiveMessage({ name, data }) {
    const mine = open?.actor === this;
    if (name === "Forms:HideDropDown") {
      if (mine) {
        close(false);
      }
      return;
    }
    if (name !== "Forms:ShowDropDown" && !(name === "Forms:UpdateDropDown" && mine)) {
      // The page's blur is not ours to act on: the host keeps the focus in the page.
      return;
    }
    const items = entries(data.options.options);
    const list = { kind: "select", items, selected: data.selectedIndex };
    if (name === "Forms:UpdateDropDown") {
      open.generation = data.generation;
      if (JSON.stringify(items) !== JSON.stringify(open.items)) {
        // A choice from the list before this one must not count.
        Object.assign(open, list, { version: open.version + 1 });
        send();
      }
      return;
    }
    show(this, {
      ...list, generation: data.generation, version: 0, ...place(this, data.rect),
      direction: data.style.direction,
      // Both events in the page: the choice first, then the list is gone.
      dismiss: () => this.sendAsyncMessage("Forms:DismissedDropDown", {}),
      choose: ({ index, version, keyboard }) => {
        if (version !== open.version) {
          return false;
        }
        this.sendAsyncMessage("Forms:SelectDropDownItem", {
          value: index, closedWithEnter: keyboard, generation: open.generation,
        });
        return true;
      },
    });
  }

  didDestroy() {
    if (open?.actor === this) {
      close(false);
    }
  }
}

// What the list shows, flat: group names, options and lines between them.
function entries(options, group = null) {
  return options.flatMap(option => {
    if (option.display === "none") {
      return [];
    }
    if (option.isHR) {
      return [{ kind: "line" }];
    }
    const disabled = !!(option.disabled || group?.disabled);
    if (option.isOptGroup) {
      return [{ kind: "group", text: option.textContent, disabled },
              ...entries(option.children, { disabled })];
    }
    return [{ kind: "option", text: option.textContent, index: option.index, disabled,
              inGroup: !!group }];
  });
}

// Gecko's autocomplete controller asks these while it handles a key, so they cannot be messages.
const suggesting = data => {
  const context = open?.actor.browsingContext;
  return open?.kind === "suggest" &&
    (context === data.browsingContext || context?.top === data.browsingContext);
};
Services.ppmm.addMessageListener("AutoComplete:GetSelectedIndex", ({ data }) =>
  suggesting(data) ? open.selected : -1);
// As a XUL list does: the arrows go round through no selection, and the pages stop at the ends.
Services.ppmm.addMessageListener("AutoComplete:SelectBy", ({ data }) => {
  if (!suggesting(data)) {
    return;
  }
  const max = open.items.length - 1;
  const now = open.selected;
  let next = now + (data.reverse ? -1 : 1) * (data.page ? 5 : 1);
  if ((data.reverse && now === -1) || (next > max && now !== max)) {
    next = max;
  } else if ((!data.reverse && now === -1) || (next < 0 && now !== 0)) {
    next = 0;
  }
  if ((next < 0 && now === 0) || (next > max && now === max)) {
    next = -1;
  }
  open.selected = next;
  send();
});

// Only what the page's own <datalist> holds. Gecko's form history is off, and logins are dropped.
// These are the labels. Gecko puts the chosen option's value into the field itself.
const listed = results => results
  .filter(result => ["", "datalist-first"].includes(result.style))
  .map(({ label }) => ({ kind: "option", text: label }));

export class AutoCompleteParent extends JSWindowActorParent {
  receiveMessage({ name, data }) {
    const mine = open?.actor === this;
    switch (name) {
      case "AutoComplete:StartSearch":
        return []; // Nothing saved is offered.
      case "AutoComplete:MaybeOpenPopup": {
        const items = listed(data.results);
        if (!items.length) {
          return undefined;
        }
        show(this, {
          kind: "suggest", items, selected: -1, ...place(this, data.rect), direction: data.dir,
          dismiss: () => this.sendAsyncMessage("AutoComplete:PopupClosed", {}),
          choose: ({ index, text }) => {
            // The list may have changed since it was drawn.
            if (open.items[index]?.text !== text) {
              return false;
            }
            open.selected = index;
            this.sendAsyncMessage("AutoComplete:HandleEnter",
                                  { selectedIndex: index, isPopupSelection: true });
            return true;
          },
        });
        // After show(), which may have told this page that its last list closed.
        this.sendAsyncMessage("AutoComplete:PopupOpened", {});
        break;
      }
      case "AutoComplete:Invalidate":
        if (mine) {
          open.items = listed(data.results);
          open.selected = -1;
          if (open.items.length) {
            send();
          } else {
            close();
          }
        }
        break;
      case "AutoComplete:ClosePopup":
        if (mine) {
          close();
        }
        break;
      case "AutoComplete:SetSelectedIndex":
        if (mine && open.selected !== data.index) {
          open.selected = data.index;
          send();
        }
        break;
    }
    return undefined;
  }

  didDestroy() {
    if (open?.actor === this) {
      close(false);
    }
  }
}

// Date, time and color fields.
class PickerParent extends JSWindowActorParent {
  receiveMessage({ name, data }) {
    if (name === "InputPicker:Close") {
      if (open?.actor === this) {
        close(false);
      }
      return;
    }
    const { type, rect, detail, dir } = data;
    show(this, {
      kind: type, detail, ...place(this, rect), direction: dir,
      dismiss: () => this.sendAsyncMessage("InputPicker:Closed", {}),
      choose: ({ value }) => this.sendAsyncMessage("InputPicker:ValueChanged", value),
    });
  }

  didDestroy() {
    if (open?.actor === this) {
      close(false);
    }
  }
}
export class DateTimePickerParent extends PickerParent {}
export class ColorPickerParent extends PickerParent {}

commands.choose = async ({ number, done, ...choice }) => {
  if (open?.number !== number) {
    return;
  }
  // Gecko's child asks for a chosen suggestion's place before it closes the list itself.
  if (open.choose(choice) !== false && done && open.kind !== "suggest") {
    close();
  }
};
commands.closeChoice = async ({ number }) => {
  if (open?.number === number) {
    close();
  }
};

// Form history would keep what the user submits, and nothing shows it.
Services.prefs.getDefaultBranch("").setBoolPref("browser.formfill.enable", false);

// Off by default outside Nightly, and without it Gecko asks a XUL service that is not there.
Services.prefs.getDefaultBranch("").setBoolPref("dom.forms.html_color_picker.enabled", true);

// Gecko would give fields and buttons in pages the font of Foxcult's own window.
commands.usePageFont = async ({ family, size }) => {
  const defaults = Services.prefs.getDefaultBranch("ui.font.");
  for (const use of ["caption", "icon", "menu", "message-box", "small-caption", "status-bar",
                     "-moz-pull-down-menu", "-moz-button", "-moz-list", "-moz-field"]) {
    defaults.setCharPref(`${use}.size`, String(size));
    defaults.setStringPref(use, `"${family}"`);
  }
};

const ACTORS = "chrome://foxcult/content/Choices.sys.mjs";
for (const [name, child, events] of [
  ["Select", "chrome://foxcult/content/ChoicesChild.sys.mjs",
   { mozshowdropdown: {}, "mozshowdropdown-sourcetouch": {},
     mozhidedropdown: { mozSystemGroup: true } }],
  ["AutoComplete", "resource://gre/actors/AutoCompleteChild.sys.mjs"],
  // EmbedLite's child, which takes whole times with their seconds.
  ["DateTimePicker", "resource://embedlite-components/EmbedLiteDateTimePickerChild.sys.mjs",
   { MozOpenDateTimePicker: {}, MozCloseDateTimePicker: {} }],
  ["ColorPicker", "moz-src:///toolkit/actors/ColorPickerChild.sys.mjs",
   { MozOpenColorPicker: {}, MozCloseColorPicker: {} }],
]) {
  ChromeUtils.unregisterWindowActor(name);
  ChromeUtils.registerWindowActor(name, {
    parent: { esModuleURI: ACTORS },
    child: { esModuleURI: child, events },
    includeChrome: true,
    allFrames: true,
  });
}
