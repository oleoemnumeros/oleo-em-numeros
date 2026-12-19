"""Prepara os royalties (robo/royalties.py) para as páginas: totais de 12 meses, anos,
participação especial, ranking e valor por habitante."""
import json
import statistics
from pathlib import Path

from robo.agregar import UFS
from robo.util import fmt, mes_extenso, slug


def dinheiro(v, curto: bool = True) -> str:
    """R$ 3,23 bi · R$ 312,4 mi · R$ 532 mil · R$ 1.841 · R$ 812.

    Abaixo de R$ 100 mil o valor sai inteiro: 'R$ 2 mil' escondia a diferença entre R$ 1.500 e R$ 2.499
    (o valor por habitante fica quase sempre nessa faixa)."""
    if v is None:
        return "—"
    a = abs(v)
    if a >= 1e9:
        return f"R$ {fmt(v / 1e9, 2)} {'bi' if curto else ('bilhão' if a < 2e9 else 'bilhões')}"
    if a >= 1e6:
        return f"R$ {fmt(v / 1e6, 1)} {'mi' if curto else ('milhão' if a < 2e6 else 'milhões')}"
    if a >= 1e5:
        return f"R$ {fmt(v / 1e3, 0)} mil"
    return f"R$ {fmt(v, 0)}"


def _var(atual, anterior):
    return atual / anterior - 1 if anterior and anterior > 0 else None


def _por_ano(meses, valores):
    anos = {}
    for m, v in zip(meses, valores):
        anos[m[:4]] = anos.get(m[:4], 0.0) + v
    return anos


def _pe_ano(pe: dict) -> dict:
    anos = {}
    for t, v in pe.items():
        anos[t[:4]] = anos.get(t[:4], 0.0) + v
    return anos


