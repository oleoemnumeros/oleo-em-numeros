"""Margem Equatorial: poços em perfuração e notificações de descoberta, do Informe Mensal de Exploração da ANP.

A Superintendência de Exploração publica todo mês um PDF com os poços exploratórios em perfuração, as
notificações de descoberta do ano, os testes de formação e as declarações de comercialidade. Este módulo
descobre o PDF mais recente, extrai o texto e mostra o que saiu, para o robô de produção ser escrito em cima
do formato real.

Uso:
    python -m robo.precos --margem-informe    # diagnóstico, roda nas Actions (gov.br não abre fora delas)
"""
import io
import re
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urljoin

from .baixar import _Links, _get, _sessao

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
    return pdfs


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
