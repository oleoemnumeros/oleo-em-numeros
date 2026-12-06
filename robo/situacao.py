"""Situação dos poços (ANP): quantos poços há em cada situação, no mar e em terra, por estado.

A ANP publica, todo mês, a situação atual de cada poço (Resolução ANP 699/2017): produzindo, fechado,
arrasado, abandonado permanente ou temporariamente etc., com a data de referência da situação.
Arquivo: informacoes-sobre-pocos/situacao-pocos-<ano inicial>-<ano final>.csv, na página de fase de
desenvolvimento e produção. Resultado: dados/processados/situacao.json, que o gerador do site lê.

Uso:
    python -m robo.situacao                 # baixa, processa e grava situacao.json
    python -m robo.situacao --sem-baixar    # usa o arquivo já baixado em dados/situacao
    python -m robo.situacao --descobrir     # diagnóstico: lista os arquivos da página da ANP
"""
import argparse
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urljoin

import pandas as pd

from . import config
from .baixar import _Links, _get, _sessao
from .util import nome_bonito, sem_acento

PAGINA = "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/fase-de-desenvolvimento-e-producao"
ARQUIVO = re.compile(r"informacoes-sobre-pocos/situacao-pocos[^/]*\.csv$", re.I)
PASTA = config.DADOS / "situacao"

# situação do arquivo da ANP -> grupo mostrado no site
GRUPOS = [
    ("Produzindo", ("PRODUZINDO", "PRODUZINDO E INJETANDO")),
    ("Injetando ou captando água", ("INJETANDO", "CEDIDO PARA A CAPTAÇÃO DE ÁGUA", "OPERANDO PARA CAPTAÇÃO DE ÁGUA", "OPERANDO PARA DESCARTE")),
    ("Fechado", ("FECHADO",)),
    ("Abandono temporário", ("ABANDONADO TEMPORARIAMENTE COM MONITORAMENTO", "ABANDONADO TEMPORARIAMENTE SEM MONITORAMENTO")),
    ("Abandono permanente", ("ABANDONADO PERMANENTEMENTE",)),
    ("Aguardando arrasamento", ("ABANDONADO AGUARDANDO ABANDONO DEFINITIVO/ARRASAMENTO",)),
    ("Arrasado", ("ARRASADO",)),
    ("Devolvido à ANP", ("DEVOLVIDO",)),
]
NOMES_GRUPOS = [g for g, _ in GRUPOS] + ["Outras situações"]
_DE_PARA = {s: g for g, ss in GRUPOS for s in ss}


def grupo_de(situacao) -> str:
    return _DE_PARA.get(str(situacao).strip().upper(), "Outras situações")


def baixar(destino: Path = PASTA) -> Path:
    s = _sessao()
    p = _Links()
    p.feed(_get(s, PAGINA, tentativas=3).text)
    links = [re.sub(r"/@@download/file$", "", urljoin(PAGINA, h.strip())) for h in p.links]
    achados = [u for u in links if ARQUIVO.search(unquote(u))]
    if not achados:
        raise RuntimeError("Não achei o arquivo de situação dos poços na página da ANP")
    url = sorted(achados)[-1]
    destino.mkdir(parents=True, exist_ok=True)
    arq = destino / "situacao-pocos.csv"
    arq.write_bytes(_get(s, url, tentativas=3).content)
    print(f"Situação dos poços: {unquote(url).rsplit('/', 1)[-1]}, {arq.stat().st_size / 1e6:.1f} MB")
    return arq


def _col(d: pd.DataFrame, parte: str) -> str:
    return next(c for c in d.columns if parte in sem_acento(c).lower())


