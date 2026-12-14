"""Lê a planilha "Nova Escala 5X2 Suporte N1 e N2" (.xlsx) e gera o JSON que o importador grava no banco.

Uso (precisa de openpyxl:  pip install openpyxl):
    python -m app.escala5x2.extrair_planilha caminho/da/planilha.xlsx
        → grava backend/data/escala_5x2.json (ou use --saida outro.json)

O que é lido:
  • abas "Escala N1 5x2 <mês>" e "Escala N2 5x2 <mês>"  → código de cada dia por pessoa (T, F, FC, FS, FÉR, P, FE)
  • aba "Horários N1, N2 e Mon. Intra"                    → horário de almoço de cada pessoa
  • aba "Cadastro Horários e Folgas"                      → cargo/horário (usado para casar nomes)
  • aba "Parâmetros" (tabela 3. FERIADOS)                 → feriados; "Ponto facultativo" é ignorado
O Monitoramento 12x36 NÃO é lido."""
from __future__ import annotations

import argparse
import json
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

SAIDA_PADRAO = Path(__file__).resolve().parents[2] / "data" / "escala_5x2.json"


def _hhmm(v) -> str | None:
    if isinstance(v, time):
        return v.strftime("%H:%M")
    if isinstance(v, timedelta):
        m = int(v.total_seconds() // 60)
        return f"{m // 60:02d}:{m % 60:02d}"
    return None


def _aba_escala(ws, equipe: str) -> list[dict]:
    datas = {}
    c = 5
    while isinstance(ws.cell(5, c).value, datetime):
        datas[c] = ws.cell(5, c).value.date()
        c += 1
    pessoas = []
    r = 8
    while ws.cell(r, 1).value and ws.cell(r, 2).value and isinstance(ws.cell(r, 3).value, (time, timedelta)):
        dias = {}
        for col, d in datas.items():
            v = ws.cell(r, col).value
            if isinstance(v, str) and v.strip():
                dias[d.isoformat()] = v.strip().upper().replace("FER", "FÉR") if v.strip().upper() == "FER" else v.strip()
        periodo = str(ws.cell(r, 2).value).strip()
        if periodo.lower().startswith("madu"):  # erro de digitação comum na planilha ("Madurgada")
            periodo = "Madrugada"
        pessoas.append({"nome": str(ws.cell(r, 1).value).strip(), "periodo": periodo,
                        "entrada": _hhmm(ws.cell(r, 3).value), "saida": _hhmm(ws.cell(r, 4).value), "dias": dias})
        r += 1
    return pessoas


def extrair(xlsx: Path) -> dict:
    import openpyxl

    wb = openpyxl.load_workbook(xlsx, data_only=True)
    setores: dict[str, dict[str, dict]] = {"Suporte N1": {}, "Suporte N2": {}}
    abas = []
    for ws in wb:
        m = re.match(r"^Escala (N1|N2) 5x2 ", ws.title)
        if m and "Monit" not in ws.title:
            abas.append((ws.cell(5, 5).value, ws, f"Suporte {m.group(1)}"))
    for _, ws, equipe in sorted(abas, key=lambda x: (x[0] or datetime.max)):
        for p in _aba_escala(ws, equipe):
            alvo = setores[equipe].setdefault(p["nome"], {**p, "dias": {}})
            alvo["periodo"], alvo["entrada"], alvo["saida"] = p["periodo"], p["entrada"], p["saida"]
            alvo["dias"].update(p["dias"])  # a aba do mês mais novo vale em caso de sobreposição

    # horário de almoço
    intervalos, sec = [], None
    if "Horários N1, N2 e Mon. Intra" in wb.sheetnames:
        ws = wb["Horários N1, N2 e Mon. Intra"]
        for r in range(1, ws.max_row + 1):
            b, nome = ws.cell(r, 2).value, ws.cell(r, 3).value
            if b and nome == "Colaborador":
                sec = str(b)
                continue
            if not nome or nome == "Em atendimento" or sec is None:
                continue
            if sec.upper().startswith(("N2 MONIT", "CENTRAL")):
                continue
            ini, fim = _hhmm(ws.cell(r, 6).value), _hhmm(ws.cell(r, 7).value)
            if ini and fim:
                intervalos.append({"nome": str(nome).strip(), "secao": "LIDERANCAS" if sec.upper().startswith("LIDER") else ("Suporte N1" if "N1" in sec else "Suporte N2"),
                                   "inicio": ini, "fim": fim})

    # cadastro
    cadastro = []
    if "Cadastro Horários e Folgas" in wb.sheetnames:
        ws = wb["Cadastro Horários e Folgas"]
        for r in range(5, ws.max_row + 1):
            if ws.cell(r, 2).value:
                cadastro.append({"nome": str(ws.cell(r, 2).value).strip(), "depto": ws.cell(r, 3).value, "cargo": ws.cell(r, 4).value,
                                 "entrada": _hhmm(ws.cell(r, 5).value), "saida": _hhmm(ws.cell(r, 6).value), "almoco": _hhmm(ws.cell(r, 7).value),
                                 "folga1": ws.cell(r, 8).value, "folga2": ws.cell(r, 9).value, "obs": ws.cell(r, 10).value})

    # feriados (tabela 3 da aba Parâmetros); ponto facultativo não conta
    feriados, facultativos = [], []
    if "Parâmetros" in wb.sheetnames:
        ws = wb["Parâmetros"]
        for r in range(1, ws.max_row + 1):
            d, tipo = ws.cell(r, 3).value, ws.cell(r, 4).value
            if isinstance(d, datetime) and isinstance(tipo, str):
                if tipo.lower().startswith("ponto"):
                    facultativos.append(d.date().isoformat())
                elif tipo.lower().startswith("feriado"):
                    feriados.append({"data": d.date().isoformat(), "nome": str(ws.cell(r, 1).value or tipo).strip()})

    return {"fonte": f"{xlsx.name} (extraído em {date.today():%d/%m/%Y})",
            "setores": {k: list(v.values()) for k, v in setores.items()},
            "cadastro": cadastro, "intervalos": intervalos, "feriados": feriados, "feriados_facultativos_ignorados": facultativos}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("xlsx", type=Path)
    ap.add_argument("--saida", type=Path, default=SAIDA_PADRAO)
    a = ap.parse_args()
    dados = extrair(a.xlsx)
    a.saida.parent.mkdir(parents=True, exist_ok=True)
    a.saida.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    for eq, ps in dados["setores"].items():
        datas = sorted({d for p in ps for d in p["dias"]})
        print(f"{eq}: {len(ps)} pessoas, dias {datas[0]} a {datas[-1]}" if datas else f"{eq}: vazio")
    print(f"almoços: {len(dados['intervalos'])} · feriados: {len(dados['feriados'])} · facultativos ignorados: {len(dados['feriados_facultativos_ignorados'])}")
    print(f"gravado em {a.saida}")


if __name__ == "__main__":
    main()
