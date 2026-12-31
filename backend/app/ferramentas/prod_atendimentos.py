"""Atendimentos do Comunica na Produtividade: gravação, retorno em 30 dias, contas e pontos.

As regras são as mesmas do painel de indicadores de dez/2026:
  recebido      aberto pelo contato; TME e TMA usam só estes
  técnico       etiqueta "Assistência Técnica", "Instaladores" ou COP: conta à parte, fora dos indicadores
  satisfação    notas 4 e 5 sobre as avaliações respondidas
  com motivo    encerrados com algum motivo que não seja "Teste"
  retorno       atendimento de suporte (motivo ST) encerrado, sem problema de rede; o cliente volta em até
                30 dias com o mesmo assunto ou com outro. Conta para quem fez o atendimento anterior."""
import re
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import and_, case, func, or_
from sqlalchemy.orm import Session

from app.db.models import Aviso, Colaborador
from app.ferramentas import analise_os as A
from app.ferramentas import produtividade as PR
from app.ferramentas.models import FtProdAtendimento as At

CHAVE_ATE = "produtividade_comunica_ate"        # último dia completo já importado
CHAVE_ENVIO = "produtividade_envio_semanal"     # "1" = manda o resumo da semana
CHAVE_MULTI = "produtividade_multiponto"        # códigos de clientes com muitos pontos (órgãos públicos)
INICIO = date(2026, 1, 1)
JANELA = 30
MAX_LOTE = 2000

_TEC = re.compile(r"ASSISTENCIA TECNICA|INSTALADOR|\bCOP\b")
_REDE = re.compile(r"MANUTENCAO (DE )?REDE|LINK EXTERNO|\bLOS\b|ROMPIMENTO|ATENUA|MASSIV")
_RUIDO = re.compile(r"PAROU DE INTERAGIR|CONTATO SEM SUCESSO|^TESTE$|DISCAGEM INCORRETA")
META_REMOTA = {"N1": 80, "N2": 80, "Monitoramento": None}  # a da proposta de PLR 2027; ainda não pontua
META = {"N1": {"tel": 58, "wa": 72, "sat": 92, "motivo": 95, "volta": 5},
        "N2": {"tel": 92, "wa": 90, "sat": 95, "motivo": 95, "volta": 5},
        "Monitoramento": {"tel": None, "wa": None, "sat": None, "motivo": 95, "volta": 5}}
# Pesos aprovados em 30/12/2026. "O.S. bem abertas" aparece na tela mas ainda não pontua.
PESOS = {"N1": {"volume": 20, "sat": 20, "motivo": 20, "volta": 20}, "N2": {"volume": 20, "sat": 20, "motivo": 20, "volta": 15, "zammad": 15}}


# ---------------------------------------------------------------- gravação

def _hora(iso: str | None) -> datetime | None:
    """ISO em UTC -> horário de São Paulo, sem fuso (o Brasil não tem horário de verão)."""
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo:
        d = d.replace(tzinfo=None) - d.utcoffset()
    return d - timedelta(hours=3)


def multiponto(db: Session) -> set[str]:
    return {c for c in re.split(r"\D+", PR._config(db, CHAVE_MULTI) or "") if c}


def _int(v) -> int | None:
    return int(v) if isinstance(v, (int, float)) and 0 <= v < 10_000_000 else None


