"""Etanol ou gasolina: preços usados na calculadora de cada município e o ranking de onde o etanol compensa.

Regra prática: o etanol rende cerca de 70% da gasolina por litro, então compensa quando custa até 70% do preço da
gasolina. Na calculadora o limite é editável (depende do carro: consumo com etanol ÷ consumo com gasolina)."""
from robo.util import slug

LIMITE = 70.0          # % do preço da gasolina até onde o etanol costuma compensar


def precos_municipio(m: dict, sem: dict | None, mes_extenso) -> dict | None:
    """Preço do etanol e da gasolina comum mais recentes da cidade: média da semana (levantamento semanal da ANP) quando
    a semana tem os dois; senão, a média do mês, se for recente. None se faltar um dos dois."""
    if sem and sem["precos"].get("Gasolina comum") and sem["precos"].get("Etanol"):
        g, e = sem["precos"]["Gasolina comum"], sem["precos"]["Etanol"]
        return {"gas": g, "eta": e, "razao": 100 * e / g, "semana": True, "fonte": f"média dos postos na semana de {sem['periodo']}"}
    b = m["p"]
    if "ETANOL" in b and b["GASOLINA"]["k"]["recente"] and b["ETANOL"]["k"]["i"] == b["GASOLINA"]["k"]["i"]:
        g, e = b["GASOLINA"]["k"]["valor"], b["ETANOL"]["k"]["valor"]
        return {"gas": g, "eta": e, "razao": 100 * e / g, "semana": False,
                "fonte": f"média dos postos em {mes_extenso(b['GASOLINA']['k']['mes'])}"}
    return None


def ranking(municipios: list, n_top: int = 5) -> dict | None:
    """Cidades da semana mais recente com os dois preços (mesma semana, para comparar): quantas com etanol compensando e
    as n_top onde ele mais compensa (menor razão etanol ÷ gasolina)."""
    sem = [m for m in municipios if m.get("eg") and m["eg"]["semana"]]
    if not sem:
        return None
    periodo = next(iter(sem))["eg"]["fonte"].split("semana de ", 1)[-1]
    ordem = sorted(sem, key=lambda m: m["eg"]["razao"])
    top = [{"nome": m["nome"], "uf": m["uf"], "razao": m["eg"]["razao"], "eta": m["eg"]["eta"], "gas": m["eg"]["gas"],
            "path": f"precos/{m['estado_slug']}/{m['slug']}/#etanol-ou-gasolina"} for m in ordem[:n_top]]
    return {"periodo": periodo, "n": len(sem), "n_compensa": sum(1 for m in sem if m["eg"]["razao"] <= LIMITE), "top": top,
            "limite": LIMITE}
