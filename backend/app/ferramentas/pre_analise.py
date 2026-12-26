"""Pré-análise da abertura da O.S.: o que o procedimento manda registrar e não aparece no texto.

Só regras de texto, no próprio servidor: nada sai daqui e nada é gravado (recalcula
a cada leitura, então mudar uma regra vale também para as O.S. antigas). Confere se
o assunto foi ANOTADO; não sabe se é verdade. Não responde nada pelo analista.

  falta   = está em um POP e não aparece no texto
  confira = contradição, nota do POP ou campo do modelo em branco (não conta como incompleta)

Para mudar uma regra, mexa em REGRAS. As expressões leem o texto sem acento e em maiúsculas.
"""
import re
import unicodedata
from functools import lru_cache

# rótulos do modelo de abertura: saem do texto para "Roteador:" em branco não valer como "falou do roteador"
_ROTULOS = re.compile(
    r"ANALISE TECNICA ?-? ?SUPORTE CRL-ST|EQUIPAMENTO (ONU|ROTEADOR)|FIBRA (ONU|CTO) ?:|VARIACAO NO HISTORICO DE POTENCIA ?:|"
    r"(QTD\. DE PORTAS|GERENCIA REMOTA|MAC AUTENTICACAO|MARCA/MODELO|FIRMWARE (INICIAL|FINAL)|INSERIDO NO ACS|DIAGNOSTICO LIA|ROTEADOR|MODELO|FTTH|ONU|MAC) ?:|"
    r"REINCIDENCIA OS ?:|QUANTIDADE EM \d+ DIAS ?:|DISPONIBILIDADE DA AGENDA|SOLICITACAO DO CLIENTE|PROTOCOLO OPA ?:|"
    r"DESCRICAO (DO )?PROBLEMA ?:|PROCEDIMENTOS REALIZADOS ?:|AGENDAMENTO ?:|=+")
_FIM = r"(DESCRICAO (DO )?PROBLEMA ?:|PROCEDIMENTOS REALIZADOS ?:|ANALISE TECNICA|EQUIPAMENTO ONU|AGENDAMENTO ?:|$)"
_DESC = re.compile(r"DESCRICAO (DO )?PROBLEMA ?:(.*?)" + _FIM)
_PROC = re.compile(r"PROCEDIMENTOS REALIZADOS ?:(.*?)" + _FIM)
_FIBRA = re.compile(r"FIBRA ONU ?:(.*?)(VARIACAO|EQUIPAMENTO|AGENDAMENTO|=|$)")
_REINC = re.compile(r"REINCIDENCIA OS ?:(.*?)(QUANTIDADE|DISPONIB|$)")
_DBM = re.compile(r"(^|[^\d/.])- ?([1-4]\d([.,]\d+)?)(?![\d/:-])|([1-4]\d([.,]\d+)?) ?DBM")
# alarme do monitoramento ou pedido do CCO: não houve cliente na linha para olhar luz, cabo e tomada
_MONITOR = re.compile(r"\bPRTG\b|TICKET ?#|\bCCO\b|ZABBIX|\bPING\b|PERDA DE PACOTE|LINK DEDICADO|\bALARMAD")

_REPORTS = r"REPORT|MANUTENC|MASSIVA|\bEVENTO|INDIVIDUAL|\bCGR\b"
_SINAL = r"\bOFF|OFFLINE|\bLOSS?\b|SEM (LEITURA|SINAL|FIBRA|PASSAGEM)|SINAL|FIBRA|POTENCIA|ATENUA|DBM|\bONU (\w+ )?(UP|OK|ONLINE|NORMAL|ATIVA)"
_LEDS = r"\bLEDS?\b|\bLUZ|\bLOSS?\b|APAGAD|PISCA|\bACES[AO]|NAO LIGA|QUEIMAD"
_CABOS = r"\bCABO|CABEAMENTO|CONECTOR|\bRJ ?-?45|RECONECT|DESCONECT|CORDAO"
_LOGIN = r"AUTENTIC|PPPOE|\bLOGIN|LOGAD|CONECTAD|\bCAIU\b|\bROTEADOR (\w+ )?(OK|OFF|UP|ONLINE|FORA|DESLIG|SEM)|\bFORA\b"
# sem sinal na ONU não existe login autenticado: já está respondido
_SEM_SINAL = r"|ONU (\w+ )?(OFF|SEM|FORA|APAGAD)|OFF-? ?LINE|\bLOSS?\b|SEM (LEITURA|FIBRA)"
_ONDE = r"WI-? ?FI|\bCABO|CABEAD|DISPOSITIVO|APARELHO|CELULAR|NOTEBOOK|COMPUTADOR|\bPC\b|\bTV\b|2[.,]4|\b5 ?G"