def processar(csv: Path, saida: Path | None = None) -> dict:
    d = pd.read_csv(csv, sep=",", dtype=str, encoding="utf-8-sig", on_bad_lines="skip").apply(lambda c: c.str.strip())
    c_sit, c_amb, c_uf = _col(d, "situacao_do_poco"), _col(d, "ambiente"), _col(d, "estado")
    c_ref, c_atu = _col(d, "data_de_referencia_situacao"), _col(d, "data_atualizacao_da_situacao")
    d = d[d[c_sit].fillna("") != ""].copy()
    d["sit"] = d[c_sit].str.upper()
    d["grupo"] = d["sit"].map(grupo_de)
    d["amb"] = d[c_amb].str.upper().map({"TERRA": "terra", "MAR": "mar"})
    d = d.dropna(subset=["amb"])
    d["ref"] = pd.to_datetime(d[c_ref], format="%d/%m/%Y", errors="coerce")
    atualizado = pd.to_datetime(d[c_atu], format="%d/%m/%Y", errors="coerce").max()

    def contagem(x):
        return {"total": int(len(x)), "terra": int((x["amb"] == "terra").sum()), "mar": int((x["amb"] == "mar").sum())}
    por_situacao = [{"situacao": nome_bonito(s) if s else s, "grupo": g, **contagem(x)}
                    for (s, g), x in d.groupby(["sit", "grupo"])]
    por_situacao.sort(key=lambda r: -r["total"])
    por_grupo = {g: contagem(d[d["grupo"] == g]) for g in NOMES_GRUPOS if (d["grupo"] == g).any()}
    por_estado = []
    for uf, x in d.groupby(c_uf):
        if not isinstance(uf, str) or not uf:
            continue
        por_estado.append({"estado": nome_bonito(uf), **contagem(x),
                           "grupos": {g: int((x["grupo"] == g).sum()) for g in NOMES_GRUPOS if (x["grupo"] == g).any()}})
    por_estado.sort(key=lambda r: -r["total"])
    # bacias da Margem Equatorial, só no mar: quantos poços e em que situação estão
    d["b"] = d[_col(d, "bacia")].map(lambda x: sem_acento(str(x)).upper().replace(" - ", "-").replace(" ", ""))
    chaves = {"FOZDOAMAZONAS": "Foz do Amazonas", "PARA-MARANHAO": "Pará-Maranhão", "BARREIRINHAS": "Barreirinhas",
              "CEARA": "Ceará", "POTIGUAR": "Potiguar"}
    bacias_mar = {}
    for k, nome in chaves.items():
        x = d[(d["b"] == k) & (d["amb"] == "mar")]
        bacias_mar[nome] = {"total": int(len(x)), "grupos": {g: int((x["grupo"] == g).sum()) for g in NOMES_GRUPOS if (x["grupo"] == g).any()}}
    arr = d[d["grupo"] == "Arrasado"]
    por_ano = arr.groupby(arr["ref"].dt.year).size()
    r = {"atualizado": atualizado.strftime("%Y-%m-%d") if pd.notna(atualizado) else None, "total": int(len(d)),
         "grupos": por_grupo, "situacoes": por_situacao, "estados": por_estado,
         "bacias_mar": bacias_mar,
         "arrasados_por_ano": {int(a): int(n) for a, n in por_ano.items()},
         "arrasados_por_ano_mar": {int(a): int(n) for a, n in arr[arr["amb"] == "mar"].groupby(arr["ref"].dt.year).size().items()},
         "ref_mais_comuns": {k: int(v) for k, v in arr[c_ref].value_counts().head(8).items()}}
    if saida:
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return r


def margem_equatorial(csv: Path) -> None:
    """Diagnóstico: poços (só mar) das bacias da Margem Equatorial no arquivo da ANP."""
    d = pd.read_csv(csv, sep=",", dtype=str, encoding="utf-8-sig", on_bad_lines="skip").apply(lambda c: c.str.strip())
    c_bacia, c_amb = _col(d, "bacia"), _col(d, "ambiente")
    d["b"] = d[c_bacia].map(lambda x: sem_acento(str(x)).upper())
    mar = d[d[c_amb].str.upper() == "MAR"]
    print("\nPoços no mar por bacia (arquivo da ANP):", mar["b"].value_counts().head(25).to_dict())
    alvo = mar[mar["b"].str.contains("FOZ|PARA|BARREIRINHAS|CEARA|MARANHAO", regex=True)]
    print(f"Margem Equatorial (Foz, Pará-Maranhão, Barreirinhas, Ceará): {len(alvo)} poços no mar")
    for b, x in alvo.groupby("b"):
        print(f"\n== {b}: {len(x)} poços; situações: {x[_col(d, 'situacao_do_poco')].value_counts().to_dict()}")
        cols = [c for c in d.columns if any(k in sem_acento(c).lower() for k in ("nome_poco", "campo", "operador", "data_inicio_perfuracao", "data_termino", "situacao_do_poco", "latitude", "longitude", "estado"))]
        recente = x.assign(_d=pd.to_datetime(x[_col(d, "data_inicio_perfuracao")], format="%d/%m/%Y", errors="coerce")).sort_values("_d", ascending=False)
        print(recente[cols].head(40).to_string(index=False, max_colwidth=28))
    pot = mar[mar["b"].str.contains("POTIGUAR")]
    print(f"\nPotiguar (mar): {len(pot)} poços; produzindo: {int((pot[_col(d, 'situacao_do_poco')].str.upper() == 'PRODUZINDO').sum())}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sem-baixar", action="store_true")
    ap.add_argument("--descobrir", action="store_true")
    ap.add_argument("--margem", action="store_true", help="diagnóstico: poços das bacias da Margem Equatorial")
    ap.add_argument("--resumo", action="store_true", help="imprime a distribuição dos arrasados por ano de referência")
    a = ap.parse_args(argv)
    if a.descobrir:
        p = _Links()
        p.feed(_get(_sessao(), PAGINA, tentativas=2).text)
        for h in p.links:
            if ARQUIVO.search(unquote(h)):
                print(unquote(h))
        return 0
    arq = PASTA / "situacao-pocos.csv" if a.sem_baixar else baixar()
    if a.margem:
        margem_equatorial(arq)
        return 0
    r = processar(arq, config.PROCESSADOS / "situacao.json")
    print(f"Situação dos poços: {r['total']} poços, atualizado em {r['atualizado']}")
    for g, v in r["grupos"].items():
        print(f"  {g}: {v['total']} (terra {v['terra']}, mar {v['mar']})")
    if a.resumo:
        print("Arrasados por ano da data de referência:", json.dumps(r["arrasados_por_ano"]))
        print("  no mar:", json.dumps(r["arrasados_por_ano_mar"]))
        print("  datas de referência mais repetidas:", r["ref_mais_comuns"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
