(() => {
  const conteudo = document.querySelector("#listing-content");
  if (!conteudo) return;

  let requisicaoAtiva;

  async function navegar(url, adicionarHistorico) {
    if (requisicaoAtiva) requisicaoAtiva.abort();
    const controlador = new AbortController();
    requisicaoAtiva = controlador;
    conteudo.setAttribute("aria-busy", "true");

    try {
      const resposta = await fetch(url, {
        headers: { "X-Requested-With": "XMLHttpRequest" },
        signal: controlador.signal,
      });

      if (resposta.redirected) {
        window.location.assign(resposta.url);
        return;
      }
      if (!resposta.ok) {
        throw new Error(`Falha ao carregar solicitações (${resposta.status}).`);
      }

      conteudo.innerHTML = await resposta.text();
      if (adicionarHistorico) window.history.pushState({}, "", url);
    } catch (erro) {
      if (erro.name === "AbortError") return;
      console.error(erro);
      const aviso = document.createElement("p");
      aviso.setAttribute("role", "alert");
      aviso.className = "load-error";
      aviso.textContent = "Não foi possível atualizar a lista. Recarregue a página para tentar novamente.";
      conteudo.prepend(aviso);
    } finally {
      if (requisicaoAtiva === controlador) {
        requisicaoAtiva = undefined;
        conteudo.setAttribute("aria-busy", "false");
      }
    }
  }

  conteudo.addEventListener("click", (evento) => {
    const link = evento.target.closest("a[data-dynamic-link]");
    if (
      !link
      || evento.defaultPrevented
      || evento.button !== 0
      || evento.metaKey
      || evento.ctrlKey
      || evento.shiftKey
      || evento.altKey
    ) {
      return;
    }

    evento.preventDefault();
    navegar(link.href, true);
  });

  window.addEventListener("popstate", () => {
    navegar(window.location.href, false);
  });
})();
