"""Margem Equatorial: poços em perfuração e notificações de descoberta, do Informe Mensal de Exploração da ANP.

A Superintendência de Exploração publica todo mês um PDF com os poços exploratórios em perfuração, as
notificações de descoberta do ano, os testes de formação e as declarações de comercialidade. Este módulo
descobre o PDF mais recente, extrai o texto e mostra o que saiu, para o robô de produção ser escrito em cima
do formato real.

Uso:
    python -m robo.margem                     # baixa o informe mais recente e grava dados/processados/margem.json
    python -m robo.precos --margem-informe    # diagnóstico, roda nas Actions (gov.br não abre fora delas)
"""
import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import unquote, urljoin

from . import config
from .baixar import _Links, _get, _sessao
from .util import sem_acento

PAGINA = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/publicacoes/boletins-anp/informe-mensal-de-exploracao"
MESES = ["janeiro", "fevereiro", "marco", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]


def _ordem(url: str):
    """(ano, mês) de um nome como .../2026/marco-26.pdf ou .../2025/outubro.pdf; (0, 0) se não reconhecer."""
    u = unquote(url).lower()
    ano = re.search(r"/(20\d\d)/", u)
    mes = next((i + 1 for i, m in enumerate(MESES) if m in u.rsplit("/", 1)[-1]), 0)
    return (int(ano[1]) if ano else 0, mes)


def informes() -> list[str]:
    p = _Links()
    p.feed(_get(_sessao(), PAGINA, tentativas=3).text)
    links = [re.sub(r"/@@download/file$", "", urljoin(PAGINA, h.strip())) for h in p.links]
    pdfs = sorted({u for u in links if "arquivos-informe-mensal-de-exploracao" in u and u.lower().split("?")[0].endswith(".pdf")}, key=_ordem)
    return [u for u in pdfs if _ordem(u)[0]]     # os de nome sem ano (2024) ficam de fora


def texto_pdf(conteudo: bytes) -> str:
    with tempfile.TemporaryDirectory() as t:
        arq = Path(t) / "informe.pdf"
        arq.write_bytes(conteudo)
        try:
            return subprocess.run(["pdftotext", "-layout", str(arq), "-"], capture_output=True, text=True, check=True).stdout
        except (FileNotFoundError, subprocess.CalledProcessError) as e:
            print(f"pdftotext indisponível ({e!r}); usando pypdf")
            from pypdf import PdfReader
            return "\n".join((p.extract_text() or "") for p in PdfReader(str(arq)).pages)


def diagnostico() -> None:
    import traceback
    try:
        _diagnostico()
    except Exception:
        traceback.print_exc()
        print("::warning::diagnóstico da Margem falhou")


def _diagnostico() -> None:
    pdfs = informes()
    print(f"{len(pdfs)} informes na página:")
    for u in pdfs:
        print("  ", unquote(u).rsplit("arquivos-informe-mensal-de-exploracao/", 1)[-1], _ordem(u))
    for u in pdfs[-2:]:
        print(f"\n===== {unquote(u).rsplit('/', 2)[-2]}/{unquote(u).rsplit('/', 1)[-1]}")
        txt = texto_pdf(_get(_sessao(), u, tentativas=3).content)
        print(f"{len(txt)} caracteres")
        print(txt[:7000])
        for chave in ("FZA", "Foz do Amazonas", "Morpho", "Pará-Maranhão", "Barreirinhas", "Potiguar", "Ceará"):
            n = len(re.findall(chave, txt))
            if n:
                print(f"  [{chave}] aparece {n}x")


# ---------------- leitura do informe ----------------

BACIAS = ["Foz do Amazonas", "Pará-Maranhão", "Barreirinhas", "Ceará", "Potiguar", "Pernambuco-Paraíba", "Alagoas", "Sergipe",
          "Camamu-Almada", "Camamu", "Almada", "Jequitinhonha", "Cumuruxatiba", "Mucuri", "Espírito Santo", "Campos", "Santos", "Pelotas",
          "Amazonas", "Solimões", "Parnaíba", "Recôncavo", "Tucano", "Paraná", "São Francisco", "Parecis", "Araripe", "Rio do Peixe",
          "Sergipe-Alagoas", "Jacuípe", "Tacutu", "Pará - Maranhão"]
