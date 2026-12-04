(() => {
  const chartScroll = document.querySelector(".chart-scroll");
  if (!chartScroll) return;

  let colunaAtiva;

  function posicionarTooltip() {
    if (!colunaAtiva) return;

    const tooltip = colunaAtiva.querySelector(".chart-tooltip");
    if (!tooltip) return;

    const coluna = colunaAtiva.getBoundingClientRect();
    const tamanhoTooltip = tooltip.getBoundingClientRect();
    const margem = 8;
    const largura = Math.min(
      tamanhoTooltip.width,
      window.innerWidth - margem * 2,
    );
    const esquerda = Math.max(
      margem,
      Math.min(
        coluna.left + coluna.width / 2 - largura / 2,
        window.innerWidth - margem - largura,
      ),
    );

    tooltip.style.position = "fixed";
    tooltip.style.top = `${Math.max(margem, coluna.top - tamanhoTooltip.height - margem)}px`;
    tooltip.style.right = "auto";
    tooltip.style.bottom = "auto";
    tooltip.style.left = `${esquerda}px`;
    tooltip.style.transform = "none";
    tooltip.style.width = `${largura}px`;
  }

  function encontrarColuna(evento) {
    const coluna = evento.target.closest(".chart-column");
    return coluna && chartScroll.contains(coluna) ? coluna : null;
  }

  chartScroll.addEventListener("pointerover", (evento) => {
    colunaAtiva = encontrarColuna(evento);
    posicionarTooltip();
  });

  chartScroll.addEventListener("focusin", (evento) => {
    colunaAtiva = encontrarColuna(evento);
    posicionarTooltip();
  });

  chartScroll.addEventListener("pointerout", (evento) => {
    const coluna = encontrarColuna(evento);
    if (coluna && !coluna.contains(evento.relatedTarget)) {
      colunaAtiva = null;
    }
  });

  chartScroll.addEventListener("focusout", (evento) => {
    const coluna = encontrarColuna(evento);
    if (
      coluna
      && !coluna.contains(evento.relatedTarget)
      && !coluna.matches(":hover")
    ) {
      colunaAtiva = null;
    }
  });

  chartScroll.addEventListener("scroll", posicionarTooltip, { passive: true });
  window.addEventListener("resize", posicionarTooltip);
  window.addEventListener("scroll", posicionarTooltip, true);
})();
