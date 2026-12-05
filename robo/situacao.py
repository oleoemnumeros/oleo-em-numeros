"""Situação dos poços (ANP): diagnóstico da fonte.

A ANP publica, todo mês, a situação atual de cada poço (Resolução ANP 699/2017): produzindo, fechado,
arrasado, abandonado permanente ou temporariamente etc., com a data de referência da situação. Este módulo,
por enquanto, só descobre o arquivo e as colunas, para o robô de produção ser escrito em cima do formato real.

Uso:
    python -m robo.precos --situacao-pocos     # (roda nas Actions: gov.br não abre fora delas)
"""
import re
from urllib.parse import unquote

from .postos import EXT, _espiar, _links

PAGINAS = [
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/fase-de-desenvolvimento-e-producao",
    "https://www.gov.br/anp/pt-br/centrais-de-conteudo/dados-abertos/situacao-de-pocos",
]
CANDIDATO = re.compile(r"situa|poco|poço", re.I)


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
            if CANDIDATO.search(nome) and not re.search(r"metadad", nome, re.I) and espiados < 5:
                espiados += 1
                print(f"\n  >> espiando {nome}")
                _espiar(u)