MARGEM_EQUATORIAL = {"Foz do Amazonas", "Pará-Maranhão", "Pará - Maranhão", "Barreirinhas", "Ceará", "Potiguar"}
_BACIA = "|".join(re.escape(b) for b in sorted(BACIAS, key=len, reverse=True))
_POCO = r"(?P<poco>\d-[A-Z0-9]+-[A-Z0-9-]+)"
LINHA_DESCOBERTA = re.compile(rf"^{_POCO}\s+(?P<data>\d\d/\d\d/\d{{4}})\s+(?P<bloco>.+?)\s+(?P<bacia>{_BACIA})\s+(?P<operadora>.+?)\s+(?P<fluido>Petróleo|Gás[\w ]*|Óleo[\w ]*)\s*$")
LINHA_PERFURACAO = re.compile(rf"^{_POCO}\s+(?P<inicio>\d\d/\d\d/\d{{4}})\s+(?:(?P<status>Em perfuração|\d\d/\d\d/\d{{4}}\*?)\s+)?(?P<bacia>{_BACIA})\s+(?P<operadora>.+?)\s*$")


def _dia(br: str) -> str:
    d, m, a = br.strip("*").split("/")
    return f"{a}-{m}-{d}"


def ler_informe(txt: str) -> dict:
    """Texto do PDF -> poços com atividade no ano, notificações de descoberta e o resumo da Margem Equatorial."""
    ref = re.search(r"(Janeiro|Fevereiro|Março|Abril|Maio|Junho|Julho|Agosto|Setembro|Outubro|Novembro|Dezembro) de (20\d\d)", txt)
    corte = re.search(r"\((\d\d/\d\d/20\d\d)\)", txt)
    secao = None
    descobertas, pocos = [], []
    for linha in (l.strip() for l in txt.splitlines()):
        if linha.startswith("Poço ANP"):
            secao = "descoberta" if "Data da Descoberta" in linha else "perfuracao" if "Início da perfuração" in linha else None
            continue
        if secao == "descoberta" and (m := LINHA_DESCOBERTA.match(linha)):
            descobertas.append({"poco": m["poco"], "dia": _dia(m["data"]), "bloco": m["bloco"].strip(), "bacia": m["bacia"],
                                "operadora": m["operadora"].strip(), "fluido": m["fluido"].strip(), "margem": m["bacia"] in MARGEM_EQUATORIAL})
        elif secao == "perfuracao" and (m := LINHA_PERFURACAO.match(linha)):
            st = m["status"] or ""
            pocos.append({"poco": m["poco"], "inicio": _dia(m["inicio"]), "em_perfuracao": st == "Em perfuração",
                          "conclusao": _dia(st) if st and st != "Em perfuração" else None, "bacia": m["bacia"],
                          "operadora": m["operadora"].strip(), "margem": m["bacia"] in MARGEM_EQUATORIAL})
    me = re.search(r"Margem Equatorial\s*:\s*(\d+)\s+blocos sob contrato.{0,200}?([\d.,]+)\s*mil\s*km.{0,200}?([\d.,]+)\s*%", txt, re.S)
    mes = {"janeiro": 1, "fevereiro": 2, "março": 3, "abril": 4, "maio": 5, "junho": 6, "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12}
    posicao = _dia(corte[1]) if corte else None
    referencia = f"{ref[2]}-{mes[ref[1].lower()]:02d}" if ref else (posicao[:7] if posicao else None)   # o PDF real traz só a data de corte
    return {"referencia": referencia, "posicao": posicao,
            "pocos": pocos, "descobertas": descobertas,
            "blocos_margem": ({"blocos": int(me[1]), "area_mil_km2": float(me[2].replace(",", ".")), "pct_area": float(me[3].replace(",", "."))} if me else None)}


def cadastro_bacias(zip_path: Path) -> dict:
    """Poços no mar das bacias da Margem no cadastro de poços da ANP (shapefile): quantos, o mais fundo e a maior lâmina d'água."""
    from .mapa import _ler
    r = _ler(zip_path)
    cols = [f[0] for f in r.fields[1:]]
    por = {}
    for rec in r.iterRecords():
        d = dict(zip(cols, rec))
        bacia = str(d.get("BACIA") or "").strip()
        if bacia not in MARGEM_EQUATORIAL or not str(d.get("TERRA_MAR") or "").upper().startswith("M"):
            continue
        b = por.setdefault(bacia.replace(" - ", "-"), {"pocos": 0, "exploratorios": 0, "maior_prof": None, "maior_lamina": 0.0, "ultimo_ano": None})
        b["pocos"] += 1
        b["exploratorios"] += int(str(d.get("TIPO") or "").lower().startswith("explor") or str(d.get("CATEGORIA") or "") in ("Pioneiro", "Extensão", "Pioneiro Adjacente", "Estratigráfico"))
        try:
            prof = float(d.get("PROF_SOND"))
        except (TypeError, ValueError):
            prof = 0
        try:
            lam = float(d.get("LAMINA_DAG"))
        except (TypeError, ValueError):
            lam = 0
        b["maior_lamina"] = max(b["maior_lamina"], lam)
        if prof and (b["maior_prof"] is None or prof > b["maior_prof"]["profundidade"]):
            b["maior_prof"] = {"poco": str(d.get("POCO")).strip(), "operador": str(d.get("OPERADOR") or "").strip(), "profundidade": prof, "lamina": lam}
        m = re.search(r"/(\d{4})", str(d.get("INICIO") or ""))
        if m and (b["ultimo_ano"] is None or int(m[1]) > b["ultimo_ano"]):
            b["ultimo_ano"] = int(m[1])
    return por


def processar(pdf: bytes | None, zip_pocos: Path | None, saida: Path | None = None, zip_blocos: Path | None = None) -> dict:
    r = {"informe": ler_informe(texto_pdf(pdf)) if pdf else None,
         "cadastro_2023": cadastro_bacias(zip_pocos) if zip_pocos and zip_pocos.exists() else None,
         "blocos": blocos(zip_blocos) if zip_blocos and zip_blocos.exists() else None}
    if saida:
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return r


def main(argv=None) -> int:
    argparse.ArgumentParser().parse_args(argv)
    pdf, url = None, None
    try:
        url = informes()[-1]
        pdf = _get(_sessao(), url, tentativas=3).content
    except Exception as e:  # noqa: BLE001 - a página sai sem o painel da ANP
        print(f"::warning::Informe de Exploração: {str(e)[:150]}")
    zip_blocos = None
    try:
        zip_blocos = baixar_blocos()
    except Exception as e:  # noqa: BLE001 - a página sai sem o mapa dos blocos
        print(f"::warning::Blocos exploratórios da ANP: {str(e)[:150]}")
    r = processar(pdf, config.DADOS / "geo" / "pocos.zip", config.PROCESSADOS / "margem.json", zip_blocos)
    inf = r["informe"]
    if inf:
        inf["url"] = url
        (config.PROCESSADOS / "margem.json").write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), "utf-8")
        print(f"Margem Equatorial: informe de {inf['referencia']} (posição {inf['posicao']}), {len(inf['pocos'])} poços com atividade, "
              f"{len(inf['descobertas'])} notificações de descoberta, {sum(p['margem'] for p in inf['pocos'])} poços da Margem")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ---------------- blocos sob contrato ----------------

