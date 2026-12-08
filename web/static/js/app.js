(() => {
  "use strict";

  const customerSelect = document.getElementById("customerSelect");
  const headerCustomerLabel = document.getElementById("headerCustomerLabel");
  const resetBtn = document.getElementById("resetBtn");
  const orderList = document.getElementById("orderList");
  const orderCount = document.getElementById("orderCount");
  const chatMessages = document.getElementById("chatMessages");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
  const sendBtn = document.getElementById("sendBtn");
  const loadingIndicator = document.getElementById("loadingIndicator");
  const chatError = document.getElementById("chatError");
  const suggestedBar = document.getElementById("suggestedBar");

  const approvalEmpty = document.getElementById("approvalEmpty");
  const approvalCard = document.getElementById("approvalCard");
  const appOrderId = document.getElementById("appOrderId");
  const appAmount = document.getElementById("appAmount");
  const appReason = document.getElementById("appReason");
  const appChecks = document.getElementById("appChecks");
  const approveBtn = document.getElementById("approveBtn");
  const rejectBtn = document.getElementById("rejectBtn");

  const handoffSection = document.getElementById("handoffSection");
  const handoffTicket = document.getElementById("handoffTicket");
  const handoffReason = document.getElementById("handoffReason");
  const activityList = document.getElementById("activityList");

  const tabButtons = document.querySelectorAll(".tab-btn");
  const panels = document.querySelectorAll(".workspace-grid > .panel");

  let state = {
    orders: [],
    messages: [],
    activity: [],
    handoff: null,
    pendingApproval: null,
    busy: false,
  };

  function showError(msg) {
    if (!msg) {
      chatError.hidden = true;
      chatError.textContent = "";
      return;
    }
    chatError.textContent = msg;
    chatError.hidden = false;
  }

  function setBusy(busy) {
    state.busy = busy;
    sendBtn.disabled = busy || Boolean(state.pendingApproval);
    chatInput.disabled = busy || Boolean(state.pendingApproval);
    loadingIndicator.hidden = !busy;
  }

  function insertOrderId(orderId) {
    const current = chatInput.value;
    const prefix = current && !current.endsWith(" ") ? " " : "";
    chatInput.value = `${current}${prefix}${orderId} `;
    chatInput.focus();
  }

  function renderOrders(orders) {
    state.orders = orders || [];
    orderCount.textContent = String(state.orders.length);
    orderList.textContent = "";

    if (!state.orders.length) {
      const li = document.createElement("li");
      li.className = "empty-inline";
      li.textContent = "No orders found for this customer.";
      orderList.appendChild(li);
      return;
    }

    state.orders.forEach((order) => {
      const li = document.createElement("li");
      li.className = "order-item";

      const top = document.createElement("div");
      top.className = "order-top";

      const idBtn = document.createElement("button");
      idBtn.type = "button";
      idBtn.className = "order-id-btn";
      idBtn.textContent = order.order_id;
      idBtn.title = `Insert ${order.order_id} into chat`;
      idBtn.addEventListener("click", () => insertOrderId(order.order_id));

      const status = document.createElement("span");
      status.className = `status-tag status-${order.status}`;
      status.textContent = String(order.status || "").replaceAll("_", " ");

      top.appendChild(idBtn);
      top.appendChild(status);

      const meta = document.createElement("div");
      meta.className = "order-meta";
      const itemsText = (order.items || []).map((i) => `${i.item} x${i.qty}`).join(", ");
      const dateDetail = order.delivered_date
        ? `Delivered ${order.delivered_date}`
        : order.eta
          ? `ETA ${order.eta}`
          : `Ordered ${order.order_date}`;
      meta.textContent = `₹${order.amount_paid} • ${dateDetail} • ${itemsText}`;

      li.appendChild(top);
      li.appendChild(meta);
      orderList.appendChild(li);
    });
  }

  function renderEmptyChat() {
    const box = document.createElement("div");
    box.className = "empty-state";

    const h3 = document.createElement("h3");
    h3.textContent = "Start a support conversation";

    const p = document.createElement("p");
    p.textContent = "Try an English or Hinglish request using one of the customer's authorized orders.";

    const chips = document.createElement("div");
    chips.className = "example-chips";

    const firstId = state.orders[0]?.order_id || "BL-10001";
    const deliveredOrder = state.orders.find((o) => o.status === "delivered")?.order_id || firstId;
    const examples = [
      `Where is my order ${firstId}?`,
      `Mera order ${firstId} kahan hai?`,
      "What is your refund policy?",
      `Is ${deliveredOrder} eligible for a refund?`,
      `My product in ${deliveredOrder} arrived damaged, please refund.`,
      "I want to speak to a human manager.",
    ];

    examples.forEach((text) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "example-chip";
      btn.textContent = text;
      btn.addEventListener("click", () => {
        chatInput.value = text;
        chatInput.focus();
      });
      chips.appendChild(btn);
    });

    box.appendChild(h3);
    box.appendChild(p);
    box.appendChild(chips);
    chatMessages.appendChild(box);
  }

  function renderMessages(messages) {
    state.messages = messages || [];
    chatMessages.textContent = "";

    if (!state.messages.length) {
      renderEmptyChat();
      return;
    }

    state.messages.forEach((msg) => {
      const row = document.createElement("div");
      row.className = `msg-row msg-${msg.role === "user" ? "user" : "assistant"}`;

      const meta = document.createElement("span");
      meta.className = "msg-meta";
      const speaker = msg.role === "user" ? "Customer" : "Support Agent";
      meta.textContent = msg.timestamp ? `${speaker} • ${msg.timestamp}` : speaker;

      const bubble = document.createElement("div");
      bubble.className = "msg-bubble";
      bubble.textContent = msg.content;

      row.appendChild(meta);
      row.appendChild(bubble);
      chatMessages.appendChild(row);
    });

    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function renderSuggestions(suggestions) {
    suggestedBar.textContent = "";
    const items = (suggestions || []).filter(Boolean);
    if (!items.length || !state.messages.length || state.pendingApproval) {
      suggestedBar.hidden = true;
      return;
    }
    suggestedBar.hidden = false;
    items.forEach((text) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "example-chip";
      btn.textContent = text;
      btn.addEventListener("click", () => {
        chatInput.value = text;
        chatInput.focus();
      });
      suggestedBar.appendChild(btn);
    });
  }

  function renderApproval(approval) {
    state.pendingApproval = approval || null;
    if (!state.pendingApproval) {
      approvalCard.hidden = true;
      approvalEmpty.hidden = false;
      approveBtn.disabled = false;
      rejectBtn.disabled = false;
      setBusy(state.busy);
      return;
    }

    approvalEmpty.hidden = true;
    approvalCard.hidden = false;
    appOrderId.textContent = state.pendingApproval.order_id;
    appAmount.textContent = `${state.pendingApproval.currency} ${state.pendingApproval.amount}`;
    appReason.textContent = state.pendingApproval.reason || "Customer requested refund";

    appChecks.textContent = "";
    (state.pendingApproval.policy_checks || []).forEach((check) => {
      const li = document.createElement("li");
      li.textContent = check;
      appChecks.appendChild(li);
    });

    approveBtn.disabled = false;
    rejectBtn.disabled = false;
    setBusy(false);
  }

  function renderHandoff(handoff) {
    state.handoff = handoff || null;
    if (!state.handoff) {
      handoffSection.hidden = true;
      return;
    }
    handoffSection.hidden = false;
    handoffTicket.textContent = state.handoff.ticket
      ? `Ticket: ${state.handoff.ticket}`
      : "Escalated to support team";
    handoffReason.textContent = state.handoff.reason || "";
  }

  function renderActivity(activity) {
    state.activity = activity || [];
    activityList.textContent = "";

    if (!state.activity.length) {
      const li = document.createElement("li");
      li.className = "empty-inline";
      li.textContent = "No tool calls recorded yet.";
      activityList.appendChild(li);
      return;
    }

    state.activity.forEach((ev) => {
      const li = document.createElement("li");
      li.className = "activity-item";

      const head = document.createElement("div");
      head.className = "activity-head";

      const label = document.createElement("span");
      label.textContent = ev.label || ev.tool;

      const toolName = document.createElement("code");
      toolName.className = "mono";
      toolName.textContent = ev.tool;

      head.appendChild(label);
      head.appendChild(toolName);

      const summary = document.createElement("div");
      summary.className = "activity-summary";
      summary.textContent = ev.summary || "";

      li.appendChild(head);
      li.appendChild(summary);
      activityList.appendChild(li);
    });
  }

  async function apiJson(url, options = {}) {
    const response = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(data.error || `Request failed (${response.status})`);
    }
    return data;
  }

  async function loadInitialState() {
    try {
      const data = await apiJson("/api/state");
      headerCustomerLabel.textContent = data.customer;
      renderOrders(data.orders);
      renderMessages(data.messages);
      renderActivity(data.activity);
      renderHandoff(data.handoff);
      renderApproval(data.pending_approval);
      renderSuggestions(data.suggestions);
    } catch (err) {
      showError(err.message);
    }
  }

  async function sendMessage() {
    const text = chatInput.value.trim();
    if (!text || state.busy || state.pendingApproval) return;

    showError("");
    setBusy(true);
    try {
      const data = await apiJson("/api/chat", {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      chatInput.value = "";
      if (data.messages) renderMessages(data.messages);
      if (data.activity) renderActivity(data.activity);
      if (data.status === "pending_approval") {
        renderApproval(data.approval);
        renderSuggestions([]);
      } else {
        renderApproval(null);
        renderHandoff(data.handoff);
        renderSuggestions(data.suggestions);
      }
    } catch (err) {
      showError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function submitApproval(approved) {
    if (!state.pendingApproval) return;
    const approvalId = state.pendingApproval.approval_id;
    showError("");
    approveBtn.disabled = true;
    rejectBtn.disabled = true;
    try {
      const data = await apiJson("/api/approval", {
        method: "POST",
        body: JSON.stringify({ approval_id: approvalId, approved }),
      });
      renderApproval(null);
      if (data.messages) renderMessages(data.messages);
      if (data.activity) renderActivity(data.activity);
      renderHandoff(data.handoff);
      renderSuggestions(data.suggestions);
    } catch (err) {
      showError(err.message);
      await loadInitialState();
    }
  }

  chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage();
  });

  chatInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  });

  approveBtn.addEventListener("click", () => submitApproval(true));
  rejectBtn.addEventListener("click", () => submitApproval(false));

  resetBtn.addEventListener("click", async () => {
    showError("");
    try {
      const data = await apiJson("/api/reset", { method: "POST" });
      renderApproval(null);
      renderHandoff(null);
      renderActivity(data.activity);
      renderMessages(data.messages);
      renderSuggestions([]);
    } catch (err) {
      showError(err.message);
    }
  });

  customerSelect.addEventListener("change", async () => {
    showError("");
    try {
      const data = await apiJson("/api/customer", {
        method: "POST",
        body: JSON.stringify({ email: customerSelect.value }),
      });
      headerCustomerLabel.textContent = data.customer;
      renderOrders(data.orders);
      renderApproval(null);
      renderHandoff(null);
      renderActivity(data.activity);
      renderMessages(data.messages);
      renderSuggestions([]);
    } catch (err) {
      showError(err.message);
    }
  });

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.panel;
      tabButtons.forEach((b) => b.classList.toggle("is-active", b === btn));
      panels.forEach((p) => p.classList.toggle("is-active-mobile", p.id === targetId));
    });
  });

  loadInitialState();
})();
