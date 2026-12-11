"""Importa a escala 5x2 (JSON gerado da planilha "Nova Escala 5X2 Suporte N1 e N2") para o banco.

Uso no servidor (a partir da pasta backend, com o venv ativo):
    python -m app.escala5x2.importar --a-partir 2026-12-12            # só mostra o que faria (nada é gravado)
    python -m app.escala5x2.importar --a-partir 2026-12-12 --aplicar --atualizar-cadastro
Também dá para rodar pela tela (Gestão > Escala automática)."""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.db.models import Colaborador, Ferias
from app.escala5x2.gerador import registrar_dominio
from app.escala5x2.models import EscalaDia
from app.escala5x2.regras import eh_fixo, get_config, norm

ARQUIVO_PADRAO = Path(__file__).resolve().parents[2] / "data" / "escala_5x2_dez2026_jan2027.json"
CARGOS_LIDERANCA = ("lider", "supervis", "coorden", "gerente")


def _turno(periodo: str | None, entrada: str | None) -> str:
    h = int((entrada or "08:00").split(":")[0])
    if h >= 22 or h < 6:
        return "Madrugada"
    if periodo:
        return "Manhã" if norm(periodo).startswith("matut") else "Tarde"  # a coluna Período da planilha manda
    return "Manhã" if h < 12 else "Tarde"


def _achar(db: Session, curto: str, equipe: str, cadastro: list[dict], todos: list[Colaborador]):
    nc = norm(curto)
    cad = [c for c in cadastro if norm(c["nome"]).startswith(nc + " ") or norm(c["nome"]) == nc]
    depto = "N1" if equipe.endswith("N1") else "N2"
    cad = [c for c in cad if (c["depto"] or "").upper() == depto]
    alvos = []
    if len(cad) == 1:
        alvos = [c for c in todos if norm(c.nome) == norm(cad[0]["nome"])]
    if not alvos:
        alvos = [c for c in todos if norm(c.nome) == nc]
    if not alvos:
        alvos = [c for c in todos if c.equipe == equipe and (norm(c.nome).startswith(nc + " ") or norm(c.nome) == nc)]
    if not alvos:
        alvos = [c for c in todos if norm(c.nome).startswith(nc + " ")]
    return (alvos[0] if len(alvos) == 1 else None), alvos, (cad[0] if len(cad) == 1 else None)


def _aplicar_intervalos(itens: list[dict], todos: list[Colaborador], rel: dict) -> None:
    """Horário de almoço (início/fim) de cada pessoa da aba 'Horários N1, N2 e Mon. Intra'. Monitoramento 12x36 fica de fora."""
    for it in itens:
        nc = norm(it["nome"])
        base = [c for c in todos if norm(c.nome) == nc or norm(c.nome).startswith(nc + " ")]
        if it["secao"] != "LIDERANCAS":
            na_equipe = [c for c in base if c.equipe == it["secao"]]
            base = na_equipe or base
        base = [c for c in base if c.equipe != "Monitoramento"]
        if len(base) == 1:
            base[0].intervalo_inicio, base[0].intervalo_fim = it["inicio"], it["fim"]
            rel["atualizados"].append(f'{base[0].nome}: {it["inicio"]}–{it["fim"]}')
        elif not base:
            rel["nao_encontrados"].append(it["nome"])
        else:
            rel["ambiguos"].append(f'{it["nome"]} ({", ".join(c.nome for c in base)})')


