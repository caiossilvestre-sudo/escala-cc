"""Produtividade da equipe — /ferramentas/produtividade.

Quem vê o quê:
  colaborador  só a própria tela, e só depois que o admin abre para a equipe
  supervisor   as pessoas dos setores dele
  admin        N1, N2 e Monitoramento
A média da equipe aparece para todos, sempre sem nomes."""
import json
import os
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.deps import equipes_do_supervisor, log_action
from app.db.models import Aviso, Colaborador
from app.db.session import get_db
from app.escala5x2.regras import TRABALHA
from app.ferramentas import analise_os as A
from app.ferramentas import prod_atendimentos as AT
from app.ferramentas import prod_os as HO
from app.ferramentas import prod_zammad as ZM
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


def _por_dia(linhas: list[dict]) -> list[dict]:
    """Uma linha por dia (a pessoa pode ter mais de um nome no Comunica)."""
    g = defaultdict(list)
    for r in linhas:
        g[r["dia"]].append(r)
    return [{**AT.juntar(ls), "dia": d} for d, ls in g.items()]


def _barra(r: dict | None) -> dict | None:
    return {k: r[k] for k in ("tel", "wa", "tec", "ativos")} if r and AT.total(r) else None


def _zammad(db: Session, alvo: Colaborador, time: list[Colaborador], ini: date, fim: date, hora: int | None = None) -> tuple[dict | None, dict]:
    """(bloco da tela, {colaborador_id: resumo do setor}). Só N2 e Monitoramento tratam chamado."""
    ultimo = ZM.ate(db)
    if not ultimo or PR.setor(alvo.equipe) == "N1":
        return None, {}
    por = ZM.ler(db, ini, fim, hora)[0]
    ids = [c.id for c in time if c.id in por]
    zam = {i: ZM.resumo(por[i]) for i in ids}
    return {"ate": ultimo, "meta": ZM.META, "eu": ZM.resumo(por.get(alvo.id, [])), "equipe": {**ZM.resumo([c for i in ids for c in por[i]]), "media": round(sum(z["n"] for z in zam.values()) / len(ids), 1) if ids else None}}, zam


def _atend(db: Session, alvo: Colaborador, por: dict, ini: date, fim: date, zam: dict, da_hora: dict | None = None) -> dict | None:
    """Tudo o que vem do Comunica para uma pessoa no período. Dos colegas sai só a média e a quantidade."""
    ultimo = AT.ate(db)
    if not ultimo:
        return None
    setor, minhas = PR.setor(alvo.equipe), por.get(alvo.id, [])
    dono = PR.ligar_nomes(db, AT.atendentes(db, ini, fim))
    horas = defaultdict(list)
    for r in AT.somar(db, ini, fim, [n for n, i in dono.items() if i == alvo.id], por=("hora",)):
        horas[r["hora"]].append(r)
    # média da equipe em cada hora: só no período de um dia, dividida por quem atendeu nele
    media_horas, quem = [], [i for i, ls in por.items() if any(AT.total(r) for r in ls)]
    if ini == fim and quem:
        soma = AT.somar(db, ini, fim, [n for n, i in dono.items() if i in quem], por=("hora",))
        media_horas = [{"hora": r["hora"], "media": round(AT.total(r) / len(quem), 1)} for r in sorted(soma, key=lambda r: r["hora"]) if AT.total(r)]
    placar = AT.placar(setor, por, zam)
    ordem = sorted((p["total"] for p in placar.values()), reverse=True)
    meu = placar.get(alvo.id)
    totais = [AT.total(AT.juntar(ls)) for ls in por.values()]
    totais = [t for t in totais if t]
    if da_hora is not None:  # uma hora só: a média divide por quem atendeu no dia, como no gráfico, e não há pontos
        minhas, por, meu = da_hora.get(alvo.id, []), da_hora, None
        totais = [sum(AT.total(AT.juntar(ls)) for ls in por.values()) / len(quem)] if quem else []
    return {"ate": ultimo, "fechado_ate": AT.corte(db), "meta": AT.META[setor], "eu": AT.resumo(AT.juntar(minhas)), "equipe": AT.resumo(AT.juntar(r for ls in por.values() for r in ls)),
            "media_total": round(sum(totais) / len(totais), 1) if totais else None, "media_horas": media_horas, "horas": [{"hora": h, **_barra(AT.juntar(ls))} for h, ls in sorted(horas.items()) if _barra(AT.juntar(ls))],
            "pontos": meu and {**meu, "posicao": ordem.index(meu["total"]) + 1, "de": len(ordem), "media": round(sum(ordem) / len(ordem))}}


