// What the page's menu needs from the clicked frame: whether a field can be edited, the edit
// itself, and the pixels of a clicked image.
const lazy = {};
ChromeUtils.defineESModuleGetters(lazy, {
  ContentDOMReference: "resource://gre/modules/ContentDOMReference.sys.mjs",
});

const COMMANDS = { undo: "cmd_undo", cut: "cmd_cut", copy: "cmd_copy", paste: "cmd_paste",
                   selectAll: "cmd_selectAll" };

const isField = element => /^(input|textarea)$/.test(element?.localName);

export class FoxcultMenuChild extends JSWindowActorChild {
  async receiveMessage({ name, data }) {
    if (name === "Image") {
      return this.draw();
    }
    const element = data.target && lazy.ContentDOMReference.resolve(data.target);
    if (name === "Edit") {
      // Without a target it is about the selection.
      if (!data.target || this.focus(element)) {
        this.docShell.doCommand(COMMANDS[data.edit]);
      }
      return null;
    }
    const can = {};
    if (data.image && element) {
      // A copy of the pixels now, which the page cannot change afterwards.
      this.bitmap = await this.contentWindow.createImageBitmap(element).catch(() => null);
      can.image = !!this.bitmap;
    }
    if (data.field && this.focus(element)) {
      for (const [edit, command] of Object.entries(COMMANDS)) {
        can[edit] = this.docShell.isCommandEnabled(command);
      }
      can.selectAll &&= !!(isField(element) ? element.value : element.textContent);
    }
    return can;
  }

  // Gecko's commands act on what has the focus, and the page can remove or disable the clicked
  // field while the menu is open.
  focus(element) {
    let editable = element;
    while (!isField(element) && editable?.parentElement?.isContentEditable) {
      editable = editable.parentElement;
    }
    editable?.focus();
    return !!element?.isConnected && !!element.getRootNode().activeElement?.contains(element);
  }

  draw() {
    if (!this.bitmap) {
      return "";
    }
    const canvas = this.document.createElement("canvas");
    canvas.width = this.bitmap.width;
    canvas.height = this.bitmap.height;
    canvas.getContext("2d").drawImage(this.bitmap, 0, 0);
    return canvas.toDataURL();
  }
}