def preparar(pasta: Path) -> dict | None:
    arq = pasta / "royalties.json"
    if not arq.exists():
        return None
    r = json.loads(arq.read_text("utf-8"))
    meses, n = r["meses"], len(r["meses"])
    tris = r["trimestres"]
    ult4 = tris[-4:]
    ano_atual = r["ultimo"][:4]
    meses_ano = sum(1 for m in meses if m.startswith(ano_atual))

    def base(x):
        rr = x["r"]
        x["ultimo_mes"] = rr[-1]
        x["r12"] = sum(rr[-12:])
        x["r12_ant"] = sum(rr[-24:-12])
        x["var12"] = _var(x["r12"], x["r12_ant"])
        x["pe12"] = sum(x["pe"].get(t, 0.0) for t in ult4)
        x["total12"] = x["r12"] + x["pe12"]
        ra, pa = _por_ano(meses, rr), _pe_ano(x["pe"])
        x["anos"] = [{"ano": a, "royalties": ra.get(a, 0.0), "pe": pa.get(a, 0.0), "total": ra.get(a, 0.0) + pa.get(a, 0.0),
                      "parcial": a == ano_atual and meses_ano < 12} for a in sorted(set(ra) | set(pa), reverse=True)]
        x["pe_lista"] = [{"tri": t, "rotulo": f"{t[-1]}º tri {t[:4]}", "valor": v} for t, v in sorted(x["pe"].items(), reverse=True)]
        x["serie_ult12"] = [{"mes": m, "valor": v} for m, v in zip(meses[-12:][::-1], rr[-12:][::-1])]
        return x

    municipios = [base(m) for m in r["municipios"] if sum(m["r"]) > 0 or m["pe"]]
    for m in municipios:
        m["per_capita"] = m["total12"] / m["populacao"] if m.get("populacao") else None
    ativos = sorted([m for m in municipios if m["total12"] > 0], key=lambda m: -m["total12"])
    for i, m in enumerate(ativos, start=1):
        m["rank"] = i
    por_uf = {}
    for m in ativos:
        por_uf.setdefault(m["uf"], []).append(m)
    for lista in por_uf.values():
        for i, m in enumerate(lista, start=1):
            m["rank_uf"] = i
    for m in municipios:
        m.setdefault("rank", None)
        m.setdefault("rank_uf", None)
    estados_r = {e["uf"]: base(e) for e in r["estados"]}
    estados = []
    for uf in sorted(set(por_uf) | set(estados_r) | {m["uf"] for m in municipios}):
        if uf not in UFS:
            continue
        art, nome = UFS[uf]
        proprio = estados_r.get(uf)
        mun_uf = sorted([m for m in municipios if m["uf"] == uf], key=lambda m: (-m["total12"], m["nome"]))
        soma_mun = sum(m["total12"] for m in mun_uf)
        for m in mun_uf:
            m["share_uf"] = m["total12"] / soma_mun * 100 if soma_mun else None
        serie_mun = [sum(m["r"][i] for m in mun_uf) for i in range(n)]
        estados.append({"uf": uf, "nome": nome, "de": f"{art} {nome}", "slug": slug(nome),
                        "proprio": proprio, "municipios": mun_uf, "n_municipios": sum(1 for m in mun_uf if m["total12"] > 0),
                        "mun_total12": soma_mun, "mun_r12": sum(m["r12"] for m in mun_uf),
                        "mun_pe12": sum(m["pe12"] for m in mun_uf), "serie_mun": serie_mun,
                        "total12": soma_mun + (proprio["total12"] if proprio else 0.0)})
    estados.sort(key=lambda e: -e["total12"])
    for m in municipios:
        e = next(x for x in estados if x["uf"] == m["uf"])
        m["estado_slug"], m["estado_nome"], m["estado_de"] = e["slug"], e["nome"], e["de"]
    brasil = {
        "mun_r12": sum(m["r12"] for m in municipios), "mun_pe12": sum(m["pe12"] for m in municipios),
        "est_r12": sum(e["r12"] for e in estados_r.values()), "est_pe12": sum(e["pe12"] for e in estados_r.values()),
        "serie_mun": [sum(m["r"][i] for m in municipios) for i in range(n)],
        "serie_est": [sum(e["r"][i] for e in estados_r.values()) for i in range(n)],
        "n_municipios": len(ativos),
    }
    brasil["serie_total"] = [a + b for a, b in zip(brasil["serie_mun"], brasil["serie_est"])]
    brasil["mun_r12_ant"] = sum(m["r12_ant"] for m in municipios)
    brasil["var12_mun"] = _var(brasil["mun_r12"], brasil["mun_r12_ant"])
    R = {"meses": meses, "ultimo": r["ultimo"], "ultimo_tri": r["ultimo_tri"], "ult4": ult4,
         "municipios": municipios, "ranking": ativos, "estados": estados, "brasil": brasil,
         "mes_extenso": mes_extenso(r["ultimo"])}
    _fundo_especial(pasta, R)
    marcar_fora_do_padrao(municipios, meses)
    return R


# ---------------------------------------------------------------- meses fora do padrão
# Um mês foge do padrão quando passa de 1,8 vez ou fica abaixo da metade da mediana dos 12 meses anteriores,
# com diferença de pelo menos R$ 20 mil (abaixo disso, oscilação pequena vira ruído). Só vale para quem recebeu
# em pelo menos 9 desses 12 meses. O arquivo da ANP traz o total pago no mês, sem separar atraso, acerto ou
# diferença de meses anteriores: a nota avisa, mas não estima quanto foi extra.
ALTA, BAIXA, DIF_MIN, JANELA = 1.8, 0.5, 20_000, 24
GERAL = 0.10   # se 10% ou mais dos municípios fogem do padrão no mesmo sentido, o movimento é geral, não da cidade


def fora_do_padrao(meses: list, rr: list, janela: int = JANELA) -> list:
    out, n = [], len(rr)
    for i in range(max(12, n - janela), n):
        ref = rr[i - 12:i]
        if sum(1 for v in ref if v > 0) < 9:
            continue
        med = statistics.median(ref)
        if med <= 0:
            continue
        v = rr[i]
        if v > ALTA * med and v - med >= DIF_MIN:
            out.append({"mes": meses[i], "i": i, "valor": v, "mediana": med, "razao": v / med, "tipo": "alta"})
        elif v < BAIXA * med and med - v >= DIF_MIN:
            out.append({"mes": meses[i], "i": i, "valor": v, "mediana": med, "razao": v / med, "tipo": "baixa"})
    return out


