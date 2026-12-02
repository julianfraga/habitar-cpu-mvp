(() => {
  const fechaMinima = document.getElementById("fecha_inicio").dataset.minDate;
  const selectorFechaInicio = flatpickr("#fecha_inicio", {
    enableTime: true,
    time_24hr: true,
    minuteIncrement: 15,
    dateFormat: "Y-m-d\\TH:i",
    altInput: true,
    altFormat: "d/m/Y H:i",
    minDate: fechaMinima,
    locale: {
      firstDayOfWeek: 1
    }
  });

  const selectorFechaFin = flatpickr("#fecha_fin", {
    enableTime: true,
    time_24hr: true,
    minuteIncrement: 15,
    dateFormat: "Y-m-d\\TH:i",
    altInput: true,
    altFormat: "d/m/Y H:i",
    minDate: fechaMinima,
    locale: {
      firstDayOfWeek: 1
    }
  });

  const tipoActividad = document.getElementById("tipo-actividad");
  const lugarInput = document.getElementById("lugar");
  const lugarVirtualInput = document.getElementById("lugar-virtual");
  let tipoActividadAnterior = tipoActividad.value;

  function actualizarLugarActividad() {
    const esVirtual = tipoActividad.value === "virtual";

    if (esVirtual) {
      lugarInput.value = "Virtual";
      lugarInput.disabled = true;
      lugarInput.required = false;
      lugarVirtualInput.disabled = false;
      lugarInput.classList.add("surface-muted", "text-subtle", "cursor-disabled");
    } else {
      if (tipoActividadAnterior === "virtual") {
        lugarInput.value = "";
      }
      lugarInput.disabled = false;
      lugarInput.required = true;
      lugarVirtualInput.disabled = true;
      lugarInput.classList.remove("surface-muted", "text-subtle", "cursor-disabled");
    }

    tipoActividadAnterior = tipoActividad.value;
  }

  tipoActividad.addEventListener("change", actualizarLugarActividad);
  actualizarLugarActividad();

  const modoDuracion = document.getElementById("modo-duracion");
  const modoFecha = document.getElementById("modo-fecha");
  const duracionInput = document.getElementById("duracion");
  const fechaFinInput = document.getElementById("fecha_fin");
  const finalizacionLabel = document.getElementById("finalizacion-label");

  function actualizarModoFinalizacion() {
    const usaDuracion = modoDuracion.checked;
    duracionInput.classList.toggle("hidden", !usaDuracion);
    selectorFechaFin.altInput.classList.toggle("hidden", usaDuracion);
    duracionInput.disabled = !usaDuracion;
    fechaFinInput.disabled = usaDuracion;
    duracionInput.required = usaDuracion;
    fechaFinInput.required = !usaDuracion;
    finalizacionLabel.setAttribute("for", usaDuracion ? "duracion" : "fecha_fin");
    finalizacionLabel.textContent = usaDuracion ? "Duración" : "Finalización";
  }

  modoDuracion.addEventListener("change", actualizarModoFinalizacion);
  modoFecha.addEventListener("change", actualizarModoFinalizacion);
  actualizarModoFinalizacion();

  const docentesNuevos = document.getElementById("docentes-nuevos");
  document.getElementById("agregar-docente").addEventListener("click", () => {
    const fila = document.createElement("div");
    fila.className = "grid grid-cols-3 gap-2";
    fila.innerHTML = `
      <input name="docentes_nombres" placeholder="Nombre" autocomplete="off" required class="border-width radius-control px-3 py-2">
      <input name="docentes_apellidos" placeholder="Apellido" autocomplete="off" required class="border-width radius-control px-3 py-2">
      <input name="docentes_emails" type="email" placeholder="Email" autocomplete="off" required class="border-width radius-control px-3 py-2">
    `;
    docentesNuevos.appendChild(fila);
  });

  const encuestaObligatoria = document.getElementById("encuesta-obligatoria");
  const preguntasEncuesta = document.getElementById("preguntas-encuesta");
  const preguntasLista = document.getElementById("preguntas-encuesta-list");
  const agregarPregunta = document.getElementById("agregar-pregunta");

  function actualizarPreguntasEncuesta() {
    const activa = encuestaObligatoria.value === "true";
    const preguntas = preguntasLista.querySelectorAll('input[name="preguntas"]');
    preguntasEncuesta.classList.toggle("hidden", !activa);
    agregarPregunta.hidden = preguntas.length >= 5;
  }

  function agregarCampoPregunta() {
    const fila = document.createElement("div");
    fila.className = "pregunta-encuesta-item flex gap-2";

    const input = document.createElement("input");
    input.name = "preguntas";
    input.placeholder = "Pregunta";
    input.autocomplete = "off";
    input.className = "w-full border-width radius-control px-3 py-2";

    const eliminar = document.createElement("button");
    eliminar.type = "button";
    eliminar.className = "eliminar-pregunta text-link type-body-small weight-medium";
    eliminar.setAttribute("aria-label", "Eliminar pregunta");
    eliminar.textContent = "Eliminar";

    fila.append(input, eliminar);
    preguntasLista.appendChild(fila);
  }

  agregarPregunta.addEventListener("click", () => {
    const preguntas = preguntasLista.querySelectorAll('input[name="preguntas"]');
    if (preguntas.length >= 5) return;
    agregarCampoPregunta();
    actualizarPreguntasEncuesta();
  });

  preguntasLista.addEventListener("click", (event) => {
    const eliminar = event.target.closest(".eliminar-pregunta");
    if (!eliminar) return;
    eliminar.closest(".pregunta-encuesta-item").remove();
    actualizarPreguntasEncuesta();
  });

  encuestaObligatoria.addEventListener("change", actualizarPreguntasEncuesta);
  actualizarPreguntasEncuesta();
})();
