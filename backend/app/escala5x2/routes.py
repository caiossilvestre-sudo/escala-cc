from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import check_escopo_equipe, equipes_do_supervisor, get_current_colaborador, log_action, require_admin, require_admin_or_supervisor
from app.db.models import Colaborador, Ferias
from app.db.session import get_db
from app.escala5x2.ajuste import aplicar_ajuste, avaliar as avaliar_ajuste, validar_pedido
from app.escala5x2.gerador import aplicar, descartar, gerar, publicar, verificar
from app.escala5x2.importar import conferir as conferir_planilha, importar
from app.escala5x2.models import EscalaDia, EscalaRevisao, FeriasAnalise
from app.db.models import Aviso
from app.escala5x2.regras import EQUIPES_ESCALA, analisar_ferias, carregar_grade, feriados_set, get_config, periodo_de, pessoas_da_escala, validar_folga
from app.logic import somar_meses

router = APIRouter(prefix="/escala5x2", tags=["escala5x2"])


def _alvo(db: Session, user: Colaborador, colaborador_id: str | None) -> Colaborador:
    if not colaborador_id or colaborador_id == user.id:
        return user
    if user.role not in ("admin", "supervisor"):
        raise HTTPException(403, "Só admin/supervisor consultam outra pessoa.")
    alvo = db.get(Colaborador, colaborador_id)
    if not alvo:
        raise HTTPException(404, "Colaborador não encontrado.")
    check_escopo_equipe(user, alvo.equipe)
    return alvo


@router.get("/dias")
def dias(de: date, ate: date, db: Session = Depends(get_db), user: Colaborador = Depends(get_current_colaborador)):
    """Colaborador só enxerga o que está PUBLICADO. Admin/supervisor também veem os rascunhos (status=rascunho)."""
    if (ate - de).days > 120:
        raise HTTPException(400, "Período grande demais (máx. 120 dias).")
    priv = user.role in ("admin", "supervisor", "visualizador")
    out = []
    for r in db.query(EscalaDia).filter(EscalaDia.data >= de, EscalaDia.data <= ate):
        if r.status == "rascunho" and not priv:
            if not r.codigo_publicado:
                continue
            out.append({"colaborador_id": r.colaborador_id, "data": r.data.isoformat(), "codigo": r.codigo_publicado, "origem": r.origem, "status": "publicada"})
        else:
            out.append({"colaborador_id": r.colaborador_id, "data": r.data.isoformat(), "codigo": r.codigo, "origem": r.origem, "status": r.status})
    return out


@router.get("/validar-folga")
def validar(data: date, colaborador_id: str | None = None, tipo: str | None = None, db: Session = Depends(get_db), user: Colaborador = Depends(get_current_colaborador)):
    return validar_folga(db, _alvo(db, user, colaborador_id), data, tipo)


class PreviaFeriasIn(BaseModel):
    data_inicio: date
    data_fim: date
    colaborador_id: str | None = None


@router.post("/ferias/previa")
def previa_ferias(body: PreviaFeriasIn, db: Session = Depends(get_db), user: Colaborador = Depends(get_current_colaborador)):
    if body.data_fim < body.data_inicio:
        raise HTTPException(400, "Data final não pode ser antes da inicial.")
    return analisar_ferias(db, _alvo(db, user, body.colaborador_id), body.data_inicio, body.data_fim)


