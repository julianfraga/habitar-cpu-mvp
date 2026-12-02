(() => {
  if (window.habitarActividadModalRegistrado) return;
  window.habitarActividadModalRegistrado = true;

  async function mostrarActividad(dialogo, url) {
    const contenido = dialogo.querySelector("[data-actividad-modal-contenido]");
    if (!contenido) return;

    contenido.textContent = "Cargando actividad...";
    dialogo.showModal();
    document.body.classList.add("overflow-hidden");
    try {
      const respuesta = await fetch(url, {
        credentials: "same-origin",
        headers: {
          Accept: "text/html",
          "X-Requested-With": "fetch",
        },
      });
      if (!respuesta.ok) throw new Error(`HTTP ${respuesta.status}`);
      contenido.innerHTML = await respuesta.text();
      dialogo.querySelector("[data-close-actividad-modal]")?.focus();
      if (window.lucide) window.lucide.createIcons();
    } catch (error) {
      console.error("No se pudo cargar el detalle de actividad:", error);
      contenido.textContent = "No se pudo cargar el detalle de la actividad.";
      window.showToast?.("No se pudo cargar el detalle de la actividad.");
    }
  }

  document.addEventListener("click", async (event) => {
    const elemento = event.target instanceof Element ? event.target : null;
    const enlace = elemento?.closest("a[data-actividad-detalle]");
    if (enlace instanceof HTMLAnchorElement) {
      const dialogo = document.querySelector("[data-actividad-modal]");
      if (!(dialogo instanceof HTMLDialogElement)) return;

      event.preventDefault();
      await mostrarActividad(dialogo, enlace.dataset.modalUrl || enlace.href);
      return;
    }

    const cerrar = elemento?.closest("[data-close-actividad-modal]");
    const dialogo = document.querySelector("[data-actividad-modal]");
    if (cerrar && dialogo instanceof HTMLDialogElement) dialogo.close();

    const fondo = elemento?.closest("[data-modal-backdrop]");
    if (fondo && event.target === fondo && dialogo instanceof HTMLDialogElement) {
      dialogo.close();
    }
  });

  document.addEventListener("close", (event) => {
    if (event.target instanceof HTMLDialogElement && event.target.matches("[data-actividad-modal]")) {
      document.body.classList.remove("overflow-hidden");
    }
  }, true);

  document.addEventListener("cancel", (event) => {
    if (event.target instanceof HTMLDialogElement && event.target.matches("[data-actividad-modal]")) {
      document.body.classList.remove("overflow-hidden");
    }
  }, true);

  const dialogoInicial = document.querySelector("[data-actividad-modal]");
  if (
    dialogoInicial instanceof HTMLDialogElement
    && dialogoInicial.dataset.modalInicialUrl
  ) {
    mostrarActividad(dialogoInicial, dialogoInicial.dataset.modalInicialUrl);
  }
})();
