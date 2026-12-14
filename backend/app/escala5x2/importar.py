"""Importa a escala 5x2 (JSON gerado da planilha "Nova Escala 5X2 Suporte N1 e N2") para o banco.

Uso no servidor (a partir da pasta backend, com o venv ativo):
    python -m app.escala5x2.importar --a-partir 2026-12-14            # só mostra o que faria (nada é gravado)
    python -m app.escala5x2.importar --a-partir 2026-12-14 --aplicar --atualizar-cadastro
Também dá para rodar pela tela (Gestão > Escala automática)."""
from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.db.models import Colaborador, Feriado, Ferias, Plantao, SolicitacaoFolga
from app.escala5x2.gerador import registrar_dominio
from app.escala5x2.models import EscalaDia
from app.escala5x2.regras import EQUIPES_ESCALA, TRABALHA, carregar_grade, codigo_fixo_aprendiz, eh_aprendiz, eh_fixo, get_config, norm

ARQUIVO_PADRAO = Path(__file__).resolve().parents[2] / "data" / "escala_5x2.json"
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


def _limpar_dominio(db: Session, a_partir: date, todos: list[Colaborador], rel: dict) -> None:
    """Remove o que uma importação ANTERIOR criou (plantões origem 'escala5x2' e as folgas de plantão aprovadas ligadas a eles)
    a partir da data, para que a planilha nova substitua tudo sem sobrar plantão/FC antigo. Plantões e folgas lançados à mão ficam."""
    nomes = {c.id: c.nome for c in todos}
    for pl in db.query(Plantao).filter(Plantao.origem == "escala5x2", Plantao.data >= a_partir).all():
        sols = db.query(SolicitacaoFolga).filter(SolicitacaoFolga.plantao_id == pl.id).all()
        if any(x.status != "aprovada" for x in sols):
            rel["avisos"].append(f"{nomes.get(pl.colaborador_id, '?')}: plantão de {pl.data:%d/%m} mantido (há pedido de folga pendente ligado a ele).")
            continue
        for x in sols:
            db.delete(x)
        db.delete(pl)
        rel["removidos"].append(f"Plantão de {nomes.get(pl.colaborador_id, '?')} em {pl.data:%d/%m}" + (f" (+{len(sols)} folga de plantão)" if sols else ""))
    db.flush()


def importar(db: Session, a_partir: date, aplicar: bool = False, atualizar_cadastro: bool = False,
             incluir_liderancas: bool = False, arquivo: Path | None = None, dados: dict | None = None) -> dict:
    if dados is None:
        dados = json.loads((arquivo or ARQUIVO_PADRAO).read_text(encoding="utf-8"))
    cfg = get_config(db)
    todos = db.query(Colaborador).filter(Colaborador.status == "ativo").all()
    rel = {"a_partir": a_partir.isoformat(), "aplicado": aplicar, "pessoas": [], "nao_encontradas": [], "ignoradas": [], "avisos": [], "totais": {}, "removidos": []}
    _limpar_dominio(db, a_partir, todos, rel)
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
            corte = date.fromisoformat(cfg.get("fc_ate_plantao") or "2026-12-13")
            dias_ln = ln["dias"]
            for iso, cod in sorted(dias_ln.items()):
                d = date.fromisoformat(iso)
                if cod == "FC":
                    # a partir de 14/12 plantão de feriado não gera mais FC: a folga fica como F comum
                    ps = [date.fromisoformat(i) for i, c in dias_ln.items() if c == "P" and d - timedelta(days=7) <= date.fromisoformat(i) < d]
                    if ps and max(ps) > corte:
                        cod = "F"
                if d < a_partir:
                    continue
                contagem[cod] = contagem.get(cod, 0) + 1
                totais[cod] = totais.get(cod, 0) + 1
                existe = db.query(EscalaDia).filter(EscalaDia.colaborador_id == col.id, EscalaDia.data == d).first()
                if existe:
                    if existe.origem != "manual":  # ajuste manual feito no sistema não é desfeito pela importação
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
    rel["feriados"] = {"criados": [], "ja_existiam": []}
    for fx in dados.get("feriados", []):
        dd = date.fromisoformat(fx["data"])
        ex = db.query(Feriado).filter(Feriado.data == dd).first()
        if ex:
            ex.tipo, ex.trabalha = "obrigatorio", True
            rel["feriados"]["ja_existiam"].append(f'{dd:%d/%m/%Y} {ex.nome}')
        else:
            db.add(Feriado(data=dd, nome=fx["nome"], tipo="obrigatorio", trabalha=True))
            rel["feriados"]["criados"].append(f'{dd:%d/%m/%Y} {fx["nome"]}')
    rel["intervalos"] = {"atualizados": [], "nao_encontrados": [], "ambiguos": []}
    if atualizar_cadastro:
        _aplicar_intervalos(dados.get("intervalos", []), todos, rel["intervalos"])
    rel["aprendizes"] = _fixos_aprendizes(db, cfg, todos, a_partir, _ultimo_dia(dados), atualizar_cadastro)
    if aplicar:
        db.commit()
    else:
        db.rollback()
    return rel


