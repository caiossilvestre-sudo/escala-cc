"""Produtividade da equipe — /ferramentas/produtividade.

Quem vê o quê:
  colaborador  só a própria tela, e só depois que o admin abre para a equipe
  supervisor   as pessoas dos setores dele
  admin        N1, N2 e Monitoramento
A média da equipe aparece para todos, sempre sem nomes."""
import json
import os
from collections import Counter
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import equipes_do_supervisor, log_action
from app.db.models import Aviso, Colaborador
from app.db.session import get_db
from app.escala5x2.regras import TRABALHA
from app.ferramentas import analise_os as A
from app.ferramentas import produtividade as PR
from app.ferramentas.models import FtProdAnotacao
from app.ferramentas.seguranca import exigir, permissoes_do

router = APIRouter(prefix="/produtividade")
VER, GERENCIAR, ADMIN = exigir("produtividade.ver"), exigir("produtividade.gerenciar"), exigir("ft.admin")
MAX_DIAS = 366


def _gestor(user: Colaborador) -> bool:
    return "produtividade.gerenciar" in user.ft_permissoes


def _no_escopo(db: Session, user: Colaborador) -> list[Colaborador]:
    """Pessoas que o gestor pode ver. Supervisor (ou quem recebeu a permissão) fica nos próprios setores."""
    if user.role == "admin":
        return PR.medidos(db)
    return PR.medidos(db, equipes_do_supervisor(user) if user.role == "supervisor" else [user.equipe])


def _alvo(db: Session, user: Colaborador, colaborador_id: str | None) -> Colaborador:
    if _gestor(user):
        pessoas = _no_escopo(db, user)
        achado = next((p for p in pessoas if p.id == colaborador_id), None) if colaborador_id else (pessoas[0] if pessoas else None)
        if achado:
            return achado
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pessoa não encontrada nos seus setores.")
    if colaborador_id and colaborador_id != user.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Você só pode ver a própria produtividade.")
    if not PR.setor(user.equipe):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "A produtividade vale para N1, N2 e Monitoramento.")
    return user


def _periodo(ini: date, fim: date) -> tuple[date, date]:
    fim = min(fim, A.hoje())
    if ini > fim or (fim - ini).days >= MAX_DIAS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Período inválido. Use até um ano, sem começar no futuro.")
    return ini, fim


def _anotacoes(db: Session, colaborador_id: str, ini: date, fim: date, gestor: bool) -> list[dict]:
    linhas = db.query(FtProdAnotacao).filter(FtProdAnotacao.colaborador_id == colaborador_id, FtProdAnotacao.data >= ini, FtProdAnotacao.data <= fim).order_by(FtProdAnotacao.data.desc(), FtProdAnotacao.criado_em.desc()).all()
    out = []
    for n in linhas:
        d = {"id": n.id, "data": n.data, "texto": n.texto, "criado_em": n.criado_em}
        if gestor:
            av = db.get(Aviso, n.aviso_id) if n.aviso_id else None
            autor = db.get(Colaborador, n.autor_id)
            d.update(autor=autor.nome if autor else None, avisada=bool(av), lida_em=av.lido_em if av and av.lido else None, no_teams=bool(av and av.teams_enviado))
        out.append(d)
    return out


