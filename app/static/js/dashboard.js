(() => {
  const contenedorGraficos = document.getElementById("dashboard-charts");
  if (!contenedorGraficos) return;

  const actividadesPorActividad = JSON.parse(contenedorGraficos.dataset.perActividad);
  const actividadesPopulares = JSON.parse(contenedorGraficos.dataset.top);
  const estilosAplicacion = getComputedStyle(document.documentElement);
  const colorGrafico = (token) => estilosAplicacion.getPropertyValue(token).trim();

  if (window.Chart && actividadesPorActividad.length) {
    new Chart(document.getElementById("chartAsistencia"), {
      type: "bar",
      data: {
        labels: actividadesPorActividad.map((actividad) => actividad.titulo),
        datasets: [
          { label: "Inscriptos", data: actividadesPorActividad.map((actividad) => actividad.inscriptos), backgroundColor: colorGrafico("--app-chart-enrollments") },
          { label: "Asistencias", data: actividadesPorActividad.map((actividad) => actividad.asistencias), backgroundColor: colorGrafico("--app-chart-attendance") },
        ],
      },
      options: { responsive: true, scales: { y: { beginAtZero: true } } },
    });
  }
  if (window.Chart && actividadesPopulares.length) {
    new Chart(document.getElementById("chartTop"), {
      type: "bar",
      data: {
        labels: actividadesPopulares.map((actividad) => actividad.titulo),
        datasets: [{ label: "Inscriptos", data: actividadesPopulares.map((actividad) => actividad.inscriptos), backgroundColor: colorGrafico("--app-chart-popularity") }],
      },
      options: { indexAxis: "y", responsive: true, scales: { x: { beginAtZero: true } } },
    });
  }
})();
