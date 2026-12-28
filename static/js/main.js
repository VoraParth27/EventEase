// Forms marked data-loading show a spinner and cannot be sent twice.
(function () {
  "use strict";
  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!form.matches("form[data-loading]") || event.defaultPrevented) return;
    const button = event.submitter || form.querySelector("button[type=submit]");
    if (!button) return;
    // Disabled a moment later: a button disabled now would be left out of the data sent.
    setTimeout(function () { button.disabled = true; }, 0);
    button.insertAdjacentHTML("afterbegin", '<span class="spinner-border spinner-border-sm" aria-hidden="true"></span>');
  });
  // Restore the button when the page comes back from the browser's history cache.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("form[data-loading] button[type=submit]").forEach(function (button) {
      button.disabled = false;
      const spinner = button.querySelector(".spinner-border");
      if (spinner) spinner.remove();
    });
  });
})();

// Print buttons.
document.addEventListener("click", function (event) {
  "use strict";
  if (event.target.closest("[data-print]")) window.print();
});

// Close the mobile menu after a link in it is tapped (in-page links do not reload).
(function () {
  "use strict";
  const menu = document.getElementById("mainMenu");
  if (!menu) return;
  menu.addEventListener("click", function (event) {
    if (event.target.closest("a") && menu.classList.contains("show")) {
      bootstrap.Collapse.getOrCreateInstance(menu).hide();
    }
  });
})();
