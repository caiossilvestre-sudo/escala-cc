"""Análise de O.S. antes da visita — rotas sob /ferramentas/analise-os.

Dentro do prefixo /ferramentas, já liberado no Nginx (não mexe na configuração).

  1. A Fila é a agenda da assistência técnica (planilha), lida na hora.
  2. O analista (usuário logado) assume a O.S., responde as perguntas e conclui.
  3. Sem horário para ligar (madrugada)? Conclui com contato pendente; quem ligar
     depois registra o contato em seu nome, sem tirar o nome de quem analisou.
  4. O retorno do técnico (IXC) mostra quais visitas foram sem intervenção.
Toda ação fica no audit_log.
"""
import base64
import binascii
import json
import os
from datetime import date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core.deps import log_action
from app.db.models import AuditLog, Colaborador, Configuracao
from app.db.session import get_db
from app.ferramentas import analise_os as A, importar_ixc as I, pre_analise as P
from app.ferramentas.models import FtOsAnalise, FtOsContato
from app.ferramentas.seguranca import exigir

VER, ANALISAR = exigir("analise_os.ver"), exigir("analise_os.analisar")
RESULTADOS = {"sem_visita": "Resolvida sem visita", "manter_visita": "Manter visita",
              "manter_insatisfeito": "Manter visita: cliente insatisfeito", "massiva": "Rede / massiva"}



def pode_script(user: Colaborador) -> bool:
    """A busca por script no IXC é só de quem está em ANALISE_OS_SCRIPT_USUARIO (.env): e-mails separados por vírgula.
    Não é uma permissão da tela, então nenhum outro admin consegue liberar. Vazio = ninguém."""
    donos = {e.strip().lower() for e in os.getenv("ANALISE_OS_SCRIPT_USUARIO", "").split(",") if e.strip()}
    return (user.email or "").strip().lower() in donos


