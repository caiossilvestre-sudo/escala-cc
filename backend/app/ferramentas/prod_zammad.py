"""Chamados do N2 no Zammad, na Produtividade.

Conta para o dono do chamado, no dia em que ele foi aberto. A 1ª tratativa é a primeira resposta por e-mail; fechado sem
resposta vale a hora do fechamento. O prazo de 4 horas é corrido, inclusive de madrugada. O Zammad não registra se a
tratativa foi por ligação ou WhatsApp: esses tempos vêm do Comunica."""
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.ferramentas import analise_os as A
from app.ferramentas import prod_atendimentos as AT
from app.ferramentas import produtividade as PR
from app.ferramentas.models import FtProdChamado as Ch

CHAVE_ATE = "produtividade_zammad_ate"
PRAZO = 4 * 3600
META = 90
_FORA = {"merged", "removed"}  # juntado a outro chamado ou removido


def ler_linha(x: list) -> dict | None:
    """[número, estado, abertura, 1ª resposta, fechamento, dono]"""
    if not isinstance(x, list) or len(x) != 6 or not x[0]:
        return None
    ini = AT._hora(x[2])
    if not ini or str(x[1]) in _FORA:
        return None
    seg = lambda v: max(0, int((v - ini).total_seconds())) if v else None  # noqa: E731
    fechado = str(x[1]) == "closed"
    fecha = seg(AT._hora(x[4])) if fechado else None
    prim = seg(AT._hora(x[3]))
    dono = str(x[5] or "").strip().lower()[:120]
    return {"numero": str(x[0])[:40], "dia": ini.date(), "inicio": ini, "dono": dono if len(dono) > 1 else None,
            "primeira": fecha if prim is None else prim, "fechamento": fecha, "aberto": int(not fechado)}


def gravar_lote(db: Session, linhas: list) -> dict:
    fichas = {f["numero"]: f for f in (ler_linha(x) for x in linhas) if f}
    # chamado que foi juntado a outro depois de importado sai da conta
    fora = [str(x[0]) for x in linhas if isinstance(x, list) and len(x) == 6 and str(x[1]) in _FORA]
    if fora:
        db.query(Ch).filter(Ch.numero.in_(fora)).delete(synchronize_session=False)
    ja = {n for (n,) in db.query(Ch.numero).filter(Ch.numero.in_(list(fichas)))}
    db.bulk_insert_mappings(Ch, [f for n, f in fichas.items() if n not in ja])
    db.bulk_update_mappings(Ch, [f for n, f in fichas.items() if n in ja])
    db.commit()
    return {"novas": len(fichas) - len(ja), "atualizadas": len(ja), "ignoradas": len(linhas) - len(fichas)}


def ate(db: Session) -> date | None:
    v = PR._config(db, CHAVE_ATE)
    return date.fromisoformat(v) if v else None


def plano(db: Session) -> dict:
    """Relê 30 dias e volta até o chamado aberto mais antigo, porque resposta e fechamento chegam depois."""
    fim, ultimo = A.hoje() - timedelta(days=1), ate(db)
    if not ultimo:
        return {"de": AT.INICIO, "ate": fim, "primeira": True}
    velho = db.query(func.min(Ch.dia)).filter(Ch.aberto == 1).scalar()
    return {"de": max(AT.INICIO, min(d for d in (ultimo - timedelta(days=30), fim, velho) if d)), "ate": fim, "primeira": False}


def ler(db: Session, ini: date, fim: date, hora: int | None = None) -> tuple[dict, dict]:
    """({colaborador_id: chamados}, {responsável sem cadastro: quantidade})"""
    todos = db.query(Ch).filter(Ch.dia >= ini, Ch.dia <= fim, Ch.dono.isnot(None)).all()
    if hora is not None:
        todos = [c for c in todos if c.inicio.hour == hora]
    # o responsável no Zammad é o e-mail, o mesmo do cadastro. Só N2 e Monitoramento (definido em 30/12/2026)
    equipe = [c for c in PR.medidos(db) if PR.setor(c.equipe) != "N1"]
    ids, a_mao = {c.id for c in equipe}, {A.plano(k): v for k, v in PR.nomes_vinculados(db).items()}
    emails = {c.email.strip().lower(): c.id for c in equipe if c.email}
    dono = {d: emails.get(d) or (a_mao.get(A.plano(d)) if a_mao.get(A.plano(d)) in ids else None) for d in {c.dono for c in todos}}
    por, fora = defaultdict(list), defaultdict(int)
    for c in todos:
        if dono[c.dono]:
            por[dono[c.dono]].append(c)
        else:
            fora[c.dono] += 1
    return por, fora


def resumo(chamados: list) -> dict:
    limite = datetime.now(A.TZ).replace(tzinfo=None) - timedelta(seconds=PRAZO)
    base = [c for c in chamados if c.primeira is not None or c.inicio < limite]  # aberto há mais de 4h sem resposta conta como fora do prazo
    ok = sum(c.primeira is not None and c.primeira <= PRAZO for c in base)
    meio = lambda vs: round(median(vs)) if vs else None  # noqa: E731
    return {"n": len(chamados), "abertos": sum(c.aberto for c in chamados), "base": len(base), "ok": ok, "no_prazo": AT._pct(ok, len(base)),
            "primeira": meio([c.primeira for c in chamados if c.primeira is not None]), "fechamento": meio([c.fechamento for c in chamados if c.fechamento is not None])}