SUFIXOS = re.compile(r"\s+(ltda\.?|s\.?\s?a\.?|s/a|do brasil)\s*$", re.I)


def operadora_curta(nome: str) -> str:
    """'Petróleo Brasileiro S.A.' -> 'Petrobras'; tira Ltda., S.A. e afins do fim do nome."""
    n = str(nome or "").strip()
    if sem_acento(n).casefold().startswith("petroleo brasileiro"):
        return "Petrobras"
    for _ in range(3):
        n = SUFIXOS.sub("", n).strip(" ,")
    return n or "Não informada"


def blocos(zip_path: Path) -> list[dict]:
    """Blocos exploratórios sob contrato das bacias da Margem Equatorial (shapefile da ANP): limites simplificados e operadora."""
    from .mapa import _anel, _area, _ler
    r = _ler(zip_path)
    cols = [f[0] for f in r.fields[1:]]
    saida, contagem = [], {}
    for sh, rec in zip(r.iterShapes(), r.iterRecords()):
        d = dict(zip(cols, rec))
        bacia = str(d.get("NOM_BACIA") or "").strip().replace(" - ", "-")
        if bacia not in MARGEM_EQUATORIAL and bacia.replace("-", " - ") not in MARGEM_EQUATORIAL:
            continue
        amb = str(d.get("AMBIENTE") or "").strip().upper()[:1]
        contagem[(bacia, amb)] = contagem.get((bacia, amb), 0) + 1
        if amb != "M":
            continue
        pts, partes = sh.points, list(sh.parts) + [len(sh.points)]
        aneis = [pts[partes[i]:partes[i + 1]] for i in range(len(partes) - 1)]
        externos = [a for a in aneis if len(a) > 3 and _area(a) < 0] or aneis
        rings = [x for x in (_anel(a, 0.003) for a in externos) if x]
        if not rings:
            continue
        ass = re.match(r"(\d\d)-(\d\d)-(\d{4})", str(d.get("DAT_ASSINA") or ""))
        try:
            area = float(d.get("AREA_TOTAL"))
        except (TypeError, ValueError):
            area = None
        saida.append({"b": str(d.get("NOM_BLOCO") or d.get("COD_BLOCO") or "").strip(), "bacia": bacia,
                      "op": operadora_curta(d.get("OPERADOR_C")), "rodada": str(d.get("RODADA") or "").strip(),
                      "assinatura": f"{ass[3]}-{ass[2]}-{ass[1]}" if ass else None, "area": area,
                      "descobertas": int(d.get("NUM_DESCOB") or 0), "r": rings})
    print("Blocos da Margem por bacia e ambiente:", {f"{b}/{a}": n for (b, a), n in sorted(contagem.items())}, "| no mapa:", len(saida))
    return sorted(saida, key=lambda x: (x["bacia"], x["b"]))