def exigir_script(user: Colaborador = Depends(ANALISAR)) -> Colaborador:
    if not pode_script(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A busca no IXC por script não está liberada para o seu usuário.")
    return user


def e_admin(user: Colaborador) -> bool:
    """Quem vê Permissões. Só ele importa do IXC, atualiza a agenda na hora e exporta."""
    return "ft.admin" in user.ft_permissoes


def exigir_importar(user: Colaborador = Depends(ANALISAR)) -> Colaborador:
    if not (e_admin(user) or pode_script(user)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Só o administrador importa os relatórios do IXC.")
    return user


router = APIRouter(prefix="/analise-os", tags=["ferramentas · análise de O.S."])


class RespostasIn(BaseModel):
    preenchimento: Literal["sim", "nao"] | None = None
    normalizou: Literal["sim", "nao", "duvida"] | None = None
    massiva: Literal["sim", "nao", "duvida"] | None = None
    contato: Literal["normal", "com_problema", "sem_contato", "pendente"] | None = None
    observacao: str | None = Field(default=None, max_length=2000)


class ConcluirIn(BaseModel):
    resultado: Literal["sem_visita", "manter_visita", "manter_insatisfeito", "massiva"]


class ContatoIn(BaseModel):
    resultado: Literal["normal", "insatisfeito", "com_problema", "sem_contato"]
    observacao: str | None = Field(default=None, max_length=2000)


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

def _contatos(db: Session, oss) -> dict:
    """{os_id: [contatos, do mais antigo ao mais novo]}"""
    r = {}
    ids = [o.os_id for o in oss if o.situacao != "pendente"]
    if ids:
        for c in db.query(FtOsContato).filter(FtOsContato.os_id.in_(ids)).order_by(FtOsContato.criado_em).all():
            r.setdefault(c.os_id, []).append(c)
    return r


def _nomes(db: Session, oss, contatos: dict) -> dict:
    ids = {o.analista_id for o in oss if o.analista_id} | {c.colaborador_id for cs in contatos.values() for c in cs}
    return {c.id: c.nome for c in db.query(Colaborador).filter(Colaborador.id.in_(ids)).all()} if ids else {}


def precisa_contato(o) -> bool:
    return o.normalizou in ("sim", "duvida") or o.massiva == "duvida"


def contato_pendente(o) -> bool:
    """Validada e resolvida sem visita, mas ninguém falou com o cliente ainda."""
    return o.situacao == "concluida" and o.resultado == "sem_visita" and o.contato == "pendente"


def falta_agenda(o) -> bool:
    """Resolvida sem visita, mas a agenda ainda não diz "Normalizada": o técnico pode ir à toa."""
    return o.resultado == "sem_visita" and o.data_visita >= A.hoje() and not A.encerrada(o)


def reagendar(o, contatos) -> bool:
    """A O.S. já saiu da agenda e, no contato de depois, o cliente precisa do técnico."""
    return (o.situacao == "concluida" and o.resultado in ("manter_visita", "manter_insatisfeito") and A.encerrada_cop(o.status_cop)
            and not A.baixada_ixc(o) and not A.plano(o.status_cop).startswith("EXECUTADA")  # o técnico já foi
            and any(c.resultado in ("com_problema", "insatisfeito") and o.concluida_em and c.criado_em >= o.concluida_em for c in contatos))


def liberados(o) -> list[str]:
    """Resultados que as respostas permitem."""
    if not (o.preenchimento and o.normalizou and o.massiva):
        return []
    ok = []
    if o.contato == "normal":
        # tudo normal no teste; se mesmo assim o cliente quer o técnico, a visita fica
        ok += ["sem_visita", "manter_insatisfeito"]
    if o.contato == "pendente" and o.normalizou == "sim" and o.massiva != "duvida":
        ok.append("sem_visita")  # validada; o contato fica para depois. Em dúvida, não cancela
    if not precisa_contato(o) or o.contato in ("com_problema", "sem_contato", "pendente"):
        ok.append("manter_visita")
    if o.massiva == "sim":
        ok.append("massiva")
    return ok


def pre(o) -> dict | None:
    """Pré-análise automática da abertura (só ST). Sugere; quem responde é o analista."""
    return P.conferir(o.abertura_desc, o.abertura_motivo or o.nomenclatura) if A.e_suporte(o.nomenclatura) else None


CAMPOS = ("os_id", "regiao", "cliente", "ftth", "ftth_chave", "nomenclatura", "data_visita", "periodo", "data_abertura",
          "tecnico_agenda", "reincidencia", "observacao_agenda", "status_cop", "abertura_desc", "abertura_por", "abertura_motivo",
          "tec_desc", "tec_por", "tec_diag", "baixada_em", "ixc_em", "situacao", "analista_id", "preenchimento", "normalizou",
          "massiva", "contato", "observacao", "resultado", "concluida_em")


def _evitada(db: Session):
    """Função que diz se a O.S. foi baixada pela equipe, sem o técnico executar."""
    pessoas = db.query(Colaborador.nome, Colaborador.equipe).all()
    abrem = {A.plano(n) for (n,) in db.query(FtOsAnalise.abertura_por).filter(FtOsAnalise.abertura_por.isnot(None)).distinct().all()}
    sabe: dict = {}

    def evitada(o) -> bool:
        if not (o.tec_desc or o.tec_diag):
            return False
        if o.tec_por not in sabe:
            sabe[o.tec_por] = A.da_equipe(o.tec_por, pessoas, abrem)
        return sabe[o.tec_por]
    return evitada


def _dict(o: FtOsAnalise, nomes: dict, contatos: list) -> dict:
    d = {c: getattr(o, c) for c in CAMPOS}
    # a planilha pode demorar: baixada no IXC vale como encerrada (a planilha não é alterada)
    baixada = A.baixada_ixc(o)
    d["planilha_atrasada"] = bool(baixada) and not A.encerrada_cop(o.status_cop)
    if d["planilha_atrasada"]:
        d["status_planilha"], d["status_cop"] = o.status_cop, baixada
    d["pre"] = pre(o)
    d.update(analista=nomes.get(o.analista_id), conexao=A.e_conexao(o.nomenclatura), st=A.e_suporte(o.nomenclatura),
             encerrada_cop=A.encerrada(o),
             precisa_contato=precisa_contato(o), liberados=liberados(o),
             falta_agenda=falta_agenda(o), contato_pendente=contato_pendente(o), reagendar=reagendar(o, contatos),
             contatos=[{"por": nomes.get(c.colaborador_id), "resultado": c.resultado, "observacao": c.observacao, "em": c.criado_em} for c in contatos])
    return d


def _dicts(db: Session, oss) -> list[dict]:
    cs = _contatos(db, oss)
    nomes = _nomes(db, oss, cs)
    evitada = _evitada(db)
    return [{**_dict(o, nomes, cs.get(o.os_id, [])), "evitada": evitada(o)} for o in oss]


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
    return _dicts(db, [o])[0]


# --------------------------------------------------------------------- fila

def _da_fila(db: Session, ids) -> list[FtOsAnalise]:
    """O que está na agenda de hoje em diante, sem limite de data. Saiu da planilha:
    some, a não ser que alguém já tenha mexido. Análise começada e não concluída
    continua na fila mesmo depois do dia da visita, para ninguém perder o trabalho.
    Contato pendente fica até alguém falar com o cliente; reagendamento, por 7 dias."""
    lista = db.query(FtOsAnalise).filter(or_(
        FtOsAnalise.data_visita >= A.hoje(), FtOsAnalise.situacao == "em_analise",
        and_(FtOsAnalise.situacao == "concluida", FtOsAnalise.resultado == "sem_visita", FtOsAnalise.contato == "pendente"))).all()
    antigas = db.query(FtOsAnalise).filter(FtOsAnalise.data_visita < A.hoje(), FtOsAnalise.data_visita >= A.hoje() - timedelta(days=7),
                                           FtOsAnalise.situacao == "concluida", FtOsAnalise.resultado.in_(("manter_visita", "manter_insatisfeito"))).all()
    cs = _contatos(db, antigas)
    lista += [o for o in antigas if reagendar(o, cs.get(o.os_id, []))]
    return [o for o in lista if ids is None or o.os_id in ids or o.situacao != "pendente"]


@router.get("/fila")
def fila(atualizar: bool = False, db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    ag = A.atualizar_agenda(db, forcar=atualizar and e_admin(user))
    lista = _da_fila(db, ag["ids"])
    lista.sort(key=lambda o: (o.data_visita, {"M": 0, "T": 1, "N": 2}.get(_turno(o.periodo), 3), o.regiao, o.os_id))
    return {
        "os": _dicts(db, lista),
        "agenda": {"ok": ag["ok"], "quando": ag["quando"], "erro": ag["erro"]},
        "ixc": {"configurado": A.ixc_configurado(), "horarios": A.horarios(db), "ultima": A.ultima_ixc(db), "importacao": ultima_importacao(db)},
        "eu": user.id, "admin": e_admin(user), "pode_analisar": "analise_os.analisar" in user.ft_permissoes, "pode_script": pode_script(user) and "analise_os.analisar" in user.ft_permissoes,
    }


def _turno(periodo: str | None) -> str:
    p = A.plano(periodo)
    return "M" if "MANH" in p else "T" if "TARDE" in p else "N" if "NOITE" in p else ""


@router.post("/massiva")
def concluir_massiva(body: MassivaIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    """Conclui como massiva todas as O.S. de conexão ainda abertas da mesma caixa."""
    alvo = [o for o in _da_fila(db, A.atualizar_agenda(db)["ids"])
            if o.ftth_chave == body.ftth_chave and A.e_conexao(o.nomenclatura) and o.situacao != "concluida" and not A.encerrada(o)]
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
    antes = o.contato
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(o, k, (v or "").strip() or None if k == "observacao" else v)
    if not precisa_contato(o):
        o.contato = None
    if o.contato != antes:
        # guarda quem falou com o cliente; mudar a resposta na mesma análise corrige, não soma
        db.query(FtOsContato).filter(FtOsContato.os_id == os_id, FtOsContato.criado_em >= o.assumida_em).delete(synchronize_session=False)
        if o.contato and o.contato != "pendente":
            db.add(FtOsContato(os_id=os_id, colaborador_id=user.id, resultado=o.contato))
    db.commit()
    return _um(db, o)


@router.post("/{os_id}/concluir")
def concluir(os_id: str, body: ConcluirIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    o = _os(db, os_id)
    _minha(o, user)
    if body.resultado not in liberados(o):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f'As respostas não permitem concluir como "{RESULTADOS[body.resultado]}".')
    if body.resultado == "manter_insatisfeito" and not o.observacao:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Conte na Observação por que o cliente está insatisfeito.")
    o.situacao, o.resultado, o.concluida_em = "concluida", body.resultado, datetime.utcnow()
    db.commit()
    log_action(db, request, user, "analise_os_concluir", "ft_os_analise", os_id,
               {k: getattr(o, k) for k in ("resultado", "preenchimento", "normalizou", "massiva", "contato")})
    return _um(db, o)


@router.post("/{os_id}/contato")
def registrar_contato(os_id: str, body: ContatoIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(ANALISAR)):
    """Contato feito depois da análise. Não troca o analista: fica quem analisou e quem ligou."""
    o = _os(db, os_id)
    if not contato_pendente(o):
        raise HTTPException(status.HTTP_409_CONFLICT, "O contato desta O.S. já foi registrado. Atualize a fila.")
    obs = (body.observacao or "").strip() or None
    if body.resultado == "insatisfeito" and not obs:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Conte na observação por que o cliente está insatisfeito.")
    db.add(FtOsContato(os_id=os_id, colaborador_id=user.id, resultado=body.resultado, observacao=obs))
    if body.resultado in ("normal", "insatisfeito"):
        o.contato = "normal"
    elif body.resultado == "com_problema":
        o.contato = "com_problema"  # sem contato: continua pendente, com a tentativa anotada
    if body.resultado in ("insatisfeito", "com_problema"):
        o.resultado = "manter_insatisfeito" if body.resultado == "insatisfeito" else "manter_visita"
    db.commit()
    log_action(db, request, user, "analise_os_contato", "ft_os_analise", os_id, {"contato": body.resultado, "analista": o.analista_id})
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
    # a tela salva sozinha enquanto a pessoa digita: um registro a cada 10 min basta
    recente = (db.query(AuditLog.id).filter(AuditLog.acao == "analise_os_textos", AuditLog.entidade_id == os_id, AuditLog.colaborador_id == user.id,
                                            AuditLog.created_at > datetime.utcnow() - timedelta(minutes=10)).first())
    if not recente:
        log_action(db, request, user, "analise_os_textos", "ft_os_analise", os_id, {"campos": sorted(novos)})
    return _um(db, o)


# --------------------------------------------------- importar relatórios do IXC

CHAVE_IMPORTACAO = "analise_os_importacao"
DIAS_BUSCA = 5  # a busca do atalho é diária: 5 dias cobrem fim de semana e feriado


class ArquivoIn(BaseModel):
    nome: str = Field(max_length=200)
    base64: str = Field(max_length=I.MAX_BYTES * 4 // 3 + 100)


class ImportarIn(BaseModel):
    arquivos: list[ArquivoIn] = Field(min_length=1, max_length=6)
    gravar: bool = False
    pelo_script: bool = False


def ultima_importacao(db: Session) -> dict | None:
    c = db.get(Configuracao, CHAVE_IMPORTACAO)
    if not c:
        return None
    u = json.loads(c.valor)
    agora = datetime.utcnow() - timedelta(hours=3)
    dia = (datetime.fromisoformat(u["em"]) - timedelta(hours=3)).date()
    u["atrasada"] = dia < agora.date() - timedelta(days=1) or (dia < agora.date() and agora.hour >= 17)
    return u


@router.get("/importar/falta")
def falta_importar(db: Session = Depends(get_db), user: Colaborador = Depends(exigir_script)):
    """O que ainda falta buscar no IXC, para o atalho não reler o que já veio. Datas no horário de São Paulo."""
    A.atualizar_agenda(db)
    agora, hoje = datetime.utcnow() - timedelta(hours=3), A.hoje()
    zero = datetime.min.time()
    u = ultima_importacao(db)
    # sempre os últimos 5 dias, contados de hoje. Se ficou mais tempo sem importar, volta até a última vez (máximo 10)
    ultimo = (datetime.fromisoformat(u["em"]) - timedelta(hours=3)).date() if u else hoje
    dia = max(min(hoje - timedelta(days=DIAS_BUSCA), ultimo), hoje - timedelta(days=10))
    piso = datetime.combine(dia, zero)
    oss = db.query(FtOsAnalise).filter(FtOsAnalise.data_visita >= hoje - timedelta(days=10)).all()

    def desde(lista):
        dias = [datetime.combine(o.data_abertura, zero) if o.data_abertura else piso for o in lista]
        return max(min(dias), piso) if dias else None

    sem_retorno = [o for o in oss if not o.tec_desc and not o.tec_diag]
    retorno = piso if sem_retorno else None
    sem_quem = [o for o in oss if not o.abertura_por]

    def br(d):
        return d.strftime("%d/%m/%Y %H:%M:%S") if d else None
    return {"agora": br(agora), "desde": br(piso), "retorno_desde": br(retorno), "abertura_desde": br(desde([o for o in oss if not o.abertura_desc])),
            "quem": bool(sem_quem), "quem_desde": br(desde(sem_quem)), "diagnostico": [o.os_id for o in oss if not o.tec_diag and o.data_visita >= piso.date() and (o.data_visita <= hoje or A.encerrada_cop(o.status_cop))]}


@router.post("/importar")
def importar(body: ImportarIn, request: Request, db: Session = Depends(get_db), user: Colaborador = Depends(exigir_importar)):
    """Lê os relatórios do IXC na memória. Com gravar=false só mostra o que faria.
    O arquivo não é guardado em lugar nenhum, nem o nome dele vai para o log."""
    if body.pelo_script:
        exigir_script(user)
    if sum(len(a.base64) for a in body.arquivos) > I.MAX_BYTES * 4 // 3 + 600:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Os arquivos passam de 8 MB. Gere com menos dias.")
    pdfs, listas, arquivos = [], [], []
    for a in body.arquivos:
        try:
            dados = base64.b64decode(a.base64, validate=True)
            pdf = dados[:1024].lstrip().startswith(b"%PDF")
            le = I.ler_pdf(dados) if pdf else I.ler_lista(dados)
        except (binascii.Error, I.ArquivoInvalido) as e:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{a.nome}: {e if isinstance(e, I.ArquivoInvalido) else 'arquivo inválido.'}") from None
        (pdfs if pdf else listas).append(le)
        arquivos.append({"nome": a.nome, "tipo": "Textos (PDF)" if pdf else "Quem abriu (atendimentos)" if "atendimentos" in le else "Diagnósticos (lista)", "os": len(le["os"]) or len(le.get("atendimentos", []))})
    lidas = I.juntar(pdfs + listas)
    atend = [a for le in listas for a in le.get("atendimentos", [])]
    por_id, por_cliente = {a["id"]: a for a in atend}, {}
    for a in atend:
        por_cliente.setdefault(a["cliente"], []).append(a)
    ids = list(lidas)
    alvo = FtOsAnalise.os_id.in_(ids)
    if atend:  # também as da agenda que ainda não têm quem abriu
        alvo = or_(alvo, and_(FtOsAnalise.abertura_por.is_(None), FtOsAnalise.data_visita >= A.hoje() - timedelta(days=7)))
    q = db.query(FtOsAnalise).filter(alvo).order_by(FtOsAnalise.os_id)
    nossas = {o.os_id: o for o in (q.with_for_update() if body.gravar else q).all()}
    problemas = [p for le in pdfs + listas for p in le["problemas"] if p["os_id"] is None or p["os_id"] in nossas]
    entram, iguais, mantidos = [], 0, 0
    for os_id, o in nossas.items():
        d = lidas.get(os_id) or {"clientes": [], "finalizada": False}
        quem = I.quem_abriu(o, d.get("atendimento"), por_id, por_cliente) if atend else None
        if os_id not in lidas and not quem:
            continue
        d["abertura_por"] = quem
        outro = next((c for c in d["clientes"] if not I.mesmo_cliente(c, o.cliente)), None)
        if outro:
            problemas.insert(0, {"os_id": os_id, "motivo": f"Cliente diferente: a agenda diz {o.cliente}, o IXC diz {outro}. Não entra."})
            continue
        r = I.aplicar(o, d)
        mantidos += bool(r["mantidos"])
        if r["novos"]:
            entram.append({"os_id": os_id, "cliente": o.cliente, "novos": r["novos"], "abertura_por": o.abertura_por if "abertura_por" in r["novos"] else None, "abertura_desc": o.abertura_desc if "abertura_desc" in r["novos"] else None,
                           "tec_desc": o.tec_desc if "tec_desc" in r["novos"] else None, "tec_diag": o.tec_diag if "tec_diag" in r["novos"] else None})
        else:
            iguais += 1
    if body.gravar:
        u = json.dumps({"em": datetime.utcnow().isoformat(), "por": user.nome, "os": len(entram)})
        c = db.get(Configuracao, CHAVE_IMPORTACAO)
        if c:
            c.valor = u
        else:
            db.add(Configuracao(chave=CHAVE_IMPORTACAO, valor=u))
        db.commit()
        log_action(db, request, user, "analise_os_importar", "ft_os_analise", None, {"lidas": len(lidas), "gravadas": len(entram), "problemas": len(problemas), "pelo_script": body.pelo_script})
    else:
        db.rollback()  # prévia: desfaz tudo
    return {"gravado": body.gravar, "arquivos": arquivos, "lidas": len(lidas), "fora": sum(i not in nossas for i in lidas), "iguais": iguais, "mantidos": mantidos,
            "total": len(entram), "entram": entram[:200], "problemas": problemas[:200]}


# --------------------------------------------------------- retorno e painel

@router.get("/retorno")
def retorno(dias: int = Query(30, ge=1, le=365), so_sem: bool = False, db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    lista = (db.query(FtOsAnalise).filter(FtOsAnalise.baixada_em >= A.hoje() - timedelta(days=dias - 1))
             .order_by(FtOsAnalise.baixada_em.desc(), FtOsAnalise.os_id.desc()).all())
    if so_sem:
        lista = [o for o in lista if A.sem_intervencao(o.tec_diag)]
    return {"total": len(lista), "importacao": ultima_importacao(db), "pode_importar": "analise_os.analisar" in user.ft_permissoes and (e_admin(user) or pode_script(user)), "pode_script": pode_script(user),
            "os": [{**d, "categoria": A.categoria_retorno(d["tec_diag"])} for d in _dicts(db, lista[:300])]}


@router.get("/painel")
def painel(dias: int = Query(7, ge=1, le=366), ini: date | None = None, fim: date | None = None,
           db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    """Uma linha leve por O.S. do período ou da fila; a tela filtra e soma, por isso cada
    clique responde na hora. Período: baixa no IXC, conclusão da análise ou data da visita."""
    fim = fim or A.hoje()
    ini = ini or fim - timedelta(days=dias - 1)
    if ini > fim or (fim - ini).days > 366:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Período inválido. Use até um ano, com o início antes do fim.")
    # concluida_em é gravada em UTC; o corte e o agrupamento são no dia de São Paulo
    de = datetime.combine(ini, datetime.min.time()) + timedelta(hours=3)
    ate = datetime.combine(fim + timedelta(days=1), datetime.min.time()) + timedelta(hours=3)
    na_fila = {o.os_id: o for o in _da_fila(db, A.atualizar_agenda(db)["ids"])}
    do_periodo = db.query(FtOsAnalise).filter(or_(
        and_(FtOsAnalise.situacao == "concluida", FtOsAnalise.concluida_em >= de, FtOsAnalise.concluida_em < ate),
        and_(FtOsAnalise.baixada_em >= ini, FtOsAnalise.baixada_em <= fim),
        and_(FtOsAnalise.data_visita >= ini, FtOsAnalise.data_visita <= fim))).all()
    todas = list({**na_fila, **{o.os_id: o for o in do_periodo}}.values())
    ligacoes = db.query(FtOsContato).filter(FtOsContato.criado_em >= de, FtOsContato.criado_em < ate).all()
    cs = _contatos(db, todas)
    nomes = _nomes(db, todas, {**cs, "": ligacoes})

    evitada = _evitada(db)

    def linha(o) -> dict:
        contatos = cs.get(o.os_id, [])
        concluida = (o.concluida_em - timedelta(hours=3)).date() if o.situacao == "concluida" and o.concluida_em else None
        baixada = o.baixada_em if o.baixada_em and ini <= o.baixada_em <= fim and (o.tec_desc or o.tec_diag) else None
        insatisfeito = next((c for c in reversed(contatos) if c.resultado == "insatisfeito"), None)
        return {
            "os_id": o.os_id, "cliente": o.cliente, "regiao": o.regiao, "motivo": o.abertura_motivo or o.nomenclatura, "st": A.e_suporte(o.nomenclatura),
            "quem_abriu": o.abertura_por, "analista": nomes.get(o.analista_id), "situacao": o.situacao, "resultado": o.resultado,
            "incorreta": o.preenchimento == "nao", "correta": o.preenchimento == "sim", "pre": pre(o), "data_visita": o.data_visita, "na_fila": o.os_id in na_fila, "encerrada_cop": A.encerrada(o),
            # só valem no período escolhido
            "concluida": concluida if concluida and ini <= concluida <= fim else None, "baixada": baixada,
            "categoria": A.categoria_retorno(o.tec_diag) if baixada else None, "evitada": bool(baixada) and evitada(o),
            "grupo": A.grupo_diagnostico(o.tec_diag) if baixada else None, "detalhe": A.detalhe_diagnostico(o.tec_diag) if baixada else None,
            "produto": A.produto(o.abertura_motivo or o.nomenclatura, o.tec_diag), "tec_diag": o.tec_diag, "tec_por": o.tec_por,
            "falta_agenda": falta_agenda(o), "contato_pendente": contato_pendente(o), "reagendar": reagendar(o, contatos),
            "observacao": (insatisfeito.observacao if insatisfeito else o.observacao) if o.resultado == "manter_insatisfeito" else None,
            "contato_por": next((nomes.get(c.colaborador_id) for c in reversed(contatos) if c.resultado != "sem_contato"), None),
        }
    return {"ini": ini, "fim": fim, "hoje": A.hoje(), "admin": e_admin(user), "importacao": ultima_importacao(db), "os": [linha(o) for o in todas],
            "contatos": [{"os_id": c.os_id, "por": nomes.get(c.colaborador_id)} for c in ligacoes]}


@router.get("/os/{os_id}")
def detalhe(os_id: str, db: Session = Depends(get_db), user: Colaborador = Depends(VER)):
    o = db.query(FtOsAnalise).filter(FtOsAnalise.os_id == os_id).first()
    if not o:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "O.S. não encontrada.")
    return _um(db, o)
