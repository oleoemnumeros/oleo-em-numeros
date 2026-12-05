"""Gasolina mais barata por município: os postos com o menor preço coletado pela ANP.

O arquivo mensal de preços da ANP traz, por coleta, o posto (razão social, rua, número, bairro, CEP e
bandeira), o produto, a data e o preço. O robô guarda, dos arquivos dos meses recentes, só a última coleta
de gasolina comum de cada posto; depois, por município, separa os três mais baratos entre os coletados
nos últimos dias do arquivo. Só entra município com pelo menos MIN_POSTOS postos na janela, e preço muito
fora da mediana do município (erro de digitação) é descartado.

Uso:
    python -m robo.postos --descobrir    # diagnóstico: lista as páginas da ANP e mostra o cabeçalho dos arquivos candidatos
"""
import argparse
import io
import json
import re
import sys
import zipfile
from pathlib import Path
from urllib.parse import unquote, urljoin

import pandas as pd

from . import config
from .baixar import _Links, _get, _sessao
from .util import slug

PASTA = config.DADOS / "precos" / "postos"
COLUNAS = ["Estado - Sigla", "Municipio", "Revenda", "CNPJ da Revenda", "Nome da Rua", "Numero Rua", "Bairro", "Cep",
           "Produto", "Data da Coleta", "Valor de Venda", "Bandeira"]
PRODUTO = "GASOLINA"
JANELA_DIAS = 21         # só entra posto com coleta nos últimos dias do arquivo; preço velho não é "o mais barato de hoje"
MIN_POSTOS = 3           # município com menos postos na janela não mostra ranking
TOP = 3
FAIXA = (0.8, 1.25)      # preço fora de 80%–125% da mediana do município é tratado como erro de digitação
SIGLAS = {"LTDA", "ME", "EPP", "EIRELI", "SA", "S/A", "MEI", "CIA", "GNV", "BR", "II", "III", "IV", "SP", "RJ", "MG", "BA", "RS", "PR", "SC"}
MINUSCULAS = {"DE", "DA", "DO", "DAS", "DOS", "E", "EM", "A", "O"}


def bonito(txt) -> str:
    """CAIXA ALTA da ANP -> Caixa Mista, mantendo siglas (LTDA, ME), rodovias (BR-364) e preposições."""
    if not isinstance(txt, str):
        return ""
    out = []
    for i, w in enumerate(re.sub(r"\s+", " ", txt).strip().split(" ")):
        up = w.upper().strip(".,()")
        if up in SIGLAS or (re.fullmatch(r"[IVX]+", up) and len(up) <= 3 and i > 0) or re.fullmatch(r"[A-Z]{1,3}-?\d+[A-Z]?", up):
            out.append(w.upper())
        elif up in MINUSCULAS and i > 0:
            out.append(w.lower())
        else:
            out.append(re.sub(r"(^|[-(/])([a-zà-ú])", lambda m: m[1] + m[2].upper(), w.lower()))
    return " ".join(out)


def extrair(caminho: Path) -> pd.DataFrame:
    """Arquivo mensal de preços -> uma linha por posto: a última coleta de gasolina comum."""
    try:
        d = pd.read_csv(caminho, sep=";", encoding="utf-8-sig", dtype=str, usecols=COLUNAS)
    except UnicodeDecodeError:
        d = pd.read_csv(caminho, sep=";", encoding="latin-1", dtype=str, usecols=COLUNAS)
    d = d[d["Produto"].str.strip().str.upper() == PRODUTO].copy()
    d["dt"] = pd.to_datetime(d["Data da Coleta"], format="%d/%m/%Y", errors="coerce")
    d["v"] = pd.to_numeric(d["Valor de Venda"].str.replace(",", ".", regex=False), errors="coerce")
    d = d.dropna(subset=["dt", "v"])
    d = d[(d["v"] >= 1) & (d["v"] <= 30)]
    d["cnpj"] = d["CNPJ da Revenda"].str.replace(r"\D", "", regex=True)
    d = d[d["cnpj"].str.len() > 0].sort_values(["dt", "v"]).drop_duplicates("cnpj", keep="last")
    out = pd.DataFrame({
        "uf": d["Estado - Sigla"].str.strip().str.upper(), "mun": d["Municipio"].str.strip().str.upper(), "cnpj": d["cnpj"],
        "nome": d["Revenda"].str.strip(), "rua": d["Nome da Rua"].fillna("").str.strip(), "numero": d["Numero Rua"].fillna("").str.strip(),
        "bairro": d["Bairro"].fillna("").str.strip(), "cep": d["Cep"].fillna("").str.strip(), "bandeira": d["Bandeira"].fillna("").str.strip(),
        "dia": d["dt"].dt.strftime("%Y-%m-%d"), "preco": d["v"].round(3)})
    return out.reset_index(drop=True)