def _ultimo_dia(dados: dict) -> date:
    ult = date(2026, 12, 31)
    for linhas in dados["setores"].values():
        for ln in linhas:
            for iso in ln["dias"]:
                ult = max(ult, date.fromisoformat(iso))
    return ult


def _fixos_aprendizes(db: Session, cfg: dict, todos: list[Colaborador], a_partir: date, ate: date, atualizar_cadastro: bool) -> list[dict]:
    """Aprendiz (CIEE): escala fixa seg-sex, sáb/dom F, feriado FE, dia de treinamento TR. Não vem na planilha de cobertura,
    então é gerada aqui para o período importado. Ajustes manuais (origem 'manual', ex.: o dia de TR) ficam como estão."""
    feriados = {f.data for f in db.query(Feriado).filter(Feriado.data >= a_partir, Feriado.data <= ate, Feriado.tipo == "obrigatorio")}
    out = []
    for c in todos:
        if c.equipe not in EQUIPES_ESCALA or not eh_aprendiz(c, cfg):
            continue
        if atualizar_cadastro:
            c.escala_tipo = "5x2"
        n, d = 0, a_partir
        while d <= ate:
            cod = codigo_fixo_aprendiz(c, d, cfg, d in feriados)
            r = db.query(EscalaDia).filter(EscalaDia.colaborador_id == c.id, EscalaDia.data == d).first()
            if r is None:
                db.add(EscalaDia(colaborador_id=c.id, data=d, codigo=cod, origem="planilha"))
                n += 1
            elif r.origem != "manual" and r.status == "publicada":
                if r.codigo != cod:
                    n += 1
                r.codigo, r.origem = cod, "planilha"
            d += timedelta(days=1)
        out.append({"nome": c.nome, "equipe": c.equipe, "dias": n})
    return out


def conferir(db: Session, a_partir: date, dados: dict | None = None, arquivo: Path | None = None) -> dict:
    """Compara a planilha com o que o sistema mostra hoje (escala + férias/atestado/folgas aprovadas por cima).
    Devolve só as diferenças, com a causa provável de cada uma."""
    if dados is None:
        dados = json.loads((arquivo or ARQUIVO_PADRAO).read_text(encoding="utf-8"))
    todos = db.query(Colaborador).filter(Colaborador.status == "ativo").all()
    cfg = get_config(db)
    cat = lambda c: "T" if c in TRABALHA or c == "TR" else ("FÉR" if c in ("FÉR", "AT") else "F")  # noqa: E731
    difs, pessoas, ok = [], [], 0
    for equipe, linhas in dados["setores"].items():
        for ln in linhas:
            col, alvos, cad = _achar(db, ln["nome"], equipe, dados["cadastro"], todos)
            if col is None:
                pessoas.append({"planilha": ln["nome"], "sistema": None, "motivo": "não encontrada no cadastro" if not alvos else "nome ambíguo: " + ", ".join(a.nome for a in alvos)})
                continue
            cargo = norm((cad or {}).get("cargo") or "")
            if col.role in ("admin", "supervisor") or any(x in cargo for x in CARGOS_LIDERANCA) or "aprendiz" in cargo or eh_aprendiz(col, cfg):
                continue
            iso_ate = max(ln["dias"]) if ln["dias"] else a_partir.isoformat()
            g = carregar_grade(db, [col], a_partir, date.fromisoformat(iso_ate))
            linhas_db = {r.data: r for r in db.query(EscalaDia).filter(EscalaDia.colaborador_id == col.id, EscalaDia.data >= a_partir)}
            n_dif = 0
            for iso, cod in sorted(ln["dias"].items()):
                d = date.fromisoformat(iso)
                if d < a_partir:
                    continue
                vis = g.get((col.id, d))
                if vis is not None and cat(vis) == cat(cod):
                    ok += 1
                    continue
                r = linhas_db.get(d)
                if r is not None and r.origem == "manual":
                    motivo = "ajuste manual no sistema"
                elif r is None:
                    motivo = "sem registro da escala no sistema (importe de novo)"
                elif r.codigo != cod:
                    motivo = f"escala do sistema diz {r.codigo} (origem {r.origem})"
                else:
                    motivo = "coberto por férias/atestado/folga solicitada"
                n_dif += 1
                difs.append({"pessoa": col.nome, "equipe": col.equipe, "data": iso, "planilha": cod, "sistema": vis, "motivo": motivo})
            pessoas.append({"planilha": ln["nome"], "sistema": col.nome, "diferencas": n_dif})
    return {"a_partir": a_partir.isoformat(), "iguais": ok, "diferencas": difs, "pessoas": pessoas}


