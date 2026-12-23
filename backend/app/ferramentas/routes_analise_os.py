"""Análise de O.S. antes da visita — rotas sob /ferramentas/analise-os.

Dentro do prefixo /ferramentas, já liberado no Nginx (não mexe na configuração).

  1. A Fila é a agenda da assistência técnica (planilha), lida na hora.
  2. O analista (usuário logado) assume a O.S., responde as perguntas e conclui.
  3. O retorno do técnico (IXC) mostra quais visitas foram sem intervenção.
Toda ação fica no audit_log.
"""
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.deps import log_action
from app.db.models import Colaborador
from app.db.session import get_db
from app.ferramentas import analise_os as A
from app.ferramentas.models import FtOsAnalise
from app.ferramentas.seguranca import exigir

VER, ANALISAR = exigir("analise_os.ver"), exigir("analise_os.analisar")
RESULTADOS = {"sem_visita": "Resolvida sem visita", "manter_visita": "Manter visita", "massiva": "Rede / massiva"}

router = APIRouter(prefix="/analise-os", tags=["ferramentas · análise de O.S."])


class RespostasIn(BaseModel):
    preenchimento: Literal["sim", "nao"] | None = None
    normalizou: Literal["sim", "nao", "duvida"] | None = None
    massiva: Literal["sim", "nao", "duvida"] | None = None
    contato: Literal["normal", "com_problema", "sem_contato"] | None = None
    observacao: str | None = Field(default=None, max_length=2000)


class ConcluirIn(BaseModel):
    resultado: Literal["sem_visita", "manter_visita", "massiva"]


class AssumirIn(BaseModel):
    de_outro: bool = False


class MassivaIn(BaseModel):
    ftth_chave: str = Field(max_length=60)


class TextosIn(BaseModel):
    """Descrições coladas do IXC à mão (enquanto a busca automática não existe)."""
    abertura_desc: str | None = Field(default=None, max_length=8000)
    abertura_por: str | None = Field(default=None, max_length=120)
    tec_desc: str | None = Field(default=None, max_length=8000)
    tec_por: str | None = Field(default=None, max_length=120)
    tec_diag: str | None = Field(default=None, max_length=200)


# ------------------------------------------------------------------ helpers

def _nomes(db: Session, oss) -> dict:
    ids = {o.analista_id for o in oss if o.analista_id}
    return {c.id: c.nome for c in db.query(Colaborador).filter(Colaborador.id.in_(ids)).all()} if ids else {}


def precisa_contato(o) -> bool:
    return o.normalizou in ("sim", "duvida") or o.massiva == "duvida"


def liberados(o) -> list[str]:
    """Resultados que as respostas permitem."""
    if not (o.preenchimento and o.normalizou and o.massiva):
        return []
    ok = []
    if o.contato == "normal":
        ok.append("sem_visita")
    if not precisa_contato(o) or o.contato in ("com_problema", "sem_contato"):
        ok.append("manter_visita")
    if o.massiva == "sim":
        ok.append("massiva")
    return ok


CAMPOS = ("os_id", "regiao", "cliente", "ftth", "ftth_chave", "nomenclatura", "data_visita", "periodo", "data_abertura",
          "tecnico_agenda", "reincidencia", "observacao_agenda", "status_cop", "abertura_desc", "abertura_por", "abertura_motivo",
          "tec_desc", "tec_por", "tec_diag", "baixada_em", "ixc_em", "situacao", "analista_id", "preenchimento", "normalizou",
          "massiva", "contato", "observacao", "resultado", "concluida_em")


def _dict(o: FtOsAnalise, nomes: dict) -> dict:
    d = {c: getattr(o, c) for c in CAMPOS}
    d.update(analista=nomes.get(o.analista_id), conexao=A.e_conexao(o.nomenclatura), encerrada_cop=A.encerrada_cop(o.status_cop),
             precisa_contato=precisa_contato(o), liberados=liberados(o),
             # resolvida sem visita, mas a agenda ainda não diz "Normalizada": o técnico pode ir à toa
             falta_agenda=o.resultado == "sem_visita" and not A.encerrada_cop(o.status_cop))
    return d


def _os(db: Session, os_id: str) -> FtOsAnalise:
    o = db.query(FtOsAnalise).filter(FtOsAnalise.os_id == os_id).with_for_update().first()
    if not o:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "O.S. não encontrada.")
    return o