@router.get("/ferias/{ferias_id}/analise")
def analise_ferias(ferias_id: str, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    f = db.get(Ferias, ferias_id)
    if not f:
        raise HTTPException(404, "Férias não encontrada.")
    dono = db.get(Colaborador, f.colaborador_id)
    if dono:
        check_escopo_equipe(user, dono.equipe)
    row = db.get(FeriasAnalise, ferias_id)
    if row is None and dono:
        r = analisar_ferias(db, dono, f.data_inicio, f.data_fim)
        return {"nivel": r["nivel"], "resumo": r["resumo"], "detalhes": {"deficit": r["deficit"], "sobrepostas": r["sobrepostas"]}}
    return {"nivel": row.nivel, "resumo": row.resumo, "detalhes": row.detalhes}


@router.get("/revisoes")
def revisoes(db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    q = db.query(EscalaRevisao).filter(EscalaRevisao.status == "pendente")
    if user.role == "supervisor":
        q = q.filter(EscalaRevisao.equipe.in_(equipes_do_supervisor(user)))
    return [{"id": r.id, "equipe": r.equipe, "data_inicio": r.data_inicio.isoformat(), "data_fim": r.data_fim.isoformat(), "motivo": r.motivo} for r in q.order_by(EscalaRevisao.data_inicio)]


@router.post("/revisoes/{rid}/resolver")
def resolver_revisao(rid: str, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    from datetime import datetime
    r = db.get(EscalaRevisao, rid)
    if not r:
        raise HTTPException(404, "Revisão não encontrada.")
    check_escopo_equipe(user, r.equipe)
    r.status, r.resolvida_em = "resolvida", datetime.utcnow()
    db.commit()
    log_action(db, request, user, "resolver_revisao_escala", "escala_revisao", rid)
    return {"ok": True}


class GerarIn(BaseModel):
    equipe: str
    inicio: date
    meses: int = Field(default=3, ge=1, le=4)
    aplicar: bool = False
    seed: int = 7


@router.post("/gerar")
def gerar_escala(body: GerarIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    if body.equipe not in EQUIPES_ESCALA:
        raise HTTPException(400, f"Equipe deve ser uma de: {', '.join(EQUIPES_ESCALA)}.")
    check_escopo_equipe(user, body.equipe)
    fim = somar_meses(body.inicio, body.meses) - timedelta(days=1)
    res = gerar(db, body.equipe, body.inicio, fim, seed=body.seed)
    if body.aplicar:
        res["aplicado"] = aplicar(db, res, user.id)
        log_action(db, request, user, "gerar_escala_5x2", "escala_dia", None, {"equipe": body.equipe, "inicio": res["inicio"], "fim": res["fim"], "violacoes": len(res["violacoes"])})
    return res


class ImportarIn(BaseModel):
    a_partir: date = date(2026, 12, 14)
    aplicar: bool = False
    atualizar_cadastro: bool = False
    xlsx_base64: str | None = None  # planilha enviada pela tela; sem ela usa backend/data/escala_5x2.json


def _dados_xlsx(b64: str | None):
    """Planilha .xlsx enviada pela tela (base64) -> mesmo formato do JSON. None = usa o JSON do servidor."""
    if not b64:
        return None
    import base64, tempfile
    from pathlib import Path
    try:
        from app.escala5x2.extrair_planilha import extrair
        raw = base64.b64decode(b64.split(",")[-1])
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "planilha.xlsx"
            f.write_bytes(raw)
            return extrair(f)
    except ImportError:
        raise HTTPException(500, "Falta o pacote openpyxl no servidor: rode 'venv/bin/pip install openpyxl' na pasta backend e reinicie o serviço.")
    except Exception as e:  # noqa: BLE001
        raise HTTPException(400, f"Não consegui ler a planilha: {e}")


@router.post("/importar")
def importar_planilha(body: ImportarIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin)):
    rel = importar(db, body.a_partir, body.aplicar, body.atualizar_cadastro, dados=_dados_xlsx(body.xlsx_base64))
    if body.aplicar:
        log_action(db, request, user, "importar_escala_5x2", "escala_dia", None, {"a_partir": body.a_partir.isoformat(), "totais": rel["totais"]})
    return rel


@router.get("/config")
def config(db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    return get_config(db)


def _ids_equipe(db: Session, equipe: str) -> list[str]:
    cfg = get_config(db)
    return [p.id for p in pessoas_da_escala(db, equipe, cfg, incluir_fixos=True)]


@router.get("/rascunho")
def ver_rascunho(equipe: str, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    """Rascunho pendente da equipe, conferido de novo com o que existe HOJE (plantões, atestados, férias, folgas)."""
    check_escopo_equipe(user, equipe)
    cfg = get_config(db)
    todos = pessoas_da_escala(db, equipe, cfg, incluir_fixos=True)
    rows = db.query(EscalaDia).filter(EscalaDia.colaborador_id.in_([p.id for p in todos]), EscalaDia.status == "rascunho").all()
    if not rows:
        return {"existe": False}
    ini, fim = min(r.data for r in rows), max(r.data for r in rows)
    pessoas = [p for p in todos if p in pessoas_da_escala(db, equipe, cfg)]
    g = carregar_grade(db, todos, ini, fim, incluir_rascunho=True)
    viol, stats = verificar(db, equipe, pessoas, g, ini, fim, cfg, feriados_set(db, ini, fim))
    grade = {p.id: {} for p in todos}
    d = ini
    while d <= fim:
        for p in todos:
            grade[p.id][d.isoformat()] = g.get((p.id, d), "T")
        d += timedelta(days=1)
    return {"existe": True, "equipe": equipe, "inicio": ini.isoformat(), "fim": fim.isoformat(), "dias_rascunho": len(rows),
            "pessoas": [{"id": p.id, "nome": p.nome, "periodo": periodo_de(p)} for p in todos],
            "grade": grade, "violacoes": viol, "estatisticas": stats}


class EquipeIn(BaseModel):
    equipe: str


@router.post("/publicar")
def publicar_rascunho(body: EquipeIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    check_escopo_equipe(user, body.equipe)
    ids = _ids_equipe(db, body.equipe)
    res = publicar(db, ids)
    if not res["publicados"]:
        raise HTTPException(400, "Não há rascunho para publicar.")
    ini, fim = res["inicio"], res["fim"]
    for cid in ids:
        db.add(Aviso(colaborador_id=cid, tipo="escala_publicada", data=date.today(), canais=["painel"],
                     mensagem=f"A escala de {ini.strftime('%d/%m/%Y')} a {fim.strftime('%d/%m/%Y')} foi publicada. Confira o seu Cronograma."))
    for r in db.query(EscalaRevisao).filter(EscalaRevisao.equipe == body.equipe, EscalaRevisao.status == "pendente", EscalaRevisao.data_inicio <= fim, EscalaRevisao.data_fim >= ini):
        r.status = "resolvida"
    db.commit()
    log_action(db, request, user, "publicar_escala_5x2", "escala_dia", None, {"equipe": body.equipe, "inicio": ini.isoformat(), "fim": fim.isoformat()})
    return {"publicados": res["publicados"], "inicio": ini.isoformat(), "fim": fim.isoformat()}


@router.post("/descartar")
def descartar_rascunho(body: EquipeIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    check_escopo_equipe(user, body.equipe)
    n = descartar(db, _ids_equipe(db, body.equipe))
    log_action(db, request, user, "descartar_rascunho_escala", "escala_dia", None, {"equipe": body.equipe, "dias": n})
    return {"descartados": n}


class AjusteIn(BaseModel):
    colaborador_id: str
    data: date
    codigo: str  # T | F
    aplicar: bool = False


@router.post("/ajuste")
def ajuste(body: AjusteIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    """Ajuste manual de um dia (T <-> F). aplicar=False só confere as regras e devolve os avisos."""
    alvo = db.get(Colaborador, body.colaborador_id)
    if not alvo:
        raise HTTPException(404, "Colaborador não encontrado.")
    check_escopo_equipe(user, alvo.equipe)
    erro = validar_pedido(db, alvo, body.data, body.codigo)
    if erro:
        raise HTTPException(409, erro)
    res = avaliar_ajuste(db, alvo, body.data, body.codigo)
    if body.aplicar:
        antes = aplicar_ajuste(db, alvo, body.data, body.codigo)
        log_action(db, request, user, "ajuste_escala", "escala_dia", alvo.id, {"data": body.data.isoformat(), "antes": antes, "depois": body.codigo, "avisos": [a["texto"] for a in res["avisos"] if a["nivel"] == "atencao"]})
    return {"aplicado": body.aplicar, **res}


@router.post("/conferir")
def conferir_importacao(body: ImportarIn, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin)):
    """Compara a planilha (enviada ou a do servidor) com o que o sistema mostra, sem gravar nada."""
    return conferir_planilha(db, body.a_partir, _dados_xlsx(body.xlsx_base64))