@router.get("/pessoas")
def pessoas(db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    gestor = _gestor(user)
    lista = _no_escopo(db, user) if gestor else [user]
    return {"gestor": gestor, "admin": "ft.admin" in user.ft_permissoes, "liberada": PR.liberada(db), "hoje": A.hoje(),
            "pessoas": [{"id": p.id, "nome": p.nome, "setor": PR.setor(p.equipe)} for p in lista]}


@router.get("/individual")
def individual(ini: date, fim: date, colaborador_id: str | None = None, db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    ini, fim = _periodo(ini, fim)
    alvo = _alvo(db, user, colaborador_id)
    time = [c for c in PR.medidos(db) if PR.setor(c.equipe) == PR.setor(alvo.equipe)]
    if alvo.id not in {c.id for c in time}:
        time.append(alvo)
    ids = [c.id for c in time]
    cods = PR.codigos(db, time, ini, fim)
    oss = PR.ler_os(db, ini, fim)
    minhas = [o for o in oss if o["colaborador_id"] == alvo.id]
    por_dia, do_time = Counter(o["dia"] for o in minhas), Counter(o["dia"] for o in oss if o["colaborador_id"] in ids)
    abriu = {(o["colaborador_id"], o["dia"]) for o in oss}
    notas = _anotacoes(db, alvo.id, ini, fim, _gestor(user))
    com_nota = {n["data"] for n in notas}
    dias, d = [], ini
    while d <= fim:
        # divide por quem trabalhou no dia, pela escala ou porque abriu O.S.
        trabalharam = sum(1 for i in ids if cods.get((i, d)) in TRABALHA or (i, d) in abriu)
        cod = cods.get((alvo.id, d))
        dias.append({"data": d, "ausencia": PR.ausencia(cod), "sem_escala": cod is None, "os": por_dia.get(d, 0), "nota": d in com_nota,
                     "media": round(do_time[d] / trabalharam, 1) if trabalharam and d >= PR.INICIO_OS else None})
        d += timedelta(days=1)
    # média do mês = O.S. do setor no mês / quem abriu alguma no mês (sem nomes)
    meses = []
    for m in sorted({x["data"].strftime("%Y-%m") for x in dias}):
        media_mes = PR.media_os([o for o in oss if o["dia"].strftime("%Y-%m") == m], ids)
        meses.append({"mes": m, "media": media_mes["abertas"] if media_mes else None})
    return {
        "pessoa": {"id": alvo.id, "nome": alvo.nome, "setor": PR.setor(alvo.equipe), "horario": f"{alvo.horario_inicio} às {alvo.horario_fim}", "escala": alvo.escala_tipo},
        "ini": ini, "fim": fim, "inicio_os": PR.INICIO_OS, "gestor": _gestor(user), "liberada": PR.liberada(db),
        "ausencias": PR.contar_ausencias(cods.get((alvo.id, x["data"])) for x in dias),
        "dias": dias, "meses": meses, "os": PR.resumo_os(minhas), "media": PR.media_os(oss, ids),
        "lista": [{k: o[k] for k in ("os_id", "dia", "motivo", "situacao", "errada", "falta")} for o in sorted(minhas, key=lambda o: o["dia"], reverse=True)[:200]],
        "anotacoes": notas,
    }


@router.get("/equipe")
def equipe(ini: date, fim: date, db: Session = Depends(get_db), user: Colaborador = Depends(GERENCIAR)):
    ini, fim = _periodo(ini, fim)
    gente = _no_escopo(db, user)
    cods, oss = PR.codigos(db, gente, ini, fim), PR.ler_os(db, ini, fim)
    n_dias = (fim - ini).days + 1
    saida = [{"id": c.id, "nome": c.nome, "setor": PR.setor(c.equipe),
              "ausencias": PR.contar_ausencias(cods.get((c.id, ini + timedelta(days=k))) for k in range(n_dias)),
              "os": PR.resumo_os([o for o in oss if o["colaborador_id"] == c.id])} for c in gente]
    fora = Counter(o["por"] for o in oss if o["por"] and not o["colaborador_id"])
    return {"ini": ini, "fim": fim, "pessoas": saida, "inicio_os": PR.INICIO_OS,
            "sem_quem_abriu": sum(1 for o in oss if not o["por"]),
            "sem_vinculo": [{"nome": n, "n": q} for n, q in fora.most_common(40)] if user.role == "admin" else []}


class AnotacaoIn(BaseModel):
    colaborador_id: str
    data: date
    texto: str = Field(min_length=3, max_length=2000)


def _link() -> str:
    base = (os.getenv("PASSAGEM_LINK") or settings.frontend_origin or "").rstrip("/")
    return f"{base}/#ft-produtividade" if base else ""


@router.post("/anotacoes", status_code=201)
def anotar(body: AnotacaoIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(GERENCIAR)):
    alvo = _alvo(db, user, body.colaborador_id)
    texto = body.texto.strip()
    if len(texto) < 3:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Escreva a informação.")
    if body.data > A.hoje():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Escolha um dia que já passou ou hoje.")
    nota = FtProdAnotacao(colaborador_id=alvo.id, data=body.data, texto=texto, autor_id=user.id)
    # O texto fica só no sistema; no Teams vai o alerta. Só avisa quem consegue abrir a tela.
    if "produtividade.ver" in permissoes_do(db, alvo):
        msg = f"Olá, {alvo.nome.split()[0]}! Sua produtividade teve uma atualização referente a {body.data:%d/%m}."
        aviso = Aviso(colaborador_id=alvo.id, tipo="produtividade_atualizacao", data=A.hoje(), canais=["painel"], mensagem=msg + (f"\nVeja no sistema: {_link()}" if _link() else ""))
        db.add(aviso)
        db.flush()
        nota.aviso_id = aviso.id
    db.add(nota)
    db.commit()
    log_action(db, request, user, "produtividade_anotar", "ft_prod_anotacao", nota.id, {"colaborador_id": alvo.id, "data": str(body.data)})
    return {"id": nota.id, "avisada": bool(nota.aviso_id)}


@router.delete("/anotacoes/{nota_id}")
def excluir(nota_id: str, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(GERENCIAR)):
    nota = db.get(FtProdAnotacao, nota_id)
    if not nota:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Anotação não encontrada.")
    _alvo(db, user, nota.colaborador_id)
    aviso = db.get(Aviso, nota.aviso_id) if nota.aviso_id else None
    if aviso and not aviso.teams_enviado:
        db.delete(aviso)  # ainda não saiu: não faz sentido avisar
    db.delete(nota)
    db.commit()
    log_action(db, request, user, "produtividade_excluir_anotacao", "ft_prod_anotacao", nota_id)
    return {"ok": True}


class LiberarIn(BaseModel):
    liberada: bool


@router.put("/liberar")
def liberar(body: LiberarIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ADMIN)):
    PR.gravar_config(db, PR.CHAVE_LIBERADA, "1" if body.liberada else "0")
    log_action(db, request, user, "produtividade_liberar", "configuracao", PR.CHAVE_LIBERADA, {"liberada": body.liberada})
    return {"liberada": body.liberada}


class VinculoIn(BaseModel):
    nome: str = Field(min_length=2, max_length=200)
    colaborador_id: str | None = None


@router.put("/vinculo")
def vincular(body: VinculoIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ADMIN)):
    """Liga um nome do IXC a uma pessoa do cadastro (ou desfaz, sem colaborador_id)."""
    if body.colaborador_id and not db.get(Colaborador, body.colaborador_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pessoa não encontrada.")
    mapa = PR.nomes_vinculados(db)
    mapa.pop(body.nome, None)
    if body.colaborador_id:
        mapa[body.nome] = body.colaborador_id
    PR.gravar_config(db, PR.CHAVE_NOMES, json.dumps(mapa, ensure_ascii=False))
    log_action(db, request, user, "produtividade_vinculo", "configuracao", PR.CHAVE_NOMES, {"colaborador_id": body.colaborador_id})
    return {"ok": True}

