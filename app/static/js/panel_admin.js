(() => {
  document.querySelectorAll("[data-tooltip]").forEach((trigger) => {
    let tooltip;

    trigger.addEventListener("mouseenter", () => {
      tooltip = document.createElement("div");
      tooltip.setAttribute("role", "tooltip");
      tooltip.textContent = trigger.dataset.tooltip;
      tooltip.className = "fixed z-50 w-64 radius-control surface-navigation px-3 py-2 text-align-center type-caption weight-medium text-on-contrast elevation-floating";
      document.body.appendChild(tooltip);

      const triggerBox = trigger.getBoundingClientRect();
      const tooltipBox = tooltip.getBoundingClientRect();
      tooltip.style.left = `${triggerBox.left + triggerBox.width / 2}px`;
      tooltip.style.top = `${Math.max(8, triggerBox.top - tooltipBox.height - 8)}px`;
      tooltip.style.transform = "translateX(-50%)";
    });

    trigger.addEventListener("mouseleave", () => {
      tooltip?.remove();
      tooltip = null;
    });
  });
})();
