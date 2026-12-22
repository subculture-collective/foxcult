// Runs in the page's process, where Gecko sends a page's alert(), confirm() and prompt() to
// Dialogs.sys.mjs and waits for the answer.
export class PromptChild extends JSWindowActorChild {}
