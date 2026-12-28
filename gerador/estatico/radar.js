/* Radar do Município: envio da lista de espera sem sair da página. O cadastro só conta quando o envio dá certo. */
(function () {
  if (!window.fetch) return;
  document.querySelectorAll(".radar-form").forEach(function (f) {
    if (f.dataset.pronto) return;
    f.dataset.pronto = "1";
    var msg = f.querySelector(".sug-msg"), b = f.querySelector("button");
    f.addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (f.elements._honey.value) return;
      b.disabled = true; msg.textContent = "Enviando…";
      var d = {}; new FormData(f).forEach(function (v, k) { d[k] = v; });
      fetch(f.dataset.ajax, {method: "POST", headers: {"Content-Type": "application/json", "Accept": "application/json"}, body: JSON.stringify(d)})
        .then(function (x) { return x.json(); })
        .then(function (j) {
          if (!j || (j.success !== true && j.success !== "true")) throw new Error("falhou");
          try { if (window.goatcounter && window.goatcounter.count) window.goatcounter.count({ path: f.dataset.evento, title: "Radar: entrou na lista", event: true }); } catch (e) { /* contador é opcional */ }
          var p = document.createElement("p"); p.className = "radar-ok"; p.tabIndex = -1; p.setAttribute("role", "status");
          p.textContent = "Pronto, você está na lista. Escrevemos quando houver novidade do Radar.";
          f.parentNode.replaceChild(p, f); p.focus();
        })
        .catch(function () { b.disabled = false; msg.textContent = "Não foi possível enviar agora. Tente de novo em instantes."; });
    });
  });
})();
