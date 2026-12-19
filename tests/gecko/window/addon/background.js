let blocked = 0;
browser.webRequest.onBeforeRequest.addListener(() => {
  browser.browserAction.setBadgeText({ text: String(++blocked) });
  return { cancel: true };
}, { urls: ["*://*/blocked"] }, ["blocking"]);

browser.runtime.onMessage.addListener(async (message, { tab }) => {
  await browser.storage.local.set({ message });
  const { message: stored } = await browser.storage.local.get("message");
  return `${stored} from ${tab.cookieStoreId}`;
});
