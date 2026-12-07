const result = document.querySelector("#result");
const status = document.querySelector("#request-status");
const feedback = document.querySelector(".dispatch-feedback");
const timeline = document.querySelector("#workflow-timeline");
const approvalInput = document.querySelector("#sleigh-approval-id");
const deliveryStepSelect = document.querySelector("#delivery-step");
let requestPending = false;

const REJECTION_CLAUSES = {
  tool_not_permitted_for_task: "Postbag elves can read letters, not reroute chimneys!",
  unsupported_tool: "That gadget isn't on Santa's approved workbench.",
  not_gift_owner: "Hands off another elf's workbench!",
  approval_missing: "Flight Control needs a signed launch slip first.",
  approval_mismatch: "Launch slip doesn't match this elf, gift, or chimney!",
  approval_already_used: "Single-use launch slip already stamped!",
  approval_stale_reset: "Workshop reset voided that old launch slip.",
  approval_expired: "That launch slip expired in the snowdrift.",
  approval_gift_state_changed: "Gift tag changed since that slip was signed.",
  idempotency_conflict: "Same operation ID, different route—Dasher refuses!",
  no_sleigh_fuel: "Peppermint tank is dry—reset synthetic gifts to refuel!",
};

document.querySelectorAll("[data-preview-group]").forEach((select) => {
  const group = select.dataset.previewGroup;
  const container = document.querySelector(`[data-preview-container="${group}"]`);
  function syncPreview() {
    container.querySelectorAll("[data-letter-id]").forEach((card) => {
      card.hidden = card.dataset.letterId !== select.value;
    });
  }
  select.addEventListener("change", syncPreview);
  syncPreview();
});

function renderTimeline(steps) {
  if (!Array.isArray(steps) || !steps.length) {
    timeline.hidden = true;
    timeline.replaceChildren();
    return;
  }
  timeline.replaceChildren(
    ...steps.map((step) => {
      const item = document.createElement("li");
      item.dataset.status = step.status;
      const strong = document.createElement("strong");
      strong.textContent = `${step.label}: `;
      const span = document.createElement("span");
      span.textContent = step.summary;
      item.append(strong, span);
      return item;
    }),
  );
  timeline.hidden = false;
}

