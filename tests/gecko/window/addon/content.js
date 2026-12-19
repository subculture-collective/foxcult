// Relative URLs do not resolve against the page here.
const result = path => fetch(location.origin + path).then(() => "loaded", () => "blocked");

(async () => {
  const results = [await result("/allowed"), await result("/blocked")];
  document.title = `${results}, ${await browser.runtime.sendMessage("hello")}`;
})();