def ler_linha(x: list) -> dict | None:
    """[protocolo, status, abertura, fim, canal, aberto por, nota, cliente, motivos, etiquetas, atendente, espera, duração]"""
    if not isinstance(x, list) or len(x) != 13 or not x[0]:
        return None
    ini = _hora(x[2])
    if not ini:
        return None
    motivos = [m.strip()[:120] for m in str(x[8] or "").split("|") if m.strip()]
    planos = [A.plano(m) for m in motivos]
    try:
        nota = float(str(x[6]).replace(",", ".")) if x[6] not in (None, "") else None
    except ValueError:
        nota = None
    cliente = str(x[7] or "").strip()
    cliente = cliente if cliente.isdigit() and len(cliente) < 16 else None
    recebido, tecnico = A.plano(x[5]) == "CONTATO", bool(_TEC.search(A.plano(x[9])))
    encerrado = A.plano(x[1]) == "ENCERRADO"
    assuntos = [m for m, p in zip(motivos, planos) if not _RUIDO.search(p)]
    de_suporte = any(re.match(r"ST\b", p) and not _RUIDO.search(p) for p in planos) and not any(_REDE.search(p) for p in planos)
    return {
        "protocolo": str(x[0])[:60], "dia": ini.date(), "hora": ini.hour, "inicio": ini, "fim": _hora(x[3]),
        "atendente": (str(x[10] or "").strip()[:120] or None), "canal": "tel" if A.plano(x[4]) == "TELEFONIA" else "wa",
        "recebido": int(recebido), "tecnico": int(tecnico), "encerrado": int(encerrado), "com_motivo": int(encerrado and any(p != "TESTE" for p in planos)),
        "avaliado": int(nota is not None), "nota_boa": int(nota is not None and nota >= 4), "espera": _int(x[11]), "duracao": _int(x[12]),
        "cliente": cliente, "assuntos": "|".join(assuntos) or None,
        "suporte": int(bool(recebido and encerrado and not tecnico and cliente and de_suporte)),
    }


def gravar_lote(db: Session, linhas: list) -> dict:
    fichas = {f["protocolo"]: f for f in (ler_linha(x) for x in linhas) if f}
    existentes = {p for (p,) in db.query(At.protocolo).filter(At.protocolo.in_(list(fichas)))}
    db.bulk_insert_mappings(At, [f for p, f in fichas.items() if p not in existentes])
    db.bulk_update_mappings(At, [f for p, f in fichas.items() if p in existentes])
    db.commit()
    return {"novas": len(fichas) - len(existentes), "atualizadas": len(existentes), "ignoradas": len(linhas) - len(fichas)}


def calcular_retorno(db: Session, mes: str) -> int:
    """Refaz, para os atendimentos de um mês, se o cliente voltou em até 30 dias. Um mês por chamada, para nenhuma demorar."""
    ini = date.fromisoformat(mes + "-01")
    prox = (ini + timedelta(days=32)).replace(day=1)
    fora = multiponto(db)
    visitas = defaultdict(list)
    q = db.query(At.cliente, At.inicio, At.assuntos).filter(At.dia >= ini, At.dia <= prox + timedelta(days=JANELA + 3), At.recebido == 1, At.tecnico == 0, At.cliente.isnot(None))
    for cli, quando, assuntos in q:
        visitas[cli].append((quando, {A.plano(a) for a in (assuntos or "").split("|") if a}))
    mudar = []
    base = db.query(At.protocolo, At.cliente, At.inicio, At.fim, At.assuntos, At.voltou_mesmo, At.voltou_outro).filter(At.dia >= ini, At.dia < prox, At.suporte == 1)
    for prot, cli, inicio, fim, assuntos, antes_m, antes_o in base:
        meus, de = {A.plano(a) for a in (assuntos or "").split("|") if a}, (fim or inicio) + timedelta(minutes=1)
        depois = [] if cli in fora else [a for quando, a in visitas.get(cli, ()) if de < quando <= de + timedelta(days=JANELA) and a]
        mesmo, outro = int(any(a & meus for a in depois)), int(any(not a & meus for a in depois))
        if (mesmo, outro) != (antes_m, antes_o):
            mudar.append({"protocolo": prot, "voltou_mesmo": mesmo, "voltou_outro": outro})
    db.bulk_update_mappings(At, mudar)
    db.commit()
    return len(mudar)


def ate(db: Session) -> date | None:
    v = PR._config(db, CHAVE_ATE)
    return date.fromisoformat(v) if v else None


def plano(db: Session) -> dict:
    """O que o favorito precisa buscar: sempre até ontem. Relê os 5 últimos dias, porque nota e motivo entram depois."""
    fim, ultimo = A.hoje() - timedelta(days=1), ate(db)
    ini = max(INICIO, min(ultimo, fim) - timedelta(days=5)) if ultimo else INICIO
    return {"de": ini, "ate": fim, "primeira": ultimo is None}