def marcar_fora_do_padrao(municipios: list, meses: list) -> None:
    """m["fora"]: meses fora do padrão nos últimos 24, cada um com a classe:
    geral (muitos municípios no mesmo mês e sentido), patamar (3 ou mais meses seguidos até o último: mudou de nível)
    ou pontual."""
    ativos = [m for m in municipios if sum(m["r"][-13:]) > 0]
    for m in municipios:
        m["fora"] = fora_do_padrao(meses, m["r"]) if m in ativos else []
    conta: dict = {}
    for m in ativos:
        for f in m["fora"]:
            conta[(f["mes"], f["tipo"])] = conta.get((f["mes"], f["tipo"]), 0) + 1
    n_ativos = len(ativos) or 1
    ultimo = len(meses) - 1
    for m in municipios:
        fs = sorted(m["fora"], key=lambda f: f["i"])
        # trechos de meses seguidos no mesmo sentido: 3 ou mais é mudança de nível (ou um período fora), não um mês isolado
        trechos, atual = [], []
        for f in fs:
            if atual and f["i"] == atual[-1]["i"] + 1 and f["tipo"] == atual[-1]["tipo"]:
                atual.append(f)
            else:
                if atual:
                    trechos.append(atual)
                atual = [f]
        if atual:
            trechos.append(atual)
        for t in trechos:
            for f in t:
                f["trecho"] = len(t)
                f["ate_ultimo"] = t[-1]["i"] == ultimo
        for f in fs:
            k = conta.get((f["mes"], f["tipo"]), 0)
            f["n_iguais"], f["n_ativos"] = k, n_ativos
            if k / n_ativos >= GERAL:
                f["classe"] = "geral"
            elif f["trecho"] >= 3:
                f["classe"] = "patamar" if f["ate_ultimo"] else "periodo"
            else:
                f["classe"] = "pontual"
            f["mes_extenso"] = mes_extenso(f["mes"])
        m["fora"] = fs
        m["fora_ult"] = next((f for f in fs if f["i"] == ultimo), None)
        m["fora_meses"] = {f["mes"]: f["classe"] for f in fs}
        m["fora_lista"] = sorted(fs, key=lambda f: f["mes"], reverse=True)[:6]


def nota_fora(m: dict) -> str:
    """Frase sobre o último mês, quando ele foge do padrão ('' se não foge)."""
    f = m.get("fora_ult")
    if not f:
        return ""
    if f["tipo"] == "alta":
        base = (f"Em {f['mes_extenso']}, {m['nome']} recebeu {dinheiro(f['valor'], False)}, {fmt(f['razao'], 1)} vezes a mediana "
                f"dos 12 meses anteriores ({dinheiro(f['mediana'], False)}).")
    else:
        base = (f"Em {f['mes_extenso']}, {m['nome']} recebeu {dinheiro(f['valor'], False)}, "
                f"{'nada' if f['valor'] <= 0 else 'menos da metade'} da mediana dos 12 meses anteriores ({dinheiro(f['mediana'], False)}).")
    if f["classe"] == "geral":
        return base + (f" Não foi só aqui: {fmt(f['n_iguais'])} dos {fmt(f['n_ativos'])} municípios que recebem royalties tiveram o mesmo "
                       f"movimento no mês: a mudança foi nos pagamentos como um todo, não algo só desta cidade.")
    if f["classe"] == "patamar":
        return base + (f" São {f['trecho']} meses seguidos no mesmo sentido: mais que um mês fora da curva, os pagamentos mudaram "
                       "de patamar.")
    return base + (" O arquivo da ANP traz só o total pago no mês e não diz o motivo: pode ser pagamento atrasado ou acerto de meses "
                   "anteriores, ou mudança na produção ou no preço. O valor não foi corrigido nem estimado.")