@router.get("/individual")
def individual(ini: date, fim: date, colaborador_id: str | None = None, hora: int | None = Query(None, ge=0, le=23), db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    """`hora` só vale para um dia: atendimentos e chamados daquela hora. A O.S. não tem horário e continua a do dia."""
    ini, fim = _periodo(ini, fim)
    hora = hora if ini == fim else None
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
    por = AT.da_equipe(db, time, ini, fim)
    meus = {r["dia"]: r for r in _por_dia(por.get(alvo.id, []))}
    dia_time = defaultdict(list)
    for linhas in por.values():
        for r in _por_dia(linhas):
            if AT.total(r):
                dia_time[r["dia"]].append(AT.total(r))
    atendeu = {(i, r["dia"]) for i, ls in por.items() for r in ls if AT.total(r)}
    comeco = PR.inicio_os(db)
    notas = _anotacoes(db, alvo.id, ini, fim, _gestor(user))
    com_nota = {n["data"] for n in notas}
    dias, d = [], ini
    while d <= fim:
        # divide por quem trabalhou no dia: pela escala, porque abriu O.S. ou porque atendeu
        trabalharam = sum(1 for i in ids if cods.get((i, d)) in TRABALHA or (i, d) in abriu or (i, d) in atendeu)
        cod = cods.get((alvo.id, d))
        dias.append({"data": d, "ausencia": PR.ausencia(cod), "sem_escala": cod is None, "os": por_dia.get(d, 0), "nota": d in com_nota,
                     "media": round(do_time[d] / trabalharam, 1) if trabalharam and d >= comeco else None, "at": _barra(meus.get(d)),
                     "at_media": round(sum(dia_time[d]) / len(dia_time[d]), 1) if dia_time[d] else None})
        d += timedelta(days=1)
    # média do mês = O.S. do setor no mês / quem abriu alguma no mês (sem nomes)
    meses = []
    for m in sorted({x["data"].strftime("%Y-%m") for x in dias}):
        media_mes = PR.media_os([o for o in oss if o["dia"].strftime("%Y-%m") == m], ids)
        at_mes = [t for t in (sum(AT.total(r) for r in ls if r["dia"].strftime("%Y-%m") == m) for ls in por.values()) if t]
        meses.append({"mes": m, "media": media_mes["abertas"] if media_mes else None, "at_media": round(sum(at_mes) / len(at_mes), 1) if at_mes else None})
    # sem escala lançada (antes de 14/12/2026), o dia com atendimento vale como trabalhado
    bloco_zam, zam = _zammad(db, alvo, time, ini, fim, hora)
    aus = PR.contar_ausencias(cods.get((alvo.id, x["data"])) or ("T" if x["at"] or x["os"] else None) for x in dias)
    janela = AT.janela_remota(db)
    do_setor = [o for o in oss if o["colaborador_id"] in ids]
    return {
        "remota": {"eu": AT.remota(por.get(alvo.id, []), minhas, janela), "equipe": AT.remota([r for ls in por.values() for r in ls], do_setor, janela), "meta": AT.META_REMOTA[PR.setor(alvo.equipe)],
                   "de": janela[0], "ate": janela[1]} if hora is None else None,
        "pessoa": {"id": alvo.id, "nome": alvo.nome, "setor": PR.setor(alvo.equipe), "horario": f"{alvo.horario_inicio} às {alvo.horario_fim}", "escala": alvo.escala_tipo},
        "ini": ini, "fim": fim, "inicio_os": comeco, "inicio_analise": PR.INICIO_OS, "gestor": _gestor(user), "liberada": PR.liberada(db),
        "ausencias": aus, "atend": _atend(db, alvo, por, ini, fim, zam, None if hora is None else AT.da_equipe(db, time, ini, fim, hora)), "zammad": bloco_zam,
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
    todos = PR.medidos(db)
    por = AT.da_equipe(db, todos, ini, fim)
    abriu = {(o["colaborador_id"], o["dia"]) for o in oss}
    ch, ch_fora = ZM.ler(db, ini, fim)
    zam = {i: ZM.resumo(cs) for i, cs in ch.items()}
    dias_at = {i: {r["dia"] for r in ls if AT.total(r)} for i, ls in por.items()}
    janela = AT.janela_remota(db)
    placar = {}
    for s in ("N1", "N2", "Monitoramento"):
        do_setor = {c.id for c in todos if PR.setor(c.equipe) == s}
        placar |= AT.placar(s, {i: ls for i, ls in por.items() if i in do_setor}, zam)
    saida = [{"id": c.id, "nome": c.nome, "setor": PR.setor(c.equipe),
              "ausencias": PR.contar_ausencias(cods.get((c.id, d)) or ("T" if d in dias_at.get(c.id, ()) or (c.id, d) in abriu else None) for d in (ini + timedelta(days=k) for k in range(n_dias))),
              "atend": AT.resumo(AT.juntar(por.get(c.id, []))), "remota": AT.remota(por.get(c.id, []), [o for o in oss if o["colaborador_id"] == c.id], janela), "zammad": zam.get(c.id), "pontos": placar[c.id]["total"] if c.id in placar else None,
              "os": PR.resumo_os([o for o in oss if o["colaborador_id"] == c.id])} for c in gente]
    fora = Counter(o["por"] for o in oss if o["por"] and not o["colaborador_id"])
    if user.role == "admin":
        dono = PR.ligar_nomes(db, AT.atendentes(db, ini, fim))
        for r in AT.somar(db, ini, fim, [n for n, i in dono.items() if not i], por=("atendente",)):
            fora[r["atendente"]] += AT.total(r)
        fora.update(ch_fora)
    return {"ini": ini, "fim": fim, "pessoas": saida, "inicio_os": PR.inicio_os(db), "comunica_ate": AT.ate(db), "zammad_ate": ZM.ate(db), "fechado_ate": AT.corte(db),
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



# -------------------------------------------- Atualizar dados (Comunica)

def exigir_script_prod(user: Colaborador = Depends(ADMIN)) -> Colaborador:
    """Mesma trava do IXC: só os e-mails de ANALISE_OS_SCRIPT_USUARIO (.env)."""
    from app.ferramentas.routes_analise_os import pode_script
    if not pode_script(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A atualização pelos sistemas não está liberada para o seu usuário.")
    return user


@router.get("/dados")
def dados(db: Session = Depends(get_db), user: Colaborador = Depends(ADMIN)):
    from app.ferramentas.routes_analise_os import pode_script, ultima_importacao
    hoje = A.hoje()
    ini, fim = AT.semana_passada(hoje)
    seg = fim + timedelta(days=1)
    enviados = db.query(Aviso).filter(Aviso.tipo == "produtividade_semana", Aviso.data == seg).count()
    ixc = ultima_importacao(db)
    return {"pode_script": pode_script(user), "hoje": hoje, "comunica": {**AT.plano(db), "importado_ate": AT.ate(db), "registros": db.query(AT.At).count()}, "zammad": {**ZM.plano(db), "importado_ate": ZM.ate(db), "registros": db.query(ZM.Ch).count()}, "ixc": {"etapas": HO.situacao(db)}, "ixc_em": ixc["em"] if ixc else None,
            "liberada": PR.liberada(db), "envio": PR._config(db, AT.CHAVE_ENVIO) == "1", "semana": {"ini": ini, "fim": fim, "falta": AT.falta_para_enviar(db, hoje), "enviados": enviados, "pessoas": len(PR.medidos(db))},
            "multiponto": sorted(AT.multiponto(db), key=int)}


class LoteIn(BaseModel):
    linhas: list[list] = Field(min_length=1, max_length=AT.MAX_LOTE)


@router.post("/comunica/lote")
def comunica_lote(body: LoteIn, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script_prod)):
    return AT.gravar_lote(db, body.linhas)


class MesIn(BaseModel):
    mes: str = Field(pattern=r"^20\d\d-(0[1-9]|1[0-2])$")


@router.post("/comunica/retorno")
def comunica_retorno(body: MesIn, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script_prod)):
    return {"mudaram": AT.calcular_retorno(db, body.mes)}


class ConcluirIn(BaseModel):
    de: date | None = None
    ate: date
    total: int = Field(ge=0)


def _concluir(db: Session, request: Request, user: Colaborador, body: ConcluirIn, fonte: str, chave: str, antes: date | None) -> dict:
    """Só é chamado quando todos os lotes entraram. É o que libera o resumo da semana."""
    if body.ate >= A.hoje():
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Só entram dias completos, até ontem.")
    novo = max(body.ate, antes or body.ate)
    PR.gravar_config(db, chave, novo.isoformat())
    log_action(db, request, user, f"produtividade_{fonte}", "configuracao", chave, {"ate": str(novo), "total": body.total})
    return {"ate": novo}


@router.post("/comunica/concluir")
def comunica_concluir(body: ConcluirIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script_prod)):
    return _concluir(db, request, user, body, "comunica", AT.CHAVE_ATE, AT.ate(db))


@router.post("/zammad/lote")
def zammad_lote(body: LoteIn, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script_prod)):
    return ZM.gravar_lote(db, body.linhas)