# ------------------------------------------------------------------ contas

def _se(cond, valor=1):
    return func.coalesce(func.sum(case((cond, valor), else_=0)), 0)


def _medidas(corte: date) -> dict:
    cli = and_(At.recebido == 1, At.tecnico == 0)
    m = {}
    for c, lim in (("wa", 300), ("tel", 60)):
        meu = and_(cli, At.canal == c)
        m |= {c: _se(meu), c + "_en": _se(and_(meu, At.espera.isnot(None))), c + "_es": _se(and_(meu, At.espera.isnot(None)), At.espera), c + "_ok": _se(and_(meu, At.espera <= lim)),
              c + "_dn": _se(and_(meu, At.duracao.isnot(None))), c + "_ds": _se(and_(meu, At.duracao.isnot(None)), At.duracao)}
    nao_tec = At.tecnico == 0
    m |= {"ativos": _se(and_(At.recebido == 0, nao_tec)), "tec": _se(At.tecnico == 1), "tec_dn": _se(and_(At.tecnico == 1, At.duracao.isnot(None))), "tec_ds": _se(and_(At.tecnico == 1, At.duracao.isnot(None)), At.duracao),
          "ava": _se(and_(nao_tec, At.avaliado == 1)), "boa": _se(and_(nao_tec, At.nota_boa == 1)), "enc": _se(and_(nao_tec, At.encerrado == 1)), "mot": _se(and_(nao_tec, At.com_motivo == 1)),
          # suporte técnico de verdade, com rede e LOS (que também viram O.S.): base da resolução remota
          "st": _se(and_(cli, At.encerrado == 1, or_(At.assuntos.like("ST %"), At.assuntos.like("%|ST %")))),
          "sup": _se(At.suporte == 1), "vm": _se(and_(At.suporte == 1, At.voltou_mesmo == 1)), "vo": _se(and_(At.suporte == 1, At.voltou_outro == 1)),
          "supf": _se(and_(At.suporte == 1, At.dia <= corte)), "vmf": _se(and_(At.suporte == 1, At.dia <= corte, At.voltou_mesmo == 1)), "vof": _se(and_(At.suporte == 1, At.dia <= corte, At.voltou_outro == 1))}
    return m


def corte(db: Session) -> date:
    """Último dia com os 30 dias completos nos dados que já temos."""
    return (ate(db) or INICIO) - timedelta(days=JANELA)


def somar(db: Session, ini: date, fim: date, nomes=None, por=("atendente", "dia"), hora: int | None = None) -> list[dict]:
    """Totais por atendente e dia (ou hora). `nomes`: só estes atendentes, como estão no Comunica."""
    if nomes is not None and not nomes:
        return []
    chaves, med = [getattr(At, p) for p in por], _medidas(corte(db))
    q = db.query(*chaves, *[v.label(k) for k, v in med.items()]).filter(At.dia >= ini, At.dia <= fim, At.atendente.isnot(None))
    if hora is not None:
        q = q.filter(At.hora == hora)
    if nomes is not None:
        q = q.filter(At.atendente.in_(list(nomes)))
    return [{k: (int(v) if k in med else v) for k, v in r._mapping.items()} for r in q.group_by(*chaves)]


def juntar(linhas) -> dict:
    t = defaultdict(int)
    for r in linhas:
        for k, v in r.items():
            if k not in ("atendente", "dia", "hora"):
                t[k] += v
    return t


def atendentes(db: Session, ini: date, fim: date) -> list[str]:
    return [n for (n,) in db.query(At.atendente).filter(At.dia >= ini, At.dia <= fim, At.atendente.isnot(None)).distinct()]


def total(t) -> int:
    return t["wa"] + t["tel"] + t["tec"] + t["ativos"]


def _pct(a, b):
    return round(100 * a / b, 1) if b else None


