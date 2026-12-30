#!/usr/bin/env python3
"""Gera o dados.json da dashboard Outbound a partir de leituras do Azure DevOps.

Uso: python tools/gerar_dados.py entrada.json [--dados dados.json] [--saida dados.json]

O dados.json anterior é a fonte do histórico (Snapshots, Velocity, CycleTime, LeadTime...) e dos
valores que não vêm do ADO. Nada é gravado se alguma validação falhar.

entrada.json (caminhos relativos à pasta do próprio entrada.json):
{
  "agora": "2026-12-22T15:50:00-03:00",
  "iteracao": {"name": "...", "path": "...", "startDate": "AAAA-MM-DD", "finishDate": "AAAA-MM-DD"},
  "ids": [ids na ordem da query da sprint],
  "itens": ["lote1.txt", ...],           saída bruta de wit_work_item get_batch (com ou sem cabeçalho)
  "impedimentos": [ids],                 itens da sprint com Custom.Impedimento = True
  "folgas_time": ["AAAA-MM-DD"],         days off do time na sprint; sem o campo, valem os da última leitura (opcional)
  "impedidos_desde": {"id": "AAAA-MM-DD"},                                     (opcional)
  "indicadores": {"Bugs": 0, ...},       contagens das Shared Queries; omita a que falhar
  "features": ["features.txt"],          saída bruta de get_batch das features já listadas (opcional)
  "ocultar": ["Nome de cliente"],        termos trocados por [cliente] nos títulos (opcional)
  "motivos_carryover": {"10012": "Dependência"},   motivo por ID; texto vazio apaga (opcional)
  "manuais": {"CycleTime": {"Dez": [54]}, "Sprint": {"Horas Planejadas": [324]}}  (opcional)
}
"""
import argparse
import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone

BRT = timezone(timedelta(hours=-3))
ORG = "https://dev.azure.com/4TAX-OUTBOUND/4TAX-OUTBOUND/"
BOARD = ORG + "_sprints/taskboard/Melhorias%20Backend%20-%20Outbound%20Cloud%20Product/"
ABAS = ["Sprint", "Impedimentos", "Burndown", "Velocity", "CycleTime", "LeadTime", "Outros Indicadores",
        "Indicadores de Produto", "Features", "Itens", "Dependencias", "Snapshots", "Config", "Capacidade",
        "Alertas_Status"]
MANUAIS = {"Sprint", "Velocity", "CycleTime", "LeadTime", "Indicadores de Produto", "Features", "Config",
           "Capacidade", "Alertas_Status"}
CAB_ITENS = ["ID", "Título", "Tipo", "Estado", "Responsável", "Equipe", "Sprint", "ID Pai", "Estimativa Original (h)",
             "Trabalho Concluído (h)", "Trabalho Restante (h)", "Atividade", "Data Criação", "Data Início",
             "Data Conclusão", "Data Entrada na Sprint", "Última Atualização", "Link", "Acordo da Sprint",
             "Data Mudança de Estado", "Prioridade", "Sprints Anteriores", "Motivo do Carry-over"]
OUTROS = ["Impedimentos Fora da Sprint", "Bugs", "Em Refinamento", "Aguardando Homologação", "Aguardando Deploy PRD"]
TIPOS_TRABALHO = {"task", "bug", "bug api"}
A_FAZER = {"to do"}
ANDAMENTO = {"em andamento", "revisão técnica", "em testes técnicos"}
CONCLUIDO = {"done", "concluído", "removed"}
ENCERRADO = CONCLUIDO | {"removido"}  # não gera carry-over
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


class Erro(Exception):
    pass


def r2(n):
    n = round(n + 1e-9, 2)
    return int(n) if n == int(n) else n


def soma(linhas, col):
    return r2(sum(l[col] for l in linhas if isinstance(l[col], (int, float))))


def ler_lote(caminho):
    """Lê a saída bruta de uma ferramenta MCP, ignorando as linhas de aviso antes e depois do JSON."""
    texto = open(caminho, encoding="utf-8").read()
    if re.match(r'\s*\[\s*\{\s*"type":\s*"text"', texto):  # na nuvem a saída vem embrulhada em blocos de texto
        texto = "\n".join(p.get("text", "") for p in json.loads(texto))
    m = re.search(r"^\[", texto, re.M)
    if not m:
        raise Erro(f"{caminho}: não encontrei a lista de itens")
    return {w["id"]: w["fields"] for w in json.JSONDecoder().raw_decode(texto[m.start():])[0]}


