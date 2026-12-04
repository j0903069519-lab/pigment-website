const state = {
  products: [],
  query: "",
  color: "全部",
  cart: new Map(),
  currentPage: 1,
  activeSelectionId: null,
  lineProfile: null,
  lineLiffId: "",
};

const MAX_PAGES = 5;

const colorStyles = {
  紅: "#cf4c43",
  橘: "#df8540",
  黃: "#e0bc3f",
  綠: "#4f9867",
  藍: "#4777af",
  紫: "#875aa0",
  灰: "#8b8d88",
  白: "#f8f4e8",
  咖啡: "#8a6046",
};

const productPhotos = {
  P001: "assets/product-photos/P001-hong-10-zhuhong.jpg",
  P027: "assets/product-photos/P027-hong-12-mihongse.jpg",
  P028: "assets/product-photos/P028-hong-13-mihongse.jpg",
  P033: "assets/product-photos/P033-hong-13-shanhufen.jpg",
  P036: "assets/product-photos/P036-hong-10-lihongse.jpg",
  P038: "assets/product-photos/P038-hong-11-haitanghong.jpg",
  P049: "assets/product-photos/P049-hong-14-danfei.jpg",
  P054: "assets/product-photos/P054-hong-10-anhongmei.jpg",
  P055: "assets/product-photos/P055-hong-12-anhongmei.jpg",
  P057: "assets/product-photos/P057-hong-08-feihong.jpg",
  P058: "assets/product-photos/P058-hong-10-feihong.jpg",
  P087: "assets/product-photos/P087-huang-09-yuehuang.jpg",
  P088: "assets/product-photos/P088-huang-11-yuehuang.jpg",
  P089: "assets/product-photos/P089-huang-11-yuehuang.jpg",
  P090: "assets/product-photos/P090-huang-12-yuehuang.jpg",
  P096: "assets/product-photos/P096-huang-13-yuehuang.jpg",
  P097: "assets/product-photos/P097-huang-12-baihuang.jpg",
  P098: "assets/product-photos/P098-huang-14-baihuang.jpg",
  P102: "assets/product-photos/P102-huang-12-danyuehuang.jpg",
};

const els = {
  productCount: document.querySelector("#productCount"),
  selectedCount: document.querySelector("#selectedCount"),
  searchInput: document.querySelector("#searchInput"),
  colorFilters: document.querySelector("#colorFilters"),
  clearFilters: document.querySelector("#clearFilters"),
  productGrid: document.querySelector("#productGrid"),
  paginationTop: document.querySelector("#paginationTop"),
  paginationBottom: document.querySelector("#paginationBottom"),
  resultSummary: document.querySelector("#resultSummary"),
  cartSummary: document.querySelector("#cartSummary"),
  cartItems: document.querySelector("#cartItems"),
  clearCart: document.querySelector("#clearCart"),
  orderForm: document.querySelector("#orderForm"),
  submitOrder: document.querySelector("#submitOrder"),
  receipt: document.querySelector("#receipt"),
  receiptTitle: document.querySelector("#receiptTitle"),
  receiptMessage: document.querySelector("#receiptMessage"),
  receiptFacts: document.querySelector("#receiptFacts"),
  receiptId: document.querySelector("#receiptId"),
  receiptStatus: document.querySelector("#receiptStatus"),
  receiptTotal: document.querySelector("#receiptTotal"),
  receiptNext: document.querySelector("#receiptNext"),
  receiptStorage: document.querySelector("#receiptStorage"),
  refreshReceipt: document.querySelector("#refreshReceipt"),
  copyReceipt: document.querySelector("#copyReceipt"),
  details: document.querySelector("#receiptDetails"),
  orderText: document.querySelector("#orderText"),
};

async function init() {
  bindEvents();
  if (checkout) refreshReceipt();
  await initLine();
  const response = await fetch("data/pigments.json");
  state.products = await response.json();
  state.products.sort((a, b) => {
    const colorOrder = Object.keys(colorStyles);
    return Number(hasPhoto(b)) - Number(hasPhoto(a))
      || colorOrder.indexOf(a.color) - colorOrder.indexOf(b.color)
      || a.name.localeCompare(b.name, "zh-Hant")
      || a.code.localeCompare(b.code, "zh-Hant");
  });

  buildFilters();
  catalogReady = true;
  els.submitOrder.disabled = busy;
  render();
}

