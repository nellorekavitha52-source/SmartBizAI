/* Bill builder. Totals shown here are a preview; the server recalculates them. */
(() => {
  "use strict";
  const form = document.getElementById("bill-form");
  const data = JSON.parse(document.getElementById("bill-data").textContent);
  const byId = new Map(data.products.map((p) => [p.id, p]));
  const el = (id) => document.getElementById(id);
  const storeKey = `smartbiz-cart-${data.user}`;
  const cart = new Map();                       // product id -> quantity
  let requestId = newId();

  function newId() {
    return crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  }
  const money = (cents) => data.symbol + (cents / 100).toLocaleString(data.indian ? "en-IN" : "en-US",
    { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  const showError = (message) => { form.querySelector(".form-error").textContent = message; };

  function fillSelect() {
    const term = el("product-search").value.trim().toLowerCase();
    const select = el("product-select");
    select.replaceChildren(...data.products
      .filter((p) => `${p.name} ${p.sku}`.toLowerCase().includes(term))
      .map((p) => {
        const option = new Option(`${p.name} — ${money(p.price_cents)} (${p.quantity} in stock)`, p.id);
        option.disabled = p.quantity === 0;
        return option;
      }));
    const first = [...select.options].find((o) => !o.disabled);
    if (first) select.value = first.value;
  }

  function cell(label, content, cls = "") {
    const td = document.createElement("td");
    td.dataset.label = label;
    td.className = cls;
    td.append(content);
    return td;
  }

  function render() {
    el("cart").replaceChildren(...[...cart].map(([id, qty]) => {
      const p = byId.get(id);
      const input = Object.assign(document.createElement("input"), { type: "number", min: 1, max: p.quantity, step: 1, value: qty });
      input.setAttribute("aria-label", `Quantity of ${p.name}`);
      input.addEventListener("change", () => setQty(id, Number(input.value)));
      const remove = Object.assign(document.createElement("button"), { type: "button", className: "btn small danger", textContent: "Remove" });
      remove.addEventListener("click", () => { cart.delete(id); showError(""); changed(); });
      const tr = document.createElement("tr");
      tr.append(cell("Product", p.name), cell("Price", money(p.price_cents), "num"), cell("Qty", input, "num"),
        cell("Amount", money(p.price_cents * qty), "num"), cell("", remove, "actions"));
      return tr;
    }));
    el("cart-empty").hidden = cart.size > 0;
    totals();
  }

  function totals() {
    const subtotal = [...cart].reduce((sum, [id, q]) => sum + byId.get(id).price_cents * q, 0);
    const bp = Math.round(Math.min(100, Math.max(0, Number(form.tax_rate.value) || 0)) * 100);
    const tax = Math.floor((subtotal * bp + 5000) / 10000);
    el("subtotal").textContent = money(subtotal);
    el("tax").textContent = money(tax);
    el("total").textContent = money(subtotal + tax);
  }

  function setQty(id, qty) {
    const p = byId.get(id);
    showError("");
    if (!Number.isInteger(qty) || qty < 1) showError("Quantity must be a whole number of at least 1.");
    else if (qty > p.quantity) showError(`Insufficient stock: only ${p.quantity} of ${p.name} available.`);
    else cart.set(id, qty);
    changed();
  }

  function changed() {
    requestId = newId();
    render();
    // Remember the draft so adding a new customer (page reload) keeps the items.
    try { sessionStorage.setItem(storeKey, JSON.stringify([...cart])); } catch { /* optional */ }
  }

  el("add-item").addEventListener("click", () => {
    const id = Number(el("product-select").value);
    if (!id) { showError("Choose a product that is in stock."); return; }
    setQty(id, (cart.get(id) || 0) + Number(el("product-qty").value));
  });
  el("product-search").addEventListener("input", fillSelect);
  [el("product-search"), el("product-qty")].forEach((i) => i.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); el("add-item").click(); }
  }));
  form.tax_rate.addEventListener("input", totals);

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    showError("");
    if (!cart.size) { showError("Add at least one product to the bill."); return; }
    const button = el("create-bill");
    button.disabled = true;
    const result = await window.SmartBiz.post(form.dataset.url, {
      items: [...cart].map(([product_id, quantity]) => ({ product_id, quantity })),
      customer_id: form.customer_id.value,
      tax_rate: form.tax_rate.value,
      payment_method: form.payment_method.value,
      request_id: requestId,
    }, true);
    if (result.ok) {
      try { sessionStorage.removeItem(storeKey); } catch { /* optional */ }
      location.href = result.redirect;
    } else {
      button.disabled = false;
      showError(result.error);
    }
  });

  try {
    JSON.parse(sessionStorage.getItem(storeKey) || "[]").forEach(([id, q]) => {
      if (byId.get(id)?.quantity > 0) cart.set(id, Math.min(q, byId.get(id).quantity));
    });
  } catch { /* ignore a damaged draft */ }
  fillSelect();
  render();
})();