def resumo(t) -> dict:
    """Números prontos para a tela."""
    canal = lambda c: {"n": t[c], "tme": round(t[c + "_es"] / t[c + "_en"]) if t[c + "_en"] else None, "tma": round(t[c + "_ds"] / t[c + "_dn"]) if t[c + "_dn"] else None, "no_prazo": _pct(t[c + "_ok"], t[c + "_en"])}  # noqa: E731
    return {"total": total(t), "wa": canal("wa"), "tel": canal("tel"), "tecnicos": {"n": t["tec"], "tma": round(t["tec_ds"] / t["tec_dn"]) if t["tec_dn"] else None}, "ativos": t["ativos"],
            "satisfacao": _pct(t["boa"], t["ava"]), "avaliacoes": t["ava"], "motivo": _pct(t["mot"], t["enc"]), "encerrados": t["enc"],
            "volta": {"base": t["sup"], "mesmo": _pct(t["vm"], t["sup"]), "outro": _pct(t["vo"], t["sup"]), "base_fechada": t["supf"], "mesmo_fechado": _pct(t["vmf"], t["supf"]), "outro_fechado": _pct(t["vof"], t["supf"])}}


def pontos(setor: str, t, dias: int, media_dia: float, zam: dict | None = None) -> dict | None:
    """0 a 100. Volume por dia com atendimento: folga, férias e atestado não tiram ponto. Item sem dado sai da conta."""
    pesos = PESOS.get(setor)
    if not pesos or not total(t) or not dias:
        return None
    m, volta = META[setor], _pct(t["vmf"], t["supf"])
    ate1 = lambda v, meta: None if v is None else min(1.0, v / meta)  # noqa: E731
    itens = [("volume", "Volume por dia trabalhado", "média da equipe", min(1.0, total(t) / dias / media_dia) if media_dia else None),
             ("sat", "Satisfação do cliente", f"meta {m['sat']}%", ate1(_pct(t["boa"], t["ava"]), m["sat"])),
             ("motivo", "Encerrado com motivo", f"meta {m['motivo']}%", ate1(_pct(t["mot"], t["enc"]), m["motivo"])),
             ("volta", "Cliente não voltou com o mesmo assunto em 30 dias", f"meta até {m['volta']}%", None if volta is None else min(1.0, m["volta"] / volta) if volta else 1.0)]
    if "zammad" in pesos:
        from app.ferramentas import prod_zammad as ZM
        itens.append(("zammad", "Chamado do Zammad tratado em até 4 h", f"meta {ZM.META}%", ate1(zam["no_prazo"] if zam else None, ZM.META)))
    valem = sum(pesos[k] for k, _, _, f in itens if f is not None)
    if not valem:
        return None
    return {"total": round(100 * sum(pesos[k] * f for k, _, _, f in itens if f is not None) / valem),
            "itens": [{"nome": n, "regra": r, "peso": pesos[k], "feito": None if f is None else round(pesos[k] * f, 1)} for k, n, r, f in itens]}


def da_equipe(db: Session, time: list[Colaborador], ini: date, fim: date, hora: int | None = None) -> dict:
    """{colaborador_id: linhas por dia}. Junta os nomes diferentes da mesma pessoa."""
    dono = PR.ligar_nomes(db, atendentes(db, ini, fim))
    ids = {c.id for c in time}
    por = defaultdict(list)
    for r in somar(db, ini, fim, [n for n, i in dono.items() if i in ids], hora=hora):
        por[dono[r["atendente"]]].append(r)
    return por


def placar(setor: str, por: dict, zam: dict | None = None) -> dict:
    """{colaborador_id: pontos}, com a média de volume do próprio setor."""
    tot = {i: (juntar(ls), len({r["dia"] for r in ls if total(r)})) for i, ls in por.items()}
    dias = sum(d for _, d in tot.values())
    media = sum(total(t) for t, _ in tot.values()) / dias if dias else 0
    return {i: p for i, (t, d) in tot.items() if (p := pontos(setor, t, d, media, (zam or {}).get(i)))}