def processar(pasta: Path = PASTA, saida: Path | None = None, ibge: dict | None = None) -> dict | None:
    """Arquivos de postos -> os TOP mais baratos por município (JSON consumido pelo gerador)."""
    from .precos import _chave, carregar_ibge
    arqs = sorted(pasta.glob("*.csv.gz"))
    if not arqs:
        return None
    t = pd.concat([pd.read_csv(a, dtype=str) for a in arqs], ignore_index=True)
    t["preco"] = t["preco"].astype(float)
    t = t.sort_values(["dia", "preco"]).drop_duplicates("cnpj", keep="last")      # a coleta mais nova de cada posto
    ate = t["dia"].max()
    corte = (pd.Timestamp(ate) - pd.Timedelta(days=JANELA_DIAS)).strftime("%Y-%m-%d")
    t = t[t["dia"] >= corte]
    ibge = carregar_ibge() if ibge is None else ibge
    ibge_solto = {re.sub(r"[^a-z0-9]", "", k): v for k, v in ibge.items()}
    municipios = {}
    for (uf, mun), x in t.groupby(["uf", "mun"]):
        if len(x) < MIN_POSTOS:
            continue
        med = x["preco"].median()
        x = x[(x["preco"] >= med * FAIXA[0]) & (x["preco"] <= med * FAIXA[1])]
        if len(x) < MIN_POSTOS:
            continue
        info = ibge.get(_chave(mun, uf)) or ibge_solto.get(re.sub(r"[^a-z0-9]", "", _chave(mun, uf)))
        nome = info["nome"] if info else mun.title()
        top = x.sort_values(["preco", "dia", "nome"], ascending=[True, False, True]).head(TOP)
        municipios[f"{uf}/{slug(nome)}"] = {"n": int(len(x)), "mediana": round(float(med), 3), "postos": [
            {"nome": bonito(r["nome"]), "rua": bonito(r["rua"]), "numero": r["numero"] if isinstance(r["numero"], str) else "",
             "bairro": bonito(r["bairro"]), "cep": r["cep"] if isinstance(r["cep"], str) else "",
             "bandeira": bonito(r["bandeira"]), "dia": r["dia"], "preco": float(r["preco"])} for _, r in top.iterrows()]}
    r = {"ate": ate, "janela_dias": JANELA_DIAS, "produto": PRODUTO, "min_postos": MIN_POSTOS, "municipios": municipios}
    if saida:
        saida.parent.mkdir(parents=True, exist_ok=True)
        saida.write_text(json.dumps(r, ensure_ascii=False, separators=(",", ":")), "utf-8")
    return r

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
        if "situacao" in nome:   # arquivo de situação dos poços: distribuição das colunas-chave
            import pandas as pd
            d = pd.read_csv(io.BytesIO(b), sep=None, engine="python", dtype=str, encoding="utf-8-sig", on_bad_lines="skip")
            print(f"    {len(d)} linhas; colunas: {list(d.columns)}")
            for c in d.columns:
                if re.search(r"situa|ambiente|estado|data", c, re.I):
                    print(f"    [{c}] {d[c].nunique()} valores; mais comuns: {d[c].value_counts().head(8).to_dict()}; vazios: {int(d[c].isna().sum())}")
                    if re.search(r"data", c, re.I):
                        dd = pd.to_datetime(d[c], dayfirst=True, errors="coerce")
                        print(f"      de {dd.min()} a {dd.max()}; por ano (últimos): {dd.dt.year.value_counts().sort_index().tail(8).to_dict()}")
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
