(() => {
  const botonEliminacion = document.getElementById("mostrar-eliminacion");
  const panelEliminacion = document.getElementById("eliminacion-panel");
  if (botonEliminacion && panelEliminacion) {
    botonEliminacion.addEventListener("click", () => panelEliminacion.classList.toggle("hidden"));
  }
})();