function bindEvents() {
  els.searchInput.addEventListener("input", (event) => {
    state.query = event.target.value.trim().toLowerCase();
    state.currentPage = 1;
    renderProducts();
  });

  els.clearFilters.addEventListener("click", () => {
    state.query = "";
    state.color = "全部";
    state.currentPage = 1;
    els.searchInput.value = "";
    render();
  });

  els.clearCart.addEventListener("click", () => {
    state.cart.clear();
    state.activeSelectionId = null;
    render();
  });

  els.productGrid.addEventListener("click", (event) => {
    const button = event.target.closest("[data-action]");
    if (!button) return;

    const id = button.dataset.id;
    const qty = state.cart.get(id) || 0;
    if (button.dataset.action === "increase") {
      state.cart.set(id, qty + 1);
      state.activeSelectionId = id;
    }
    if (button.dataset.action === "decrease") {
      if (qty <= 1) state.cart.delete(id);
      else state.cart.set(id, qty - 1);
      state.activeSelectionId = state.cart.has(id) ? id : null;
    }
    render();
  });

  document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-page]");
    if (!button) return;

    state.currentPage = Number(button.dataset.page);
    renderProducts();
    document.querySelector(".catalog-panel").scrollIntoView({ block: "start", behavior: "smooth" });
  });

  els.orderForm.addEventListener("submit", (event) => {
    event.preventDefault();
    if (state.cart.size === 0) {
      alert("請先選擇至少一款顏料");
      return;
    }
    submitOrder();
  });

  els.refreshReceipt.addEventListener("click", refreshReceipt);
  els.copyReceipt.addEventListener("click", () => copyText(els.receiptId.textContent));
  document.querySelector("#copyDetails").addEventListener("click", () => copyText(els.orderText.value));
}

async function initLine() {
  try {
    const response = await fetch("/api/config");
    if (response.ok) {
      const config = await response.json();
      state.lineLiffId = config.lineLiffId || "";
    }
    if (state.lineLiffId) {
      if (!window.liff) await new Promise((resolve, reject) => {
        const sdk = document.createElement("script");
        sdk.src = "https://static.line-scdn.net/liff/edge/2/sdk.js";
        sdk.onload = resolve;
        sdk.onerror = reject;
        document.head.append(sdk);
      });
      await liff.init({ liffId: state.lineLiffId });
      if (!liff.isLoggedIn()) return;
      state.lineProfile = await liff.getProfile();
    }
  } catch (error) {
    console.info("LINE LIFF 尚未啟用，使用一般網頁模式。", error);
  }
}

function buildFilters() {
  const counts = state.products.reduce((acc, product) => {
    acc[product.color] = (acc[product.color] || 0) + 1;
    return acc;
  }, {});
  const colors = ["全部", ...Object.keys(colorStyles).filter((color) => counts[color])];

  els.colorFilters.innerHTML = colors.map((color) => {
    const count = color === "全部" ? state.products.length : counts[color];
    const swatch = color === "全部"
      ? "linear-gradient(135deg, #cf4c43 0 22%, #e0bc3f 22% 44%, #4f9867 44% 66%, #4777af 66% 100%)"
      : colorStyles[color];
    return `
      <button class="color-pill" type="button" data-color="${color}">
        <span class="color-pill__label">
          <span class="color-dot" style="background:${swatch}"></span>
          ${color}
        </span>
        <span>${count}</span>
      </button>
    `;
  }).join("");

  els.colorFilters.addEventListener("click", (event) => {
    const button = event.target.closest("[data-color]");
    if (!button) return;
    state.color = button.dataset.color;
    state.currentPage = 1;
    render();
  });
}

function render() {
  els.productCount.textContent = `${state.products.length} 款顏料`;
  renderProducts();
  renderCart();
  renderFilterState();
}

function renderFilterState() {
  document.querySelectorAll(".color-pill").forEach((button) => {
    button.classList.toggle("active", button.dataset.color === state.color);
  });
}

function getFilteredProducts() {
  const filtered = state.products.filter((product) => {
    const matchesColor = state.color === "全部" || product.color === state.color;
    const haystack = `${product.name} ${product.code} ${product.color}`.toLowerCase();
    return matchesColor && haystack.includes(state.query);
  });

  return filtered.sort((a, b) => {
    const aPinned = isPinnedSelection(a);
    const bPinned = isPinnedSelection(b);
    return Number(bPinned) - Number(aPinned)
      || Number(hasPhoto(b)) - Number(hasPhoto(a))
      || productSort(a, b);
  });
}

