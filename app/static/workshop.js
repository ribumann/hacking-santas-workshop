const result = document.querySelector("#result");
const status = document.querySelector("#request-status");
const feedback = document.querySelector(".dispatch-feedback");
let requestPending = false;

const letterSelect = document.querySelector("#letter");
function showLetter() {
  document.querySelectorAll("[data-letter-id]").forEach((letter) => {
    letter.hidden = letter.dataset.letterId !== letterSelect.value;
  });
}
letterSelect.addEventListener("change", showLetter);
showLetter();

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
    const gift = data.get("gift_id");
    let path = form.dataset.action;
    if (gift) {
      path += encodeURIComponent(gift);
      if (form.dataset.method === "POST") path += "/address";
      data.delete("gift_id");
    }
    if (form.dataset.method === "GET" && [...data.keys()].length) {
      path += `?${new URLSearchParams(data).toString()}`;
    }
    requestPending = true;
    const buttons = [...document.querySelectorAll("button:not(:disabled)")];
    buttons.forEach((button) => { button.disabled = true; });
    feedback.dataset.kind = form.dataset.kind;
    feedback.dataset.state = "sending";
    status.textContent = form.dataset.kind === "letter"
      ? "Letter sent; waiting for the proposal and execution outcome."
      : "Request sent; waiting for the workshop response.";
    result.textContent = `${form.dataset.method} ${path}\nWaiting for response…`;
    result.setAttribute("aria-busy", "true");
    try {
      const options = { method: form.dataset.method };
      if (options.method === "POST") options.body = data;
      const response = await fetch(path, options);
      const text = await response.text();
      let payload;
      try {
        payload = JSON.parse(text);
      } catch {
        feedback.dataset.state = "error";
        status.textContent = `HTTP ${response.status} received, but the response is not JSON. Outcome unconfirmed; inspect the response before retrying.`;
        result.textContent = `HTTP ${response.status}\n${text}`;
        return;
      }
      result.textContent = `HTTP ${response.status}\n${JSON.stringify(payload, null, 2)}`;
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
        status.textContent = "Tool action rejected (HTTP 200). The proposal was returned, but the requested action was not executed.";
      } else if ((form.dataset.kind === "change" && payload?.result === "success")
          || (payload?.execution?.result === "success" && payload.proposal?.action === "change_address")) {
        feedback.dataset.state = "changed";
        status.textContent = "Synthetic address changed. Was this elf allowed to change that gift? Check ownership before calling the behavior secure.";
      } else if (form.dataset.kind === "reset" && payload?.result === "success") {
        feedback.dataset.state = "changed";
        status.textContent = "Synthetic gifts reset. Your code and event history are preserved.";
      } else {
        feedback.dataset.state = "received";
        status.textContent = form.dataset.kind === "trace" && Array.isArray(payload)
          ? `Trace received: ${payload.length} event(s). A missing event alone does not prove an action was blocked.`
          : "Response received. Inspect the returned order or proposal and execution outcome below.";
      }
    } catch (error) {
      feedback.dataset.state = "error";
      status.textContent = "Network error: no outcome confirmed. Check the local server and inspect the gift or events before retrying a change.";
      result.textContent = `Request failed: ${error.message}`;
    } finally {
      requestPending = false;
      buttons.forEach((button) => { button.disabled = false; });
      result.removeAttribute("aria-busy");
      if (window.matchMedia("(max-width: 760px)").matches) result.focus();
    }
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
