"""Página da Margem Equatorial: junta o informe da ANP (robô), o cadastro de poços e o texto escrito à mão."""
import json
from pathlib import Path

from robo.util import MESES

from .semanal import dia

PALETA = ["#0F4C5C", "#E36414", "#7B2CBF", "#2A9D8F", "#D62828", "#C9A227", "#457B9D", "#8D6B3F", "#6A994E"]
CINZA = "#8A9099"
BACIAS = ["Foz do Amazonas", "Pará-Maranhão", "Barreirinhas", "Ceará", "Potiguar"]


def rotulo_data(iso: str) -> str:
    """'2026-10-20' -> '20/10/2026'; '2026-10' -> 'outubro de 2026'."""
    if len(iso) == 7:
        a, m = iso.split("-")
        return f"{MESES[int(m) - 1].lower()} de {a}"
    return dia(iso)


def noticias_da_margem(noticias: list[dict], limite: int = 12) -> list[dict]:
    return [n for n in noticias if n.get("margem")][:limite]


def blocos_do_mapa(blocos: list[dict] | None) -> dict | None:
    """Cor por operadora (as maiores têm cor própria, as demais ficam em cinza) e o resumo por operadora."""
    if not blocos:
        return None
    por: dict[str, dict] = {}
    for b in blocos:
        o = por.setdefault(b["op"], {"op": b["op"], "blocos": 0, "area": 0.0, "bacias": set()})
        o["blocos"] += 1
        o["area"] += b.get("area") or 0
        o["bacias"].add(b["bacia"])
    ordem = sorted(por.values(), key=lambda o: (-o["blocos"], -o["area"], o["op"]))
    for i, o in enumerate(ordem):
        o["cor"] = PALETA[i] if i < len(PALETA) else CINZA
        o["bacias"] = ", ".join(sorted(o["bacias"]))
    cor = {o["op"]: o["cor"] for o in ordem}
    dados = [{"b": b["b"], "bacia": b["bacia"], "op": b["op"], "c": cor[b["op"]], "rodada": b["rodada"], "area": b["area"],
              "ass": b["assinatura"][:4] if b.get("assinatura") else None, "d": b["descobertas"], "r": b["r"]} for b in blocos]
    return {"operadoras": ordem, "blocos": dados, "n": len(blocos), "area": sum(o["area"] for o in ordem)}


def contexto(dados: Path, manual: Path, sit: dict | None, noticias: list[dict]) -> dict | None:
    if not manual.exists():
        return None
    m = json.loads(manual.read_text("utf-8"))
    arq = dados / "margem.json"
    auto = json.loads(arq.read_text("utf-8")) if arq.exists() else {}
    inf = auto.get("informe")
    cad = auto.get("cadastro_2023") or {}
    nome_poco = {m["morpho"]["poco_anp"]: m["morpho"]["nome"]}

    painel = None
    if inf:
        pocos = [{**p, "nome": nome_poco.get(p["poco"]), "inicio_br": dia(p["inicio"]), "conclusao_br": dia(p["conclusao"]) if p["conclusao"] else None}
                 for p in inf["pocos"] if p["margem"]]
        desc = [{**d, "dia_br": dia(d["dia"]), "nome": nome_poco.get(d["poco"])} for d in inf["descobertas"] if d["margem"]]
        painel = {"posicao": dia(inf["posicao"]) if inf.get("posicao") else None, "referencia": inf.get("referencia"), "url": inf.get("url"),
                  "pocos": pocos, "perfurando": sum(p["em_perfuracao"] for p in pocos),
                  "descobertas": desc, "descobertas_brasil": len(inf["descobertas"]),
                  "perfurando_brasil": sum(p["em_perfuracao"] for p in inf["pocos"]), "blocos": inf.get("blocos_margem")}

    mar = (sit or {}).get("bacias_mar", {})
    bacias = []
    for b in m["bacias"]:
        c = cad.get(b["nome"], {})
        s = mar.get(b["nome"], {})
        bacias.append({**b, "pocos_mar": s.get("total"), "produzindo": (s.get("grupos") or {}).get("Produzindo", 0),
                       "exploratorios": c.get("exploratorios"), "maior_prof": c.get("maior_prof"), "maior_lamina": c.get("maior_lamina"),
                       "ultimo_ano": c.get("ultimo_ano")})
    mapa = blocos_do_mapa(auto.get("blocos"))
    tempo = [{**t, "rotulo": rotulo_data(t["dia"])} for t in reversed(m["linha_do_tempo"])]
    return {"manual": m, "painel": painel, "mapa": mapa, "bacias": bacias, "tempo": tempo, "revisado": dia(m["revisado"]),
            "noticias": noticias_da_margem(noticias), "sit_atualizado": dia(sit["atualizado"]) if sit and sit.get("atualizado") else None}