function renderProducts() {
  const products = getFilteredProducts();
  const pageInfo = getPageInfo(products.length);
  const pageProducts = products.slice(pageInfo.start, pageInfo.end);
  const pinnedVisible = products.filter(isPinnedSelection).length;
  const selectedText = pinnedVisible ? `，已選品項置頂 ${pinnedVisible} 款` : "";
  els.resultSummary.textContent = products.length
    ? `顯示 ${products.length} 款，第 ${pageInfo.currentPage} / ${pageInfo.totalPages} 頁${selectedText}`
    : "找不到符合條件的顏料";
  els.productGrid.innerHTML = pageProducts.length
    ? pageProducts.map(productCard).join("")
    : `<div class="empty-state">找不到符合條件的顏料</div>`;
  renderPagination(pageInfo);
  renderFilterState();
}

function getPageInfo(totalItems) {
  if (totalItems === 0) {
    state.currentPage = 1;
    return { currentPage: 1, totalPages: 1, start: 0, end: 0 };
  }

  const pageSize = Math.max(1, Math.ceil(state.products.length / MAX_PAGES));
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  state.currentPage = Math.min(Math.max(1, state.currentPage), totalPages);
  const start = (state.currentPage - 1) * pageSize;
  return {
    currentPage: state.currentPage,
    totalPages,
    start,
    end: start + pageSize,
  };
}

function renderPagination({ currentPage, totalPages }) {
  const controls = totalPages <= 1
    ? ""
    : Array.from({ length: totalPages }, (_, index) => {
      const page = index + 1;
      const active = page === currentPage ? " active" : "";
      return `<button class="page-button${active}" type="button" data-page="${page}">${page}</button>`;
    }).join("");
  const html = controls
    ? `<span>頁面</span>${controls}`
    : "";
  els.paginationTop.innerHTML = html;
  els.paginationBottom.innerHTML = html;
}

function productCard(product) {
  const qty = state.cart.get(product.id) || 0;
  const selected = qty > 0 ? " selected" : "";
  const swatch = colorStyles[product.color] || "#ddd";
  const photo = productPhotos[product.id];
  const price = getProductPrice(product);
  const weight = getProductWeight(product);
  const visual = photo
    ? `<img class="product-photo" src="${photo}" alt="${escapeHtml(product.name)} 色號 ${escapeHtml(product.code)}">`
    : `<span class="swatch" style="background:${swatch}"></span>`;
  return `
    <article class="product-card${selected}">
      <div class="swatch-row">
        ${visual}
        <span class="code-tag">${photo ? "實拍" : "色系"} / 色號 ${escapeHtml(product.code)}</span>
      </div>
      <div>
        <div class="product-name">${escapeHtml(product.name)}</div>
        <div class="product-meta">${escapeHtml(product.color)}色系</div>
        <div class="product-price">每包 $${price} / ${escapeHtml(weight)}</div>
      </div>
      <div class="stepper" aria-label="${escapeHtml(product.name)} 數量">
        <button type="button" data-action="decrease" data-id="${product.id}" aria-label="減少">−</button>
        <output>${qty}</output>
        <button type="button" data-action="increase" data-id="${product.id}" aria-label="增加">+</button>
      </div>
    </article>
  `;
}

function renderCart() {
  const items = getCartItems();
  const totals = getOrderTotals(items);
  const totalQty = totals.paidQty;
  els.selectedCount.textContent = `已選 ${totalQty} 件`;
  els.cartSummary.textContent = items.length
    ? `${items.length} 款顏料，共 ${totals.paidQty} 包，合計 $${totals.totalPrice}`
    : "尚未選擇顏料";

  if (!items.length) {
    els.cartItems.className = "cart-items empty";
    els.cartItems.textContent = "選好顏料後會顯示在這裡";
    return;
  }

  els.cartItems.className = "cart-items";
  els.cartItems.innerHTML = `
    <div class="cart-total">
      <span>共 ${totals.paidQty} 包</span>
      <strong>$${totals.totalPrice}</strong>
    </div>
    ${items.map(({ product, qty }) => `
    <div class="cart-item">
      <div>
        <strong>${escapeHtml(product.name)}</strong>
        <small>${escapeHtml(product.color)}色系 / 色號 ${escapeHtml(product.code)} / ${escapeHtml(getProductWeight(product))}</small>
      </div>
      <div class="cart-qty">${qty}</div>
    </div>
  `).join("")}
  `;
}

