// Gecko's own part of a <select>, which also keeps a choice off any other option than the one that
// the list showed, however the page changes the select meanwhile.
import {
  SelectChild as GeckoSelectChild, SelectContentHelper,
} from "resource://gre/actors/SelectChild.sys.mjs";

export class SelectChild extends GeckoSelectChild {
  #select;
  // What the last list that was sent holds: each option at its place, and its text.
  #shown;
  #generation = 0;

  handleEvent(event) {
    // While a list is open, Gecko ignores another select's request.
    if (!SelectContentHelper.open && event.type !== "mozhidedropdown") {
      this.#select = event.target;
    }
    super.handleEvent(event);
  }

  sendAsyncMessage(name, data) {
    if (name === "Forms:ShowDropDown" || name === "Forms:UpdateDropDown") {
      this.#shown = Array.from(this.#select.options, option => [option, option.label]);
      data.generation = ++this.#generation;
    }
    super.sendAsyncMessage(name, data);
  }

  receiveMessage(message) {
    if (message.name === "Forms:SelectDropDownItem") {
      const { value, generation } = message.data;
      const [option, label] = this.#shown[value] ?? [];
      // A list that has been replaced since, or an option that is gone or says something else.
      if (generation !== this.#generation || !option || this.#select.disabled ||
          this.#select.options[option.index] !== option || option.label !== label ||
          option.matches(":disabled")) {
        return;
      }
      message = { name: message.name, data: { ...message.data, value: option.index } };
    }
    super.receiveMessage(message);
  }
}
