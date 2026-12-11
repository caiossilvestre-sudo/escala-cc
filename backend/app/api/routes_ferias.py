from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.deps import check_escopo_equipe, equipes_do_supervisor, get_current_colaborador, log_action, require_admin_or_supervisor
from app.core.email import enviar_email_aviso, smtp_configurado
from app.db.models import Aviso, Colaborador, Ferias
from app.db.session import get_db
from app.schemas import FeriasAvancarIn, FeriasIn, FeriasOut

router = APIRouter(prefix="/ferias", tags=["ferias"])

TRANSICOES_VALIDAS = {
    "solicitada": {"enviado_rh", "rejeitada"},
    "enviado_rh": {"aprovada", "ajustar"},
}


@router.get("", response_model=list[FeriasOut])
def listar(db: Session = Depends(get_db), user: Colaborador = Depends(get_current_colaborador)):
    q = db.query(Ferias)
    if user.role == "colaborador":
        colegas_ids = [c.id for c in db.query(Colaborador.id).filter(Colaborador.equipe == user.equipe)]
        q = q.filter(Ferias.colaborador_id.in_(colegas_ids))
    elif user.role == "supervisor":
        colegas_ids = [c.id for c in db.query(Colaborador.id).filter(Colaborador.equipe.in_(equipes_do_supervisor(user)))]
        q = q.filter(Ferias.colaborador_id.in_(colegas_ids))
    return q.order_by(Ferias.created_at.desc()).all()


@router.post("", response_model=FeriasOut, status_code=status.HTTP_201_CREATED)
def solicitar(body: FeriasIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(get_current_colaborador)):
    if user.role == "visualizador":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Perfil de visualização não pode realizar essa ação.")
    if body.data_fim < body.data_inicio:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Data final não pode ser antes da inicial.")
    nova = Ferias(colaborador_id=user.id, data_inicio=body.data_inicio, data_fim=body.data_fim, status="solicitada")
    db.add(nova)
    db.commit()
    db.refresh(nova)
    log_action(db, request, user, "solicitar_ferias", "ferias", nova.id)
    # Escala 5x2: analisa a cobertura e já avisa o supervisor (nunca derruba o pedido se der erro).
    try:
        from app.escala5x2.regras import registrar_analise_e_avisar
        registrar_analise_e_avisar(db, nova, user)
    except Exception:
        db.rollback()
    return nova


@router.delete("/{ferias_id}")
def remover(ferias_id: str, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(get_current_colaborador)):
    """Admin/supervisor podem excluir qualquer solicitação (em qualquer
    status) dentro do próprio escopo. O colaborador pode excluir a PRÓPRIA
    solicitação, mas só enquanto ainda estiver em 'solicitada' — depois que
    o admin já mandou pro RH ('enviado_rh' em diante), só admin/supervisor
    decidem, pra não sumir uma solicitação que já está em andamento."""
    alvo = db.get(Ferias, ferias_id)
    if not alvo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitação de férias não encontrada.")

    if user.role in ("admin", "supervisor"):
        dono = db.get(Colaborador, alvo.colaborador_id)
        if dono:
            check_escopo_equipe(user, dono.equipe)
    elif alvo.colaborador_id == user.id:
        if alvo.status != "solicitada":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Só é possível excluir enquanto a solicitação ainda não foi enviada ao RH — fale com seu supervisor/admin.")
    else:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você só pode excluir as próprias solicitações.")

    db.delete(alvo)
    db.commit()
    log_action(db, request, user, "remover_ferias", "ferias", ferias_id)
    return {"ok": True}


@router.post("/{ferias_id}/avancar", response_model=FeriasOut)
def avancar(ferias_id: str, body: FeriasAvancarIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(require_admin_or_supervisor)):
    alvo = db.get(Ferias, ferias_id)
    if not alvo:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Solicitação de férias não encontrada.")
    dono = db.get(Colaborador, alvo.colaborador_id)
    if dono:
        check_escopo_equipe(user, dono.equipe)
    permitidas = TRANSICOES_VALIDAS.get(alvo.status, set())
    if body.status not in permitidas:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Não é possível ir de '{alvo.status}' para '{body.status}'.")
    alvo.status = body.status
    if body.nota_admin is not None:
        alvo.nota_admin = body.nota_admin

    if body.status == "aprovada" and dono:
        retorno = alvo.data_fim + timedelta(days=1)
        mensagem = (
            f"Suas férias de {alvo.data_inicio.strftime('%d/%m/%Y')} a {alvo.data_fim.strftime('%d/%m/%Y')} "
            f"foram aprovadas! Retorno ao trabalho em {retorno.strftime('%d/%m/%Y')}."
        )
        if alvo.nota_admin:
            mensagem += f"\nObservação: {alvo.nota_admin}"
        aviso = Aviso(colaborador_id=dono.id, tipo="ferias_aprovada", data=date.today(), canais=["painel"], mensagem=mensagem)
        db.add(aviso)
        db.commit()
        db.refresh(aviso)
        # Mesmo padrão dos outros avisos: tenta e-mail na hora (se SMTP
        # estiver configurado); o Teams quem busca é o próprio Power
        # Automate, via /avisos/pendentes-teams — não precisa fazer nada
        # aqui, só já deixa o aviso pronto pra fila.
        if smtp_configurado():
            sucesso, erro = enviar_email_aviso(dono.email, aviso.tipo, aviso.mensagem)
            aviso.email_enviado = sucesso
            aviso.email_erro = erro
            if sucesso:
                aviso.canais = aviso.canais + ["email"]
            db.commit()
    else:
        db.commit()

    if body.status == "aprovada" and dono:
        # férias aprovada: a escala do período precisa ser revista (fica pendente na tela Escala automática)
        try:
            from app.escala5x2.regras import registrar_revisao
            registrar_revisao(db, alvo, dono)
        except Exception:
            db.rollback()
    log_action(db, request, user, "avancar_ferias", "ferias", alvo.id, {"novo_status": body.status})
    return alvo
