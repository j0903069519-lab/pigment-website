const statusLabels = {
  pending_quote: "待核庫存與報價",
  pending_payment: "已報價，待付款",
  paid: "已付款",
  preparing: "備貨中",
  shipped: "已出貨",
  canceled: "已取消",
};

const els = {
  loginPanel: document.querySelector("#loginPanel"),
  ordersPanel: document.querySelector("#ordersPanel"),
  loginForm: document.querySelector("#loginForm"),
  loginError: document.querySelector("#loginError"),
  adminToken: document.querySelector("#adminToken"),
  refreshOrders: document.querySelector("#refreshOrders"),
  logoutAdmin: document.querySelector("#logoutAdmin"),
  ordersStatus: document.querySelector("#ordersStatus"),
  orderCounts: document.querySelector("#orderCounts"),
  ordersList: document.querySelector("#ordersList"),
  orderTemplate: document.querySelector("#orderTemplate"),
};

localStorage.removeItem("pigmentAdminToken");
let adminToken = "";

function setLoggedIn(isLoggedIn) {
  els.loginPanel.classList.toggle("admin-panel--hidden", isLoggedIn);
  els.ordersPanel.classList.toggle("admin-panel--hidden", !isLoggedIn);
}

function formatDate(value) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-TW", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function money(value) {
  return `$${Number(value || 0).toLocaleString("zh-TW")}`;
}

function setText(root, selector, value) {
  root.querySelector(selector).textContent = value || "";
}

function renderCounts(orders) {
  const counts = orders.reduce((result, order) => {
    result[order.status] = (result[order.status] || 0) + 1;
    return result;
  }, {});
  els.orderCounts.replaceChildren(
    ...Object.entries(statusLabels).map(([status, label]) => {
      const item = document.createElement("span");
      item.textContent = `${label} ${counts[status] || 0}`;
      return item;
    }),
  );
}

function renderOrders(orders) {
  els.ordersList.replaceChildren();
  renderCounts(orders);
  els.ordersStatus.textContent = orders.length ? `共 ${orders.length} 筆訂單` : "目前沒有訂單";

  for (const order of orders) {
    const node = els.orderTemplate.content.firstElementChild.cloneNode(true);
    setText(node, ".order-id", order.id);
    setText(node, ".order-created", formatDate(order.createdAt));
    setText(node, ".order-recipient", order.recipient);
    setText(node, ".order-phone", order.phone);
    setText(node, ".order-total-qty", `${order.totalQty} 包`);
    setText(node, ".order-total-price", money(order.totalPrice));
    setText(node, ".order-address", order.address);
    setText(node, ".order-note", order.note ? `備註：${order.note}` : "備註：無");

    const status = node.querySelector(".order-status");
    status.value = order.status;
    status.addEventListener("change", () => updateOrderStatus(order.id, status.value));

    const items = node.querySelector(".order-items");
    for (const item of order.items || []) {
      const row = document.createElement("div");
      const product = item.product || {};
      row.textContent = `${product.name || ""} / ${product.color || ""} / 色號 ${product.code || ""} / ${product.weight || ""} x ${item.qty} 包`;
      items.append(row);
    }

    els.ordersList.append(node);
  }
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-Admin-Token": adminToken,
      ...(options.headers || {}),
    },
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(result.error || "後台連線失敗");
  }
  return result;
}

async function loadOrders() {
  const requestToken = adminToken;
  els.ordersStatus.textContent = "載入中";
  try {
    const result = await api("/api/admin/orders");
    if (requestToken !== adminToken) return;
    setLoggedIn(true);
    renderOrders(result.orders);
  } catch (error) {
    if (requestToken !== adminToken) return;
    setLoggedIn(false);
    els.loginError.textContent = error.message;
    if (adminToken) {
      els.adminToken.value = "";
    }
  }
}

async function updateOrderStatus(orderId, status) {
  els.ordersStatus.textContent = "更新訂單狀態中";
  try {
    await api(`/api/admin/orders/${encodeURIComponent(orderId)}/status`, {
      method: "POST",
      body: JSON.stringify({ status }),
    });
    await loadOrders();
  } catch {
    await loadOrders();
    els.ordersStatus.textContent = "狀態更新結果待核對，請重新整理訂單。";
  }
}

els.loginForm.addEventListener("submit", (event) => {
  event.preventDefault();
  els.loginError.textContent = "";
  adminToken = els.adminToken.value.trim();
  els.adminToken.value = "";
  loadOrders();
});

els.refreshOrders.addEventListener("click", loadOrders);

els.logoutAdmin.addEventListener("click", () => {
  adminToken = "";
  els.ordersList.replaceChildren();
  els.orderCounts.replaceChildren();
  setLoggedIn(false);
});

setLoggedIn(false);