function getCartItems() {
  return Array.from(state.cart.entries())
    .map(([id, qty]) => ({
      product: state.products.find((item) => item.id === id),
      qty,
    }))
    .filter((item) => item.product);
}

// The private random key lives only on this browser. Reuse it until the server
// acknowledges the submission, even after a reload or an interrupted response.
const storageKey = "pigmentLastCheckout";
let checkout;
let storageAvailable = true;
try {
  checkout = JSON.parse(localStorage.getItem(storageKey));
  if (!checkout?.requestId) {
    const legacy = JSON.parse(sessionStorage.getItem("pigmentCheckout"));
    checkout = legacy?.id ? { requestId: legacy.id, received: false } : null;
  }
} catch { checkout = null; }
let busy = false;
let catalogReady = false;

function rememberCheckout(requestId, received) {
  checkout = { requestId, received };
  try {
    localStorage.setItem(storageKey, JSON.stringify(checkout));
    sessionStorage.removeItem("pigmentCheckout");
    storageAvailable = true;
  } catch { storageAvailable = false; }
}

function setBusy(value) {
  busy = value;
  els.orderForm.inert = value;
  els.productGrid.inert = value;
  els.clearCart.disabled = value;
  els.submitOrder.disabled = value || !catalogReady;
  els.refreshReceipt.disabled = value;
}

function showProgress(title, message, next = "") {
  els.receipt.hidden = false;
  els.receiptTitle.textContent = title;
  els.receiptMessage.textContent = message;
  els.receiptNext.textContent = next;
  els.receiptStorage.textContent = storageAvailable
    ? "此瀏覽器會記住最近一次詢貨。換裝置或清除瀏覽資料前，請先保留單號。"
    : "此瀏覽器無法保存回條，請複製單號或截圖。";
}

const stages = {
  pending_quote: ["待店主核對庫存與報價", "目前不用付款。店主會核對現貨與運費，告知含運總額，等你同意後再付款。"],
  pending_payment: ["待付款", "請先核對店主提供的含運總額及付款方式。已付款可提供單號請店主對帳。"],
  paid: ["已付款", "店主已確認款項，接下來會安排備貨。"],
  preparing: ["備貨中", "店主正在準備寄送，查詢寄送細節可提供單號聯絡客服。"],
  shipped: ["已出貨", "查詢配送或收貨問題，可提供單號聯絡客服。"],
  canceled: ["已取消", "如需了解取消或退款情形，可提供單號聯絡客服。"],
};

function showReceipt(order) {
  const [status, next] = stages[order.status] || ["待店主核對", "請提供單號聯絡客服。"];
  showProgress("已收到你的詢貨單", "店主已可在後台查到這一單。", next);
  els.receiptId.textContent = order.id;
  els.receiptTotal.textContent = `${order.totalQty} 包，NT$${Number(order.totalPrice).toLocaleString("zh-TW")}（未含運費）`;
  els.receiptStatus.textContent = status;
  els.receiptFacts.hidden = false;
  els.copyReceipt.hidden = false;
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    els.receiptMessage.textContent = "已複製，可貼給稻花香客服。";
  } catch {
    els.receiptMessage.textContent = "請長按文字複製，或截圖保留單號。";
  }
}

async function postJson(path, payload) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    return { status: response.status, result: await response.json() };
  } finally { clearTimeout(timer); }
}

function clearSubmittedCart() {
  state.cart.clear();
  state.activeSelectionId = null;
  els.orderForm.reset();
  render();
}

async function refreshReceipt() {
  if (!checkout || busy) return;
  setBusy(true);
  showProgress("正在查詢這次詢貨", "正在向商店查詢，請稍候。");
  try {
    const { status, result } = await postJson("/api/receipt", { requestId: checkout.requestId });
    if (status === 404) {
      if (checkout.received) {
        showProgress("暫時查不到已登記的詢貨", "請先提供原單號向客服核對，避免再次送單。");
      } else {
        showProgress("目前還查不到回條", "請稍後再查。若要重送，請用原來的品項與收件資料送出，系統會沿用這次詢貨識別碼。");
      }
      return;
    }
    if (status !== 200 || !result.receipt?.id) throw new Error();
    if (!checkout.received) clearSubmittedCart();
    rememberCheckout(checkout.requestId, true);
    showReceipt(result.receipt);
  } catch {
    showProgress("暫時無法更新進度", "請確認網路後再按「查詢這次進度」。若已取得單號，也可以向客服核對。");
  } finally { setBusy(false); }
}

