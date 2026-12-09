// Calculadora "etanol ou gasolina" das páginas de preço por município (Óleo em Números).
(function () {
  var fmt = function (v, c) { return v.toLocaleString("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c }); };
  var num = function (el) { var v = parseFloat(String(el.value).replace(",", ".")); return isFinite(v) && v > 0 ? v : null; };
  document.querySelectorAll(".calc-eg").forEach(function (box) {
    var eta = box.querySelector("[name=eta]"), gas = box.querySelector("[name=gas]"), lim = box.querySelector("[name=lim]");
    var resp = box.querySelector(".eg-resp"), det = box.querySelector(".eg-det");
    function calcula() {
      var e = num(eta), g = num(gas), l = num(lim);
      box.classList.remove("eg-eta", "eg-gas", "eg-empate");
      if (!e || !g || !l) { resp.textContent = "Preencha os dois preços."; det.textContent = ""; return; }
      var r = 100 * e / g, max = g * l / 100;
      var cls, txt;
      if (r < l - 0.5) { cls = "eg-eta"; txt = "Abasteça com etanol"; }
      else if (r > l + 0.5) { cls = "eg-gas"; txt = "Abasteça com gasolina"; }
      else { cls = "eg-empate"; txt = "Tanto faz: empate técnico"; }
      box.classList.add(cls);
      resp.textContent = txt;
      det.innerHTML = "O etanol está a <strong>" + fmt(r, 1) + "%</strong> do preço da gasolina. Com o limite de " + fmt(l, 0) +
        "%, ele compensa até <strong>R$ " + fmt(max, 2) + "</strong> o litro.";
    }
    [eta, gas, lim].forEach(function (el) { el.addEventListener("input", calcula); });
    calcula();
  });
})();
