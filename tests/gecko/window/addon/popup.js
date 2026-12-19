addEventListener("click", async () => {
  const [tab] = await browser.tabs.query({ active: true, currentWindow: true });
  document.title = `clicked over ${new URL(tab.url).pathname}`;
});
