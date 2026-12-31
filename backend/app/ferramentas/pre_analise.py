"""Pré-análise da abertura da O.S.: com o que está escrito, o técnico consegue trabalhar?

Só regras de texto, no próprio servidor: nada sai daqui e nada é gravado (recalcula
a cada leitura, então mudar uma regra vale também para as O.S. antigas). Confere se
o assunto foi ANOTADO; não sabe se é verdade. Não responde nada pelo analista.

  falta   = o técnico precisa e não aparece no texto (fonte: POP, regra do suporte ou visão do técnico)
  confira = contradição, nota ou campo do modelo em branco (não conta como incompleta)
  escrita = trechos com erro provável de concordância ou grafia
  tecnico = o que já dá para testar e o que se perde com o que falta

Para mudar uma regra, mexa em REGRAS ou ESCRITA. REGRAS lê o texto sem acento e em maiúsculas.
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
# Campos dos modelos de abertura de 31/12/2026. O nome do campo já traz a palavra procurada ("Cabos reconectados:"),
# então campo em branco ou opção não marcada sai do texto antes de conferir. Campo novo no IXC entra aqui.
_CAMPO = re.compile(
    r"\b(RELATO DO CLIENTE|DESDE QUANDO OU COM QUE FREQUENCIA|ONDE OCORRE|MASSIVA OU MANUTENCAO NA REGIAO \(REPORTS\)|REPORTS \(MANUTENCAO NA REGIAO\)|CLIENTES DA MESMA CTO|"
    r"LUZES DA ONU E DO ROTEADOR|CABOS RECONECTADOS|LOGIN|VELOCIDADE MEDIDA|O QUE FOI FEITO E O RESULTADO|MOTIVO DA VISITA|"
    r"STB REINICIADO|CANAIS COM PROBLEMA|QUANTAS TVS COM PROBLEMA|CAMERA \(NUMERO OU NOME E LOCAL\)|O QUE APRESENTA|IMAGEM ANEXADA|"
    r"APARECE NO ROTEADOR|RESPONDE AO PING|FONTE OU SWITCH POE|SENSOR \(NUMERO E NOME\)|LOCAL DO SENSOR|CENTRAL|N[Oº°] DO CLIENTE OU RAMAL|"
    r"NUMERO USADO NO TESTE|RAMAL REGISTRADO|SENHA SIP|IP SERVIDOR|APARELHO \(MARCA/MODELO\)|TESTADO EM OUTRO APARELHO OU SOFTPHONE|"
    r"CAUSA ENCONTRADA|O QUE RESOLVEU|CLIENTE TESTOU E CONFIRMOU|REINCIDENTE) ?:")
_SECAO = re.compile(r"=+|PROCEDIMENTOS REALIZADOS ?:|ANALISE TECNICA|EQUIPAMENTO (ONU|ROTEADOR)|AGENDAMENTO ?:|\b(IP|PORTA|MAC) ?:")
_OPCAO = (r"(SIM|NAO CONFERIDO|NAO FAZ|NAO RECEBE|NAO GRAVA|NAO ARMA|NAO|WI-FI|CABO|TODOS OS APARELHOS|TODOS|SO EM|SO|SEM EVENTO|COM EVENTO|NORMAIS|AFETADOS|"
          r"AUTENTICADO|DESCONECTADO|SEM IMAGEM|TRAVANDO|LIGADO|APAGADO|OFFLINE|ONLINE|DISPARO FALSO|BATERIA|MUDO|CAI|OUTRO)\b(, (MOTIVO|EVENTO))? ?:?")
_NAO_MARCADA = re.compile(r"\[ ?\] ?" + _OPCAO + r"|\[ ?X ?\] ?NAO CONFERIDO")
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

_IP = r"\b(10|100|172|192)\.\d{1,3}\.\d{1,3}\.\d{1,3}"
_MAC = r"\b([0-9A-F]{2}[:-]){5}[0-9A-F]{2}\b|\b(?=\d*[A-F])[0-9A-F]{12}\b"
_QUANDO = r"\bDESDE\b|\bHOJE\b|\bONTEM\b|\d ?(DIA|HORA|SEMANA)|\bDIAS\b|\bAPOS\b|MANHA DE|\b(DIA|EM) \d{1,2}/\d{1,2}\b|RECORREN|REINCID|NOVAMENTE|CONSTANTE|SEMPRE"
_MODELO = r"\bZTE|INTELBRAS|TP-?LINK|HUAWEI|FIBERHOME|MIKROTIK|LIFE ?FIBER|\bH1\d\d|\bF6\d\d|\bRG ?1200|\bAX\d|\bR1\b|110B"
_DEFEITO = r"TOMADA|TESTE|TESTAD|NAO LIGA|QUEIM|\bLUZ|\bLEDS?\b|REINIC|APAGAD|PORTAS? LAN|OUTRA FONTE|TROCAD|TROCA D"
SUP, TEC = "regra do suporte", "visão do técnico"


def _r(id_, nome, regra, fonte, testa, porque, cliente=False, nota=False):
    """testa = o que o técnico já consegue fazer se estiver escrito; porque = o que ele perde se não estiver.
    cliente = só se cobra quando havia cliente na linha; nota = vai para "confira", não conta como falta."""
    return {"id": id_, "nome": nome, "regra": regra, "fonte": fonte, "testa": testa, "porque": porque, "cliente": cliente, "nota": nota}


def _desde():
    return _r("quando", "Desde quando ou com que frequência", _QUANDO, TEC, "ligar o defeito a um horário ou evento", "não dá para saber se é novo, antigo ou se vai e volta", nota=True)


_R_REPORTS = _r("reports", "Se há manutenção na região (Reports)", _REPORTS, "PG-ST141 p. 4", "ir direto à casa do cliente, sem suspeitar da rede", "o defeito pode ser da rede, e a visita seria perdida")
_R_SINAL = _r("sinal", "Sinal da fibra na ONU", _SINAL, "PG-ST141 p. 7", "comparar o sinal ao chegar", "não dá para saber se leva material de fibra ou de rede interna")

# A primeira linha que casar com o motivo vale. "Visão do técnico" não está em POP: é bom senso de quem vai a campo.
REGRAS = [
    (re.compile(r"LIFE ?GUARD|CAMERA"), [
        _r("ip", "IP da câmera", _IP, SUP, "dar ping e abrir a câmera pelo IP", "não dá para testar a câmera antes de sair nem achá-la na rede"),
        _r("mac", "MAC da câmera", _MAC, SUP, "achar a câmera certa no roteador", "não dá para confirmar qual equipamento é, nem reprovisionar"),
        _r("qual", "Qual câmera (número, nome ou lugar)", _IP + r"|\bCAM(ERA)?S? ?[\w ]{0,14}\d|CAMERA (D[AEO]|EXTERNA|INTERNA|POSTE|LPR|FRENTE)|TODAS|\bNAS CAMERAS|PORTARIA|CORREDOR|\bRUA\b", TEC, "ir direto à câmera com defeito", "ele teria de procurar uma por uma no local"),
        _r("rede", "Se a câmera aparece no roteador ou responde ao ping", r"\bPING|PERDA|PERCA|OFFLINE|OFF-LINE|CONECTAD|\bCONECTA\b|BITRATE|BIRATE|PROVISION|FORA DO ROTEADOR|DHCP|FUNCIONANDO", TEC, "separar defeito de rede de defeito da câmera", "não dá para saber se é rede, energia ou a câmera"),
        _r("poe", "Fonte ou switch PoE (luz acesa, tomada)", r"\bPOE\b|\bFONTE|\bSWITCH|TOMADA|ENERGIA", "PG-ST076 p. 14", "levar ou descartar a fonte", "pode ser só energia, e ele não saberia levar a fonte", cliente=True),
        _r("cabos", "Se os cabos da câmera foram reconectados", _CABOS, "PG-ST076 p. 14", "descartar mau contato", "a visita pode ser só um cabo solto", cliente=True), _desde()]),
    (re.compile(r"ALARME|SENSOR"), [
        _r("sensor", "Nome ou número do sensor", r"SENSOR[\w -]{0,20}\d|\bZONA ?\d|SENSOR (D[AEO]|MAGNETICO|INFRA|[A-Z]+ D[AEO])", SUP, "achar o sensor na central e testar o acionamento", "não dá para saber qual sensor testar na central"),
        _r("local", "Localização do sensor", r"SECRETARIA|\bSALA|\bPORTA\b|PORTAO|JANELA|CORREDOR|COZINHA|GARAGEM|QUADRA|PATIO|FUNDOS|FRENTE|ENTRADA|RECEPCAO|DEPOSITO|BANHEIRO|QUARTO|ESCRITORIO|DIRETORIA|PORTARIA|REFEITORIO|\| ?[A-Z]", SUP, "ir direto ao ponto", "ele teria de procurar o sensor pelo prédio"),
        _r("falha", "O que o sensor ou a central apresenta", r"OFFLINE|OFF-LINE|KEEP ALIVE|FALHA|DISPAR|NAO ARMA|BATERIA|INIBI|VIOLAD|ABERTO|SEM COMUNIC|MIGRAC", TEC, "repetir a falha e ver se sumiu", "não dá para saber o que reproduzir nem quando está resolvido"), _desde()]),
    (re.compile(r"SUBSTITUICAO"), [
        _r("modelo", "Marca e modelo do equipamento", _MODELO + r"|\bSTB\b|MODELO ?: ?(?!SEM)\w", TEC, "sair já com o equipamento certo", "ele pode chegar com a peça errada", ),
        _r("defeito", "O teste que mostrou o defeito", _DEFEITO, TEC, "confirmar o defeito antes de trocar", "pode trocar uma peça boa e o problema continuar")]),
    (re.compile(r"TELEFONIA|RAMAL"), [
        _r("linha", "Número da linha ou do ramal", r"RAMAL ?:? ?\d|(^|[^\dE])\(?\d{2}\)? ?9?\d{4}-?\d{4}\b", TEC, "ligar para o número e conferir o registro", "não dá para fazer uma chamada de teste"),
        _r("sentido", "Se não faz, não recebe ou está mudo", r"(FAZ|REALIZA|RECEB|EFETUA)|\bMUD[AO]\b|SEM (LINHA|TOM)|NAO ESTAR COM LINHA|PAROU", TEC, "repetir a mesma chamada", "não dá para saber o que testar"),
        _r("registro", "Se o ramal está registrado", r"REGISTRAD|\bVOIP|MICROSIP|\bSIP\b|NAO TEMOS ACESSO", TEC, "separar conta de aparelho", "não dá para saber se o defeito é na conta ou no aparelho")]),
    (re.compile(r"LIFE CELULAR"), [
        _r("linha", "Número da linha", r"(^|[^\dE])\(?\d{2}\)? ?9\d{4}-?\d{4}\b", TEC, "conferir a linha no sistema", "não dá para consultar a linha"),
        _r("aparelho", "Modelo do celular", r"SAMSUNG|MOTOROLA|\bMOTO\b|IPHONE|XIAOMI|REDMI|GALAXY|\bLG\b|REALME|ANDROID|\bIOS\b", TEC, "preparar a configuração de APN do aparelho", "o passo a passo muda conforme o aparelho"),
        _r("chip", "Se o chip foi testado em outro aparelho", r"OUTRO (APARELHO|CELULAR)|TROCA(DO)? (DE|O) CHIP|\bAPN\b", TEC, "separar chip de aparelho", "não dá para saber se é o chip ou o celular")]),
    (re.compile(r"CONTROLE"), [
        _r("pilha", "Se as pilhas foram trocadas", r"PILHA|BATERIA", TEC, "levar outro controle", "pode ser só a pilha"),
        _r("sintoma", "O que o controle faz (luz, botão, pareamento)", r"\bLUZ|PISCA|BOTAO|PAREA|NAO LIGA|QUEBR", TEC, "repetir o defeito", "não dá para separar controle de STB")]),
    (re.compile(r"LED LOS"), [
        _R_REPORTS, _R_SINAL,
        _r("cabos", "Se os cabos da ONU foram conferidos", _CABOS, "PG-ST141 p. 7", "descartar cabo solto", "a visita pode ser só um cabo solto", cliente=True, nota=True), _desde()]),
    (re.compile(r"SEM ACESSO.*INTERNET"), [
        _R_REPORTS,
        _r("leds", "Como estão as luzes do equipamento", _LEDS, "PG-ST141 p. 6", "separar energia, fibra e roteador", "não dá para saber se leva fonte, ONU ou material de fibra", cliente=True),
        _r("cabos", "Se os cabos foram conferidos", _CABOS, "PG-ST141 p. 6", "descartar cabo solto", "a visita pode ser só um cabo solto", cliente=True),
        _r("login", "Se o login está autenticado", _LOGIN + _SEM_SINAL, "PG-ST141 p. 7", "saber se o defeito está antes ou depois do roteador", "não dá para saber se é o roteador ou o Wi-Fi"),
        _R_SINAL, _desde()]),
    (re.compile(r"ATENUAD"), [
        _r("dbm", "Valor do sinal da fibra (dBm)", None, "PG-ST144 p. 4 e PG-ST141 p. 9", "medir ao chegar e ver se melhorou", "não há com o que comparar a medição"),
        _r("cto", "Se é só este cliente ou a caixa CTO toda", _REPORTS + r"|\bCTO\b|\bCAIXA\b|SO (ESTE|O) CLIENTE|DEMAIS|VIZINH", "PG-ST141 p. 9", "saber se começa pela casa ou pela caixa", "ele não sabe se começa pela casa ou pela caixa"), _desde()]),
    (re.compile(r"LENTID|WI-? ?FI"), [
        _r("onde", "Se é no Wi-Fi ou no cabo e em quais aparelhos", _ONDE, "PG-ST144 p. 3", "repetir o teste no mesmo aparelho", "não dá para saber o que testar no local", cliente=True),
        _r("medida", "Velocidade medida no teste", r"\d ?(MBPS|MEGAS?|MB\b|KBPS|GBPS)", TEC, "comparar antes e depois", "não há número para provar que melhorou", cliente=True),
        _R_SINAL, _desde()]),
    (re.compile(r"QUEDAS"), [
        _r("onde", "Se cai no Wi-Fi ou no cabo e em quais aparelhos", _ONDE, "PG-ST143 p. 6", "repetir o teste no mesmo aparelho", "não dá para saber o que observar", cliente=True),
        _r("login", "Autenticação e motivo da desconexão do login", _LOGIN + _SEM_SINAL + r"|USER-?REQUEST|LOST-?SERVICE|ADMIN-?RESET|MOTIVO D", "PG-ST143 p. 6", "separar queda de energia, fibra e roteador", "não dá para saber o que está caindo"),
        _r("quando", "Horário ou frequência das quedas", _QUANDO + r"|\d ?H\b|HORARIO|VEZES|DIVERSAS|VARIAS", "PG-ST143 p. 6", "saber por quanto tempo observar", "a conexão pode estar boa na hora da visita")]),
    (re.compile(r"\bTV\b|LIFE ?PLAY|CANAIS|\bSTB\b"), [
        dict(_R_SINAL, fonte="PG-ST151 p. 2"),
        _r("stb", "Se o STB foi reiniciado", r"REINICI|DESABILIT|RESET|DESLIG", "PG-ST151 p. 2", "partir para troca ou configuração", "a visita pode ser só um reinício", cliente=True),
        _r("canais", "Se ocorre em todos os canais e em quantas TVs", r"TODOS OS CANAIS|CANAL|CANAIS|APENAS|TODAS AS TVS|SO (NA|UMA) TV|\d TVS?", TEC, "separar STB, rede e canal", "não dá para saber se o defeito é no STB ou no canal", cliente=True)]),
]

# revisão de escrita: só erros com pouca chance de alarme falso, a maioria tirada de aberturas reais
_PLURAIS = r"(?:c[aâã]meras|equipamentos|luzes|leds|canais|aparelhos|sensores|dispositivos|roteadores|cabos|testes)"
ESCRITA = [(re.compile(a, re.I), b) for a, b in (
    (rf"(?<!\bd[aeo] )(?<!\bd[ao]s )(?<!\bn[ao]s )(?<!\bde )\b{_PLURAIS} (?:n[aã]o )?(?:est[aá]|estava|foi|ficou|continua|voltou|parou|funciona|possui|apresenta|encontra-se)\b", "concordância: o verbo deve ir para o plural"),
    (r"\b(?:est[aá]|estava|foi|ficou) tod[oa]s\b", "concordância: use o verbo no plural (estavam todos)"),
    (r"\b(?:foram|est[aã]o|estavam) (?:n[aã]o )?\w{3,}(?:ad|id)[oa]\b", "concordância: use o plural (foram trocadas, estão conectadas)"),
    (r"\b(?:foi|est[aá]|estava) \w{3,}(?:ad|id)[oa]s\b", "concordância: verbo no singular com palavra no plural"),
    (rf"\b(?:o|um|do|no|ao) (?:procedimentos|equipamentos|testes|cabos|aparelhos)\b", "concordância: artigo no singular com palavra no plural"),
    (r"\b(?:[oa]s|d[oa]s|n[oa]s) (?:procedimento|equipamento|c[aâ]mera|cabo|teste|sensor|aparelho|roteador)\b", "concordância: falta o plural"),
    (r"\b(?:agendado|solicitado|realizado|feito|efetuado|necess[aá]rio) (?:a |uma )?(?:visita|troca|limpeza|verifica[cç][aã]o|manuten[cç][aã]o|assist[eê]ncia)\b", "concordância: use o feminino (agendada a visita, feita a troca)"),
    (r"\baberto (?:a )?(?:o\.?s\b\.?|ordem)", "concordância: aberta a O.S."),
    (r"\besta (?=sem\b|com\b|tod[oa]\b|off|fora\b|apagad|desligad|conectad|funcionando\b|em\b)", "acento: está"),
    (r"\ba \d+ ?(?:dias?|horas?|semanas?|m[eê]s(?:es)?)\b(?= (?:que|sem|com|conect|estava|est[aá]))|\bocorrendo a \d+ ?dias", "tempo passado: há (há 2 dias)"),
    (r"\bperca de (?:pacotes?|sinal)\b", "perda, não perca"), (r"\boque\b", "o que (separado)"), (r"\bcomtanto que\b", "contanto que"),
    (r"\b(?:luz|led|leds|luzes)[\w ]{0,20} acess[ao]s?\b|\bacessando o led\b", "acesa (luz), não acessa"),
    (r"\bc[aã]mera", "câmera"), (r"\breposta\b", "resposta"), (r"\bbirate\b", "bitrate"), (r"\bsubsitui", "substituição"), (r"\bre[ií]nicio\b(?<!reinicio)", "reinício"),
    (r"\bprovisionaria\b", "provisória"), (r"\bos pa[ií]s s[aã]o\b", "os pais"), (r"\b(?:t[eé]cnico|cliente) (?:foram|est[aã]o)\b", "concordância: verbo no singular"),
    (r"\b(?:concerteza|derrepente|apartir|encima|agente (?:fez|foi|testou)|mais n[aã]o (?:voltou|funcionou|resolveu))\b", "revise esta expressão"))]


def escrita(texto: str | None) -> list[dict]:
    """Trechos a revisar, um por tipo de erro. O modelo de abertura não entra."""
    t = re.sub(r"\s+", " ", re.split(r"AN[AÁ]LISE T[EÉ]CNICA ?-|AGENDAMENTO:", texto or "", flags=re.I)[0])
    achados = {}
    for regra, dica in ESCRITA:
        m = regra.search(t)
        if m and dica not in achados:
            achados[dica] = m[0].strip()
    return [{"id": f"e{i}", "trecho": x, "dica": d} for i, (d, x) in enumerate(achados.items())]


def _plano(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    return re.sub(r"\s+", " ", "".join(c for c in s if not unicodedata.combining(c))).strip().upper()


def _sem_campos_vazios(t: str) -> tuple[str, set]:
    """Texto só com os campos respondidos, e os nomes dos que ficaram em branco."""
    partes, vazios, fim = [], set(), 0
    for m in _CAMPO.finditer(t):
        partes.append(t[fim:m.start()])
        limites = [x.start() for x in (_CAMPO.search(t, m.end()), _SECAO.search(t, m.end())) if x]
        fim = min(limites, default=len(t))
        valor = re.sub(r"\s+", " ", _NAO_MARCADA.sub(" ", t[m.end():fim])).strip(" /.,-")
        if re.search(r"[A-Z0-9]", valor):
            partes.append(f"{m[0]} {valor} ")
        else:
            vazios.add(m[1])
    return "".join(partes) + t[fim:], vazios


def _vazio(s: str) -> bool:
    return len(re.sub(r"[^A-Z0-9]|DBM", "", s)) == 0


def potencias(t: str) -> list[float]:
    return [-float((m[2] or m[4]).replace(",", ".")) for m in _DBM.finditer(t)]


def _juntar(partes: list[str]) -> str:
    return partes[0] if len(partes) == 1 else ", ".join(partes[:-1]) + " e " + partes[-1]


def _opiniao(tem: list[dict], faltou: bool) -> dict:
    """O que um técnico conseguiria fazer só com o que está escrito. O que falta, e por quê, vai em "falta"."""
    nota = "parte" if tem and faltou else "nao" if faltou else "sim"
    titulo = {"sim": "dá para trabalhar com o que está escrito", "parte": "dá para trabalhar só em parte", "nao": "não dá para testar nada antes de chegar"}[nota]
    return {"nota": nota, "titulo": titulo, "texto": f"Com o que está escrito, já consigo {_juntar([r['testa'] for r in tem[:3]])}." if tem else ""}


@lru_cache(maxsize=4000)
def conferir(texto: str | None, motivo: str | None) -> dict:
    """{"nivel": completa | falta | sem_texto | sem_regra, "falta": [...], "confira": [...], "escrita": [...], "tecnico": {nota, titulo, texto} | None}"""
    t, m = _plano(texto), _plano(motivo)
    if not t:
        return {"nivel": "sem_texto", "falta": [], "confira": [], "escrita": [], "tecnico": None}
    t, vazios = _sem_campos_vazios(t)
    falta, confira = [], []
    desc, proc, fibra, reinc = _DESC.search(t), _PROC.search(t), _FIBRA.search(t), _REINC.search(t)
    livre = re.sub(r"\s+", " ", _ROTULOS.sub(" ", t)).strip()
    # IP e MAC da ONU ou do roteador não valem como os da câmera
    sem_equip = re.sub(r"\b(ONU|ROTEADOR) ?:.{0,90}?MAC ?: ?\S*", " ", re.sub(r"(ANALISE TECNICA|EQUIPAMENTO ONU).*?(AGENDAMENTO ?:|$)", " ", t))
    sinal = fibra[1] if fibra and not _vazio(fibra[1]) else ""  # "0" e "OFF" valem: foi anotado
    sem_agenda = _ROTULOS.sub(" ", re.sub(r"AGENDAMENTO ?:.*", " ", t))  # a data da visita não é "desde quando"
    monitor = bool(_MONITOR.search(_CAMPO.sub(" ", livre)))  # "Responde ao ping:" é campo do modelo, não alarme
    if "RELATO DO CLIENTE" in vazios or (desc and len(desc[2].strip(" .-")) < 5) or len(livre) < 25:
        falta.append({"id": "problema", "texto": "O que o cliente relatou", "pop": "campo Descrição da O.S. nos POPs"})
    if "O QUE FOI FEITO E O RESULTADO" in vazios or (proc and len(proc[1].strip(" .-")) < 5):
        falta.append({"id": "feito", "texto": "O que foi feito no atendimento", "pop": "campo Descrição da O.S. nos POPs"})
    itens = next((i for casa, i in REGRAS if casa.search(m)), None)
    tem, faltou = [], []
    # O.S. da central (sem falar em sensor): não se cobra nome e lugar do sensor
    central = "ALARME" in m and "CENTRAL" in livre and "SENSOR" not in livre
    for r in itens or []:
        if (r["cliente"] and monitor) or (central and r["id"] in ("sensor", "local")):
            continue
        if r["id"] == "dbm":
            ok = bool(potencias(livre) or potencias(sinal) or re.search(r"[1-4]\d", sinal))
        else:
            alvo = sem_equip if r["id"] in ("ip", "mac", "qual") else t if r["id"] == "modelo" else sem_agenda if r["id"] == "quando" else livre
            ok = bool(re.search(r["regra"], alvo)) or (r["id"] == "sinal" and bool(sinal))
        if ok:
            tem.append(r)
        else:
            (confira if r["nota"] else falta).append({"id": r["id"], "texto": r["nome"], "pop": r["fonte"], "porque": r["porque"]})
            if not r["nota"]:
                faltou.append(r)
    # contradição: motivo de sinal, mas a potência anotada está boa (−25 dBm é o limite do PG-ST151 p. 2)
    anotadas = potencias(sinal) or potencias(livre)
    if anotadas and min(anotadas) >= -25:
        if "ATENUAD" in m and min(anotadas) <= -15:
            confira.append({"id": "sinal_bom", "texto": f"Motivo é sinal atenuado, mas o sinal anotado é {min(anotadas):g} dBm", "pop": "limite de -25 dBm: PG-ST151 p. 2"})
        elif "LED LOS" in m and not re.search(r"\bOFF|OFFLINE|SEM (LEITURA|SINAL|FIBRA)", livre + sinal):
            confira.append({"id": "sinal_bom", "texto": f"Motivo é LED LOS, mas há sinal anotado ({min(anotadas):g} dBm)", "pop": "PG-ST141 p. 7: LOS aparece como offline"})
    if "LED LOS" in m and re.search(r"TOD[OA]S? APAGAD|SEM LEDS?|NAO LIGA|NENHUMA LUZ", livre):
        confira.append({"id": "energia", "texto": "Motivo é LED LOS, mas o equipamento está apagado: parece energia ou fonte", "pop": TEC})
    if re.search(r"\bSENHA(?! SIP\b)[\w ]{0,12}: ?\S", t):  # a senha SIP é do modelo: o técnico usa no local
        confira.append({"id": "senha", "texto": "Há uma senha escrita na O.S.: retire", "pop": "segurança"})
    if reinc and not re.search(r"\[ ?X ?\]|\] ?X", reinc[1]):
        confira.append({"id": "reincidencia", "texto": "Reincidência não marcada", "pop": "modelo de abertura"})
    return {"nivel": "falta" if falta else "completa" if itens else "sem_regra", "falta": falta, "confira": confira, "escrita": escrita(texto),
            "tecnico": _opiniao([r for r in tem if not r["nota"]], bool(faltou)) if itens else None}