def _nota_ano(meses: list, ano: str) -> str:
    """'' para ano completo; '(até setembro)', '(a partir de novembro)' ou '(de março a agosto)' para ano parcial."""
    do_ano = [m for m in meses if m.startswith(ano)]
    if len(do_ano) == 12:
        return ""
    nome = lambda m: mes_extenso(m).split(" de ")[0]  # noqa: E731
    if do_ano[0].endswith("-01"):
        return f"(até {nome(do_ano[-1])})"
    if do_ano[-1].endswith("-12"):
        return f"(a partir de {nome(do_ano[0])})"
    return f"(de {nome(do_ano[0])} a {nome(do_ano[-1])})"


def _fep_resumo(x: dict, meses: list) -> dict:
    """Série do Fundo Especial de um município -> números das páginas."""
    n = len(meses)
    fep, fpm = x["fep"], x["fpm"]
    r12, r12_ant, fpm12 = sum(fep[-12:]), sum(fep[-24:-12]) if n >= 24 else None, sum(fpm[-12:])
    anos = _por_ano(meses, fep)
    return {"meses": meses, "serie": fep, "ultimo_mes": fep[-1], "r12": r12,
            "var12": _var(r12, r12_ant) if r12_ant else None,
            "pct_fpm": r12 / fpm12 * 100 if fpm12 else None, "fpm12": fpm12,
            "anos": [{"ano": a, "valor": v, "nota": _nota_ano(meses, a)} for a, v in sorted(anos.items(), reverse=True)],
            "serie_ult12": [{"mes": m, "valor": v} for m, v in zip(meses[-12:][::-1], fep[-12:][::-1])],
            "mes_extenso": mes_extenso(meses[-1])}


def _fundo_especial(pasta: Path, R: dict) -> None:
    """Fundo Especial do Petróleo (robo/fep.py): entra nas páginas de quem já recebe royalties direto da ANP e cria
    a lista R["so_fep"] dos municípios que só recebem pelo fundo (os não produtores), com página própria.
    Sem o arquivo, nada muda."""
    arq = pasta / "fep.json"
    R["so_fep"], R["fep"] = [], None
    for m in R["municipios"]:
        m["fep"] = None
    if not arq.exists():
        return
    d = json.loads(arq.read_text("utf-8"))
    meses = d["meses"]
    if len(meses) < 12:
        return
    por_ibge = {str(m["ibge"]): m for m in R["municipios"] if m.get("ibge")}
    usados = {(m["uf"], m["slug"]) for m in R["municipios"]}
    estados = {e["uf"]: e for e in R["estados"]}
    so = []
    for cod, x in d["mun"].items():
        if x["uf"] not in UFS:
            continue
        f = _fep_resumo(x, meses)
        m = por_ibge.get(cod)
        if m is not None:
            m["fep"] = f
            continue
        if f["r12"] <= 0 or (x["uf"], slug(x["nome"])) in usados:
            continue
        if x["uf"] not in estados:   # estado sem nenhum município produtor: ganha a página só com o fundo
            art, nome = UFS[x["uf"]]
            e = {"uf": x["uf"], "nome": nome, "de": f"{art} {nome}", "slug": slug(nome), "proprio": None, "municipios": [],
                 "n_municipios": 0, "mun_total12": 0.0, "mun_r12": 0.0, "mun_pe12": 0.0, "serie_mun": [0.0] * len(R["meses"]),
                 "total12": 0.0, "so_fundo": True}
            estados[x["uf"]] = e
            R["estados"].append(e)
        e = estados[x["uf"]]
        pop = x.get("populacao")
        so.append({"nome": x["nome"], "uf": x["uf"], "ibge": cod, "slug": slug(x["nome"]), "populacao": pop,
                   "estado_slug": e["slug"], "estado_nome": e["nome"], "estado_de": e["de"], "fep": f,
                   "per_capita": f["r12"] / pop if pop else None})
    # posição no estado e no país entre os que só recebem pelo fundo; a lista de cada estado vai na página do estado
    so.sort(key=lambda m: (-m["fep"]["r12"], m["nome"]))
    for i, m in enumerate(so, start=1):
        m["rank_fep"] = i
    for e in R["estados"]:
        e["so_fep"] = [m for m in so if m["uf"] == e["uf"]]
        for i, m in enumerate(e["so_fep"], start=1):
            m["rank_fep_uf"] = i
        e["fep12_so"] = sum(m["fep"]["r12"] for m in e["so_fep"])
        com = [m["fep"]["r12"] for m in R["municipios"] if m["uf"] == e["uf"] and m.get("fep")]
        e["fep12_todos"] = e["fep12_so"] + sum(com)
        e["n_fep"] = len(e["so_fep"]) + len(com)
    for m in so:
        e = estados[m["uf"]]
        m["media_uf"] = e["fep12_todos"] / e["n_fep"] if e["n_fep"] else None
    R["so_fep"] = so
    tot12 = sum(_fep_resumo(x, meses)["r12"] for x in d["mun"].values())
    R["fep"] = {"meses": meses, "ultimo": meses[-1], "mes_extenso": mes_extenso(meses[-1]), "inicio": mes_extenso(meses[0]),
                "n": len(d["mun"]), "n_so": len(so), "total12": tot12}