def _minha(o: FtOsAnalise, user):
    if o.situacao != "em_analise":
        raise HTTPException(status.HTTP_409_CONFLICT, "Assuma a análise antes de preencher.")
    if o.analista_id != user.id:
        raise HTTPException(status.HTTP_409_CONFLICT, "Outra pessoa assumiu esta O.S. Atualize a fila.")


def _um(db, o):
    return _dict(o, _nomes(db, [o]))


# --------------------------------------------------------------------- fila

def _da_fila(db: Session, ids) -> list[FtOsAnalise]:
    """O que está na agenda de hoje em diante. Saiu da planilha: some, a não ser
    que alguém já tenha mexido (para não perder a análise de vista)."""
    lista = db.query(FtOsAnalise).filter(FtOsAnalise.data_visita >= A.hoje()).all()
    return [o for o in lista if ids is None or o.os_id in ids or o.situacao != "pendente"]


@router.get("/fila")
def fila(atualizar: bool = False, db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    ag = A.atualizar_agenda(db, forcar=atualizar)
    lista = _da_fila(db, ag["ids"])
    lista.sort(key=lambda o: (o.data_visita, {"M": 0, "T": 1, "N": 2}.get(_turno(o.periodo), 3), o.regiao, o.os_id))
    nomes = _nomes(db, lista)
    return {
        "os": [_dict(o, nomes) for o in lista],
        "agenda": {"ok": ag["ok"], "quando": ag["quando"], "erro": ag["erro"]},
        "ixc": {"configurado": A.ixc_configurado(), "horarios": A.horarios(db), "ultima": A.ultima_ixc(db)},
        "eu": user.id, "pode_analisar": "analise_os.analisar" in user.ft_permissoes,
    }


def _turno(periodo: str | None) -> str:
    p = A.plano(periodo)
    return "M" if "MANH" in p else "T" if "TARDE" in p else "N" if "NOITE" in p else ""


@router.post("/massiva")
def concluir_massiva(body: MassivaIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    """Conclui como massiva todas as O.S. de conexão ainda abertas da mesma caixa."""
    alvo = [o for o in _da_fila(db, A.atualizar_agenda(db)["ids"])
            if o.ftth_chave == body.ftth_chave and A.e_conexao(o.nomenclatura) and o.situacao != "concluida" and not A.encerrada_cop(o.status_cop)]
    if not alvo:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Nenhuma O.S. aberta neste FTTH.")
    outros = [o for o in alvo if o.situacao == "em_analise" and o.analista_id != user.id]
    if outros:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A O.S. {outros[0].os_id} está em análise por outra pessoa.")
    for o in alvo:
        o.situacao, o.resultado, o.massiva = "concluida", "massiva", "sim"
        o.analista_id, o.concluida_em = user.id, datetime.utcnow()
    db.commit()
    log_action(db, request, user, "analise_os_massiva", "ft_os_analise", body.ftth_chave, {"os": [o.os_id for o in alvo]})
    return {"ok": True, "concluidas": len(alvo)}


@router.post("/{os_id}/assumir")
def assumir(os_id: str, body: AssumirIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    o = _os(db, os_id)
    if o.situacao == "concluida":
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta O.S. já foi concluída.")
    anterior = o.analista_id if o.situacao == "em_analise" else None
    if anterior and anterior != user.id and not body.de_outro:
        raise HTTPException(status.HTTP_409_CONFLICT, "Outra pessoa acabou de assumir esta O.S.")
    o.situacao, o.analista_id, o.assumida_em = "em_analise", user.id, datetime.utcnow()
    db.commit()
    log_action(db, request, user, "analise_os_assumir", "ft_os_analise", os_id, {"antes": anterior} if anterior else None)
    return _um(db, o)


@router.patch("/{os_id}")
def responder(os_id: str, body: RespostasIn, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    o = _os(db, os_id)
    _minha(o, user)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(o, k, (v or "").strip() or None if k == "observacao" else v)
    if not precisa_contato(o):
        o.contato = None
    db.commit()
    return _um(db, o)


@router.post("/{os_id}/concluir")
def concluir(os_id: str, body: ConcluirIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    o = _os(db, os_id)
    _minha(o, user)
    if body.resultado not in liberados(o):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f'As respostas não permitem concluir como "{RESULTADOS[body.resultado]}".')
    o.situacao, o.resultado, o.concluida_em = "concluida", body.resultado, datetime.utcnow()
    db.commit()
    log_action(db, request, user, "analise_os_concluir", "ft_os_analise", os_id,
               {k: getattr(o, k) for k in ("resultado", "preenchimento", "normalizou", "massiva", "contato")})
    return _um(db, o)


@router.post("/{os_id}/reabrir")
def reabrir(os_id: str, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    o = _os(db, os_id)
    if o.situacao != "concluida":
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta O.S. não está concluída.")
    antes = {"resultado": o.resultado, "analista": o.analista_id}
    o.situacao, o.resultado, o.concluida_em = "em_analise", None, None
    o.analista_id, o.assumida_em = user.id, datetime.utcnow()
    db.commit()
    log_action(db, request, user, "analise_os_reabrir", "ft_os_analise", os_id, antes)
    return _um(db, o)


@router.put("/{os_id}/textos")
def colar_textos(os_id: str, body: TextosIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    o = _os(db, os_id)
    novos = {k: (v or "").strip() or None for k, v in body.model_dump(exclude_unset=True).items()}
    for k, v in novos.items():
        setattr(o, k, v)
    if any(k.startswith("tec_") for k in novos):
        o.baixada_em = (o.baixada_em or A.hoje()) if (o.tec_desc or o.tec_diag) else None
    db.commit()
    log_action(db, request, user, "analise_os_textos", "ft_os_analise", os_id, {"campos": sorted(novos)})
    return _um(db, o)


# --------------------------------------------------------- retorno e painel

@router.get("/retorno")
def retorno(dias: int = Query(30, ge=1, le=365), so_sem: bool = False, db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    lista = (db.query(FtOsAnalise).filter(FtOsAnalise.baixada_em >= A.hoje() - timedelta(days=dias - 1))
             .order_by(FtOsAnalise.baixada_em.desc(), FtOsAnalise.os_id.desc()).all())
    if so_sem:
        lista = [o for o in lista if A.sem_intervencao(o.tec_diag)]
    nomes = _nomes(db, lista[:300])
    return {"total": len(lista), "os": [{**_dict(o, nomes), "sem_intervencao": A.sem_intervencao(o.tec_diag)} for o in lista[:300]]}


@router.get("/painel")
def painel(dias: int = Query(7, ge=1, le=365), db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    ini = A.hoje() - timedelta(days=dias - 1)
    # concluida_em é gravada em UTC; o corte e o agrupamento são no dia de São Paulo
    corte = datetime.combine(ini, datetime.min.time()) + timedelta(hours=3)
    feitas = db.query(FtOsAnalise).filter(FtOsAnalise.situacao == "concluida", FtOsAnalise.concluida_em >= corte).all()
    baixadas = db.query(FtOsAnalise).filter(FtOsAnalise.baixada_em >= ini, or_(FtOsAnalise.tec_desc.isnot(None), FtOsAnalise.tec_diag.isnot(None))).all()
    sem = [o for o in baixadas if A.sem_intervencao(o.tec_diag)]
    fila_ = _da_fila(db, A.atualizar_agenda(db)["ids"])
    nomes = _nomes(db, feitas)

    def dia(o) -> date:
        return (o.concluida_em - timedelta(hours=3)).date()

    def contar(itens, f):
        return [{"nome": k, "qtd": n} for k, n in Counter(f(o) or "Não informado" for o in itens).most_common(8)]

    por_dia = [{"dia": ini + timedelta(days=i), "total": 0, "evitadas": 0} for i in range(dias)] if dias <= 31 else []
    for o in feitas:
        i = (dia(o) - ini).days
        if 0 <= i < len(por_dia):
            por_dia[i]["total"] += 1
            por_dia[i]["evitadas"] += o.resultado == "sem_visita"
    return {
        "dias": dias,
        "evitadas": sum(o.resultado == "sem_visita" for o in feitas),
        "analisadas": len(feitas),
        "incorretas": sum(o.preenchimento == "nao" for o in feitas),
        "pendentes": sum(o.situacao == "pendente" and not A.encerrada_cop(o.status_cop) for o in fila_),
        "falta_agenda": sum(o.resultado == "sem_visita" and not A.encerrada_cop(o.status_cop) for o in fila_),
        "baixadas": len(baixadas), "sem_intervencao": len(sem),
        "por_dia": por_dia,
        "resultados": [{"nome": v, "qtd": sum(o.resultado == k for o in feitas)} for k, v in RESULTADOS.items()],
        "sem_por_motivo": contar(sem, lambda o: o.abertura_motivo or o.nomenclatura),
        "sem_por_quem_abriu": contar(sem, lambda o: o.abertura_por),
        "por_analista": contar(feitas, lambda o: nomes.get(o.analista_id)),
    }
