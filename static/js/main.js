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

// Show/hide password fields, with a live strength meter on new-password fields.
(function () {
  "use strict";
  const fields = document.querySelectorAll('input[type="password"]');
  if (!fields.length) return;

  const LEVELS = [
    ["Too weak", "danger"],
    ["Weak", "danger"],
    ["Fair", "warning"],
    ["Good", "info"],
    ["Strong", "success"],
  ];

  function strength(value) {
    let score = 0;
    if (value.length >= 8) score++;
    if (value.length >= 12) score++;
    if (/[a-z]/.test(value) && /[A-Z]/.test(value)) score++;
    if (/\d/.test(value)) score++;
    if (/[^A-Za-z0-9]/.test(value)) score++;
    return Math.min(score, 4);
  }

  fields.forEach(function (input) {
    const wrap = document.createElement("div");
    wrap.className = "ee-password";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);

    const toggle = document.createElement("button");
    toggle.type = "button";
    toggle.className = "ee-password-toggle";
    toggle.setAttribute("aria-label", "Show password");
    toggle.innerHTML = '<i class="bi bi-eye" aria-hidden="true"></i>';
    wrap.appendChild(toggle);
    toggle.addEventListener("click", function () {
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
      toggle.innerHTML = show
        ? '<i class="bi bi-eye-slash" aria-hidden="true"></i>'
        : '<i class="bi bi-eye" aria-hidden="true"></i>';
    });

    // Meter only on fields that set a new password (Django names them
    // password1 on sign-up and new_password1 on reset/change).
    if (/^(new_)?password1$/.test(input.name)) {
      const meter = document.createElement("div");
      meter.className = "ee-strength";
      meter.setAttribute("aria-live", "polite");
      meter.innerHTML =
        '<div class="ee-strength-bar"><span></span></div>' +
        '<div class="ee-strength-label small"></div>';
      wrap.insertAdjacentElement("afterend", meter);
      const bar = meter.querySelector("span");
      const label = meter.querySelector(".ee-strength-label");
      input.addEventListener("input", function () {
        const level = strength(input.value);
        bar.style.width = (level / 4) * 100 + "%";
        bar.className = "ee-strength-fill ee-strength-" + LEVELS[level][1];
        label.textContent = input.value ? "Password strength: " + LEVELS[level][0] : "";
        label.className = "small ee-strength-label ee-strength-" + LEVELS[level][1];
      });
    }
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
