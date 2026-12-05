"""Executa o ciclo mensal: baixar, ler, agregar e conferir.

Uso:
    python -m robo.executar                 # baixa da ANP e processa
    python -m robo.executar --sem-baixar    # usa o que já está em dados/brutos
    python -m robo.executar --brutos testes/amostras   # roda com outra pasta
"""
import argparse
import json
import sys
from pathlib import Path

from . import config
from .agregar import agregar
from .conferir import conferir, relatorio
from .ler import consolidar


def _leve(ag: dict) -> dict:
    """Versão do JSON sem repetir os campos dentro de cada operadora."""
    copia = dict(ag)
    copia["operadores"] = [{**o, "campos": [c["slug"] for c in o["campos"]]} for o in ag["operadores"]]
    copia["rankings"] = {k: {lado: [c["slug"] for c in lista] for lado, lista in v.items()}
                         for k, v in ag["rankings"].items()}
    for chave in ("estados", "bacias"):
        copia[chave] = [{**r, "campos": [c["slug"] for c in r.get("campos", [])]} for r in ag.get(chave, [])]
    return copia


def aparar_incompletos(base):
    """Tira do fim da série os meses que a ANP ainda não terminou de publicar.

    Mês incompleto = falta terra ou mar, ou um dos ambientes tem menos de 70% dos poços ativos da mediana dos
    3 meses anteriores (a ANP às vezes solta o trimestre de terra aos pedaços). O site fica no último mês
    completo e avança quando os dados chegarem. Só o que vem depois do último mês completo é adiado: lacunas
    no meio da série continuam como estão.
    """
    ativos = base[(base["petroleo_bbl_d"] > 0) | (base["gas_mil_m3_d"] > 0)]
    n = ativos.groupby(["periodo", "ambiente"])["poco"].nunique().unstack(fill_value=0)
    for amb in ("terra", "mar"):
        if amb not in n:
            n[amb] = 0
    meses = sorted(base["periodo"].unique())
    n = n.reindex(meses, fill_value=0)
    presentes = base.groupby("periodo")["ambiente"].agg(lambda x: {"terra", "mar"} <= set(x))

    def completo(i):
        m = meses[i]
        if not presentes.get(m, False):
            return False
        ref = n.iloc[max(0, i - 3):i]
        return all(n.iloc[i][a] >= 0.7 * ref[a].median() for a in ("terra", "mar")) if len(ref) else True

    k = len(meses)
    while k > 0 and not completo(k - 1):
        k -= 1
    if k == 0 or k == len(meses):
        return base, []
    return base[base["periodo"] <= meses[k - 1]], meses[k:]


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--sem-baixar", action="store_true")
    p.add_argument("--brutos", type=Path, default=config.BRUTOS)
    p.add_argument("--saida", type=Path, default=config.PROCESSADOS)
    a = p.parse_args(argv)

    if not a.sem_baixar and a.brutos == config.BRUTOS:
        from .baixar import baixar_tudo
        try:
            r = baixar_tudo(a.brutos)
            print(f"Baixados: {len(r['novos'])} novos, {len(r['sem_mudanca'])} sem mudança, "
                  f"{len(r['fora_do_periodo'])} fora do período.")
            for nome in r["novos"]:
                print(f"  novo: {nome}")
        except Exception as e:  # noqa: BLE001 - gov.br fora do ar ou bloqueando: segue com os arquivos já guardados
            print(f"::warning::Download da ANP falhou ({type(e).__name__}: {e}). Sigo com os arquivos já guardados; "
                  "configure a ponte (RELAY_URL) se o gov.br continuar bloqueando o GitHub.")

    a.saida.mkdir(parents=True, exist_ok=True)
    base, leitura = consolidar(a.brutos)
    (a.saida / "leitura.json").write_text(json.dumps(leitura, ensure_ascii=False, indent=1), "utf-8")
    print("\nLeitura dos arquivos:")
    for r in leitura:
        estado = f"ERRO {r['erro']}" if r.get("erro") else f"{r.get('formato')} {r.get('linhas', '')} {r.get('periodos', '')}"
        print(f"  {r['arquivo']} / {r['membro']}: {estado}")
        for linha in r.get("inicio", []):
            print(f"      | {linha[:300]}")
    erros = [r for r in leitura if r.get("erro")]
    if base.empty:
        print("\nNenhum dado lido. Veja os erros acima.")
        return 1

    resumo = (base[(base["petroleo_bbl_d"] > 0) | (base["gas_mil_m3_d"] > 0)].groupby(["periodo", "ambiente"])["poco"].nunique()
              .unstack(fill_value=0).tail(6))
    print("\nPoços ativos por mês e ambiente (últimos 6 meses):\n" + resumo.to_string())
    base, adiados = aparar_incompletos(base)
    ag = agregar(base)
    ok, criticos, avisos = conferir(base, ag)
    if adiados:
        from .util import mes_extenso
        avisos.insert(0, "Mês ainda incompleto na ANP (falta terra ou mar), adiado até os dois chegarem: "
                         + ", ".join(mes_extenso(m) for m in adiados) + ".")
    if erros:
        ok = False
        criticos.insert(0, f"{len(erros)} arquivo(s) da ANP não puderam ser lidos: "
                           + ", ".join(sorted({r['arquivo'] for r in erros}))[:500])

    base.to_csv(a.saida / "base_pocos.csv.gz", index=False, compression="gzip")
    (a.saida / "agregados.json").write_text(json.dumps(_leve(ag), ensure_ascii=False, default=str), "utf-8")
    texto = relatorio(ag, criticos, avisos)
    (a.saida / "conferencia.md").write_text(texto, "utf-8")
    print(texto)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
