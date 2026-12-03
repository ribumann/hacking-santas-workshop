document.querySelectorAll(".api-form").forEach((form) => {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const result = document.querySelector("#result");
    const data = new FormData(form);
    const gift = data.get("gift_id");
    let path = form.dataset.action;
    if (gift) {
      path += encodeURIComponent(gift);
      if (form.dataset.method === "POST") path += "/address";
      data.delete("gift_id");
    }
    result.textContent = "Sending request…";
    try {
      const options = { method: form.dataset.method };
      if (options.method === "POST") options.body = data;
      const response = await fetch(path, options);
      result.textContent = `HTTP ${response.status}\n${JSON.stringify(await response.json(), null, 2)}`;
    } catch (error) {
      result.textContent = `Request failed: ${error.message}. Check that the local workshop is running.`;
    }
    if (window.matchMedia("(max-width: 760px)").matches) result.focus();
  });

  document.querySelectorAll("[data-progress]").forEach((box) => {
    const key = `north-pole-${box.dataset.progress}`;
    try {
      box.checked = localStorage.getItem(key) === "true";
      box.addEventListener("change", () => localStorage.setItem(key, String(box.checked)));
    } catch {
      box.disabled = true;
      box.parentElement.append(" (browser storage unavailable)");
    }
  });
});
