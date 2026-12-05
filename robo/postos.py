"""Preço por posto nas últimas semanas (ANP): diagnóstico das fontes.

A ANP divulga, além do resumo semanal por município, os preços coletados posto a posto das últimas
semanas. Este módulo, por enquanto, só descobre quais arquivos existem e como são as colunas, para o
robô de produção ser escrito em cima do formato real.

Uso:
    python -m robo.postos --descobrir    # lista os links das duas páginas da ANP e mostra o cabeçalho dos candidatos
"""
import argparse
import io
import re
import sys
import zipfile
from urllib.parse import unquote, urljoin

from .baixar import _Links, _get, _sessao

PAGINAS = [
    "https://www.gov.br/anp/pt-br/assuntos/precos-e-defesa-da-concorrencia/precos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas",
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/serie-historica-de-precos-de-combustiveis",
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/levantamento-de-precos-de-combustiveis-ultimas-semanas-pesquisadas",
]
EXT = (".csv", ".xlsx", ".xls", ".zip", ".pdf")
CANDIDATO = re.compile(r"posto|revend|glp|semana|ultimas|4-ultimas|quatro", re.I)


def _links(pagina: str) -> list[str]:
    p = _Links()
    p.feed(_get(_sessao(), pagina, tentativas=2).text)
    vistos = []
    for h in p.links:
        u = re.sub(r"/@@download/file$", "", urljoin(pagina, h.strip()))
        if u not in vistos:
            vistos.append(u)
    return vistos


def _espiar(url: str) -> None:
    """Baixa o arquivo candidato e imprime o cabeçalho e 2 linhas (sem guardar nada)."""
    try:
        r = _get(_sessao(), url, tentativas=2, stream=False)
    except RuntimeError as e:
        print(f"    não baixou: {str(e)[:120]}")
        return
    b = r.content
    print(f"    {len(b) / 1e6:.2f} MB")
    nome = unquote(url).lower()
    try:
        if nome.endswith(".zip"):
            z = zipfile.ZipFile(io.BytesIO(b))
            for n in z.namelist()[:5]:
                print(f"    [zip] {n}")
            b = z.read(z.namelist()[0])
            nome = z.namelist()[0].lower()
        if nome.endswith((".xlsx", ".xls")):
            import pandas as pd
            xl = pd.ExcelFile(io.BytesIO(b))
            print(f"    abas: {xl.sheet_names[:8]}")
            print(xl.parse(xl.sheet_names[0], header=None, nrows=8).to_string(max_colwidth=30)[:1500])
            return
        txt = b[:6000].decode("utf-8-sig", errors="replace")
        for linha in txt.splitlines()[:4]:
            print("    |", linha[:300])
    except Exception as e:  # diagnóstico: nunca derruba a execução
        print(f"    não consegui abrir: {e!r}"[:200])


def descobrir() -> None:
    espiados = 0
    for pg in PAGINAS:
        print(f"\n=== {pg}")
        try:
            links = _links(pg)
        except RuntimeError as e:
            print(f"  página inacessível: {str(e)[:150]}")
            continue
        arqs = [u for u in links if unquote(u).lower().split("?")[0].endswith(EXT)]
        print(f"  {len(links)} links, {len(arqs)} arquivos")
        for u in arqs:
            print("  ", unquote(u))
        for u in arqs:
            nome = unquote(u).rsplit("/", 1)[-1]
            if CANDIDATO.search(nome) and not re.search(r"resumo[_-]?semanal", nome, re.I) and espiados < 6:
                espiados += 1
                print(f"\n  >> espiando {nome}")
                _espiar(u)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--descobrir", action="store_true")
    ap.parse_args()
    descobrir()


if __name__ == "__main__":
    sys.exit(main())