def ler_capacidade(caminho, uteis, horas_dia):
    """Capacidade do ADO: horas por dia viram % da jornada da Config; ausência em feriado não conta de novo."""
    texto = open(caminho, encoding="utf-8").read()
    if re.match(r'\s*\[\s*\{\s*"type":\s*"text"', texto):
        texto = "\n".join(p.get("text", "") for p in json.loads(texto))
    m = re.search(r"^\{", texto, re.M)
    if not m:
        raise Erro(f"{caminho}: não encontrei a capacidade do time")
    linhas = []
    for p in json.JSONDecoder().raw_decode(texto[m.start():])[0]["teamMembers"]:
        horas = sum(a.get("capacityPerDay") or 0 for a in p.get("activities", []))
        fora = {d for o in p.get("daysOff", []) for d in uteis
                if o["start"][:10] <= d.isoformat() <= o["end"][:10]}
        linhas.append([p["teamMember"]["displayName"], r2(horas / horas_dia * 100), len(fora)])  # 0 h fica como 0%
    return sorted(linhas)


def ler_lotes(base, nomes):
    itens = {}
    for n in nomes:
        itens.update(ler_lote(os.path.join(base, n)))
    return itens


def instante(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(BRT) if iso else None


def data_hora(iso):
    d = instante(iso)
    return d.strftime("%Y-%m-%d %H:%M") if d else ""


def pessoa(v):
    nome = v.get("displayName", "") if isinstance(v, dict) else str(v or "")
    return re.sub(r"\s*<[^>]*>", "", nome).strip()


def dias_uteis(ini, fim, feriados):
    out, d = [], ini
    while d <= fim:
        if d.weekday() < 5 and d.isoformat() not in feriados:
            out.append(d)
        d += timedelta(days=1)
    return out


def mapa(linhas):
    return {l[0]: l[1] for l in linhas[1:] if l and l[0] != ""}


def sprints_anteriores(velho, atual):
    """Na virada, acrescenta a sprint anterior aos itens que não foram encerrados nela."""
    if not velho:
        return ""
    if velho[6] == atual or velho[3].lower() in ENCERRADO:
        return velho[21]
    return "; ".join(x for x in (velho[21], velho[6]) if x)


def aplicar_manuais(abas, manuais):
    for aba, linhas in manuais.items():
        if aba not in MANUAIS:
            raise Erro(f'"{aba}" é calculada; não aceita ajuste manual')
        for chave, valores in linhas.items():
            atual = next((l for l in abas[aba][1:] if str(l[0]) == str(chave)), None)
            if atual is None:
                atual = [chave] + [""] * (len(abas[aba][0]) - 1)
                abas[aba].append(atual)
            atual[1:1 + len(valores)] = valores


def gerar(ent, ant, base="."):
    abas = json.loads(json.dumps(ant["abas"]))
    agora = datetime.fromisoformat(ent["agora"]).astimezone(BRT) if ent.get("agora") else datetime.now(BRT)
    hoje = agora.date()
    manuais = ent.get("manuais", {})
    termos = [re.compile(re.escape(t), re.I) for t in ent.get("ocultar", [])]

    def titulo(t):
        for rx in termos:
            t = rx.sub("[cliente]", t)
        return t.replace("[[cliente]]", "[cliente]")

    aplicar_manuais(abas, {k: v for k, v in manuais.items() if k not in ("Sprint", "Velocity")})

    it = ent["iteracao"]
    nome = it["name"]
    ini, fim = date.fromisoformat(it["startDate"][:10]), date.fromisoformat(it["finishDate"][:10])
    cfg = mapa(abas["Config"])
    feriados = set(re.findall(r"\d{4}-\d{2}-\d{2}", str(cfg.get("Feriados", ""))))
    # Days off do time (ADO) entram em Feriados. Guarda-se quais vieram do ADO para que um day off cancelado saia
    # da lista sem apagar os feriados cadastrados pelo dono nem os days off de sprints anteriores.
    folgas = set(ant.get("folgas_time", []))
    if "folgas_time" in ent:
        desta = {f for f in folgas if ini.isoformat() <= f <= fim.isoformat()}
        feriados -= desta
        novas = set(ent["folgas_time"]) - feriados
        folgas = (folgas - desta) | novas
        feriados |= novas
        for l in abas["Config"][1:]:
            if l[0] == "Feriados":
                l[1] = ";".join(sorted(feriados))
    uteis = dias_uteis(ini, fim, feriados)
    for l in abas["Config"][1:]:
        if l[0] == "Data início da sprint":
            l[1] = ini.isoformat()
        elif l[0] == "Data fim da sprint":
            l[1] = fim.isoformat()

    # ---- Itens
    brutos, ids = ler_lotes(base, ent["itens"]), ent["ids"]
    if not ids or len(ids) != len(set(ids)):
        raise Erro("lista de IDs da sprint vazia ou com duplicatas")
    faltam = [i for i in ids if i not in brutos]
    if faltam:
        raise Erro(f"itens não lidos do ADO: {faltam}")
    antes = {l[0]: l + [""] * (len(CAB_ITENS) - len(l)) for l in abas["Itens"][1:]}
    motivos = ent.get("motivos_carryover", {})
    estranhos = set(motivos) - {str(i) for i in ids}
    if estranhos:
        raise Erro(f"motivos_carryover com itens fora da sprint: {sorted(estranhos)}")
    itens = []
    for i in ids:
        f = brutos[i]
        if f["System.IterationPath"] != it["path"]:
            raise Erro(f"item {i} está em {f['System.IterationPath']}, fora da sprint atual")
        velho = antes.get(i)
        criado = data_hora(f["System.CreatedDate"])
        h = lambda c: f.get("Microsoft.VSTS.Scheduling." + c, "")
        itens.append([
            i, titulo(f["System.Title"].strip()), f["System.WorkItemType"], f["System.State"],
            pessoa(f.get("System.AssignedTo")), velho[5] if velho else "4TAX-OUTBOUND", nome,
            f.get("System.Parent", ""), h("OriginalEstimate"), h("CompletedWork"), h("RemainingWork"),
            f.get("Microsoft.VSTS.Common.Activity", ""), criado,
            data_hora(f.get("Microsoft.VSTS.Common.ActivatedDate")), data_hora(f.get("Microsoft.VSTS.Common.ClosedDate")),
            # item já conhecido mantém a data; item novo entra no início da sprint ou, se posterior, na criação
            velho[15] if velho else max(criado[:10], ini.isoformat()),
            data_hora(f.get("System.ChangedDate")), velho[17] if velho else "",
            f.get("Custom.AcordodaSprint", ""), data_hora(f.get("Microsoft.VSTS.Common.StateChangeDate")),
            f.get("Microsoft.VSTS.Common.BacklogPriority", ""), sprints_anteriores(velho, nome),
            motivos.get(str(i), velho[22] if velho else "")])
    abas["Itens"] = [CAB_ITENS] + itens

    trabalho = [l for l in itens if l[2].lower() in TIPOS_TRABALHO]
    conta = lambda estados: sum(l[3].lower() in estados for l in trabalho)
    pais = {l[7] for l in itens}
    folhas = [l for l in itens if l[0] not in pais]
    estimado, concluido, restante = soma(folhas, 8), soma(folhas, 9), soma(folhas, 10)
    pbis = [l for l in itens if l[2] == "Product Backlog Item"]

    # ---- Snapshots (só em dia útil da sprint; uma linha por dia)
    if hoje in uteis:
        linha = [hoje.isoformat(), nome, estimado, concluido, restante, len(pbis),
                 sum(l[3] == "Done" for l in pbis)]
        abas["Snapshots"] = [abas["Snapshots"][0]] + sorted(
            [l for l in abas["Snapshots"][1:] if (l[0], l[1]) != (linha[0], nome)] + [linha])

    # ---- Sprint
    sp_ant = mapa(abas["Sprint"])
    nova = sp_ant.get("Nome da Sprint") != nome
    planejado = estimado if nova else sp_ant["Horas Planejadas"]
    planejado = manuais.get("Sprint", {}).get("Horas Planejadas", [planejado])[0]
    dia = 0 if hoje < ini else len([d for d in uteis if d <= hoje])
    fazer, andam, feito = conta(A_FAZER), conta(ANDAMENTO), conta(CONCLUIDO)
    total, horas = fazer + andam + feito, soma(itens, 9)
    pct = lambda a, b: (f"{a / b * 100:.1f}".replace(".", ",") + "%") if b else ""
    obs = {l[0]: l[2] if len(l) > 2 else "" for l in abas["Sprint"][1:]}
    novo = {
        "Nome da Sprint": nome, "Link Azure DevOps": BOARD + it["path"].replace("\\", "/").replace(" ", "%20"),
        "Data Início": ini.isoformat(), "Data Fim": fim.isoformat(), "Dia Atual": dia, "Total de Dias": len(uteis),
        "Impedimentos (qtd.)": len(ent["impedimentos"]), "A Fazer (qtd.)": fazer, "Em Andamento (qtd.)": andam,
        "Concluído (qtd.)": feito, "Horas Trabalhadas": horas, "Horas Planejadas": planejado,
        "% Tempo Decorrido": pct(dia, len(uteis)), "Total de Itens": total, "% A Fazer": pct(fazer, total),
        "% Em Andamento": pct(andam, total), "% Concluído": pct(feito, total), "% Horas Utilizadas": pct(horas, planejado)}
    abas["Sprint"] = [["Campo", "Valor", "Observação"]] + [[k, v, obs.get(k, "")] for k, v in novo.items()]

    # ---- Impedimentos: dias corridos desde que o campo Impedimento foi marcado
    desde = {}
    for i in ent["impedimentos"]:
        if i not in brutos:
            raise Erro(f"impedimento {i} não está entre os itens lidos")
        k = str(i)
        desde[k] = ent.get("impedidos_desde", {}).get(k) or ant.get("impedidos_desde", {}).get(k) or hoje.isoformat()
    abas["Impedimentos"] = [abas["Impedimentos"][0]] + sorted(
        ([k, titulo(brutos[int(k)]["System.Title"].strip()), (hoje - date.fromisoformat(d)).days] for k, d in desde.items()),
        key=lambda l: -l[2])

    # ---- Burndown: cada medição entra no seu dia útil; dia sem medição fica vazio
    medidas = {l[0]: l for l in abas["Snapshots"][1:] if l[1] == nome}
    burn, n = [], len(uteis)
    ideal0 = medidas[min(medidas)][2] if medidas else ""
    for k, d in enumerate(uteis):
        ideal = "" if ideal0 == "" else ideal0 if k == 0 else round(ideal0 * (n - 1 - k) / (n - 1) + 1e-9, 1)
        real = medidas[d.isoformat()][4] if d.isoformat() in medidas else ""
        burn.append([f"D{k + 1}", ideal, real, "" if "" in (real, ideal) else r2(real - ideal)])
    abas["Burndown"] = [abas["Burndown"][0]] + burn

    # ---- Velocity: a linha da sprint atual é recalculada; as anteriores ficam congeladas
    vel = {l[0]: l for l in abas["Velocity"][1:]}
    atraso = vel[nome][3] if nome in vel else 0
    incompleto = soma([l for l in itens if l[3].lower() in ANDAMENTO], 10)
    vel[nome] = [nome, planejado, horas, atraso, incompleto, 0, ""]
    for chave, valores in manuais.get("Velocity", {}).items():
        l = vel.setdefault(chave, [chave, 0, 0, 0, 0, 0, ""])
        l[1:1 + len(valores)] = valores
    for l in vel.values():
        l[5] = r2(l[2] + l[3] + l[4])
        l[6] = f"{l[5] / l[1] * 100:.0f}%" if l[1] else ""
    abas["Velocity"] = [abas["Velocity"][0]] + list(vel.values())

    # ---- Outros indicadores (o que não foi lido mantém o valor anterior)
    out = mapa(abas["Outros Indicadores"])
    estranhos = set(ent.get("indicadores", {})) - set(OUTROS)
    if estranhos:
        raise Erro(f"indicadores desconhecidos: {sorted(estranhos)}")
    out.update(ent.get("indicadores", {}))
    abas["Outros Indicadores"] = [["Campo", "Valor"]] + [[k, out[k]] for k in OUTROS]

    # ---- Capacidade: vem do ADO quando lida; só contam as ausências que ainda vão acontecer
    if ent.get("capacidade"):
        abas["Capacidade"] = [abas["Capacidade"][0]] + ler_capacidade(
            os.path.join(base, ent["capacidade"]), [d for d in uteis if d > hoje], float(cfg["Horas por dia por pessoa"]))

    # ---- Features: título e status vêm do ADO; o progresso é mantido
    feats = ler_lotes(base, ent.get("features", []))
    for l in abas["Features"][1:]:
        if l[0] in feats:
            l[1], l[2] = feats[l[0]]["System.Title"].strip(), feats[l[0]]["System.State"]
        l[1] = titulo(l[1])

    novo_json = {
        "versao": 1, "atualizado_em": agora.isoformat(timespec="seconds"), "origem": "Azure DevOps (4TAX-OUTBOUND)",
        "nao_atualizados": sorted(set(OUTROS) - set(ent.get("indicadores", {}))) + ([] if feats else ["Features"]),
        "impedidos_desde": desde, "folgas_time": sorted(folgas), "abas": {a: abas[a] for a in ABAS + [x for x in ("Fluxo",) if x in abas]}}
    validar(novo_json, ant, ids)
    return novo_json


def validar(dados, ant=None, ids=None):
    abas = dados["abas"]
    faltam = [a for a in ABAS if len(abas.get(a, [])) < 1]
    if faltam:
        raise Erro(f"abas ausentes: {faltam}")
    texto = json.dumps(dados, ensure_ascii=False)
    if EMAIL.search(texto):
        raise Erro("há e-mail nos dados; não publicar")
    if re.search(r"NaN|Infinity", texto):
        raise Erro("há número inválido nos dados")
    if ids is not None and [l[0] for l in abas["Itens"][1:]] != ids:
        raise Erro("Itens difere da query da sprint")
    if ant:
        for a in ("Snapshots", "Velocity", "CycleTime", "LeadTime"):
            chave = (lambda l: (l[0], l[1])) if a == "Snapshots" else (lambda l: l[0])
            sumiu = {chave(l) for l in ant["abas"][a][1:]} - {chave(l) for l in abas[a][1:]}
            if sumiu:
                raise Erro(f"histórico perdido em {a}: {sorted(sumiu)}")


def gravar(dados, caminho):
    """Uma linha do arquivo por linha de aba: o diff do git mostra o que mudou."""
    d = lambda v: json.dumps(v, ensure_ascii=False)
    topo = ",\n".join(f"  {d(k)}: {d(v)}" for k, v in dados.items() if k != "abas")
    abas = ",\n".join(f"    {d(a)}: [\n" + ",\n".join("      " + d(l) for l in ls) + "\n    ]" for a, ls in dados["abas"].items())
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("{\n" + topo + ',\n  "abas": {\n' + abas + "\n  }\n}\n")
    json.load(open(tmp, encoding="utf-8"))
    os.replace(tmp, caminho)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    raiz = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dados.json")
    ap = argparse.ArgumentParser(description="Gera o dados.json da dashboard Outbound")
    ap.add_argument("entrada")
    ap.add_argument("--dados", default=raiz, help="dados.json anterior (histórico)")
    ap.add_argument("--saida", help="padrão: o mesmo arquivo de --dados")
    a = ap.parse_args()
    try:
        ent = json.load(open(a.entrada, encoding="utf-8"))
        ant = json.load(open(a.dados, encoding="utf-8"))
        novo = gerar(ent, ant, os.path.dirname(os.path.abspath(a.entrada)))
    except (Erro, KeyError, ValueError, OSError) as e:
        sys.exit(f"ERRO, nada foi gravado: {type(e).__name__}: {e}")
    gravar(novo, a.saida or a.dados)
    ids_a, ids_n = ({l[0] for l in x["abas"]["Itens"][1:]} for x in (ant, novo))
    print("Gerado em", novo["atualizado_em"])
    for k, v, *_ in novo["abas"]["Sprint"][1:]:
        print(f"  {k}: {v}")
    for k, v in novo["abas"]["Outros Indicadores"][1:]:
        print(f"  {k}: {v}")
    print("  Última medição:", novo["abas"]["Snapshots"][-1])
    print("  Itens novos:", sorted(ids_n - ids_a), "| saíram:", sorted(ids_a - ids_n))
    print("  Não atualizados nesta execução:", novo["nao_atualizados"] or "nenhum")


if __name__ == "__main__":
    main()