NOTAS = {("LED LOS", "cabos")}  # no POP é uma nota: vai para "confira"
# motivo -> [(id, o que falta, expressão que basta aparecer, procedimento, só com o cliente na linha?)]
REGRAS = [
    (re.compile(r"LED LOS"), [
        ("reports", "Se há manutenção na região (Reports)", _REPORTS, "PG-ST141 p. 4", False),
        ("sinal", "Sinal da fibra na ONU", _SINAL, "PG-ST141 p. 7", False),
        ("cabos", "Se os cabos da ONU foram conferidos", _CABOS, "PG-ST141 p. 7", True)]),
    (re.compile(r"SEM ACESSO.*INTERNET"), [
        ("reports", "Se há manutenção na região (Reports)", _REPORTS, "PG-ST141 p. 4", False),
        ("leds", "Como estão as luzes do equipamento", _LEDS, "PG-ST141 p. 6", True),
        ("cabos", "Se os cabos foram conferidos", _CABOS, "PG-ST141 p. 6", True),
        ("login", "Se o login está autenticado", _LOGIN + _SEM_SINAL, "PG-ST141 p. 7", False),
        ("sinal", "Sinal da fibra na ONU", _SINAL, "PG-ST141 p. 7", False)]),
    (re.compile(r"ATENUAD"), [
        ("dbm", "Valor do sinal da fibra (dBm)", None, "PG-ST144 p. 4 e PG-ST141 p. 9", False),
        ("cto", "Se é só este cliente ou a caixa CTO toda", _REPORTS + r"|\bCTO\b|\bCAIXA\b|SO (ESTE|O) CLIENTE|DEMAIS|VIZINH", "PG-ST141 p. 9", False)]),
    (re.compile(r"LENTID"), [
        ("onde", "Se é no Wi-Fi ou no cabo e em quais aparelhos", _ONDE, "PG-ST144 p. 3", True),
        ("sinal", "Sinal da fibra na ONU", _SINAL, "PG-ST144 p. 4", False)]),
    (re.compile(r"QUEDAS"), [
        ("onde", "Se cai no Wi-Fi ou no cabo e em quais aparelhos", _ONDE, "PG-ST143 p. 6", True),
        ("login", "Autenticação e motivo da desconexão do login", _LOGIN + _SEM_SINAL + r"|USER-?REQUEST|LOST-?SERVICE|ADMIN-?RESET|MOTIVO D", "PG-ST143 p. 6", False)]),
    (re.compile(r"LIFE ?GUARD.*IMAGEM"), [
        ("poe", "Fonte ou switch PoE (luz acesa, tomada)", r"\bPOE\b|\bFONTE|\bSWITCH|TOMADA|ENERGIA", "PG-ST076 p. 14", True),
        ("cabos", "Se os cabos da câmera foram reconectados", _CABOS, "PG-ST076 p. 14", True)]),
    (re.compile(r"\bTV\b|LIFE ?PLAY|CANAIS|\bSTB\b"), [
        ("sinal", "Sinal da fibra na ONU", _SINAL, "PG-ST151 p. 2", False),
        ("stb", "Se o STB foi reiniciado", r"REINICI|DESABILIT|RESET|DESLIG", "PG-ST151 p. 2", True)]),
]


def _plano(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip().upper()


def _vazio(s: str) -> bool:
    return len(re.sub(r"[^A-Z0-9]|DBM", "", s)) == 0


def potencias(t: str) -> list[float]:
    return [-float((m[2] or m[4]).replace(",", ".")) for m in _DBM.finditer(t)]


@lru_cache(maxsize=4000)
def conferir(texto: str | None, motivo: str | None) -> dict:
    """{"nivel": completa | falta | sem_texto | sem_regra (nenhum POP para o motivo), "falta": [...], "confira": [...]}; cada item: {"id", "texto", "pop"}"""
    t, m = _plano(texto), _plano(motivo)
    if not t:
        return {"nivel": "sem_texto", "falta": [], "confira": []}
    falta, confira = [], []
    desc, proc, fibra, reinc = _DESC.search(t), _PROC.search(t), _FIBRA.search(t), _REINC.search(t)
    livre = re.sub(r"\s+", " ", _ROTULOS.sub(" ", t)).strip()
    sinal = fibra[1] if fibra and not _vazio(fibra[1]) else ""  # "0" e "OFF" valem: foi anotado
    monitor = bool(_MONITOR.search(livre))
    if (desc and len(desc[2].strip(" .-")) < 5) or len(livre) < 25:
        falta.append({"id": "problema", "texto": "O que o cliente relatou", "pop": "campo Descrição da O.S. nos POPs"})
    if proc and len(proc[1].strip(" .-")) < 5:
        falta.append({"id": "feito", "texto": "O que foi feito no atendimento", "pop": "campo Descrição da O.S. nos POPs"})
    tem_regra = False
    for casa, itens in REGRAS:
        if not casa.search(m):
            continue
        tem_regra = True
        for id_, nome, regra, pop, com_cliente in itens:
            if com_cliente and monitor:
                continue
            if id_ == "dbm":
                ok = bool(potencias(livre) or potencias(sinal) or re.search(r"[1-4]\d", sinal))
            else:
                ok = bool(re.search(regra, livre)) or (id_ == "sinal" and bool(sinal))
            if not ok:
                (confira if (casa.pattern, id_) in NOTAS else falta).append({"id": id_, "texto": nome, "pop": pop})
        break
    # contradição: motivo de sinal, mas a potência anotada está boa (−25 dBm é o limite do PG-ST151 p. 2)
    anotadas = potencias(sinal) or potencias(livre)
    if anotadas and min(anotadas) >= -25:
        if "ATENUAD" in m and min(anotadas) <= -15:
            confira.append({"id": "sinal_bom", "texto": f"Motivo é sinal atenuado, mas o sinal anotado é {min(anotadas):g} dBm", "pop": "limite de -25 dBm: PG-ST151 p. 2"})
        elif "LED LOS" in m and not re.search(r"\bOFF|OFFLINE|SEM (LEITURA|SINAL|FIBRA)", livre + sinal):
            confira.append({"id": "sinal_bom", "texto": f"Motivo é LED LOS, mas há sinal anotado ({min(anotadas):g} dBm)", "pop": "PG-ST141 p. 7: LOS aparece como offline"})
    if reinc and not re.search(r"\[ ?X ?\]|\] ?X", reinc[1]):
        confira.append({"id": "reincidencia", "texto": "Reincidência não marcada", "pop": "modelo de abertura"})
    return {"nivel": "falta" if falta else "completa" if tem_regra else "sem_regra", "falta": falta, "confira": confira}
