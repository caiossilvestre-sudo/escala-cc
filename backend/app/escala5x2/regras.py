"""Regras da escala 5x2 (N1/N2) — vindas do histórico de decisões de 11/12/2026.
Tudo que valida (folga, férias) e o gerador automático usam as MESMAS funções daqui."""
from __future__ import annotations

import copy
import json
import unicodedata
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models import Atestado, Aviso, Colaborador, Configuracao, Feriado, Ferias, SolicitacaoFolga
from app.escala5x2.models import EscalaDia, EscalaRevisao, FeriasAnalise

EQUIPES_ESCALA = ("Suporte N1", "Suporte N2")
TRABALHA = {"T", "P"}
FOLGAS = {"F", "FC", "FS", "FE", "FÉR", "AT", "OFF", "SOL", "TR"}
DIAS_PT = ["seg", "ter", "qua", "qui", "sex", "sáb", "dom"]

_MIN_N1_DEZ = {"Matutino": {"util": 4, "sab": 2, "dom": 2, "fer": 2, "util_ferias": 3},
               "Vespertino": {"util": 3, "sab": 2, "dom": 2, "fer": 2, "util_ferias": 3}}
_MIN_N1_JAN = {"Matutino": {"util": 2, "sab": 2, "dom": 2, "fer": 2, "util_ferias": 2},
               "Vespertino": {"util": 3, "sab": 2, "dom": 2, "fer": 2, "util_ferias": 3}}
_MIN_N2 = {"Matutino": {"util": 3, "sab": 2, "dom": 1, "fer": 1, "util_ferias": 2},
           "Vespertino": {"util": 3, "sab": 2, "dom": 1, "fer": 1, "util_ferias": 2}}

CONFIG_PADRAO = {
    "mulheres": ["Janaina", "Mayara"],          # domingo sim, domingo não + 2 domingos de folga/mês
    "fixos_semana": ["Carlos"],                 # seg–sex fixos, folgam sáb/dom (madrugada)
    "fixos_trabalham_feriado": ["Carlos"],      # Carlos trabalha seg–sex inclusive feriados; aprendiz não
    # jovem aprendiz: escala fixa seg–sex, sáb/dom F, feriado FE; 1 dia da semana de treinamento CIEE (código TR),
    # que varia: marque no Cronograma (clique na célula > TR) ou fixe um dia padrão em "treino_padrao" (0=seg ... 4=sex)
    "aprendizes": ["João Celso", "João C S N S", "Beatriz", "Flávio"],  # no cadastro o nome vem abreviado ("JOÃO C S N S")
    "treino_padrao": {},
    "exatos": {"Suporte N1": ["dom", "fer"], "Suporte N2": ["sab", "dom", "fer"]},  # dias em que o quadro é EXATO (nem mais, nem menos)
    "folgas_fixas": {"Hugo": ["2027-01-01", "2027-01-02"]},  # folgas combinadas (nome → datas), entram como F
    "max_dias_seguidos": 5,
    "folgas_por_semana": 2,
    "fc_ate_plantao": "2099-12-31",  # feriado é PLANTÃO (P) com folga compensatória (FC) até esta data (21/12: voltou a valer; antes era até 13/12)
    # mínimos de analistas por período. "ate": última data em que o bloco vale (None = sem fim)
    "minimos": {
        "Suporte N1": [{"ate": "2027-01-03", **copy.deepcopy(_MIN_N1_DEZ)}, {"ate": None, **copy.deepcopy(_MIN_N1_JAN)}],
        "Suporte N2": [{"ate": None, **copy.deepcopy(_MIN_N2)}],
    },
}


# ---------------- util ----------------
def norm(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "")
    return "".join(ch for ch in s if unicodedata.category(ch) != "Mn").lower().strip()


def fmt(d: date) -> str:
    return d.strftime("%d/%m")


def inicio_semana(d: date) -> date:
    return d - timedelta(days=d.weekday())