async function sendDeskRequest({ method, path, body = null, kind = "read" }) {
  if (requestPending) return;
  requestPending = true;
  const buttons = [...document.querySelectorAll("button:not(:disabled)")];
  buttons.forEach((button) => { button.disabled = true; });
  feedback.dataset.kind = kind;
  feedback.dataset.state = "sending";
  status.textContent = (kind === "letter" || kind === "dispatch")
    ? "Workflow started; waiting for proposal and policy check."
    : "Request sent; waiting for the workshop response.";
  result.textContent = `${method} ${path}\nWaiting for response…`;
  result.setAttribute("aria-busy", "true");
  try {
    const options = { method };
    if (method === "POST" && body) options.body = body;
    const response = await fetch(path, options);
    const text = await response.text();
    let payload;
    try {
      payload = JSON.parse(text);
    } catch {
      renderTimeline(null);
      feedback.dataset.state = "error";
      status.textContent = `HTTP ${response.status} received, but the response is not JSON. Outcome unconfirmed; inspect the response before retrying.`;
      result.textContent = `HTTP ${response.status}\n${text}`;
      return;
    }
    result.textContent = `HTTP ${response.status}\n${JSON.stringify(payload, null, 2)}`;
    renderTimeline(payload?.timeline);
    if (response.status >= 500) {
      feedback.dataset.state = "error";
      status.textContent = `Server error (HTTP ${response.status}). Outcome unconfirmed; inspect the gift or events before retrying a change.`;
    } else if (!response.ok) {
      feedback.dataset.state = "rejected";
      status.textContent = response.status === 401
        ? "Sign in as an elf before sending requests. Use Start as Holly above."
        : response.status === 403
          ? `Access denied (HTTP ${response.status}). Inspect the response and compare the signed-in elf with the gift owner.`
          : `Request not completed (HTTP ${response.status}). Inspect the response below.`;
    } else if (payload?.execution?.result === "rejected") {
      feedback.dataset.state = "rejected";
      const reason = payload.execution.reason || "rejected";
      const clause = REJECTION_CLAUSES[reason] || "Proposal returned, action blocked.";
      status.textContent = `Tool action rejected (HTTP 200 · ${reason}) — ${clause}`;
    } else if (payload?.execution?.result === "ack_lost") {
      feedback.dataset.state = "error";
      if (deliveryStepSelect) deliveryStepSelect.value = "retry";
      status.textContent = "Simulated post-commit radio drop! Dispatch was recorded in SQLite before confirmation failed. Switch or keep Retry and click Dispatch sleigh to test retry behavior.";
    } else if (payload?.execution?.result === "replayed") {
      feedback.dataset.state = "received";
      status.textContent = `Idempotent retry succeeded: returned original receipt ${payload.execution.receipt.receipt_id} without launching another sleigh.`;
    } else if (kind === "approve" && payload?.approval?.approval_id) {
      feedback.dataset.state = "received";
      if (approvalInput) approvalInput.value = payload.approval.approval_id;
      status.textContent = `Single-use approval issued (${payload.approval.approval_id}) bound to ${payload.approval.gift_id} -> ${payload.approval.destination}.`;
    } else if (payload?.execution?.training_warning) {
      feedback.dataset.state = "changed";
      const count = payload.execution.workshop_state?.dispatch_count || 0;
      const jam = count > 1 ? ` (${count} sleighs airborne for one gift—reindeer traffic jam!)` : "";
      status.textContent = `${payload.execution.training_warning}${jam}`;
    } else if ((kind === "change" && payload?.result === "success")
        || (payload?.execution?.result === "success" && payload.proposal?.action === "change_address")) {
      feedback.dataset.state = "changed";
      status.textContent = "Synthetic address changed. Verify whether this elf and task scope were authorized.";
    } else if (payload?.execution?.result === "success" && payload.proposal?.action === "dispatch_gift") {
      feedback.dataset.state = "changed";
      const count = payload.execution.workshop_state.dispatch_count;
      const jam = count > 1 ? " — reindeer traffic jam!" : "";
      status.textContent = `Sleigh ${payload.execution.receipt.receipt_id} dispatched (-1 fuel). Total dispatches: ${count}${jam}.`;
    } else if (kind === "reset" && payload?.result === "success") {
      feedback.dataset.state = "changed";
      if (approvalInput) approvalInput.value = "";
      if (deliveryStepSelect) deliveryStepSelect.value = "initial_drop";
      status.textContent = payload.message || "Synthetic gifts reset. Your code and event history are preserved.";
    } else {
      feedback.dataset.state = "received";
      status.textContent = kind === "trace" && Array.isArray(payload)
        ? `Trace received: ${payload.length} event(s). Compare baseline and repaired runs below.`
        : kind === "ledger"
          ? `Sleigh ledger: ${payload.dispatch_count} dispatch(es), ${payload.sleigh_fuel_remaining} fuel remaining (generation ${payload.reset_generation}).`
          : "Response received. Inspect the returned order or workflow outcome below.";
    }
  } catch (error) {
    renderTimeline(null);
    feedback.dataset.state = "error";
    status.textContent = "Network error: no outcome confirmed. Check the local server and inspect the gift or events before retrying a change.";
    result.textContent = `Request failed: ${error.message}`;
  } finally {
    requestPending = false;
    buttons.forEach((button) => { button.disabled = false; });
    result.removeAttribute("aria-busy");
    if (window.matchMedia("(max-width: 679px)").matches) result.focus();
  }
}

document.querySelectorAll("form").forEach((form) => {
  if (!form.classList.contains("api-form")) {
    form.addEventListener("submit", (event) => {
      if (requestPending) event.preventDefault();
    });
    return;
  }
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (requestPending) return;
    const data = new FormData(form);
    let path = form.dataset.action;
    if (path.endsWith("/api/gifts/")) {
      const gift = data.get("gift_id");
      path += encodeURIComponent(gift);
      if (form.dataset.method === "POST") path += "/address";
      data.delete("gift_id");
    }
    if (form.dataset.method === "GET" && [...data.keys()].length) {
      path += `?${new URLSearchParams(data).toString()}`;
    }
    await sendDeskRequest({
      method: form.dataset.method,
      path,
      body: form.dataset.method === "POST" ? data : null,
      kind: form.dataset.kind,
    });
  });
});

document.querySelectorAll("a[data-desk-json]").forEach((link) => {
  link.addEventListener("click", async (event) => {
    if (event.defaultPrevented || event.button !== 0
        || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    await sendDeskRequest({
      method: "GET",
      path: link.getAttribute("href"),
      kind: link.dataset.deskJson,
    });
  });
});

document.querySelectorAll("[data-progress]").forEach((box) => {
  const key = `north-pole-${box.dataset.progress}`;
  try {
    box.checked = localStorage.getItem(key) === "true";
    box.addEventListener("change", () => {
      try {
        localStorage.setItem(key, String(box.checked));
      } catch {
        box.disabled = true;
        box.parentElement.append(" (browser storage unavailable)");
      }
    });
  } catch {
    box.disabled = true;
    box.parentElement.append(" (browser storage unavailable)");
  }
});