def janela_remota(db: Session) -> tuple[date, date]:
    """Dias em que há atendimento e O.S. com quem abriu: do início das O.S. até a véspera da última importação do IXC."""
    from app.ferramentas.routes_analise_os import ultima_importacao
    u, ini = ultima_importacao(db), PR.inicio_os(db)
    ixc = (datetime.fromisoformat(u["em"]) - timedelta(hours=3)).date() - timedelta(days=1) if u else ini - timedelta(days=1)
    return ini, min(ixc, ate(db) or ixc)


def remota(linhas, oss, janela: tuple[date, date]) -> dict | None:
    """Resolução remota: atendimentos de suporte do cliente (motivo ST, encerrados) menos as O.S. que a pessoa abriu.
    O "real" devolve as evitadas: a O.S. foi aberta, mas a equipe resolveu sem o técnico ir.
    É por quantidade, não caso a caso: a O.S. raramente traz o protocolo do Comunica preenchido."""
    ini, fim = janela
    base = sum(r["st"] for r in linhas if ini <= r["dia"] <= fim)
    if not base:
        return None
    minhas = [o for o in oss if ini <= o["dia"] <= fim]
    evitadas = sum(1 for o in minhas if o["situacao"] == "evitada")
    sem, real = max(0, base - len(minhas)), max(0, base - len(minhas) + evitadas)
    return {"base": base, "os": len(minhas), "evitadas": evitadas, "sem_os": sem, "pct": _pct(sem, base), "sem_visita": real, "real": _pct(real, base)}


# -------------------------------------------------------- resumo da semana

def semana_passada(hoje: date) -> tuple[date, date]:
    seg = hoje - timedelta(days=hoje.weekday() + 7)
    return seg, seg + timedelta(days=6)


def falta_para_enviar(db: Session, hoje: date) -> list[str]:
    """O que ainda não foi atualizado até domingo. Vazio = pode enviar."""
    from app.ferramentas.routes_analise_os import ultima_importacao
    _, dom = semana_passada(hoje)
    falta = []
    if (ate(db) or INICIO) < dom:
        falta.append("Comunica")
    from app.ferramentas import prod_zammad as ZM
    if (ZM.ate(db) or INICIO) < dom:
        falta.append("Zammad")
    u = ultima_importacao(db)
    if not u or (datetime.fromisoformat(u["em"]) - timedelta(hours=3)).date() <= dom:
        falta.append("IXC (Análise de O.S.)")
    return falta


def _t(seg: int | None) -> str:
    if seg is None:
        return "—"
    if seg < 60:
        return f"{seg}s"
    return f"{seg // 60}min{seg % 60:02d}s" if seg < 600 else f"{seg // 60}min" if seg < 3600 else f"{seg // 3600}h{seg % 3600 // 60:02d}"


def _n(v) -> str:
    return "—" if v is None else f"{v:g}%".replace(".", ",")