def get_config(db: Session) -> dict:
    cfg = copy.deepcopy(CONFIG_PADRAO)
    row = db.get(Configuracao, "escala5x2_config")
    if row:
        try:
            cfg.update(json.loads(row.valor))
        except Exception:
            pass
    return cfg


def _h(hhmm: str | None) -> int:
    try:
        return int((hhmm or "08:00").split(":")[0])
    except Exception:
        return 8


def periodo_de(c: Colaborador) -> str | None:
    t = norm(c.turno or "")
    if t in ("madrugada",) or _h(c.horario_inicio) >= 22 or _h(c.horario_inicio) < 6:
        return "Madrugada"
    if t == "supervisor":
        return None
    if t in ("manha", "matutino"):
        return "Matutino"
    if t in ("tarde", "noite", "vespertino"):
        return "Vespertino"
    return "Matutino" if _h(c.horario_inicio) < 12 else "Vespertino"


def eh_aprendiz(c: Colaborador, cfg: dict) -> bool:
    n = norm(c.nome)
    return any(norm(f) in n for f in cfg.get("aprendizes", []))


def eh_fixo(c: Colaborador, cfg: dict) -> bool:
    n = norm(c.nome)
    return periodo_de(c) in ("Madrugada", None) or any(norm(f) in n for f in cfg["fixos_semana"]) or eh_aprendiz(c, cfg)


def codigo_fixo_aprendiz(c: Colaborador, d: date, cfg: dict, feriado: bool) -> str:
    """Código do dia de um aprendiz: sáb/dom F, feriado FE, dia de treinamento TR, senão T."""
    if d.weekday() >= 5:
        return "F"
    if feriado:
        return "FE"
    n = norm(c.nome)
    for nome, wd in (cfg.get("treino_padrao") or {}).items():
        if norm(nome) in n and d.weekday() == int(wd):
            return "TR"
    return "T"


def eh_mulher(c: Colaborador, cfg: dict) -> bool:
    n = norm(c.nome)
    return any(norm(f) in n for f in cfg["mulheres"])


def pessoas_da_escala(db: Session, equipe: str, cfg: dict, incluir_fixos: bool = False) -> list[Colaborador]:
    q = db.query(Colaborador).filter(Colaborador.equipe == equipe, Colaborador.status == "ativo", Colaborador.escala_tipo == "5x2")
    out = [c for c in q.order_by(Colaborador.nome).all()]
    return out if incluir_fixos else [c for c in out if not eh_fixo(c, cfg)]


def feriados_set(db: Session, ini: date, fim: date) -> dict[date, Feriado]:
    return {f.data: f for f in db.query(Feriado).filter(Feriado.data >= ini, Feriado.data <= fim).all()}


def tipo_dia(d: date, feriados: dict) -> str:
    f = feriados.get(d)
    if f is not None and f.tipo == "obrigatorio":  # ponto facultativo não conta como feriado
        return "fer"
    return {6: "dom", 5: "sab"}.get(d.weekday(), "util")


def minimo(cfg: dict, equipe: str, periodo: str, d: date, tipo: str, tem_ferias: bool) -> int:
    blocos = cfg["minimos"].get(equipe)
    if not blocos:
        return 0
    bloco = blocos[-1]
    for b in blocos:
        if b["ate"] is None or d <= date.fromisoformat(b["ate"]):
            bloco = b
            break
    p = bloco.get(periodo)
    if not p:
        return 0
    if tipo == "util" and tem_ferias:
        return p.get("util_ferias", p["util"])
    return p[tipo]