@router.post("/zammad/concluir")
def zammad_concluir(body: ConcluirIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script_prod)):
    return _concluir(db, request, user, body, "zammad", ZM.CHAVE_ATE, ZM.ate(db))


@router.post("/ixc/lote")
def ixc_lote(body: LoteIn, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script_prod)):
    return HO.gravar_lote(db, body.linhas)


@router.post("/ixc/concluir")
def ixc_concluir(body: ConcluirIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script_prod)):
    if not body.de:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Faltou o início do período.")
    prontas = HO.concluir(db, body.de, body.ate)
    log_action(db, request, user, "produtividade_ixc", "configuracao", HO.CHAVE_ETAPAS, {"de": str(body.de), "ate": str(body.ate), "total": body.total})
    return {"etapas": prontas}


class EnvioIn(BaseModel):
    ligado: bool


@router.put("/envio")
def envio(body: EnvioIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ADMIN)):
    PR.gravar_config(db, AT.CHAVE_ENVIO, "1" if body.ligado else "0")
    log_action(db, request, user, "produtividade_envio", "configuracao", AT.CHAVE_ENVIO, {"ligado": body.ligado})
    return {"ligado": body.ligado}


class MultipontoIn(BaseModel):
    codigos: str = Field(max_length=4000)


@router.put("/multiponto")
def gravar_multiponto(body: MultipontoIn, db: Session = Depends(get_db), user: Colaborador = Depends(ADMIN)):
    """Clientes com muitos pontos (órgãos públicos) distorcem o retorno: ficam fora dessa conta."""
    PR.gravar_config(db, AT.CHAVE_MULTI, body.codigos)
    return {"codigos": sorted(AT.multiponto(db), key=int)}


class TesteIn(BaseModel):
    colaborador_id: str


@router.post("/teste-semana")
def teste_semana(body: TesteIn, db: Session = Depends(get_db), user: Colaborador = Depends(ADMIN)):
    """Manda para quem clicou, no Teams, o resumo de uma pessoa: serve para conferir antes de ligar o envio."""
    texto = AT.mensagem_semana(db, _alvo(db, user, body.colaborador_id), A.hoje())
    if not texto:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Esta pessoa não trabalhou na semana, então não há mensagem.")
    db.add(Aviso(colaborador_id=user.id, tipo="produtividade_semana_teste", data=A.hoje(), canais=[], lido=True, lido_via="automatico", lido_em=datetime.utcnow(), mensagem=texto))
    db.commit()
    return {"ok": True}


@router.get("/previa-semana")
def previa_semana(colaborador_id: str, db: Session = Depends(get_db), user: Colaborador = Depends(GERENCIAR)):
    return {"mensagem": AT.mensagem_semana(db, _alvo(db, user, colaborador_id), A.hoje())}
