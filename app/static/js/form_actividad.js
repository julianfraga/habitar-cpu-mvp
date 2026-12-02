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
    locale: flatpickr.l10ns.es
  });

  const selectorFechaFin = flatpickr("#fecha_fin", {
    enableTime: true,
    time_24hr: true,
    minuteIncrement: 15,
    dateFormat: "Y-m-d\\TH:i",
    altInput: true,
    altFormat: "d/m/Y H:i",
    minDate: fechaMinima,
    locale: flatpickr.l10ns.es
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
  let fechaFinAutomatica = false;

  function autocompletarFechaFin() {
    const fechaInicio = selectorFechaInicio.selectedDates[0];
    if (!fechaInicio) return;

    const fechaFin = new Date(fechaInicio.getTime() + 60 * 60 * 1000);
    selectorFechaFin.setDate(fechaFin, false);
    fechaFinAutomatica = true;
  }

  selectorFechaInicio.config.onChange.push(() => {
    if (
      modoFecha.checked &&
      (fechaFinAutomatica || !fechaFinInput.value)
    ) {
      autocompletarFechaFin();
    }
  });
  selectorFechaFin.config.onChange.push(() => {
    fechaFinAutomatica = false;
  });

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
    if (!usaDuracion && (fechaFinAutomatica || !fechaFinInput.value)) {
      autocompletarFechaFin();
    }
  }

  modoDuracion.addEventListener("change", actualizarModoFinalizacion);
  modoFecha.addEventListener("change", actualizarModoFinalizacion);
  actualizarModoFinalizacion();

  const selectorDocentes = document.getElementById("docentes-selector");
  if (selectorDocentes) {
    const camposDocente = [
      document.getElementById("docente-nombre"),
      document.getElementById("docente-apellido"),
      document.getElementById("docente-email")
    ];
    const chipsDocentes = document.getElementById("docentes-chips");
    const sugerenciasDocentes = document.getElementById("docentes-sugerencias");
    const estadoDocentes = document.getElementById("docentes-estado");
    const botonAgregarDocente = document.getElementById("agregar-docente");
    const formularioActividad = selectorDocentes.closest("form");
    let temporizadorBusqueda;
    let solicitudBusqueda;

    function normalizarEmail(email) {
      return email.trim().toLowerCase();
    }

    function normalizarNombre(nombre) {
      return nombre.trim().replace(/\s+/g, " ");
    }

    function ocultarSugerencias() {
      sugerenciasDocentes.classList.add("hidden");
      sugerenciasDocentes.replaceChildren();
      camposDocente.forEach((campo) => campo.setAttribute("aria-expanded", "false"));
    }

    function docenteYaAgregado(id, email) {
      const emailNormalizado = normalizarEmail(email);
      return Array.from(chipsDocentes.querySelectorAll("[data-docente-chip]")).some((chip) =>
        (id && chip.dataset.docenteId === String(id)) ||
        (emailNormalizado && normalizarEmail(chip.dataset.email || "") === emailNormalizado)
      );
    }

    function agregarChipDocente({ id, nombre, apellido, email }) {
      const emailNormalizado = normalizarEmail(email || "");
      if (docenteYaAgregado(id, emailNormalizado)) {
        estadoDocentes.textContent = "Este docente ya está agregado.";
        return false;
      }

      const nombreNormalizado = normalizarNombre(nombre);
      const apellidoNormalizado = normalizarNombre(apellido);
      const chip = document.createElement("div");
      chip.dataset.docenteChip = "";
      chip.dataset.email = emailNormalizado;
      if (id) chip.dataset.docenteId = String(id);
      chip.className = "inline-flex items-center gap-2 px-3 py-1 radius-control surface-muted type-caption";

      const etiqueta = document.createElement("span");
      etiqueta.textContent = `${nombreNormalizado} ${apellidoNormalizado}${emailNormalizado ? ` · ${emailNormalizado}` : ""}`;
      chip.appendChild(etiqueta);

      const camposOcultos = id
        ? [["docentes_ids", id]]
        : [
            ["docentes_nombres", nombreNormalizado],
            ["docentes_apellidos", apellidoNormalizado],
            ["docentes_emails", emailNormalizado]
          ];
      camposOcultos.forEach(([nombreCampo, valor]) => {
        const campo = document.createElement("input");
        campo.type = "hidden";
        campo.name = nombreCampo;
        campo.value = valor;
        chip.appendChild(campo);
      });

      const botonQuitar = document.createElement("button");
      botonQuitar.type = "button";
      botonQuitar.dataset.quitarDocente = "";
      botonQuitar.setAttribute("aria-label", `Quitar ${nombreNormalizado} ${apellidoNormalizado}`);
      botonQuitar.className = "text-link weight-bold";
      botonQuitar.textContent = "×";
      chip.appendChild(botonQuitar);
      chipsDocentes.appendChild(chip);
      return true;
    }

    function limpiarCamposDocente() {
      camposDocente.forEach((campo) => {
        campo.value = "";
        campo.setAttribute("aria-expanded", "false");
      });
      ocultarSugerencias();
    }

    function seleccionarDocente(docente) {
      const agregado = agregarChipDocente(docente);
      ocultarSugerencias();
      if (agregado) {
        limpiarCamposDocente();
        estadoDocentes.textContent = "Docente agregado.";
        camposDocente[0].focus();
      }
    }

    function renderizarSugerencias(docentes) {
      sugerenciasDocentes.replaceChildren();
      const disponibles = docentes.filter((docente) =>
        !docenteYaAgregado(docente.id, docente.email)
      );
      if (disponibles.length === 0) {
        ocultarSugerencias();
        estadoDocentes.textContent = "No hay coincidencias. Completá los datos para agregar un docente nuevo.";
        return;
      }

      disponibles.forEach((docente) => {
        const opcion = document.createElement("li");
        opcion.setAttribute("role", "presentation");
        const boton = document.createElement("button");
        boton.type = "button";
        boton.setAttribute("role", "option");
        boton.className = "w-full text-left px-3 py-2 surface-muted-hover";
        boton.textContent = `${docente.nombre} ${docente.apellido}${docente.email ? ` · ${docente.email}` : ""}`;
        boton.addEventListener("click", () => seleccionarDocente(docente));
        opcion.appendChild(boton);
        sugerenciasDocentes.appendChild(opcion);
      });
      sugerenciasDocentes.classList.remove("hidden");
      camposDocente.forEach((campo) => campo.setAttribute("aria-expanded", "true"));
      estadoDocentes.textContent = "Elegí un docente existente o completá los datos para agregar uno nuevo.";
    }

    async function buscarDocentes(consulta) {
      if (solicitudBusqueda) solicitudBusqueda.abort();
      const controlador = new AbortController();
      solicitudBusqueda = controlador;
      const url = `${selectorDocentes.dataset.searchUrl}?q=${encodeURIComponent(consulta)}`;

      try {
        const respuesta = await fetch(url, {
          headers: { Accept: "application/json" },
          signal: controlador.signal
        });
        if (!respuesta.ok) throw new Error("Error en búsqueda de docentes");
        const datos = await respuesta.json();
        if (solicitudBusqueda !== controlador) return;
        if (!Array.isArray(datos.docentes)) throw new Error("Respuesta inválida en búsqueda de docentes");
        renderizarSugerencias(datos.docentes);
      } catch (error) {
        if (error.name === "AbortError" || solicitudBusqueda !== controlador) return;
        ocultarSugerencias();
        estadoDocentes.textContent = "No se pudieron buscar docentes. Intentá nuevamente.";
      }
    }

    camposDocente.forEach((campo) => {
      campo.addEventListener("input", () => {
        clearTimeout(temporizadorBusqueda);
        if (solicitudBusqueda) solicitudBusqueda.abort();
        const consulta = campo.value.trim();
        if (consulta.length < 2) {
          ocultarSugerencias();
          estadoDocentes.textContent = "";
          return;
        }
        estadoDocentes.textContent = "Buscando docentes...";
        temporizadorBusqueda = setTimeout(() => buscarDocentes(consulta), 250);
      });

      campo.addEventListener("keydown", (event) => {
        if (event.key !== "Enter") return;
        event.preventDefault();
        botonAgregarDocente.click();
      });
    });

    chipsDocentes.addEventListener("click", (event) => {
      const boton = event.target.closest("[data-quitar-docente]");
      if (!boton) return;
      boton.closest("[data-docente-chip]").remove();
      estadoDocentes.textContent = "Docente quitado.";
    });

    botonAgregarDocente.addEventListener("click", () => {
      const [campoNombre, campoApellido, campoEmail] = camposDocente;
      const nombre = normalizarNombre(campoNombre.value);
      const apellido = normalizarNombre(campoApellido.value);
      const email = normalizarEmail(campoEmail.value);
      if (!nombre || !apellido || !email) {
        estadoDocentes.textContent = "Completá nombre, apellido y correo electrónico.";
        return;
      }
      if (
        nombre.length > 120 ||
        apellido.length > 120 ||
        email.length > 120 ||
        !/^[^@\s]+@[^@\s]+$/.test(email)
      ) {
        estadoDocentes.textContent = "Revisá los datos del docente y el formato del correo electrónico.";
        return;
      }
      if (agregarChipDocente({ nombre, apellido, email })) {
        limpiarCamposDocente();
        estadoDocentes.textContent = "Docente agregado. Se guardará al guardar la actividad.";
        campoNombre.focus();
      }
    });

    formularioActividad.addEventListener("submit", (event) => {
      if (camposDocente.some((campo) => campo.value.trim())) {
        event.preventDefault();
        estadoDocentes.textContent = "Completá los datos y agregá el docente, o borrá los campos.";
        camposDocente.find((campo) => campo.value.trim()).focus();
      }
    });
  }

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