def baixar_blocos() -> Path | None:
    s = _sessao()
    p = _Links()
    p.feed(_get(s, PAGINA_GEO, tentativas=3).text)
    links = [re.sub(r"/@@download/file$", "", urljoin(PAGINA_GEO, h.strip())) for h in p.links]
    url = next((u for u in links if re.search(r"blocos-exploratorios\.zip$", unquote(u), re.I)), None)
    if not url:
        raise RuntimeError("Shapefile de blocos exploratórios não encontrado na página da ANP")
    destino = config.DADOS / "geo" / "blocos.zip"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(_get(s, url, tentativas=3).content)
    return destino


PAGINA_GEO = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/dados-georreferenciados-das-bacias-sedimentares-brasileiras"
PAGINA_CONTRATOS = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/gestao-contratos-exploracao-producao-dados-e-p"


# ---------------- blocos sob contrato (diagnóstico) ----------------

def diagnostico_blocos():
    """Lista os arquivos de blocos da ANP e mostra os campos do shapefile de blocos sob contrato."""
    import traceback
    s = _sessao()
    for nome, pagina in (("georreferenciados", PAGINA_GEO), ("gestão de contratos", PAGINA_CONTRATOS)):
        try:
            p = _Links()
            p.feed(_get(s, pagina, tentativas=3).text)
            links = sorted({re.sub(r"/@@download/file$", "", urljoin(pagina, h.strip())) for h in p.links})
            print(f"\n== {nome}: {len(links)} links; os de blocos/zip/csv:")
            for u in links:
                if re.search(r"bloco|concession|operadora|\.zip|\.csv", unquote(u), re.I) and "metadado" not in u.lower():
                    print("  ", u)
        except Exception:  # noqa: BLE001
            print(f"erro em {pagina}:\n{traceback.format_exc()}")
    try:
        p = _Links()
        p.feed(_get(s, PAGINA_GEO, tentativas=3).text)
        zips = [re.sub(r"/@@download/file$", "", urljoin(PAGINA_GEO, h.strip())) for h in p.links]
        alvo = next(u for u in zips if re.search(r"blocos-exploratorios\.zip$", unquote(u), re.I))
        print("\nBaixando", alvo)
        arq = Path(tempfile.mkdtemp()) / "blocos.zip"
        arq.write_bytes(_get(s, alvo, tentativas=3).content)
        from .mapa import _ler
        print("\nblocos():", [(b["b"], b["op"]) for b in blocos(arq)][:60])
        r = _ler(arq)
        cols = [f[0] for f in r.fields[1:]]
        print("campos:", cols, "| registros:", len(r), "| tipo:", r.shapeTypeName)
        for i, rec in enumerate(r.iterRecords()):
            d = dict(zip(cols, rec))
            if i < 3 or "FOZ" in str(d).upper():
                print(d)
            if i > 4000:
                break
    except Exception:  # noqa: BLE001
        print("erro no shapefile:\n" + traceback.format_exc())
