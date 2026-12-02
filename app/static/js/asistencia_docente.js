(() => {
  const idActividad = document.getElementById("qr").dataset.actividadId;

  async function actualizarCodigoAsistencia() {
    try {
      const respuesta = await fetch(`/docente/actividades/${idActividad}/token`);
      const estado = document.getElementById("window-status");
      if (respuesta.status === 409) {
        estado.textContent = "El QR estará disponible al cerrar la inscripción.";
        return;
      }
      if (!respuesta.ok) {
        estado.textContent = "No se pudo cargar el código de asistencia.";
        return;
      }
      const datos = await respuesta.json();
      document.getElementById("qr").src = datos.qr;
      document.getElementById("code").textContent = datos.token;
      estado.textContent = datos.closed_manually
        ? "Período de asistencia cerrado manualmente."
        : datos.is_open
          ? "Ventana de asistencia abierta."
          : "Código asociado a esta actividad. Se habilita 30 minutos antes del inicio y cierra 6 horas después.";
    } catch (error) {
      document.getElementById("window-status").textContent =
        "No se pudo cargar el código de asistencia.";
    }
  }

  actualizarCodigoAsistencia();
  setInterval(actualizarCodigoAsistencia, 30000);
  setInterval(() => {
    if (document.visibilityState === "visible") location.reload();
  }, 30000);
})();
