const form = document.getElementById("extract-form");
const statusEl = document.getElementById("status");
const resultEl = document.getElementById("result");
const submitBtn = document.getElementById("submit");

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const body = new FormData();
  body.append("document", document.getElementById("document").files[0]);
  body.append("llm_api_key", document.getElementById("llm-api-key").value);
  body.append("llm_base_url", document.getElementById("llm-base-url").value);
  body.append("llm_model", document.getElementById("llm-model").value);

  submitBtn.disabled = true;
  statusEl.className = "";
  statusEl.textContent = "Extracting…";
  resultEl.hidden = true;

  try {
    const response = await fetch("/api/extract", { method: "POST", body });
    const text = await response.text();
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error(
        `Server error (${response.status}). Check the terminal running uvicorn for the traceback.`
      );
    }
    if (!response.ok) {
      throw new Error(data.detail || `Request failed (${response.status})`);
    }
    resultEl.textContent = JSON.stringify(data, null, 2);
    resultEl.hidden = false;
    statusEl.textContent = data.needs_review
      ? "Done — flagged for review (see review_reasons)."
      : "Done.";
  } catch (error) {
    statusEl.className = "error";
    statusEl.textContent = error.message;
  } finally {
    submitBtn.disabled = false;
  }
});