def mensagem_semana(db: Session, c: Colaborador, hoje: date) -> str | None:
    """Só o resumo; o detalhe fica no sistema. None = não trabalhou na semana."""
    ini, fim = semana_passada(hoje)
    setor = PR.setor(c.equipe)
    time = [x for x in PR.medidos(db) if PR.setor(x.equipe) == setor]
    por = da_equipe(db, time, ini, fim)
    minhas = por.get(c.id, [])
    minhas_os = [o for o in PR.ler_os(db, ini, fim) if o["colaborador_id"] == c.id]
    r, os_ = resumo(juntar(minhas)), PR.resumo_os(minhas_os)
    from app.ferramentas import prod_zammad as ZM
    zam = {i: ZM.resumo(cs) for i, cs in ZM.ler(db, ini, fim)[0].items()}
    z = zam.get(c.id)
    if not r["total"] and not os_["abertas"] and not z:
        return None
    cods = PR.codigos(db, [c], ini, fim)
    com_at = {x["dia"] for x in minhas}
    a = PR.contar_ausencias(cods.get((c.id, d)) or ("T" if d in com_at else None) for d in (ini + timedelta(days=k) for k in range(7)))
    trab = a["T"]
    p = lambda n, um, varios: f"{n} {um if n == 1 else varios}"  # noqa: E731
    linhas = [f"Olha lá seus indicadores da semana, {c.nome.split()[0].capitalize()}! 📊",
              " · ".join([f"{ini:%d/%m} a {fim:%d/%m}", p(trab, "dia trabalhado", "dias trabalhados")] + ([p(a["F"], "folga", "folgas")] if a["F"] else []) + ([f"{a['FS']} FS"] if a["FS"] else [])), ""]
    linhas.append(f"📊 Total: {p(r['total'], 'atendimento', 'atendimentos')}")  # a soma das linhas de baixo, igual ao gráfico
    for k, nome in (("wa", "💬 WhatsApp"), ("tel", "📞 Telefone")):
        linhas.append(f"{nome}: {p(r[k]['n'], 'atendimento', 'atendimentos')}" + (f" · TME {_t(r[k]['tme'])} · TMA {_t(r[k]['tma'])}" if r[k]["n"] else ""))
    if r["tecnicos"]["n"]:
        linhas.append(f"🔧 Técnicos: {p(r['tecnicos']['n'], 'atendimento', 'atendimentos')}")
    if r["ativos"]:
        linhas.append(f"📤 Feitos por você: {p(r['ativos'], 'atendimento', 'atendimentos')}")
    if r["avaliacoes"]:
        linhas.append(f"⭐ Satisfação: {_n(r['satisfacao'])} ({p(r['avaliacoes'], 'avaliação', 'avaliações')})")
    linhas.append(f"📝 Com motivo: {_n(r['motivo'])} (meta 95%)")
    if os_["abertas"]:
        linhas.append(f"🧾 O.S.: {p(os_['abertas'], 'aberta', 'abertas')} · {p(os_['situacoes']['evitada'], 'evitada', 'evitadas')} · {os_['com_falta']} com informação faltando")
    rem = remota(minhas, minhas_os, janela_remota(db))
    if rem:
        linhas.append(f"🏠 Resolução remota: {_n(rem['pct'])} · {rem['sem_os']} de {rem['base']} sem abrir O.S." + (f" · real {_n(rem['real'])} com {p(rem['evitadas'], 'evitada', 'evitadas')}" if rem["evitadas"] else "") + (f" (meta {META_REMOTA[setor]}%)" if META_REMOTA[setor] else ""))
    if z:
        linhas.append(f"🎫 Zammad: {p(z['n'], 'chamado', 'chamados')} · {_n(z['no_prazo'])} tratados em até 4h (meta {ZM.META}%)")
    pts = placar(setor, por, zam).get(c.id)
    if pts:
        linhas.append(f"🏆 Pontos da semana: {pts['total']} de 100")
    from app.ferramentas.routes_produtividade import _link
    linhas += ["", "Quer mais detalhes? Veja no sistema" + (f": {_link()}" if _link() else ".")]
    return "\n".join(linhas)


def gerar_resumos(db: Session, agora: datetime | None = None) -> int:
    """Roda a cada consulta do Power Automate. Envia a partir das 8h, só depois que os dados até domingo entraram, uma vez
    por pessoa por semana e quando ela está trabalhando (quem está de folga ou férias recebe ao voltar, até domingo)."""
    if PR._config(db, CHAVE_ENVIO) != "1" or not PR.liberada(db):
        return 0
    agora = agora or datetime.now(A.TZ).replace(tzinfo=None)
    hoje, seg = agora.date(), agora.date() - timedelta(days=agora.weekday())
    if agora.hour < 8:
        return 0
    ja = {i for (i,) in db.query(Aviso.colaborador_id).filter(Aviso.tipo == "produtividade_semana", Aviso.data == seg)}
    faltam = [c for c in PR.medidos(db) if c.id not in ja]
    if not faltam or falta_para_enviar(db, hoje):
        return 0
    from app.api.routes_avisos import _esta_de_servico
    n = 0
    for c in faltam:
        if not _esta_de_servico(db, c, hoje, agora.hour * 60 + agora.minute):
            continue
        texto = mensagem_semana(db, c, hoje)
        if texto:
            db.add(Aviso(colaborador_id=c.id, tipo="produtividade_semana", data=seg, canais=["painel"], mensagem=texto))
            n += 1
    db.commit()
    return n