def importar(db: Session, a_partir: date, aplicar: bool = False, atualizar_cadastro: bool = False,
             incluir_liderancas: bool = False, arquivo: Path | None = None) -> dict:
    dados = json.loads((arquivo or ARQUIVO_PADRAO).read_text(encoding="utf-8"))
    cfg = get_config(db)
    todos = db.query(Colaborador).filter(Colaborador.status == "ativo").all()
    rel = {"a_partir": a_partir.isoformat(), "aplicado": aplicar, "pessoas": [], "nao_encontradas": [], "ignoradas": [], "avisos": [], "totais": {}}
    totais: dict[str, int] = {}
    for equipe, linhas in dados["setores"].items():
        for ln in linhas:
            col, alvos, cad = _achar(db, ln["nome"], equipe, dados["cadastro"], todos)
            if col is None:
                rel["nao_encontradas"].append({"planilha": ln["nome"], "equipe": equipe, "candidatos": [a.nome for a in alvos]})
                continue
            cargo = norm((cad or {}).get("cargo") or "")
            if not incluir_liderancas and (col.role in ("admin", "supervisor") or any(x in cargo for x in CARGOS_LIDERANCA) or "aprendiz" in cargo):
                rel["ignoradas"].append({"nome": col.nome, "motivo": "liderança/aprendiz (fora da escala de cobertura)"})
                continue
            if atualizar_cadastro:
                col.escala_tipo = "5x2"
                col.horario_inicio, col.horario_fim = ln["entrada"], ln["saida"]
                col.turno = _turno(ln["periodo"], ln["entrada"])
            ferias_dias, contagem = [], {}
            for iso, cod in sorted(ln["dias"].items()):
                d = date.fromisoformat(iso)
                if d < a_partir:
                    continue
                contagem[cod] = contagem.get(cod, 0) + 1
                totais[cod] = totais.get(cod, 0) + 1
                existe = db.query(EscalaDia).filter(EscalaDia.colaborador_id == col.id, EscalaDia.data == d).first()
                if existe:
                    existe.codigo, existe.origem = cod, "planilha"
                else:
                    db.add(EscalaDia(colaborador_id=col.id, data=d, codigo=cod, origem="planilha"))
                if cod in ("P", "FC", "FS"):
                    db.flush()
                    registrar_dominio(db, col.id, d, cod)
                if cod == "FÉR":
                    ferias_dias.append(d)
            # férias: agrupa dias consecutivos em períodos
            periodos, ini = [], None
            for i, d in enumerate(ferias_dias):
                if ini is None:
                    ini = fim = d
                elif d == fim + timedelta(days=1):
                    fim = d
                else:
                    periodos.append((ini, fim))
                    ini = fim = d
            if ini is not None:
                periodos.append((ini, fim))
            for ini, fim in periodos:
                sobrepoe = db.query(Ferias).filter(Ferias.colaborador_id == col.id, Ferias.status != "rejeitada", Ferias.data_inicio <= fim, Ferias.data_fim >= ini).first()
                if sobrepoe:
                    rel["avisos"].append(f"{col.nome}: já existe férias que coincide com {ini:%d/%m} a {fim:%d/%m}; mantida a existente.")
                else:
                    db.add(Ferias(colaborador_id=col.id, data_inicio=ini, data_fim=fim, status="aprovada", nota_admin="Importada da planilha 5x2"))
                    rel["avisos"].append(f"{col.nome}: férias {ini:%d/%m} a {fim:%d/%m} lançadas como aprovadas.")
            rel["pessoas"].append({"planilha": ln["nome"], "sistema": col.nome, "equipe": col.equipe, "codigos": contagem})
    rel["totais"] = totais
    rel["intervalos"] = {"atualizados": [], "nao_encontrados": [], "ambiguos": []}
    if atualizar_cadastro:
        _aplicar_intervalos(dados.get("intervalos", []), todos, rel["intervalos"])
    if aplicar:
        db.commit()
    else:
        db.rollback()
    return rel


if __name__ == "__main__":
    from app.db.session import Base, SessionLocal, engine
    import app.escala5x2.models  # noqa: F401  (registra as tabelas)

    ap = argparse.ArgumentParser()
    ap.add_argument("--a-partir", default="2026-12-12")
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--atualizar-cadastro", action="store_true")
    ap.add_argument("--incluir-liderancas", action="store_true")
    a = ap.parse_args()
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    try:
        r = importar(s, date.fromisoformat(a.a_partir), a.aplicar, a.atualizar_cadastro, a.incluir_liderancas)
    finally:
        s.close()
    print(json.dumps(r, ensure_ascii=False, indent=1))
    print("\n>>> GRAVADO no banco." if a.aplicar else "\n>>> SIMULAÇÃO: nada foi gravado. Rode de novo com --aplicar.")