# ---------------- grade ----------------
def carregar_grade(db: Session, pessoas: list[Colaborador], ini: date, fim: date, incluir_rascunho: bool = False) -> dict:
    """{(colaborador_id, data): código}. Escala dia a dia + sobreposição de férias, atestado e folgas.
    Por padrão só vale o que está PUBLICADO (rascunho do gerador não conta); incluir_rascunho=True mostra o rascunho."""
    ids = [p.id for p in pessoas]
    g: dict = {}
    if not ids:
        return g
    for r in db.query(EscalaDia).filter(EscalaDia.colaborador_id.in_(ids), EscalaDia.data >= ini, EscalaDia.data <= fim):
        if r.status == "rascunho" and not incluir_rascunho:
            if r.codigo_publicado:
                g[(r.colaborador_id, r.data)] = r.codigo_publicado
            continue
        g[(r.colaborador_id, r.data)] = r.codigo
    for f in db.query(Ferias).filter(Ferias.colaborador_id.in_(ids), Ferias.status.in_(["aprovada", "enviado_rh"]), Ferias.data_fim >= ini, Ferias.data_inicio <= fim):
        d = max(f.data_inicio, ini)
        while d <= min(f.data_fim, fim):
            g[(f.colaborador_id, d)] = "FÉR"
            d += timedelta(days=1)
    for a in db.query(Atestado).filter(Atestado.colaborador_id.in_(ids), Atestado.data_fim >= ini, Atestado.data_inicio <= fim):
        d = max(a.data_inicio, ini)
        while d <= min(a.data_fim, fim):
            if g.get((a.colaborador_id, d)) != "FÉR":
                g[(a.colaborador_id, d)] = "AT"
            d += timedelta(days=1)
    for s in db.query(SolicitacaoFolga).filter(SolicitacaoFolga.colaborador_id.in_(ids), SolicitacaoFolga.status != "rejeitada", SolicitacaoFolga.data_solicitada >= ini, SolicitacaoFolga.data_solicitada <= fim):
        k = (s.colaborador_id, s.data_solicitada)
        if g.get(k) in ("FÉR", "AT", "FE"):
            continue
        if s.status == "aprovada":
            g[k] = "FS" if s.tipo == "folga_sindicato" else ("FC" if s.tipo == "folga_plantao" else "F")
        elif g.get(k) in TRABALHA or g.get(k) is None:
            g[k] = "SOL"  # pedida e ainda não decidida: já conta como ausência pra cobertura
    return g


def contar(g: dict, pessoas: list[Colaborador], d: date) -> int:
    return sum(1 for p in pessoas if g.get((p.id, d)) in TRABALHA)


def tem_dados(g: dict, pessoas: list[Colaborador], d: date) -> bool:
    return any((p.id, d) in g for p in pessoas)


def _rotulo_dia(d: date) -> str:
    return f"{DIAS_PT[d.weekday()]} {fmt(d)}"


