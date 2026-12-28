"""Análise de O.S. — leitura da agenda (Google Planilhas) e do IXC.

Agenda: consultada na hora, por um Apps Script publicado na conta Google de quem
tem acesso à planilha (só leitura; ver docs/ANALISE-OS.md). Nada é escrito nela.

IXC: só TEXTO (descrição, quem abriu, motivo, retorno do técnico), às 9h e às
15h, pela API oficial (webservice). Sem ANALISE_OS_IXC_TOKEN não faz nada e a
pessoa cola as descrições na tela. NÃO consulta conexão, e login, senha PPPoE,
telefone e endereço do cliente nunca são gravados.
"""
import base64
import json
import os
import re
import threading
import time
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Configuracao
from app.db.session import SessionLocal
from app.ferramentas.models import FtOsAnalise

TZ = ZoneInfo("America/Sao_Paulo")
CACHE_SEG = 60          # várias pessoas na tela = uma consulta por minuto (por worker)
CHAVE_HORARIOS = "analise_os_horarios_ixc"   # tabela configuracoes; padrão 9h e 15h
CHAVE_RODADA = "analise_os_ixc_rodada"
CHAVE_ULTIMA = "analise_os_ixc_ultima"


def hoje() -> date:
    return datetime.now(TZ).date()


def _post(url: str, corpo: dict, headers: dict | None = None, timeout: int = 25) -> dict:
    req = urllib.request.Request(url, data=json.dumps(corpo).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 — endereço vem do .env
        return json.loads(r.read().decode("utf-8"))


# ------------------------------------------------------------------- agenda

# campo -> começo do título da coluna (sem acento, maiúsculo). As três abas têm
# as mesmas colunas, mas a posição pode mudar: por isso vai pelo título.
COLUNAS = {
    "data_visita": "DATA", "periodo": "PERIODO", "tecnico_agenda": "TECNICO", "reincidencia": "REINCID",
    "cliente": "NOME DO CLIENTE", "ftth": "CIDADE", "nomenclatura": "NOMENCLATURA", "os_id": "ID ",
    "data_abertura": "DATA ABERTURA", "observacao_agenda": "OBSERVA", "status_cop": "ACOMPANHAMENTO",
}
_CONEXAO = re.compile(r"SEM ACESSO A INTERNET|LED LOS|ATENUADO|LENTID|QUEDAS")
_NAO_E_CLIENTE = re.compile(r"^(HORARIO BLOQUEADO|BLOQUEADO|EXPIRADO)")
_SEM_INTERVENCAO = re.compile(r"NORMALIZ|SEM INTERVEN|IMPRODUTIV")
_OUTROS_TIPOS = re.compile(r"^(COP|CGR|O\.? ?S\b|OP)\b")   # o resto conta como ST (inclusive em branco)
_ENCERRADA_COP = re.compile(r"^(EXECUTADA|NORMALIZADA|CANCELADA)")


def plano(s) -> str:
    """Sem acento, maiúsculo e com espaços simples (para comparar)."""
    s = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip().upper()


def _data(s) -> date | None:
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", str(s or ""))
    try:
        return date(int(m[3]), int(m[2]), int(m[1])) if m else None
    except ValueError:
        return None


def chave_ftth(regiao: str, ftth: str | None) -> str | None:
    """'MIA:FTTH 120 (CTO) N4' -> 'MIA FTTH 120' (mesma caixa = mesma chave)."""
    p = plano(ftth)
    m = re.search(r"(?:^([A-Z]{2,5}) ?: ?-? ?)?.*?FTTH ?0*(\d+)", p)
    return f"{m[1] or regiao} FTTH {int(m[2])}" if m else None


def e_conexao(nomenclatura: str | None) -> bool:
    return bool(_CONEXAO.search(plano(nomenclatura)))


def e_suporte(nomenclatura: str | None) -> bool:
    return not _OUTROS_TIPOS.match(plano(nomenclatura))


def encerrada_cop(status: str | None) -> bool:
    return bool(_ENCERRADA_COP.match(plano(status)))


def sem_intervencao(diagnostico: str | None) -> bool:
    return bool(_SEM_INTERVENCAO.search(plano(diagnostico)))


def categoria_retorno(diagnostico: str | None) -> str:
    """sem_intervencao | sem_execucao | auditoria | sem_diagnostico | com_intervencao"""
    p = plano(diagnostico)
    if not p:
        return "sem_diagnostico"
    if _SEM_INTERVENCAO.search(p):
        return "sem_intervencao"
    if "AUDITORIA" in p:
        return "auditoria"
    return "sem_execucao" if re.search(r"^SEM EXECU|\bAUSENTE\b", p) else "com_intervencao"


_EQUIPE_INTERNA = re.compile(r"\bN\d\b|MONITOR|COORDENA|GERENCIA|SUPERVIS|CENTRAL|\bCOP\b")


def _partes_nome(nome: str | None) -> list[str]:
    s = re.sub(r"\(.*?\)", " ", plano(nome))
    return [p for p in re.split(r"[^A-Z]+", s) if p and p not in ("DE", "DA", "DO", "DOS", "DAS")]


def mesmo_nome(a: str | None, b: str | None) -> bool:
    """O IXC e o sistema abreviam diferente: "MARIA CLARA S" = "MARIA C S"."""
    pa, pb = _partes_nome(a), _partes_nome(b)
    return (len(pa) > 1 and len(pa) == len(pb) and pa[0] == pb[0]
            and all(x == y or (len(x) == 1 and y.startswith(x)) or (len(y) == 1 and x.startswith(y)) for x, y in zip(pa, pb)))


def da_equipe(executor: str | None, pessoas: list[tuple], abrem: set[str]) -> bool:
    """Quem baixou no IXC é do suporte? Então o técnico não executou: visita evitada, seja qual for o diagnóstico.

    pessoas = (nome, setor) do sistema. O técnico também tem cadastro (setor Ferramentas): quem decide é o setor.
    abrem = nomes que abrem O.S. no IXC, para quem é do atendimento e está cadastrado aqui com outra abreviação.
    Técnico terceirizado vem com a empresa entre parênteses e nunca é da equipe."""
    if not executor or "(" in executor:
        return False
    setores = [setor for nome, setor in pessoas if mesmo_nome(executor, nome)]
    if setores:
        return any(_EQUIPE_INTERNA.search(plano(s)) for s in setores)
    return plano(executor) in abrem


# componente do diagnóstico; o primeiro que casar vale
_GRUPOS = [(n, re.compile(r)) for n, r in (
    ("Normalizado", r"NORMALIZ|SEM INTERVEN|IMPRODUTIV"), ("Auditoria", r"AUDITORIA"), ("Cliente ausente", r"AUSENTE"), ("Sem execução", r"^SEM EXECU"),
    ("Controle remoto", r"CONTROLE REMOTO"), ("Switch", r"\bSWITCH\b"), ("Fonte PoE", r"\bPOE\b"), ("Câmera", r"CAMERA|LIFE ?GUARD"), ("Alarme / sensor", r"ALARME|SENSOR"),
    ("App Life Play", r"LIFE ?PLAY"), ("STB", r"\bSTB\b|\bTV\b"), ("Chip", r"\bCHIP\b"), ("Equipamento do cliente", r"DISPOSITIVO CLIENTE"),
    ("Cabo externo", r"FIBRA EXTERN|CABO.*EXTERNO"), ("Cabo interno", r"FIBRA INTERN|CABO.*INTERNO"), ("Cabo de rede", r"CABO DE REDE"), ("Conector", r"CONECTOR|PIGTAIL"),
    ("CTO / emenda", r"\bCTO\b|EMENDA|\bSPL\b"), ("Roteador", r"ROTEADOR|WI-?FI"), ("ONU", r"\bONU\b"), ("Fonte / energia", r"FONTE|NOBREAK|ENERGIA|TOMADA"))]
_DE_INTERNET = {"Cabo externo", "Cabo interno", "Conector", "CTO / emenda", "Cabo de rede", "Roteador", "ONU"}
# produto pelo motivo da abertura: é o serviço do cliente que estava com problema
_PRODUTOS = [(n, re.compile(r)) for n, r in (
    ("TV", r"\bTV\b|\bSTB\b|LIFE ?PLAY|CONTROLE REMOTO|CANAIS"), ("Life Guard", r"LIFE ?GUARD|CAMERA"), ("Alarme", r"ALARME|SENSOR"), ("Telefonia", r"TELEFON|RAMAL|\bVOIP\b"),
    ("Life Celular", r"CELULAR|\bCHIP\b"), ("Rede externa", r"MANUTENCAO DE REDE|^CGR\b"), ("Internet", r"INTERNET|\bONU\b|\bONT\b|LED LOS|WI-?FI|ROTEADOR|\bFONTE\b|MODEM"))]


def grupo_diagnostico(diagnostico: str | None) -> str | None:
    """Junta os diagnósticos parecidos do IXC ("CONECTOR MECÂNICO R.I", "R.E"...)."""
    p = plano(diagnostico)
    return next((n for n, r in _GRUPOS if r.search(p)), "Outros") if p else None


def detalhe_diagnostico(diagnostico: str | None) -> str | None:
    """O defeito, sem o código e o componente: "A.T - CONECTOR MECÂNICO R.I - Atenuado" -> "Atenuado (R.I)"."""
    t = re.sub(r"\s+", " ", diagnostico or "").strip()
    if not t:
        return None
    t = re.sub(r"^(A\.?T|INST|SEM EXECUÇÃO)\b\.?\s*-?\s*", "", t, flags=re.I) or t
    partes = [x.strip() for x in t.split(" - ") if x.strip()]
    lado = re.search(r"\bR\.?([IE])\b", partes[0]) if len(partes) > 1 else None
    fim = partes[-1].rstrip(".")
    fim = fim.capitalize() if fim.isupper() else fim[0].upper() + fim[1:]
    return fim + (f" (R.{lado[1]})" if lado else "")


def produto(motivo: str | None, diagnostico: str | None = None) -> str:
    p = plano(motivo)
    achado = next((n for n, r in _PRODUTOS if r.search(p)), None)
    return achado or ("Internet" if grupo_diagnostico(diagnostico) in _DE_INTERNET else "Outros")


def baixada_ixc(o) -> str | None:
    """Com texto do técnico e diagnóstico, a O.S. já foi baixada no IXC, mesmo que a planilha demore."""
    if not (o.tec_desc and o.tec_diag):
        return None
    return "Baixada sem execução" if categoria_retorno(o.tec_diag) == "sem_execucao" else "Executada"


def encerrada(o) -> bool:
    return encerrada_cop(o.status_cop) or bool(baixada_ixc(o))


def interpretar(abas: list[dict]) -> list[dict]:
    """[{regiao, cabecalho, linhas}] -> uma ficha por O.S. (a visita mais recente vale)."""
    fichas: dict[str, dict] = {}
    for aba in abas:
        titulos = [plano(c) + " " for c in aba["cabecalho"]]
        pos = {}
        for campo, inicio in COLUNAS.items():
            achadas = [i for i, t in enumerate(titulos) if t.startswith(inicio)]
            if campo == "data_visita":  # "DATA" também é o começo de "DATA ABERTURA"
                achadas = [i for i, t in enumerate(titulos) if t.strip() == "DATA"]
            if not achadas:
                raise ValueError(f'Coluna "{inicio.strip()}" não encontrada na aba {aba["regiao"]}. O título mudou?')
            pos[campo] = achadas[0]
        for linha in aba["linhas"]:
            v = {c: re.sub(r"\s+", " ", str(linha[i])).strip() if i < len(linha) else "" for c, i in pos.items()}
            m = re.match(r"\d{5,9}", v["os_id"])
            visita = _data(v["data_visita"])
            if not m or not visita or _NAO_E_CLIENTE.match(plano(v["cliente"])):
                continue
            f = {**{k: (x or None) for k, x in v.items()}, "os_id": m[0], "regiao": aba["regiao"],
                 "data_visita": visita, "data_abertura": _data(v["data_abertura"]),
                 "ftth_chave": chave_ftth(aba["regiao"], v["ftth"])}
            ant = fichas.get(m[0])
            if not ant or visita >= ant["data_visita"]:
                fichas[m[0]] = f
    return list(fichas.values())


_cache = {"em": 0.0, "ids": None, "quando": None, "erro": None}
_trava = threading.Lock()


def agenda_configurada() -> bool:
    return bool(os.getenv("ANALISE_OS_AGENDA_URL") and os.getenv("ANALISE_OS_AGENDA_CHAVE"))


def baixar_agenda(desde: date) -> list[dict]:
    r = _post(os.environ["ANALISE_OS_AGENDA_URL"], {"chave": os.environ["ANALISE_OS_AGENDA_CHAVE"], "desde": desde.isoformat()})
    if not r.get("ok"):
        raise ValueError(r.get("erro") or "A agenda respondeu sem dados.")
    return interpretar(r["abas"])


def gravar_agenda(db: Session, fichas: list[dict]):
    """Guarda o retrato da agenda. Nunca toca no que o analista preencheu."""
    atuais = {o.os_id: o for o in db.query(FtOsAnalise).filter(FtOsAnalise.os_id.in_([f["os_id"] for f in fichas])).all()} if fichas else {}
    for f in fichas:
        o = atuais.get(f["os_id"])
        if o:
            for k, v in f.items():
                if getattr(o, k) != v:
                    setattr(o, k, v)
        else:
            try:
                with db.begin_nested():  # outro worker pode ter criado a mesma O.S. agora
                    db.add(FtOsAnalise(**f))
            except IntegrityError:
                pass
    db.commit()


def atualizar_agenda(db: Session, forcar: bool = False) -> dict:
    """Consulta a planilha (no máximo 1x por minuto) e devolve a situação dela."""
    if not agenda_configurada():
        return {"ok": False, "ids": None, "quando": None, "erro": "A ligação com a planilha ainda não foi configurada no servidor."}
    with _trava:
        if time.monotonic() - _cache["em"] > (10 if forcar else CACHE_SEG) or not _cache["em"]:
            try:
                fichas = baixar_agenda(hoje())
                gravar_agenda(db, fichas)
                _cache.update(ids={f["os_id"] for f in fichas}, quando=datetime.utcnow(), erro=None)
            except Exception as e:  # noqa: BLE001 — planilha fora do ar não derruba a tela
                db.rollback()
                print(f"[analise-os] agenda: {type(e).__name__}: {e}")
                _cache["erro"] = str(e) if isinstance(e, ValueError) and "http" not in str(e) else "Não consegui ler a planilha agora."
            _cache["em"] = time.monotonic()
        return {"ok": _cache["erro"] is None, "ids": _cache["ids"], "quando": _cache["quando"], "erro": _cache["erro"]}


# ---------------------------------------------------------------------- IXC

def ixc_configurado() -> bool:
    return bool(os.getenv("ANALISE_OS_IXC_TOKEN"))


def ixc_listar(tabela: str, campo: str, valor, quantos: int = 20) -> list[dict]:
    base = os.getenv("ANALISE_OS_IXC_URL", "https://ixc.life.net.br").rstrip("/")
    token = base64.b64encode(os.environ["ANALISE_OS_IXC_TOKEN"].strip().encode()).decode()
    r = _post(f"{base}/webservice/v1/{tabela}",
              {"qtype": f"{tabela}.{campo}", "query": str(valor), "oper": "=", "page": "1", "rp": str(quantos),
               "sortname": f"{tabela}.id", "sortorder": "desc"},
              {"Authorization": f"Basic {token}", "ixcsoft": "listar"})
    if r.get("type") == "error":
        raise ValueError(f"IXC ({tabela}): {r.get('message')}")
    return r.get("registros") or []


class LeitorIxc:
    """Busca os textos de uma O.S. Nomes repetidos (assunto, técnico...) ficam em memória."""

    def __init__(self):
        self._nomes: dict = {}

    def _nome(self, tabela: str, id_, campo: str) -> str | None:
        if not id_ or str(id_) == "0":
            return None
        k = (tabela, str(id_))
        if k not in self._nomes:
            r = ixc_listar(tabela, "id", id_, 1)
            self._nomes[k] = (r[0].get(campo) or None) if r else None
        return self._nomes[k]

    def ler(self, os_id: str) -> dict | None:
        r = ixc_listar("su_oss_chamado", "id", os_id, 1)
        if not r:
            return None
        c = r[0]
        dados = {"abertura_desc": c.get("mensagem") or None, "abertura_por": None, "abertura_motivo": None}
        ticket = ixc_listar("su_ticket", "id", c["id_ticket"], 1) if str(c.get("id_ticket") or "0") != "0" else []
        if ticket:  # quem abriu e o motivo ficam no atendimento: a O.S. nasce de um processo
            dados["abertura_por"] = self._nome("usuarios", ticket[0].get("id_usuarios"), "nome")
            dados["abertura_motivo"] = self._nome("su_oss_assunto", ticket[0].get("id_assunto"), "assunto")
        if c.get("status") == "F":
            eventos = ixc_listar("su_oss_chamado_mensagem", "id_chamado", os_id, 50)
            fim = next((m for m in eventos if m.get("status") == "F" and m.get("mensagem")), {})
            dados.update(tec_desc=c.get("mensagem_resposta") or fim.get("mensagem") or None,
                         tec_por=self._nome("funcionarios", c.get("id_tecnico"), "funcionario"),
                         tec_diag=self._nome("su_diagnostico", c.get("id_su_diagnostico"), "descricao"))
            dados["baixada_em"] = hoje()
            m = re.match(r"(\d{4})-(\d\d)-(\d\d)", str(c.get("data_fechamento") or ""))
            if m and m[1] != "0000":
                dados["baixada_em"] = date(int(m[1]), int(m[2]), int(m[3]))
        return dados


def _config(db: Session, chave: str) -> str | None:
    c = db.get(Configuracao, chave)
    return c.valor if c else None


def _gravar_config(db: Session, chave: str, valor: str):
    c = db.get(Configuracao, chave)
    if c:
        c.valor = valor
    else:
        db.add(Configuracao(chave=chave, valor=valor))
    db.commit()


def horarios(db: Session) -> list[str]:
    achados = re.findall(r"\b([01]\d|2[0-3]):([0-5]\d)\b", _config(db, CHAVE_HORARIOS) or "")
    return sorted({f"{h}:{m}" for h, m in achados}) or ["09:00", "15:00"]


def ultima_ixc(db: Session) -> dict | None:
    v = _config(db, CHAVE_ULTIMA)
    return json.loads(v) if v else None


def _pegar_rodada(db: Session, rodada: str) -> bool:
    """Só um worker do Gunicorn faz cada rodada."""
    if db.get(Configuracao, CHAVE_RODADA) is None:
        try:
            db.add(Configuracao(chave=CHAVE_RODADA, valor=rodada))
            db.commit()
            return True
        except IntegrityError:
            db.rollback()
    n = (db.query(Configuracao).filter(Configuracao.chave == CHAVE_RODADA, Configuracao.valor < rodada)
         .update({"valor": rodada}, synchronize_session=False))
    db.commit()
    return n == 1


def sincronizar_ixc(db: Session, pausa: float = 0.15) -> dict:
    """O.S. da agenda (últimos 10 dias em diante) que ainda não têm tudo do IXC."""
    atualizar_agenda(db)
    alvo = (db.query(FtOsAnalise).filter(FtOsAnalise.data_visita >= hoje() - timedelta(days=10), FtOsAnalise.baixada_em.is_(None)).all())
    leitor, lidas, erros = LeitorIxc(), 0, 0
    primeiro_erro = None
    for o in alvo:
        try:
            dados = leitor.ler(o.os_id)
            if dados:
                for k, v in dados.items():
                    if v:
                        setattr(o, k, v)
                o.ixc_em = datetime.utcnow()
                db.commit()
                lidas += 1
        except Exception as e:  # noqa: BLE001
            db.rollback()
            erros += 1
            primeiro_erro = primeiro_erro or f"{type(e).__name__}: {e}"[:200]
            if erros >= 5 and not lidas:
                break  # IXC fora do ar ou token recusado: não insiste
        time.sleep(pausa)
    r = {"em": datetime.utcnow().isoformat(), "ok": not erros, "lidas": lidas, "erros": erros, "detalhe": primeiro_erro}
    _gravar_config(db, CHAVE_ULTIMA, json.dumps(r))
    return r


def _loop():
    while True:
        time.sleep(30)
        db = SessionLocal()
        try:
            agora = datetime.now(TZ)
            passados = [h for h in horarios(db) if h <= agora.strftime("%H:%M")]
            # se o serviço estava fora do ar no horário, a rodada sai assim que ele volta
            if passados and _pegar_rodada(db, f"{agora:%Y-%m-%d} {passados[-1]}"):
                r = sincronizar_ixc(db)
                print(f"[analise-os] IXC {passados[-1]}: {r['lidas']} O.S. lidas, {r['erros']} erros")
        except Exception as e:  # noqa: BLE001 — nunca derruba o backend
            db.rollback()
            print(f"[analise-os] IXC falhou: {type(e).__name__}: {e}")
        finally:
            db.close()


def iniciar_agendador():
    if ixc_configurado():
        threading.Thread(target=_loop, name="analise-os-ixc", daemon=True).start()
