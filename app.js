/* Shared behaviour: AJAX forms, modals, search, theme, live refresh. */
(() => {
  "use strict";
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => [...root.querySelectorAll(s)];
  const csrf = $('meta[name="csrf-token"]').content;

  function toast(message, type = "") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    $("#toasts").append(el);
    dismissLater(el);
  }
  function dismissLater(el) {
    setTimeout(() => { el.style.opacity = 0; setTimeout(() => el.remove(), 400); }, 4500);
  }
  $$(".toast").forEach(dismissLater);

  /** POST helper. Always resolves to {ok, error?, redirect?, field?}. */
  async function post(url, body, json = false) {
    const headers = { "X-CSRF-Token": csrf };
    if (json) { headers["Content-Type"] = "application/json"; body = JSON.stringify(body); }
    try {
      const res = await fetch(url, { method: "POST", headers, body });
      return await res.json();
    } catch {
      return { ok: false, error: "Could not reach the server. Check that SmartBiz is running." };
    }
  }
  window.SmartBiz = { post, toast };

  // Forms marked data-ajax: validate in the browser, then on the server, keeping input on errors.
  $$("form[data-ajax]").forEach((form) => {
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const error = $(".form-error", form);
      const button = $("button:not([type=button])", form);
      $$(".invalid", form).forEach((el) => el.classList.remove("invalid"));
      error.textContent = "";
      button.disabled = true;
      const result = await post(form.getAttribute("action"), new FormData(form));
      if (result.ok) { location.href = result.redirect; return; }
      button.disabled = false;
      error.textContent = result.error;
      const field = result.field && form.elements[result.field];
      if (field) { field.classList.add("invalid"); field.focus(); }
    });
  });

  // Modal dialogs. A button can set the title, form action and field values.
  $$("[data-open]").forEach((button) => button.addEventListener("click", () => {
    const dialog = $(button.dataset.open);
    const form = $("form", dialog);
    const { title, action, values } = button.dataset;
    if (form) {
      if (action || values) form.reset();
      if (action) form.setAttribute("action", action);
      if (values) Object.entries(JSON.parse(values)).forEach(([k, v]) => { form.elements[k].value = v; });
      $(".form-error", form).textContent = "";
      $$(".invalid", form).forEach((el) => el.classList.remove("invalid"));
    }
    if (title) $("h2", dialog).textContent = title;
    dialog.showModal();
  }));
  $$("[data-close]").forEach((b) => b.addEventListener("click", () => b.closest("dialog").close()));

  // Delete / void buttons.
  $$("[data-post]").forEach((button) => button.addEventListener("click", async () => {
    if (button.dataset.confirm && !confirm(button.dataset.confirm)) return;
    button.disabled = true;
    const result = await post(button.dataset.post);
    if (result.ok) location.href = result.redirect;
    else { button.disabled = false; toast(result.error, "error"); }
  }));
  $$("[data-print]").forEach((b) => b.addEventListener("click", () => window.print()));

  // Instant table search, optionally combined with a category filter.
  function applyFilter(selector) {
    const table = $(selector);
    if (!table) return;
    const term = ($(`[data-filter="${selector}"]`)?.value || "").trim().toLowerCase();
    const category = $(`[data-filter-category="${selector}"]`)?.value || "";
    let shown = 0;
    $$("tbody tr", table).forEach((row) => {
      const match = row.dataset.search.includes(term) && (!category || row.dataset.category === category);
      row.hidden = !match;
      if (match) shown++;
    });
    const none = table.closest(".card").querySelector(".no-match");
    if (none) none.hidden = shown > 0;
  }
  $$("[data-filter]").forEach((i) => i.addEventListener("input", () => applyFilter(i.dataset.filter)));
  $$("[data-filter-category]").forEach((s) => s.addEventListener("change", () => applyFilter(s.dataset.filterCategory)));

  // Mobile sidebar
  const sidebar = $("#sidebar");
  if (sidebar) {
    const toggle = (open) => { sidebar.classList.toggle("open", open); $("#backdrop").classList.toggle("show", open); };
    $("#menu-btn").addEventListener("click", () => toggle(true));
    $("#backdrop").addEventListener("click", () => toggle(false));
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") toggle(false); });
  }

  // Theme toggle, saved to the database.
  $("#theme-btn")?.addEventListener("click", async () => {
    const root = document.documentElement;
    const theme = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = theme;
    const select = $('select[name="theme"]');
    if (select) select.value = theme;
    const result = await post("/settings/theme", { theme }, true);
    if (!result.ok) toast(result.error, "error");
    document.dispatchEvent(new Event("themechange"));
  });

  // Live updates (polling): dashboard figures and inventory levels.
  async function getJSON(url) {
    try { const r = await fetch(url); return r.ok ? await r.json() : null; } catch { return null; }
  }
  if ($("#live-stats")) {
    setInterval(async () => {
      const data = await getJSON("/api/stats");
      if (data) Object.entries(data).forEach(([k, v]) => $$(`[data-stat="${k}"]`).forEach((el) => { el.textContent = v; }));
    }, 5000);
  }
  const stockTable = $("#stock-table");
  if (stockTable) {
    setInterval(async () => {
      const data = await getJSON("/api/inventory");
      // Any new movement means levels changed: reload, unless the user is typing.
      const busy = $("dialog[open]") || document.activeElement?.matches("input, select, textarea");
      if (data && data.latest > Number(stockTable.dataset.latest) && !busy) location.reload();
    }, 5000);
  }
})();