def resumo_fep(m: dict) -> str:
    """'Em resumo' da página de quem só recebe pelo Fundo Especial."""
    f, nome = m["fep"], f"{m['nome']} ({m['uf']})"
    partes = [f"{nome} não produz petróleo nem está entre os municípios afetados pela produção, mas recebe royalties pelo "
              f"Fundo Especial do Petróleo: {dinheiro(f['r12'], False)} nos últimos 12 meses"]
    if f["var12"] is not None:
        partes[0] += f", {fmt(abs(f['var12']) * 100, 0)}% {'a mais' if f['var12'] >= 0 else 'a menos'} que nos 12 meses anteriores"
    partes[0] += "."
    if f["ultimo_mes"] > 0:
        partes.append(f"Em {f['mes_extenso']}, foram {dinheiro(f['ultimo_mes'], False)}.")
    if f["pct_fpm"]:
        partes.append(f"O valor equivale a {fmt(f['pct_fpm'], 1)}% do que a cidade recebe de FPM no mesmo período.")
    if m.get("per_capita") and m["per_capita"] >= 1:
        partes.append(f"Por habitante, dá {dinheiro(m['per_capita'], False)} por ano.")
    return " ".join(partes)


def resumo_municipio(m: dict, R: dict) -> str:
    nome = f"{m['nome']} ({m['uf']})"
    partes = []
    if m["r12"] > 0:
        s = f"{nome} recebeu {dinheiro(m['r12'], False)} em royalties de petróleo e gás nos últimos 12 meses"
        if m["var12"] is not None:
            s += f", {fmt(abs(m['var12']) * 100, 0)}% {'a mais' if m['var12'] >= 0 else 'a menos'} que nos 12 meses anteriores"
        partes.append(s + ".")
        if m["ultimo_mes"] > 0:
            partes.append(f"Só em {R['mes_extenso']}, foram {dinheiro(m['ultimo_mes'], False)}.")
    elif m["ultimo_mes"] > 0:
        partes.append(f"Em {R['mes_extenso']}, {nome} recebeu {dinheiro(m['ultimo_mes'], False)} em royalties de petróleo e gás.")
    else:
        partes.append(f"{nome} não recebeu royalties de petróleo e gás em {R['mes_extenso']}.")
    if m["pe12"] > 0:
        partes.append(f"Além disso, recebeu {dinheiro(m['pe12'], False)} de participação especial nos últimos quatro trimestres.")
    if m["rank"]:
        ordem = "o município que mais recebe" if m["rank"] == 1 else f"o {m['rank']}º município que mais recebe"
        partes.append(f"É {ordem} no Brasil, entre {R['brasil']['n_municipios']}, e o {m['rank_uf']}º {m['estado_de']}.")
    if m.get("per_capita") and m["per_capita"] >= 1:
        partes.append(f"Isso dá {dinheiro(m['per_capita'], False)} por habitante por ano.")
    return " ".join(partes)


def escala(valores: list) -> tuple[list, str]:
    """Série em reais -> (série na unidade que cabe no gráfico, nome da unidade)."""
    topo = max((abs(v) for v in valores), default=0)
    if topo >= 1e8:
        return [v / 1e6 for v in valores], "R$ milhões"
    if topo >= 1e5:
        return [v / 1e3 for v in valores], "R$ mil"
    return list(valores), "R$"
