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

CHAVE_ETAPAS = "produtividade_os_etapas"  # trimestres já gravados: "4,3"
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


def etapas() -> dict[int, tuple[date, date]]:
    """A busca é por trimestre: cada uma leva poucos minutos, menos que a sessão dos dois sistemas."""
    from app.ferramentas.produtividade import INICIO_OS
    return {1: (INICIO, date(2026, 3, 31)), 2: (date(2026, 4, 1), date(2026, 6, 30)), 3: (date(2026, 7, 1), date(2026, 9, 30)), 4: (date(2026, 10, 1), INICIO_OS - timedelta(days=1))}


def feitas(db: Session) -> set[int]:
    from app.ferramentas.produtividade import _config
    return {int(x) for x in (_config(db, CHAVE_ETAPAS) or "").split(",") if x}


def concluir(db: Session, de: date, ate: date) -> list[int]:
    """Marca os trimestres que o período gravado cobre inteiros."""
    from app.ferramentas.produtividade import gravar_config
    novas = feitas(db) | {n for n, (a, b) in etapas().items() if de <= a and ate >= b}
    gravar_config(db, CHAVE_ETAPAS, ",".join(str(n) for n in sorted(novas)))
    return sorted(novas)


def comeco(db: Session) -> date | None:
    """Desde quando o histórico é contínuo até a Análise. Trimestre solto, com buraco depois dele, ainda não conta."""
    ini, prontas = None, feitas(db)
    for n in (4, 3, 2, 1):
        if n not in prontas:
            break
        ini = etapas()[n][0]
    return ini


def situacao(db: Session) -> list[dict]:
    prontas = feitas(db)
    return [{"n": n, "de": a, "ate": b, "pronto": n in prontas, "registros": db.query(Os).filter(Os.dia >= a, Os.dia <= b).count()} for n, (a, b) in etapas().items()]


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
