"""Ajuste manual de um dia da escala 5x2 (T <-> F) com conferência das regras.

Usado pelo Cronograma: supervisor/admin clica na célula, vê os avisos e salva.
O ajuste fica como origem "manual" e já vale (publicado)."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.db.models import Colaborador
from app.escala5x2.models import EscalaDia
from app.escala5x2.regras import (
    TRABALHA, EQUIPES_ESCALA, eh_aprendiz, carregar_grade, feriados_set, get_config, inicio_semana, minimo, periodo_de, pessoas_da_escala, tipo_dia,
)

CODIGOS = ("T", "F", "TR")  # TR = treinamento CIEE (só aprendiz)
NAO_FOLGA = {"FÉR", "AT", "TR"}  # ausências que não contam como folga da escala


def _fmt(d: date) -> str:
    return d.strftime("%d/%m")


def avaliar(db: Session, alvo: Colaborador, d: date, codigo: str) -> dict:
    """Simula o ajuste e devolve os avisos, sem gravar."""
    cfg = get_config(db)
    avisos: list[dict] = []
    if eh_aprendiz(alvo, cfg):
        return {"codigo_antes": carregar_grade(db, [alvo], d, d).get((alvo.id, d)), "avisos": [{"nivel": "info", "texto": "Aprendiz: escala fixa (seg–sex, sáb/dom folga). TR = dia de treinamento CIEE; não entra na cobertura."}]}
    ini, fim = inicio_semana(d) - timedelta(days=7), inicio_semana(d) + timedelta(days=13)
    g = carregar_grade(db, [alvo], ini, fim)
    antes = g.get((alvo.id, d))
    g[(alvo.id, d)] = codigo

    # folgas da semana (segunda a domingo)
    s0 = inicio_semana(d)
    folgas = [x for x in (s0 + timedelta(days=i) for i in range(7)) if g.get((alvo.id, x)) not in TRABALHA and g.get((alvo.id, x)) not in NAO_FOLGA and (alvo.id, x) in g]
    if len(folgas) != 2:
        avisos.append({"nivel": "atencao", "texto": f"{alvo.nome.split()[0]} fica com {len(folgas)} folga(s) na semana de {_fmt(s0)} a {_fmt(s0 + timedelta(days=6))} (a regra é 2)."})

    # dias seguidos de trabalho (máx. 5)
    a = d
    while g.get((alvo.id, a - timedelta(days=1))) in TRABALHA:
        a -= timedelta(days=1)
    b = d
    while g.get((alvo.id, b + timedelta(days=1))) in TRABALHA:
        b += timedelta(days=1)
    if g.get((alvo.id, d)) in TRABALHA and (b - a).days + 1 > 5:
        avisos.append({"nivel": "atencao", "texto": f"{(b - a).days + 1} dias seguidos de trabalho ({_fmt(a)} a {_fmt(b)}); o máximo é 5."})

    # cobertura do dia, no mesmo período
    per = periodo_de(alvo)
    if per and alvo.equipe in EQUIPES_ESCALA:
        grupo = [p for p in pessoas_da_escala(db, alvo.equipe, cfg, incluir_fixos=True) if periodo_de(p) == per]
        if alvo.id not in [p.id for p in grupo]:
            grupo.append(alvo)
        gg = carregar_grade(db, grupo, d, d)
        gg[(alvo.id, d)] = codigo
        trab = sum(1 for p in grupo if gg.get((p.id, d)) in TRABALHA)
        fer = feriados_set(db, d, d)
        tem_fer = any(gg.get((p.id, d)) == "FÉR" for p in grupo)
        minimo_dia = minimo(cfg, alvo.equipe, per, d, tipo_dia(d, fer), tem_fer)
        if minimo_dia and trab < minimo_dia:
            avisos.append({"nivel": "atencao", "texto": f"Cobertura {per} em {_fmt(d)}: {trab} trabalhando, mínimo {minimo_dia}."})
        elif minimo_dia:
            avisos.append({"nivel": "info", "texto": f"Cobertura {per} em {_fmt(d)}: {trab} trabalhando (mínimo {minimo_dia})."})
    return {"codigo_antes": antes, "avisos": avisos}


def validar_pedido(db: Session, alvo: Colaborador, d: date, codigo: str) -> str | None:
    """Mensagem de bloqueio, ou None se pode ajustar."""
    if codigo not in CODIGOS:
        return "Código inválido: use T (trabalha), F (folga) ou TR (treinamento, só aprendiz)."
    if codigo == "TR" and not eh_aprendiz(alvo, get_config(db)):
        return "TR (treinamento CIEE) vale só para aprendiz."
    if alvo.escala_tipo != "5x2" or alvo.equipe not in EQUIPES_ESCALA:
        return "Só dá para ajustar a escala 5x2 do Suporte N1/N2."
    g = carregar_grade(db, [alvo], d, d, incluir_rascunho=True)
    atual = g.get((alvo.id, d))
    if atual in ("FÉR", "AT"):
        return "Esse dia é férias/atestado; ajuste pela tela de férias ou atestados."
    if atual in ("FS", "FC", "SOL"):
        return "Esse dia tem uma folga solicitada (FS/FC); cancele ou altere pela solicitação."
    r = db.query(EscalaDia).filter(EscalaDia.colaborador_id == alvo.id, EscalaDia.data == d).first()
    if r is not None and r.status == "rascunho":
        return "Há um rascunho do gerador neste dia; publique ou descarte o rascunho antes de ajustar."
    return None


def aplicar_ajuste(db: Session, alvo: Colaborador, d: date, codigo: str) -> str | None:
    r = db.query(EscalaDia).filter(EscalaDia.colaborador_id == alvo.id, EscalaDia.data == d).first()
    antes = r.codigo if r else None
    if r:
        r.codigo, r.origem, r.status, r.codigo_publicado = codigo, "manual", "publicada", None
    else:
        db.add(EscalaDia(colaborador_id=alvo.id, data=d, codigo=codigo, origem="manual", status="publicada"))
    db.commit()
    return antes
