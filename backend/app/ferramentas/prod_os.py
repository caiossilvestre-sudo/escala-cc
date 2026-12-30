"""Histórico de O.S. do IXC na Produtividade: de 01/01/2026 até a véspera da Análise de O.S. (23/12/2026).

Nesse período ninguém conferia a O.S., então não há "aberta errada" nem "faltou informação". O que dá para saber é quantas
cada um abriu, o motivo e o desfecho: baixada pela própria equipe (visita evitada), técnico foi, ou técnico foi e estava normal."""
from collections import Counter
from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.models import Colaborador
from app.ferramentas import analise_os as A
from app.ferramentas.models import FtProdOs as Os

CHAVE_ATE = "produtividade_os_ate"
INICIO = date(2026, 1, 1)


def _txt(v, n=160) -> str | None:
    return str(v or "").strip()[:n] or None


def ler_linha(x: list) -> dict | None:
    """[número, status, abertura, quem abriu, quem baixou, diagnóstico, motivo]"""
    from app.ferramentas.produtividade import INICIO_OS
    if not isinstance(x, list) or len(x) != 7 or not str(x[0] or "").isdigit():
        return None
    try:
        dia = date.fromisoformat(str(x[2])[:10])
    except ValueError:
        return None
    if not INICIO <= dia < INICIO_OS:  # dali em diante vale a Análise de O.S.
        return None
    return {"os_id": str(x[0])[:20], "dia": dia, "por": _txt(x[3]), "executor": _txt(x[4]), "diagnostico": _txt(x[5]), "motivo": _txt(x[6])}


def gravar_lote(db: Session, linhas: list) -> dict:
    fichas = {f["os_id"]: f for f in (ler_linha(x) for x in linhas) if f}
    ja = {n for (n,) in db.query(Os.os_id).filter(Os.os_id.in_(list(fichas)))}
    db.bulk_insert_mappings(Os, [f for n, f in fichas.items() if n not in ja])
    db.bulk_update_mappings(Os, [f for n, f in fichas.items() if n in ja])
    db.commit()
    return {"novas": len(fichas) - len(ja), "atualizadas": len(ja), "ignoradas": len(linhas) - len(fichas)}


def plano() -> dict:
    from app.ferramentas.produtividade import INICIO_OS
    return {"de": INICIO, "ate": INICIO_OS - timedelta(days=1)}


def _equipe(db: Session) -> set[str]:
    """Quem abre O.S. com frequência é do atendimento. O técnico que abriu uma ou outra não entra."""
    abriu, baixou = Counter(), Counter()
    for col, conta in ((Os.por, abriu), (Os.executor, baixou)):
        for nome, n in db.query(col, func.count()).filter(col.isnot(None)).group_by(col):
            conta[A.plano(nome)] += n
    return {n for n, q in abriu.items() if q >= 0.2 * baixou[n]}


def ler(db: Session, ini: date, fim: date) -> list[dict]:
    """No mesmo formato de produtividade.ler_os, sem o dono."""
    linhas = db.query(Os.os_id, Os.dia, Os.por, Os.motivo, Os.executor, Os.diagnostico).filter(Os.dia >= ini, Os.dia <= fim).all()
    if not linhas:
        return []
    pessoas, abrem, sabe = db.query(Colaborador.nome, Colaborador.equipe).all(), _equipe(db), {}

    def desfecho(o) -> str:
        if not o.diagnostico:
            return "sem_diagnostico"
        if o.executor not in sabe:
            sabe[o.executor] = A.da_equipe(o.executor, pessoas, abrem)
        return "evitada" if sabe[o.executor] else "foi_normal" if A.sem_intervencao(o.diagnostico) else "tecnico_foi"
    return [{"os_id": o.os_id, "dia": o.dia, "por": o.por, "motivo": o.motivo, "situacao": desfecho(o), "avaliada": False, "errada": False, "conferida": False, "falta": []} for o in linhas]