# ---------------- validar folga ----------------
def validar_folga(db: Session, colab: Colaborador, data: date, tipo: str | None = None) -> dict:
    cfg = get_config(db)
    out = {"nivel": "ok", "mensagens": [], "sugestoes": []}
    if colab.equipe not in EQUIPES_ESCALA or eh_fixo(colab, cfg):
        return out
    periodo = periodo_de(colab)
    grupo = [p for p in pessoas_da_escala(db, colab.equipe, cfg) if periodo_de(p) == periodo]
    ini, fim = inicio_semana(data) - timedelta(days=1), inicio_semana(data) + timedelta(days=14)
    g = carregar_grade(db, grupo, ini, fim)
    feriados = feriados_set(db, ini, fim)

    def aviso(msg, nivel="aviso"):
        out["mensagens"].append(msg)
        if out["nivel"] != "bloqueio":
            out["nivel"] = nivel

    codigo = g.get((colab.id, data))
    if codigo in FOLGAS and codigo != "SOL":
        aviso(f"Você já está de folga em {_rotulo_dia(data)} ({codigo}).")
        return out
    if codigo == "SOL":
        aviso(f"Você já tem uma folga solicitada em {_rotulo_dia(data)}.")
        return out
    if not tem_dados(g, grupo, data):
        out["nivel"] = "sem_escala"
        out["mensagens"].append("Ainda não há escala lançada para essa data; a cobertura será conferida pelo supervisor.")
        return out

    def checar(d):
        tipo_d = tipo_dia(d, feriados)
        ferias_no_dia = any(g.get((p.id, d)) == "FÉR" for p in grupo)
        mini = minimo(cfg, colab.equipe, periodo, d, tipo_d, ferias_no_dia)
        depois = contar(g, grupo, d) - (1 if g.get((colab.id, d)) in TRABALHA else 0)
        return depois, mini

    depois, mini = checar(data)
    if depois < mini:
        aviso(f"Não dá para folgar em {_rotulo_dia(data)}: o {periodo} do {colab.equipe} ficaria com {depois} pessoa(s) e o mínimo é {mini}.", "bloqueio")
        for k in range(1, 15):
            for d in (data + timedelta(days=k), data - timedelta(days=k)):
                if len(out["sugestoes"]) >= 4 or d < date.today() or d.weekday() == 6 or tipo_dia(d, feriados) == "fer":
                    continue
                if d < ini or d > fim or g.get((colab.id, d)) not in TRABALHA:
                    continue
                dep, mi = checar(d)
                if dep >= mi:
                    out["sugestoes"].append(d.isoformat())
        if out["sugestoes"]:
            out["mensagens"].append("Dias com cobertura livre: " + ", ".join(_rotulo_dia(date.fromisoformat(s)) for s in sorted(out["sugestoes"])) + ".")
    ini_sem = inicio_semana(data)
    folgas_sem = sum(1 for k in range(7) if g.get((colab.id, ini_sem + timedelta(days=k))) in ("F", "FC", "FS", "SOL"))
    if folgas_sem >= cfg["folgas_por_semana"] and out["nivel"] != "bloqueio":
        aviso(f"Você já tem {folgas_sem} folgas nessa semana. Uma a mais reduz a carga semanal de 36h.")
    return out


# ---------------- férias ----------------
def analisar_ferias(db: Session, colab: Colaborador, ini: date, fim: date) -> dict:
    cfg = get_config(db)
    if colab.equipe not in EQUIPES_ESCALA or eh_fixo(colab, cfg):
        return {"nivel": "sem_escala", "resumo": "Esse colaborador não entra na escala 5x2 de cobertura; avalie manualmente.", "deficit": [], "sobrepostas": []}
    periodo = periodo_de(colab)
    grupo = [p for p in pessoas_da_escala(db, colab.equipe, cfg) if periodo_de(p) == periodo]
    g = carregar_grade(db, grupo, ini - timedelta(days=1), fim + timedelta(days=1))
    feriados = feriados_set(db, ini, fim)
    deficit, com_dados, d = [], 0, ini
    while d <= fim:
        if tem_dados(g, grupo, d):
            com_dados += 1
            if g.get((colab.id, d)) in TRABALHA:
                tipo_d = tipo_dia(d, feriados)
                ferias_no_dia = any(g.get((p.id, d)) == "FÉR" for p in grupo if p.id != colab.id)
                mini = minimo(cfg, colab.equipe, periodo, d, tipo_d, ferias_no_dia)
                depois = contar(g, grupo, d) - 1
                if depois < mini:
                    deficit.append({"data": d.isoformat(), "pessoas": depois, "minimo": mini})
        d += timedelta(days=1)
    outras = db.query(Ferias).filter(Ferias.colaborador_id != colab.id, Ferias.status != "rejeitada", Ferias.data_inicio <= fim, Ferias.data_fim >= ini).all()
    ids_grupo = {p.id for p in grupo}
    sobrepostas = []
    for f in outras:
        if f.colaborador_id in ids_grupo:
            c = db.get(Colaborador, f.colaborador_id)
            sobrepostas.append({"nome": c.nome if c else "?", "inicio": f.data_inicio.isoformat(), "fim": f.data_fim.isoformat()})
    total = (fim - ini).days + 1
    if com_dados == 0:
        return {"nivel": "sem_escala", "resumo": "Ainda não há escala lançada para esse período; a cobertura precisa ser avaliada manualmente.", "deficit": [], "sobrepostas": sobrepostas}
    if not deficit:
        resumo = f"Cobertura OK em todos os dias com escala lançada ({com_dados} de {total})."
        nivel = "ok"
    else:
        lista = ", ".join(f"{fmt(date.fromisoformat(x['data']))} ({x['pessoas']}/{x['minimo']})" for x in deficit[:8])
        resumo = f"Deixa o {periodo} abaixo do mínimo em {len(deficit)} dia(s): {lista}{'…' if len(deficit) > 8 else ''}."
        nivel = "atencao" if len(deficit) <= 3 else "inviavel"
    if sobrepostas:
        resumo += " Coincide com férias de " + ", ".join(s["nome"].split()[0] for s in sobrepostas) + " no mesmo período."
        if nivel == "ok":
            nivel = "atencao"
    if com_dados < total:
        resumo += f" Escala lançada só em {com_dados} dos {total} dias."
    return {"nivel": nivel, "resumo": resumo, "deficit": deficit, "sobrepostas": sobrepostas}


