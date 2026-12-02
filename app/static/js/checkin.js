(() => {
  const estadoEscaneo = document.getElementById("scan-status");
  let lectorQr = null;
  document.getElementById("start").addEventListener("click", () => {
    if (!window.Html5Qrcode) {
      estadoEscaneo.textContent = "No se pudo cargar el escáner. Usá el código manual.";
      return;
    }
    lectorQr = new Html5Qrcode("reader");
    lectorQr.start(
      { facingMode: "environment" },
      { fps: 10, qrbox: 220 },
      (codigoLeido) => {
        estadoEscaneo.textContent = "Código leído: " + codigoLeido;
        document.getElementById("codigo").value = codigoLeido.trim();
        lectorQr.stop().then(() => document.querySelector("form").submit());
      },
      () => {}
    ).catch(() => {
      estadoEscaneo.textContent = "No se pudo abrir la cámara. Usá el código manual.";
    });
  });
})();
