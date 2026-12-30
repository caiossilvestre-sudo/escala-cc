"""Produtividade da equipe: contas da tela (N1, N2 e Monitoramento).

Só junta o que o sistema já tem: ausências (escala 5x2, ciclo 12x36, férias, atestados e
folgas) e O.S. (Análise de O.S.). As regras de O.S. são as da própria Análise, chamadas
daqui, para os números das duas telas nunca divergirem."""
import json
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache

from sqlalchemy.orm import Session

from app.db.models import Colaborador, Configuracao
from app.escala5x2.regras import TRABALHA, carregar_grade
from app.ferramentas import analise_os as A
from app.ferramentas import pre_analise as P
from app.ferramentas.models import FtOsAnalise
from app.logic import dia_e_trabalho_12x36

CHAVE_LIBERADA = "produtividade_liberada"   # "1" = colaborador vê a própria tela
CHAVE_NOMES = "produtividade_nomes_ixc"     # {"NOME NO IXC": colaborador_id}, quando o nome não casa sozinho
INICIO_OS = date(2026, 12, 23)              # antes disso a Análise de O.S. não existia

FOLGAS = {"F", "FC", "FE", "OFF"}           # aparecem como "Folga"; FS, FÉR, AT, TR e SOL têm nome próprio
SITUACOES = ("evitada", "resolvida", "mantida", "massiva", "em_analise", "resolvida_foi", "nao_analisada",
             "tecnico_foi", "foi_normal", "sem_diagnostico")  # os três últimos: histórico, sem análise


def setor(equipe: str | None) -> str | None:
    e = A.plano(equipe)
    if "MONITOR" in e:
        return "Monitoramento"
    partes = e.split()
    if "SUPORTE" in partes or len(partes) == 1:
        return "N1" if "N1" in partes else "N2" if "N2" in partes else None
    return None


def equipes_medidas(equipes) -> list[str]:
    return [e for e in (equipes or []) if setor(e)]


def _config(db: Session, chave: str) -> str | None:
    c = db.get(Configuracao, chave)
    return c.valor if c else None


def gravar_config(db: Session, chave: str, valor: str) -> None:
    c = db.get(Configuracao, chave)
    if c:
        c.valor = valor
    else:
        db.add(Configuracao(chave=chave, valor=valor))
    db.commit()


def liberada(db: Session) -> bool:
    return _config(db, CHAVE_LIBERADA) == "1"


def nomes_vinculados(db: Session) -> dict:
    try:
        return json.loads(_config(db, CHAVE_NOMES) or "{}")
    except ValueError:
        return {}


def medidos(db: Session, equipes: list[str] | None = None) -> list[Colaborador]:
    """Colaboradores ativos dos três setores. Liderança e perfil só de Ferramentas ficam de fora."""
    todos = db.query(Colaborador).filter(Colaborador.status == "ativo", Colaborador.role == "colaborador").order_by(Colaborador.nome).all()
    return [c for c in todos if setor(c.equipe) and (equipes is None or c.equipe in equipes)]


# ---------------------------------------------------------------- ausências

def codigos(db: Session, pessoas: list[Colaborador], ini: date, fim: date) -> dict:
    """{(colaborador_id, dia): código}. Sem escala lançada no dia, a chave não existe."""
    g = carregar_grade(db, pessoas, ini, fim)
    for c in pessoas:
        if c.escala_tipo != "12x36" or not c.ciclo_12x36_inicio:
            continue
        d = max(ini, c.ciclo_12x36_inicio)
        while d <= fim:
            g.setdefault((c.id, d), "T" if dia_e_trabalho_12x36(c.ciclo_12x36_inicio, d) else "F")
            d += timedelta(days=1)
    return g


def ausencia(codigo: str | None) -> str | None:
    """O que a tela mostra no dia: Folga | FS | FÉR | AT | TR | SOL. None = trabalhou (ou sem escala)."""
    if not codigo or codigo in TRABALHA:
        return None
    return "F" if codigo in FOLGAS else codigo


def contar_ausencias(cods) -> dict:
    c = Counter("T" if x in TRABALHA else ausencia(x) for x in cods if x)
    return {k: c.get(k, 0) for k in ("T", "F", "FS", "FÉR", "AT", "TR", "SOL")}


# --------------------------------------------------------------------- O.S.

@lru_cache(maxsize=20000)
def _pre(texto: str | None, motivo: str | None) -> tuple:
    r = P.conferir(texto, motivo)
    return r["nivel"], tuple(f["texto"] for f in r["falta"])


