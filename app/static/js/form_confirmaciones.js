document.addEventListener("submit", (event) => {
  const formulario = event.target;
  if (!(formulario instanceof HTMLFormElement)) return;

  const confirmacion = formulario.dataset.confirm;
  if (confirmacion && !window.confirm(confirmacion)) {
    event.preventDefault();
    return;
  }

  const confirmacionFinal = formulario.dataset.confirmFinal;
  if (confirmacionFinal && !window.confirm(confirmacionFinal)) {
    event.preventDefault();
  }
}, true);
