"""Feriado como PLANTÃO: marca P em quem trabalha o feriado e FC na folga compensatória.

NÃO muda a escala de ninguém: a folga compensatória tem de ser um dia que já é folga (F); se for dia
de trabalho, o item é recusado e listado. Os dias ficam como ajuste manual (a importação não desfaz).

Uso (a partir da pasta backend, com o venv ativo):
    python -m app.escala5x2.plantao_feriado             # só simula
    python -m app.escala5x2.plantao_feriado --aplicar   # grava
"""
from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path

from sqlalchemy.orm import Session

from app.db.models import Colaborador, Plantao, SolicitacaoFolga
from app.escala5x2.gerador import registrar_dominio
from app.escala5x2.models import EscalaDia
from app.escala5x2.regras import get_config, norm

ARQUIVO_PADRAO = Path(__file__).resolve().parents[2] / "data" / "plantao_feriado_2026.json"


def _achar(todos: list[Colaborador], equipe: str, nome: str):
    n = norm(nome)
    c = [p for p in todos if p.equipe == equipe and (norm(p.nome) == n or norm(p.nome).startswith(n + " "))]
    return (c[0] if len(c) == 1 else None), len(c)


def _linha(db: Session, cid: str, d: date):
    return db.query(EscalaDia).filter(EscalaDia.colaborador_id == cid, EscalaDia.data == d).first()


def processar(db: Session, itens: list[dict], aplicar: bool = False) -> dict:
    todos = db.query(Colaborador).all()
    res = {"ok": [], "conflitos": [], "extras": []}
    marcados: dict[date, set] = {}
    equipes = {it["equipe"] for it in itens}
    for it in itens:
        fer, folga = date.fromisoformat(it["feriado"]), date.fromisoformat(it["folga"])
        rotulo = f'{it["equipe"][-2:]} {it["nome"]}'
        col, n = _achar(todos, it["equipe"], it["nome"])
        if not col:
            res["conflitos"].append(f"{rotulo}: " + ("mais de um cadastro com esse nome" if n else "não encontrado no cadastro"))
            continue
        marcados.setdefault(fer, set()).add(col.id)
        r_fer, r_fol = _linha(db, col.id, fer), _linha(db, col.id, folga)
        pend = []
        if not r_fer:
            pend.append(f"sem escala em {fer:%d/%m}")
        elif r_fer.codigo not in ("T", "P"):
            pend.append(f"em {fer:%d/%m} o sistema tem {r_fer.codigo} (não trabalha o feriado)")
        elif r_fer.status != "publicada":
            pend.append(f"{fer:%d/%m} está em rascunho")
        if not r_fol:
            pend.append(f"sem escala em {folga:%d/%m}")
        elif r_fol.codigo not in ("F", "FC"):
            pend.append(f"em {folga:%d/%m} o sistema tem {r_fol.codigo}, não é folga (trocar mudaria a escala)")
        elif r_fol.status != "publicada":
            pend.append(f"{folga:%d/%m} está em rascunho")
        outra = db.query(SolicitacaoFolga).filter(SolicitacaoFolga.colaborador_id == col.id, SolicitacaoFolga.data_solicitada == folga, SolicitacaoFolga.status != "rejeitada").first()
        if outra and outra.tipo != "folga_plantao":
            pend.append(f"em {folga:%d/%m} já existe outra solicitação ({outra.tipo})")
        if pend:
            res["conflitos"].append(f"{rotulo} ({col.nome}): " + "; ".join(pend) + " — NADA foi alterado")
            continue
        res["ok"].append(f"{rotulo} ({col.nome}): P em {fer:%d/%m} -> FC em {folga:%d/%m}")
        if not aplicar:
            continue
        r_fer.codigo, r_fer.origem = "P", "manual"
        r_fol.codigo, r_fol.origem = "FC", "manual"
        db.flush()
        registrar_dominio(db, col.id, fer, "P")
        pl = db.query(Plantao).filter(Plantao.colaborador_id == col.id, Plantao.data == fer).first()
        if outra:
            if outra.plantao_id is None and pl:
                outra.plantao_id = pl.id
        else:
            db.add(SolicitacaoFolga(colaborador_id=col.id, tipo="folga_plantao", plantao_id=pl.id if pl else None, data_solicitada=folga, status="aprovada", resolved_at=datetime.utcnow()))
        db.flush()
    # quem trabalha (T) no feriado e não está na lista: continua T, só avisa
    ids_eq = {c.id: c for c in todos if c.equipe in equipes}
    for fer, ids in sorted(marcados.items()):
        for r in db.query(EscalaDia).filter(EscalaDia.data == fer, EscalaDia.codigo == "T", EscalaDia.colaborador_id.in_(list(ids_eq))):
            if r.colaborador_id not in ids:
                res["extras"].append(f"{ids_eq[r.colaborador_id].equipe[-2:]} {ids_eq[r.colaborador_id].nome}: trabalha {fer:%d/%m} (T) e não está na lista — continua T")
    if aplicar:
        db.commit()
    else:
        db.rollback()
    return res


if __name__ == "__main__":
    from app.db.session import Base, SessionLocal, engine
    import app.escala5x2.models  # noqa: F401

    ap = argparse.ArgumentParser()
    ap.add_argument("--arquivo", type=Path, default=ARQUIVO_PADRAO)
    ap.add_argument("--aplicar", action="store_true")
    a = ap.parse_args()
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    try:
        r = processar(s, json.loads(a.arquivo.read_text(encoding="utf-8"))["itens"], a.aplicar)
        print(f"Regra de feriado no gerador: plantão (P) + folga compensatória (FC) {'ATIVA' if (get_config(s).get('fc_ate_plantao') or '') >= '2027-01-01' else 'INATIVA (config antiga: fc_ate_plantao)'}")
    finally:
        s.close()
    print(f"\nOK ({len(r['ok'])}):")
    for x in r["ok"]:
        print("  +", x)
    print(f"\nCONFLITOS ({len(r['conflitos'])}) — não alterados:")
    for x in r["conflitos"]:
        print("  !", x)
    if r["extras"]:
        print("\nAVISOS:")
        for x in r["extras"]:
            print("  ?", x)
    print("\n>>> GRAVADO no banco." if a.aplicar else "\n>>> SIMULAÇÃO: nada foi gravado. Rode de novo com --aplicar.")