def ligar_nomes(db: Session, nomes) -> dict:
    """{nome do IXC: colaborador_id}. Vínculo feito à mão vale primeiro; dois cadastros parecidos = sem vínculo."""
    todos = db.query(Colaborador.id, Colaborador.nome).filter(Colaborador.status == "ativo").all()
    a_mao = {A.plano(k): v for k, v in nomes_vinculados(db).items()}
    ids = {i for i, _ in todos}
    out = {}
    for n in nomes:
        fixo = a_mao.get(A.plano(n))
        if fixo in ids:
            out[n] = fixo
            continue
        iguais = [i for i, nome in todos if A.mesmo_nome(n, nome)]
        out[n] = iguais[0] if len(iguais) == 1 else None
    return out


def situacao(o, evitada: bool) -> str:
    """Uma situação por O.S. Evitada segue a regra da Análise: baixada pela equipe, sem técnico."""
    if evitada:
        return "evitada"
    if o.situacao == "em_analise":
        return "em_analise"
    if o.situacao != "concluida":
        return "nao_analisada"
    if o.resultado == "massiva":
        return "massiva"
    if o.resultado == "sem_visita":
        return "resolvida_foi" if (o.tec_desc or o.tec_diag) else "resolvida"
    return "mantida"


def ler_os(db: Session, ini: date, fim: date) -> list[dict]:
    """O.S. de suporte abertas no período, com quem abriu já ligado ao cadastro."""
    from app.ferramentas.routes_analise_os import _evitada
    linhas = [o for o in db.query(FtOsAnalise).filter(FtOsAnalise.data_abertura >= max(ini, INICIO_OS), FtOsAnalise.data_abertura <= fim) if A.e_suporte(o.nomenclatura)]
    from app.ferramentas import prod_os
    antes = prod_os.ler(db, ini, min(fim, INICIO_OS - timedelta(days=1))) if ini < INICIO_OS else []
    dono = ligar_nomes(db, {o.abertura_por for o in linhas if o.abertura_por} | {o["por"] for o in antes if o["por"]})
    evitada = _evitada(db)
    out = [{**o, "colaborador_id": dono.get(o["por"])} for o in antes]
    for o in linhas:
        nivel, falta = _pre(o.abertura_desc, o.abertura_motivo or o.nomenclatura)
        out.append({
            "os_id": o.os_id, "dia": o.data_abertura, "por": o.abertura_por, "colaborador_id": dono.get(o.abertura_por),
            "motivo": o.abertura_motivo or o.nomenclatura, "situacao": situacao(o, evitada(o)),
            "avaliada": o.preenchimento in ("sim", "nao"), "errada": o.preenchimento == "nao",
            "conferida": nivel in ("completa", "falta"), "falta": list(falta) if nivel == "falta" else [],
        })
    return out


def inicio_os(db: Session) -> date:
    from app.ferramentas import prod_os
    return prod_os.INICIO if _config(db, prod_os.CHAVE_ATE) else INICIO_OS


def resumo_os(lista: list[dict]) -> dict:
    s = Counter(o["situacao"] for o in lista)
    return {
        "abertas": len(lista), "situacoes": {k: s.get(k, 0) for k in SITUACOES},
        "avaliadas": sum(o["avaliada"] for o in lista), "erradas": sum(o["errada"] for o in lista),
        "conferidas": sum(o["conferida"] for o in lista), "com_falta": sum(bool(o["falta"]) for o in lista),
        "o_que_faltou": [{"texto": t, "n": n} for t, n in Counter(f for o in lista for f in o["falta"]).most_common(8)],
    }


def media_os(oss: list[dict], ids: list[str]) -> dict | None:
    """Média por pessoa do setor. Entra quem abriu ao menos uma O.S. no período. Nunca devolve nomes."""
    do_setor = [o for o in oss if o["colaborador_id"] in ids]
    n = len({o["colaborador_id"] for o in do_setor})
    if not n:
        return None
    r = resumo_os(do_setor)
    pct = lambda a, b: round(100 * a / b, 1) if b else None  # noqa: E731
    return {"pessoas": n, "abertas": round(r["abertas"] / n, 1), "evitadas": round(r["situacoes"]["evitada"] / n, 1),
            "erradas_pct": pct(r["erradas"], r["avaliadas"]), "falta_pct": pct(r["com_falta"], r["conferidas"])}