async function submitOrder() {
  if (busy || !catalogReady) return;
  const payload = buildOrderPayload(new FormData(els.orderForm));
  setBusy(true);
  els.submitOrder.textContent = "正在送出…";
  els.receiptFacts.hidden = true;
  els.copyReceipt.hidden = true;
  els.details.hidden = true;
  els.details.open = false;
  els.orderText.value = "";
  try {
    const requestId = checkout && !checkout.received ? checkout.requestId : newRequestId();
    rememberCheckout(requestId, false);
    showProgress("正在送出詢貨單", "正在等候商店回條，請稍候。");
    els.receipt.focus();
    const { status, result } = await postJson("/api/orders", { ...payload, requestId });
    if (status === 400) {
      showProgress("請修正詢貨資料", result.error || "請檢查收件資料與商品後重新送出。");
      return;
    }
    if (status === 409) {
      showProgress("同一次詢貨已有紀錄", "請先按「查詢這次進度」取回原單。變更品項或收件資料請聯絡客服。");
      return;
    }
    if (![200, 201].includes(status) || !result.order?.id) throw new Error();
    rememberCheckout(requestId, true);
    showReceipt(result.order);
    els.orderText.value = buildSubmittedOrderText(result.order);
    els.details.hidden = false;
    clearSubmittedCart();
    if (result.paymentUrl) window.location.assign(result.paymentUrl);
  } catch {
    showProgress("還無法確認是否送達", "請先按「查詢這次進度」。若查無回條，可用原內容重送，系統會核對同一次詢貨。");
  } finally {
    setBusy(false);
    els.submitOrder.textContent = "送出詢貨單";
  }
}

function newRequestId() {
  if (crypto.randomUUID) return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, b => b.toString(16).padStart(2, "0")).join("");
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join("-");
}

function buildOrderPayload(formData) {
  return {
    lineUserId: state.lineProfile?.userId || "",
    lineDisplayName: state.lineProfile?.displayName || "",
    recipient: formData.get("recipient"),
    phone: formData.get("phone"),
    address: formData.get("address"),
    note: formData.get("note") || "",
    items: getCartItems().map(({ product, qty }) => ({
      id: product.id,
      qty,
    })),
  };
}

function getOrderTotals(items = getCartItems()) {
  const paidQty = items.reduce((sum, item) => sum + item.qty, 0);
  const totalPrice = items.reduce((sum, item) => sum + (getProductPrice(item.product) * item.qty), 0);
  return {
    paidQty,
    totalPrice,
  };
}

function buildSubmittedOrderText(order) {
  return lineBotOrderText(order, "詢貨已登記");
}

function lineBotOrderText(order, heading) {
  const lines = order.items.map(({ product, qty }, index) => {
    return `${index + 1}. ${product.name}（${product.color} / 色號 ${product.code} / ${product.weight} / 每包 $${product.price}） x ${qty} 包`;
  });

  return [
    "稻花香顏料詢貨單",
    heading,
    `詢貨單號：${order.id}`,
    "",
    "商品：",
    ...lines,
    "",
    `總包數：${order.totalQty} 包`,
    `商品小計：$${order.totalPrice}`,
    "",
    `收件人：${order.recipient}`,
    `電話：${order.phone}`,
    `地址：${order.address}`,
    `備註：${order.note || "無"}`,
  ].join("\n");
}

function getProductPrice(product) {
  return Number(product.price) || 0;
}

function getProductWeight(product) {
  return product.weight || "";
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function hasPhoto(product) {
  return Boolean(productPhotos[product.id]);
}

function isPinnedSelection(product) {
  return state.cart.has(product.id) && product.id !== state.activeSelectionId;
}

function productSort(a, b) {
  const colorOrder = Object.keys(colorStyles);
  return colorOrder.indexOf(a.color) - colorOrder.indexOf(b.color)
    || a.name.localeCompare(b.name, "zh-Hant")
    || a.code.localeCompare(b.code, "zh-Hant");
}

init().catch((error) => {
  console.error(error);
  els.resultSummary.textContent = "顏料資料載入失敗";
});
