// Light/dark theme toggle (issue #174).
// The inline script in head.html applies the saved theme before first
// paint; this deferred script only syncs the button state and handles
// clicks, persisting the choice in localStorage across sessions/pages.
(function () {
  var STORAGE_KEY = "kanvas-theme";
  var toggle = document.getElementById("theme-toggle");
  if (!toggle) return;

  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "light"
      ? "light"
      : "dark";
  }

  function sync(theme) {
    var isLight = theme === "light";
    toggle.setAttribute("aria-pressed", String(isLight));
    toggle.setAttribute(
      "aria-label",
      isLight ? "Switch to dark theme" : "Switch to light theme"
    );
    var meta = document.getElementById("theme-color-meta");
    if (meta) {
      meta.setAttribute("content", isLight ? "#f7fbfb" : "#0a151c");
    }
  }

  sync(currentTheme());

  toggle.addEventListener("click", function () {
    var next = currentTheme() === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    sync(next);
    try {
      window.localStorage.setItem(STORAGE_KEY, next);
    } catch (e) {
      // Storage unavailable (e.g. private mode): the theme still applies
      // for this page, it just will not persist.
    }
  });
})();