def registrar_analise_e_avisar(db: Session, ferias: Ferias, colab: Colaborador) -> dict:
    """Roda na hora em que a férias é solicitada: guarda a análise e avisa o(s) supervisor(es)."""
    res = analisar_ferias(db, colab, ferias.data_inicio, ferias.data_fim)
    row = db.get(FeriasAnalise, ferias.id)
    if row is None:
        row = FeriasAnalise(ferias_id=ferias.id, nivel=res["nivel"], resumo=res["resumo"], detalhes={"deficit": res["deficit"], "sobrepostas": res["sobrepostas"]})
        db.add(row)
    else:
        row.nivel, row.resumo, row.detalhes = res["nivel"], res["resumo"], {"deficit": res["deficit"], "sobrepostas": res["sobrepostas"]}
    dias = (ferias.data_fim - ferias.data_inicio).days + 1
    msg = (f"{colab.nome} solicitou férias de {ferias.data_inicio.strftime('%d/%m/%Y')} a {ferias.data_fim.strftime('%d/%m/%Y')} ({dias} dias). "
           f"Análise automática: {res['resumo']} Valide em Solicitações > Férias.")
    supervisores = [u for u in db.query(Colaborador).filter(Colaborador.role == "supervisor", Colaborador.status == "ativo").all()
                    if colab.equipe in ((u.equipes_gerenciadas or [u.equipe]))]
    destinos = supervisores or db.query(Colaborador).filter(Colaborador.role == "admin", Colaborador.status == "ativo").all()
    for u in destinos:
        db.add(Aviso(colaborador_id=u.id, tipo="ferias_para_validar", data=date.today(), canais=["painel"], mensagem=msg))
    db.commit()
    return res


def registrar_revisao(db: Session, ferias: Ferias, colab: Colaborador) -> None:
    """Férias aprovada: a escala do período precisa ser revista (e regenerada)."""
    if colab.equipe not in EQUIPES_ESCALA:
        return
    if db.query(EscalaRevisao).filter(EscalaRevisao.ferias_id == ferias.id, EscalaRevisao.status == "pendente").first():
        return
    db.add(EscalaRevisao(equipe=colab.equipe, data_inicio=inicio_semana(ferias.data_inicio), data_fim=ferias.data_fim,
                         motivo=f"Férias aprovadas de {colab.nome} ({ferias.data_inicio.strftime('%d/%m')} a {ferias.data_fim.strftime('%d/%m/%Y')}): rever a escala do período.",
                         ferias_id=ferias.id))
    db.commit()
