// The page's part of the message beside a field that does not let its form be sent. Gecko sends such a
// form unless the browser takes over here. After Firefox's FormValidationChild.sys.mjs, which this
// engine does not carry.
export class ValidationChild extends JSWindowActorChild {
  // The field whose message shows, its window and where it was.
  #field = null;
  #window = null;
  #at = "";

  handleEvent(event) {
    switch (event.type) {
      case "MozInvalidForm":
        event.preventDefault();
        this.#show(event.detail);
        break;
      case "keydown":
        if (event.key === "Escape") {
          this.#hide();
        }
        break;
      case "scroll":
        // Not for the scroll that brought the field into view, after which it has not moved.
        if (JSON.stringify(this.#rect()) !== this.#at) {
          this.#hide();
        }
        break;
      default: // input, blur and pagehide
        this.#hide();
    }
  }

  // Gives the keyboard to the first field that can take it, and says what is wrong with it.
  #show(invalid) {
    for (const element of invalid) {
      if (element.documentGlobal !== this.contentWindow) {
        return;
      }
      const custom = element.isFormAssociatedCustomElement;
      const field = (custom && element.internals.validationAnchor) || element;
      if (!Services.focus.elementIsFocusable(field, 0)) {
        continue;
      }
      this.#hide();
      field.focus();
      this.#field = field;
      this.#window = this.contentWindow;
      this.#listen("addEventListener");
      const rect = this.#rect();
      this.#at = JSON.stringify(rect);
      this.sendAsyncMessage("Validation:Show", {
        rect,
        message: (custom ? element.internals : element).validationMessage,
        direction: this.contentWindow.getComputedStyle(field).direction,
      });
      return;
    }
  }

  #rect() {
    const { left, top, width, height } =
      this.#window.windowUtils.getElementBoundingScreenRect(this.#field);
    return { left, top, width, height };
  }

  #listen(change) {
    for (const type of ["input", "blur"]) {
      this.#field[change](type, this);
    }
    for (const type of ["keydown", "scroll", "pagehide"]) {
      this.#window[change](type, this, { capture: true, mozSystemGroup: true });
    }
  }

  #hide() {
    if (this.#field) {
      this.#listen("removeEventListener");
      this.#field = null;
      this.sendAsyncMessage("Validation:Hide", {});
    }
  }
}
