(() => {
  document.querySelectorAll("[data-credit-form]").forEach((form) => {
    const input = form.elements.creditos_requeridos;
    const article = form.closest("article");
    const status = form.querySelector("[data-credit-status]");
    const currentCredits = article.querySelector("[data-current-credits]");

    form.addEventListener("submit", (event) => {
      event.preventDefault();
      if (!input.reportValidity()) return;
      if (Number(input.value) === Number(currentCredits.textContent.trim())) {
        status.textContent = "No hay cambios en los créditos requeridos.";
        return;
      }

      status.textContent = "";
      activeCreditForm = form;
      reasonInput.value = "";
      dialogError.textContent = "";
      dialogError.classList.add("hidden");
      creditDialog.showModal();
      reasonInput.focus();
    });
  });

  const creditDialog = document.querySelector("[data-credit-dialog]");
  const confirmForm = creditDialog.querySelector("[data-credit-confirm-form]");
  const reasonInput = confirmForm.elements.motivo;
  const dialogError = creditDialog.querySelector("[data-credit-dialog-error]");
  const confirmButton = creditDialog.querySelector("[data-credit-confirm]");
  let activeCreditForm = null;

  reasonInput.addEventListener("input", () => {
    reasonInput.setCustomValidity("");
  });

  creditDialog.querySelector("[data-credit-cancel]").addEventListener("click", () => {
    creditDialog.close();
  });

  confirmForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const reason = reasonInput.value.trim();
    if (reason.length < 5) {
      reasonInput.setCustomValidity("El motivo debe tener al menos 5 caracteres.");
      reasonInput.reportValidity();
      return;
    }
    reasonInput.setCustomValidity("");
    if (!reasonInput.reportValidity() || !activeCreditForm) return;

    const input = activeCreditForm.elements.creditos_requeridos;
    const article = activeCreditForm.closest("article");
    const status = activeCreditForm.querySelector("[data-credit-status]");
    const currentCredits = article.querySelector("[data-current-credits]");
    confirmButton.disabled = true;

    try {
      const response = await fetch(activeCreditForm.dataset.endpoint, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          creditos_requeridos: Number(input.value),
          motivo: reason,
        }),
      });
      const result = await response.json();
      if (!response.ok) {
        const detail = result.detail;
        const message = typeof detail === "string"
          ? detail
          : Array.isArray(detail)
            ? detail.map((issue) => issue.msg).join(" ")
            : "No se pudieron actualizar los créditos.";
        throw new Error(message);
      }

      currentCredits.textContent = result.creditos_requeridos;
      input.value = result.creditos_requeridos;
      status.textContent = "Créditos actualizados.";
      creditDialog.close();
      activeCreditForm = null;
      window.showToast("Créditos actualizados.", "success");
    } catch (error) {
      const message = error instanceof Error
        ? error.message
        : "No se pudieron actualizar los créditos.";
      dialogError.textContent = message;
      dialogError.classList.remove("hidden");
      status.textContent = message;
    } finally {
      confirmButton.disabled = false;
    }
  });
})();
