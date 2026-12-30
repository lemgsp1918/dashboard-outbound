"""Seção "Fluxo" do dados.json: o histórico dos cards que a aba Fluxo de decisão usa.

Chamado por atualizar_dashboard_fiscal.py a cada atualização. Só lê o Azure DevOps.
A seção guarda fatos (datas, tags e o que o comentário contém). Quem decide a fila é a página, em C.decisao.
O texto dos comentários nunca é gravado, porque a dashboard é pública.
"""
import html
import re

import gerar_dados as g

TAG_TRIAGEM, TAG_HEAD = "triagem lt", "escalado head"
MOTIVO = re.compile(r"^(aguardando|motivo)\b", re.I)  # tags aceitas como motivo do impedimento
CAB = ["ID", "Última Movimentação", "Tipo da Movimentação", "Impedido Desde", "Impedimento Retirado Em", "Motivo",
       "Comentário no Impedimento", "Cita Pessoa", "Cita Data", "Triagem LT Em", "Escalado Head Em", "Revisor", "Leitura"]
HORAS = ("Microsoft.VSTS.Scheduling.CompletedWork", "Microsoft.VSTS.Scheduling.RemainingWork")
DATA = re.compile(r"(?<![\d/])(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])(/\d{2,4})?(?![\d/])")


def candidato(tipo, estado):
    """Só Task/Bug com o desenvolvimento iniciado. Em "To do" não entra, nem com impedimento (decisão do dono)."""
    return tipo.lower() in g.TIPOS_TRABALHO and estado.lower() in g.ANDAMENTO


def tags(f):
    return [t.strip() for t in (f.get("System.Tags") or "").split(";") if t.strip()]


def ler_comentario(texto):
    """(cita pessoa, cita data); links saem antes, para que números de um endereço não pareçam data."""
    pessoa = "data-vss-mention=\"version:2.0" in texto
    limpo = re.sub(r"https?://\S+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto)))
    return pessoa, bool(DATA.search(limpo))


def analisar(ident, revisoes, mascarar=lambda t: t):
    """Uma linha da seção Fluxo a partir das revisões do card, da mais antiga para a mais nova."""
    quando = lambda f: g.data_hora(f["System.ChangedDate"])
    horas = lambda f: tuple(f.get(c) or 0 for c in HORAS)  # vazio e zero são a mesma coisa
    mov, tipo, desde, retirado = quando(revisoes[0]), "Criação", "", ""
    marcos, coment, ant = {TAG_TRIAGEM: "", TAG_HEAD: ""}, [], None
    for f in revisoes:
        q = quando(f)
        if ant is not None:
            if f["System.State"] != ant["System.State"]:
                mov, tipo = q, "Mudança de estado"
            elif horas(f) != horas(ant):
                mov, tipo = q, "Mudança de horas"
        imp, antes = bool(f.get("Custom.Impedimento")), bool(ant and ant.get("Custom.Impedimento"))
        if imp and not antes:
            desde, retirado = q, ""
        elif antes and not imp:
            desde, retirado = "", q
        agora, velhas = ({t.lower() for t in tags(x)} if x else set() for x in (f, ant))
        for t in marcos:
            marcos[t] = "" if t not in agora else marcos[t] if t in velhas else q
        if f.get("System.History"):
            coment.append((q, *ler_comentario(f["System.History"])))
        ant = f
    # vale o comentário feito do dia em que o impedimento foi marcado em diante
    validos = [c for c in coment if desde and c[0][:10] >= desde[:10]]
    # pessoa e data precisam estar no mesmo comentário para contar como plano; senão, mostra o mais completo
    melhor = max(validos, key=lambda c: (c[1] + c[2], c[0]), default=None)
    sn = lambda v: "Sim" if v else "Não"
    campo = str(ant.get("Custom.MotivodoImpediento") or "").strip()  # nem todo projeto tem este campo
    motivo = "; ".join(mascarar(t) for t in ([campo] if campo else []) + [t for t in tags(ant) if MOTIVO.match(t)])
    return [ident, mov, tipo, desde, retirado, motivo, sn(melhor), sn(melhor and melhor[1]), sn(melhor and melhor[2]),
            marcos[TAG_TRIAGEM], marcos[TAG_HEAD], g.pessoa(ant.get("Microsoft.VSTS.Common.ReviewedBy")), "OK"]


def revisoes(az, ident):
    out = []
    while True:
        lote = az.pedir(f"/_apis/wit/workItems/{ident}/revisions", **{"$top": 200, "$skip": len(out)})["value"]
        out += [r["fields"] for r in lote]
        if len(lote) < 200:
            return out


def coletar(az, itens, impedidos, ocultar, avisos):
    """itens: linhas da seção Itens, sem o cabeçalho. Card sem histórico vai para a fila Não calculável.

    impedidos é passado pela rotina, mas não é usado: o impedimento sai do histórico de cada card.
    """
    def mascarar(t):
        for c in ocultar:
            t = re.sub(re.escape(c), "[cliente]", t, flags=re.I)
        return t

    alvo = [l[0] for l in itens if candidato(l[2], l[3])]
    linhas, falhas = [], []
    for i in alvo:
        try:
            linhas.append(analisar(i, revisoes(az, i), mascarar))
        except Exception as e:
            falhas.append(i)
            erro = e
            linhas.append([i] + [""] * (len(CAB) - 2) + ["Falha ao ler o histórico"])
    if falhas and len(falhas) == len(alvo):
        raise RuntimeError(f"nenhum histórico foi lido: {erro}")
    if falhas:
        avisos.append(f"histórico não lido dos cards {falhas}: {erro}")
    return [CAB] + linhas