def imprimir(r: dict) -> None:
    """Relatório legível da importação (simulação ou aplicada)."""
    print(f"\nImportação a partir de {date.fromisoformat(r['a_partir']):%d/%m/%Y} — {'APLICADA' if r['aplicado'] else 'simulação'}")
    print(f"  Pessoas casadas: {len(r['pessoas'])}")
    for p in r["pessoas"]:
        cods = " ".join(f"{k}:{v}" for k, v in sorted(p["codigos"].items()))
        print(f"    - {p['sistema']:<34} {p['equipe']:<11} {cods}")
    print("  Totais por código: " + "  ".join(f"{k}:{v}" for k, v in sorted(r["totais"].items())))
    if r["nao_encontradas"]:
        print("  NÃO ENCONTRADAS no cadastro (ajustar o nome/cadastro e rodar de novo): " + ", ".join(n["planilha"] for n in r["nao_encontradas"]))
    if r["ignoradas"]:
        print("  Ignoradas (liderança/aprendiz): " + ", ".join(n["nome"] for n in r["ignoradas"]))
    for a in r.get("aprendizes", []):
        print(f"  Aprendiz (escala fixa seg–sex, sáb/dom F, TR = treinamento): {a['nome']} ({a['equipe']}) — {a['dias']} dia(s) gravados")
    if r["removidos"]:
        print(f"  Removidos da importação anterior ({len(r['removidos'])}):")
        for x in r["removidos"]:
            print("    - " + x)
    for a in r["avisos"]:
        print("  • " + a)
    fer = r.get("feriados") or {}
    print(f"  Feriados: {len(fer.get('criados', []))} novos, {len(fer.get('ja_existiam', []))} já cadastrados")
    iv = r.get("intervalos") or {}
    print(f"  Intervalos (almoço): {len(iv.get('atualizados', []))} atualizados" + (f"; não encontrados: {', '.join(iv['nao_encontrados'])}" if iv.get("nao_encontrados") else "") + (f"; ambíguos: {'; '.join(iv['ambiguos'])}" if iv.get("ambiguos") else ""))


if __name__ == "__main__":
    from app.db.session import Base, SessionLocal, engine
    import app.escala5x2.models  # noqa: F401  (registra as tabelas)

    ap = argparse.ArgumentParser()
    ap.add_argument("--a-partir", default="2026-12-14")
    ap.add_argument("--arquivo", type=Path, default=None, help="JSON gerado pelo extrair_planilha (padrão: backend/data/escala_5x2.json)")
    ap.add_argument("--aplicar", action="store_true")
    ap.add_argument("--atualizar-cadastro", action="store_true")
    ap.add_argument("--incluir-liderancas", action="store_true")
    ap.add_argument("--conferir", action="store_true", help="compara a planilha com o sistema e lista as diferenças (não grava)")
    ap.add_argument("--xlsx", type=Path, default=None, help="usa direto a planilha .xlsx (precisa de openpyxl) em vez do JSON")
    ap.add_argument("--json", action="store_true", help="mostra o relatório bruto em JSON")
    a = ap.parse_args()
    Base.metadata.create_all(bind=engine)
    s = SessionLocal()
    try:
        dados = None
        if a.xlsx:
            from app.escala5x2.extrair_planilha import extrair
            dados = extrair(a.xlsx)
        if a.conferir:
            c = conferir(s, date.fromisoformat(a.a_partir), dados, a.arquivo)
            print(f"Conferência a partir de {a.a_partir}: {c['iguais']} dias iguais, {len(c['diferencas'])} diferença(s)")
            for p in c["pessoas"]:
                if p.get("sistema") is None:
                    print(f"  ? {p['planilha']}: {p['motivo']}")
            for x in c["diferencas"]:
                print(f"  {x['pessoa'][:24]:<24} {x['data']}  planilha={x['planilha']:<4} sistema={x['sistema']}  -> {x['motivo']}")
            raise SystemExit(0)
        r = importar(s, date.fromisoformat(a.a_partir), a.aplicar, a.atualizar_cadastro, a.incluir_liderancas, a.arquivo, dados)
    finally:
        s.close()
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        imprimir(r)
    print("\n>>> GRAVADO no banco." if a.aplicar else "\n>>> SIMULAÇÃO: nada foi gravado. Rode de novo com --aplicar.")
