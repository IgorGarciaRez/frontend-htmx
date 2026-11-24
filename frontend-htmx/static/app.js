// Tratamento de erros e avisos no navegador.
(function () {
  "use strict";

  function toast(tipo, msg) {
    const el = document.createElement("div");
    el.className = "toast " + tipo;
    el.textContent = msg;
    document.getElementById("toasts").appendChild(el);
    setTimeout(() => el.remove(), 6000);
  }
  window.toast = toast;

  // Avisos enviados pelo servidor no cabeçalho HX-Trigger.
  document.body.addEventListener("toast", (e) => toast(e.detail.tipo, e.detail.msg));

  // Exibe respostas 4xx/5xx marcadas com X-Amigavel.
  document.addEventListener("htmx:beforeSwap", (e) => {
    const xhr = e.detail.xhr;
    if (xhr.status >= 400 && xhr.getResponseHeader("X-Amigavel")) {
      e.detail.shouldSwap = true;
      e.detail.isError = false;
    }
  });

  // Erro não tratado pelo servidor.
  document.addEventListener("htmx:responseError", (e) => {
    toast("erro", "O servidor respondeu com erro (" + e.detail.xhr.status + "). Tente novamente.");
  });

  // Falha de conexão com o servidor do front-end.
  document.addEventListener("htmx:sendError", (e) => {
    const indicador = document.getElementById("indicador-api");
    if (indicador && indicador.contains(e.detail.elt)) {
      indicador.innerHTML = '<span class="api off">● Sistema offline</span>';
      return; // O indicador consulta a cada 10 s.
    }
    toast("erro", "Sem conexão com o servidor. Verifique se ele está em execução e tente novamente.");
  });

  document.addEventListener("htmx:timeout", () => toast("erro", "A operação demorou demais. Tente novamente."));
  ["htmx:swapError", "htmx:targetError", "htmx:onLoadError"].forEach((ev) =>
    document.addEventListener(ev, () => toast("erro", "Não foi possível atualizar a tela. Recarregue a página (F5)."))
  );

  // Erro de validação (422): foco no primeiro campo com erro.
  document.addEventListener("htmx:afterRequest", (e) => {
    if (!e.detail.xhr || e.detail.xhr.status !== 422) return;
    const erro = document.querySelector("small.erro:not(:empty)");
    const campo = erro && erro.closest(".campo") && erro.closest(".campo").querySelector("input, select, textarea");
    if (campo) campo.focus();
    else document.getElementById("erro-geral")?.scrollIntoView({ behavior: "smooth", block: "center" });
  });

  // Indicador de carregamento nos botões de envio.
  document.addEventListener("htmx:beforeRequest", (e) =>
    e.detail.elt.querySelectorAll?.("button[type=submit]").forEach((b) => b.setAttribute("aria-busy", "true"))
  );
  document.addEventListener("htmx:afterRequest", (e) =>
    e.detail.elt.querySelectorAll?.("[aria-busy]").forEach((b) => b.removeAttribute("aria-busy"))
  );

  // Validação da extensão e do tamanho do PDF antes do envio.
  document.addEventListener("change", (e) => {
    const input = e.target;
    if (!input.matches || !input.matches("input[type=file][data-max-mb]")) return;
    const arq = input.files[0];
    const max = Number(input.dataset.maxMb);
    let msg = "";
    if (arq && !/\.pdf$/i.test(arq.name)) msg = "Selecione um arquivo .pdf.";
    else if (arq && arq.size > max * 1024 * 1024)
      msg = "O arquivo tem " + (arq.size / 1048576).toFixed(1) + " MB; o limite é " + max + " MB.";
    input.setCustomValidity(msg);
    if (msg) input.reportValidity();
  });

  // Inicialização do conteúdo carregado.
  htmx.onLoad((el) => {
    if (!el.querySelectorAll) return;
    el.querySelectorAll(".toast").forEach((t) => setTimeout(() => t.remove(), 6000));
    const modais = el.matches("dialog.modal") ? [el] : el.querySelectorAll("dialog.modal");
    modais.forEach((d) => {
      d.addEventListener("close", () => d.remove());
      if (!d.open) d.showModal();
    });
    el.querySelectorAll("canvas[data-grafico]").forEach(desenhar);
  });

  // Gráficos do dashboard
  const COR = "#257de0", TEXTO = "#666666", GRADE = "#eeeeee";

  function desenhar(canvas) {
    try {
      if (!window.Chart) throw new Error("Chart.js não carregou");
      const g = JSON.parse(canvas.dataset.grafico);
      const horizontal = canvas.dataset.orientacao === "h";
      new Chart(canvas, {
        type: "bar",
        data: {
          labels: g.labels,
          datasets: [{ label: "TCCs", data: g.valores, backgroundColor: COR, hoverBackgroundColor: "#1b64be",
            borderRadius: 4, borderSkipped: "start", maxBarThickness: 18 }],
        },
        options: {
          indexAxis: horizontal ? "y" : "x",
          maintainAspectRatio: false,
          animation: { duration: 300 },
          plugins: { legend: { display: false }, tooltip: { displayColors: false } },
          scales: {
            x: { grid: { display: !horizontal ? false : true, color: GRADE }, border: { display: false },
              ticks: { color: TEXTO, precision: 0 } },
            y: { grid: { display: horizontal ? false : true, color: GRADE }, border: { display: false },
              ticks: { color: TEXTO, precision: 0, autoSkip: false,
                callback(v) { const l = this.getLabelForValue(v); return horizontal && l.length > 34 ? l.slice(0, 33) + "…" : l; } } },
          },
          onHover: (ev, els) => { ev.native.target.style.cursor = els.length && g.links ? "pointer" : "default"; },
          onClick: (ev, els) => { if (els.length && g.links) window.location.href = g.links[els[0].index]; },
        },
      });
    } catch (err) {
      console.error(err);
      const p = document.createElement("p");
      p.className = "vazio";
      p.textContent = "Não foi possível desenhar este gráfico. Os dados estão na tabela abaixo.";
      canvas.parentElement.replaceWith(p);
    }
  }
})();
