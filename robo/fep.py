"""Fundo Especial do Petróleo (FEP): a parte dos royalties que vai para TODOS os municípios do país.

Os royalties que a ANP distribui direto (robo/royalties.py) chegam só aos municípios produtores, confrontantes com
campos no mar ou com instalações de embarque e desembarque: cerca de mil cidades. Outra parte dos royalties forma o
Fundo Especial do Petróleo, que o Tesouro Nacional divide entre todos os estados e municípios pelos critérios do FPE e
do FPM. Por isso toda cidade do Brasil recebe algum royalty do petróleo.

Fonte: arquivos mensais "Transferências Constitucionais para Municípios" do Tesouro Transparente, linha
"Royalties / FEP". O Economia em Números (mesma família de portais) já baixa e organiza esses arquivos por código do
IBGE em data/transferencias/AAAA-MM.json.gz, num repositório público; lemos de lá para não baixar o Tesouro duas vezes.
O FPM do mesmo arquivo entra só para comparação (quanto o FEP representa perto do FPM).

Saída: dados/processados/fep.json
  {"meses": [...], "ultimo": "AAAA-MM", "mun": {ibge: {"nome", "uf", "populacao", "fep": [...], "fpm": [...]}}}
Uso: python -m robo.fep [--sem-baixar]
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
from datetime import date
from pathlib import Path

import requests

from . import config

PASTA = config.BRUTOS / "fep"
SAIDA = config.PROCESSADOS / "fep.json"
FONTE = "https://raw.githubusercontent.com/oleoemnumeros/economia-em-numeros/main/data/transferencias/{mes}.json.gz"
INICIO = "2023-01"
VERSAO_DADOS = "2"   # sobe quando o Economia corrige os meses antigos: o cache do FEP é descartado e tudo é baixado de novo
REBAIXAR = 6   # o Tesouro às vezes republica meses recentes: os últimos N são baixados de novo a cada execução


def _meses_ate_hoje() -> list[str]:
    a, m = map(int, INICIO.split("-"))
    hoje = date.today()
    out = []
    while (a, m) <= (hoje.year, hoje.month):
        out.append(f"{a}-{m:02d}")
        a, m = (a + 1, 1) if m == 12 else (a, m + 1)
    return out


def baixar(pasta: Path = PASTA) -> dict:
    pasta.mkdir(parents=True, exist_ok=True)
    marca = pasta / "versao.txt"
    if (marca.read_text("utf-8").strip() if marca.exists() else "") != VERSAO_DADOS:
        for velho in pasta.glob("*.json.gz"):
            velho.unlink()
        marca.write_text(VERSAO_DADOS, "utf-8")
    meses = _meses_ate_hoje()
    novos, falhas = [], []
    for i, mes in enumerate(meses):
        arq = pasta / f"{mes}.json.gz"
        if arq.exists() and i < len(meses) - REBAIXAR:
            continue
        try:
            r = requests.get(FONTE.format(mes=mes), timeout=60)
        except requests.RequestException as e:
            falhas.append(f"{mes}: {type(e).__name__}")
            continue
        if r.status_code == 404:
            continue   # mês ainda não publicado (ou anterior ao início da série)
        if r.status_code != 200:
            falhas.append(f"{mes}: HTTP {r.status_code}")
            continue
        try:
            json.loads(gzip.decompress(r.content))
        except Exception as e:  # noqa: BLE001 - arquivo truncado: fica o que já tínhamos
            falhas.append(f"{mes}: {type(e).__name__}")
            continue
        arq.write_bytes(r.content)
        novos.append(mes)
    return {"novos": novos, "falhas": falhas}


def _nomes() -> dict:
    import csv
    out = {}
    with open(config.MANUAIS / "municipios.csv", encoding="utf-8") as f:
        for l in csv.DictReader(x for x in f if not x.startswith("#")):
            out[l["ibge"]] = (l["nome"], l["uf"])
    return out


def _populacao() -> dict:
    try:
        from .royalties import PASTA as PASTA_ROY, carregar_populacao
        return carregar_populacao(PASTA_ROY / "populacao.xls")
    except Exception:  # noqa: BLE001 - sem população, as páginas saem sem o valor por habitante
        return {}


def montar(pasta: Path = PASTA) -> dict | None:
    arqs = sorted(pasta.glob("*.json.gz"))
    if not arqs:
        return None
    dados = {}
    for a in arqs:
        try:
            d = json.loads(gzip.decompress(a.read_bytes()))
        except Exception:  # noqa: BLE001
            continue
        # mês incompleto (algum estado não veio): a série pararia num valor falso; fica de fora
        if len(d.get("ufs", {})) < 27 or any(v != "ok" for v in d["ufs"].values()):
            continue
        dados[d["mes"]] = d["mun"]
    if not dados:
        return None
    primeiro, ultimo = min(dados), max(dados)
    meses = [m for m in _meses_ate_hoje() if primeiro <= m <= ultimo]
    nomes, pop = _nomes(), _populacao()
    mun = {}
    for i, mes in enumerate(meses):
        for cod, linhas in (dados.get(mes) or {}).items():
            if cod not in nomes:
                continue
            x = mun.setdefault(cod, {"fep": [0.0] * len(meses), "fpm": [0.0] * len(meses)})
            x["fep"][i] = round(float((linhas.get("Royalties/FEP") or [0, 0, 0, 0])[3] or 0), 2)
            x["fpm"][i] = round(sum(float((linhas.get(k) or [0, 0, 0, 0])[3] or 0) for k in ("FPM/FPM", "FPM 1%/FPM 1%")), 2)
    # Alguns arquivos do Tesouro vieram sem a linha do FEP para nenhum município (jul/2023, fev, jun e out/2024): o
    # dinheiro não aparece em mês nenhum, então somar zero ali subestimaria o ano e inflaria a variação de 12 meses.
    # Não estimamos o que falta: a série começa no mês seguinte à última falha (ou a um mês sem arquivo).
    faltam = [m for i, m in enumerate(meses) if m not in dados or not any(x["fep"][i] for x in mun.values())]
    corte = meses.index(faltam[-1]) + 1 if faltam else 0
    meses = meses[corte:]
    for cod, x in mun.items():
        x["fep"], x["fpm"] = x["fep"][corte:], x["fpm"][corte:]
        x["nome"], x["uf"] = nomes[cod]
        x["populacao"] = pop.get(cod)
    return {"meses": meses, "ultimo": ultimo, "faltam": faltam, "mun": mun}


def executar(baixar_dados: bool = True) -> dict | None:
    if baixar_dados:
        r = baixar()
        print(f"FEP: {len(r['novos'])} arquivos baixados" + (f"; falhas: {', '.join(r['falhas'])}" if r["falhas"] else ""))
    d = montar()
    if d is None:
        print("FEP: nenhum arquivo do Tesouro disponível; o site sai sem o Fundo Especial.")
        return None
    SAIDA.parent.mkdir(parents=True, exist_ok=True)
    SAIDA.write_text(json.dumps(d, ensure_ascii=False, separators=(",", ":")), "utf-8")
    n = len(d["meses"])
    ult12 = slice(max(0, n - 12), n)
    tot = sum(sum(x["fep"][ult12]) for x in d["mun"].values())
    print(f"FEP: {len(d['mun'])} municípios, {d['meses'][0]} a {d['ultimo']}, R$ {tot / 1e9:.2f} bi em 12 meses"
          + (f"; meses sem a linha do FEP (a série começa depois deles): {', '.join(d['faltam'])}" if d["faltam"] else ""))
    return d


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--sem-baixar", action="store_true")
    a = p.parse_args(argv)
    executar(baixar_dados=not a.sem_baixar)
    return 0


if __name__ == "__main__":
    sys.exit(main())
