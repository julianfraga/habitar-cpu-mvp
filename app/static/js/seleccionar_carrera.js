(() => {
  const passwordInput = document.getElementById("password");
  const passwordConfirmInput = document.getElementById("password_confirm");
  const passwordToggle = document.getElementById("password-toggle");
  const carreraSelect = document.getElementById("carrera_id");
  const submitButton = document.getElementById("onboarding-submit");
  const validationMessage = document.getElementById("password-validation");

  function actualizarEstadoInicial() {
    const esValida = passwordInput.value.length >= 8
      && passwordInput.value === passwordConfirmInput.value;
    carreraSelect.disabled = !esValida;
    submitButton.disabled = !esValida;

    for (const elemento of [carreraSelect, submitButton]) {
      elemento.classList.toggle("surface-gray-muted", !esValida);
      elemento.classList.toggle("text-neutral-subtle", !esValida);
      elemento.classList.toggle("cursor-disabled", !esValida);
      elemento.classList.toggle("surface-card", esValida);
      elemento.classList.toggle("text-neutral-heading", esValida);
    }

    validationMessage.textContent = esValida
      ? "Contraseña válida. Ahora selecciona tu carrera."
      : "Usa al menos 8 caracteres y confirma la misma contraseña.";
  }

  passwordInput.addEventListener("input", actualizarEstadoInicial);
  passwordConfirmInput.addEventListener("input", actualizarEstadoInicial);

  passwordToggle.addEventListener("click", () => {
    const esVisible = passwordInput.type === "password";
    for (const input of [passwordInput, passwordConfirmInput]) {
      input.type = esVisible ? "text" : "password";
    }
    passwordToggle.textContent = esVisible ? "Ocultar" : "Mostrar";
    passwordToggle.setAttribute(
      "aria-label",
      `${esVisible ? "Ocultar" : "Mostrar"} contraseñas`
    );
  });
})();
