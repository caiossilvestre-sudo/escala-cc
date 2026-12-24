"""Importação dos relatórios do IXC para a Análise de O.S.

Dois arquivos, baixados à mão por quem tem acesso ao IXC:
  1. PDF "Detalhado" (Relatórios O.S. › Ordens de serviço): textos do atendente e do técnico.
  2. Lista de O.S. exportada (CSV ou XLSX) com ID, Status e Diagnóstico.
  3. Lista de Atendimentos (CSV ou XLSX) com Cliente, Assunto, Criado em e Usuário: quem abriu.

Os arquivos são lidos SÓ NA MEMÓRIA e descartados ao fim do pedido: nada aqui
grava arquivo, nem conteúdo em log. Só preenche campo vazio; o que a equipe já
escreveu nunca é trocado.
"""
import csv
import io
import re
from collections import Counter
from datetime import date, datetime

from app.ferramentas.analise_os import hoje, plano

MAX_BYTES, MAX_PAGINAS = 8 * 1024 * 1024, 1500
_EVENTO = re.compile(r"^(\d{4})-(\d\d)-(\d\d) \d\d:\d\d:\d\d\s+(\S.*)$")
_TECNICO = re.compile(r"^(?:T[ée]cnico|Colaborador):\s*(?:\d+\s*-\s*)?(.*)$", re.I)
_NR = re.compile(r"\bNr\.? ?OS:\s*(\d+)", re.I)
_CABECALHO = re.compile(r"^Nr\.? ?OS:\s*\d+\s.*Cliente:", re.I)
_PAGINA = re.compile(r"^P[áa]gina:? *\d+( *(de|/) *\d+)?$", re.I)


class ArquivoInvalido(ValueError):
    pass


# ---------------------------------------------------------------------- PDF

def _linhas(doc) -> list[tuple[str, bool]]:
    """[(texto, negrito)] na ordem de leitura; None separa parágrafos com linha em branco."""
    paginas = []
    for pg in doc:
        trechos = []
        for bloco in pg.get_text("dict")["blocks"]:
            for ln in bloco.get("lines", []):
                for s in ln["spans"]:
                    if s["text"].strip():
                        trechos.append((s["origin"][1], s["bbox"][0], s["text"].strip(), bool(s["flags"] & 16) or "bold" in s["font"].lower(), s["size"]))
        trechos.sort(key=lambda t: (t[0], t[1]))
        linhas = []  # [y, [trechos]]
        for t in trechos:
            if linhas and abs(t[0] - linhas[-1][0]) <= 2:
                linhas[-1][1].append(t)
            else:
                linhas.append([t[0], [t]])
        paginas.append([(y, " ".join(x[2] for x in sorted(ts, key=lambda x: x[1])), min(ts, key=lambda x: x[1])[3], ts[0][4]) for y, ts in linhas])
    # cabeçalho e rodapé: mesmo texto na mesma altura em todas as páginas
    def marca(y, txt):
        return round(y), re.sub(r"\d+", "#", txt)
    vezes = Counter(m for p in paginas for m in {marca(y, t) for y, t, _, _ in p})
    fixas = {m for m, n in vezes.items() if len(paginas) >= 3 and n == len(paginas)}
    saida = []
    for p in paginas:
        antes = None
        for y, txt, negrito, tam in p:
            if marca(y, txt) in fixas and not _NR.search(txt) and not _EVENTO.match(txt) or _PAGINA.match(txt):
                continue
            if antes is not None and y - antes > tam * 1.9:
                saida.append(("", False))
            saida.append((txt, negrito))
            antes = y
    return saida


def _campo(txt: str, nome: str, proximo: str) -> str | None:
    m = re.search(rf"{nome}:\s*(.*?)\s*(?:{proximo}|$)", txt, re.I)
    return (m[1].strip() or None) if m else None


def _texto_abertura(linhas: list[str]) -> str | None:
    """Tira o preâmbulo do processo e deixa a partir da mensagem do atendente."""
    t = "\n".join(linhas).strip()
    m = re.search(r"^\s*Mensagem do cliente:\s*", t, re.I | re.M)
    if m and m.start() < 600:
        t = t[m.end():].strip()
    return t[:8000] or None


def ler_pdf(dados: bytes) -> dict:
    """{"os": {id: ficha}, "blocos": n, "problemas": [...]}"""
    import pymupdf
    try:
        doc = pymupdf.open(stream=dados, filetype="pdf")
    except Exception:
        raise ArquivoInvalido("não consegui abrir este PDF.") from None
    with doc:
        if doc.needs_pass:
            raise ArquivoInvalido("o PDF tem senha.")
        if doc.page_count > MAX_PAGINAS:
            raise ArquivoInvalido("o PDF é grande demais. Gere com menos dias.")
        linhas = _linhas(doc)
    if not any(t for t, _ in linhas):
        raise ArquivoInvalido("o PDF não tem texto (parece imagem).")
    blocos = sum(bool(_CABECALHO.match(t)) for t, _ in linhas)
    if not blocos:
        raise ArquivoInvalido('não encontrei "Nr. OS". Use o botão Detalhado do relatório de ordens de serviço.')
    # os títulos do relatório são em negrito: um texto colado parecido com título não engana
    usa_negrito = any(n and _EVENTO.match(t) for t, n in linhas)
    fichas, repetidas, tecnico, atual, evento = [], [], None, None, None
    for txt, negrito in linhas:
        titulo = negrito or not usa_negrito
        nr = _NR.search(txt) if titulo else None
        if nr:
            atual = {"os_id": nr[1], "cliente": _campo(txt, "Cliente", r"Assunto:|Protocolo:|Status:"), "eventos": [], "tecnico": tecnico}
            s = re.search(r"Status:\s*([A-Za-zÀ-ú]+)", txt)
            atual["status"] = plano(s[1]) if s else ""
            fichas.append(atual)
            evento = None
            continue
        if titulo and _TECNICO.match(txt):
            tecnico, atual, evento = _TECNICO.match(txt)[1].strip() or None, None, None
            continue
        if not atual:
            continue
        ev = _EVENTO.match(txt) if titulo else None
        if ev:
            try:
                quando = date(int(ev[1]), int(ev[2]), int(ev[3]))
            except ValueError:
                quando = None
            evento = {"tipo": plano(ev[4]), "dia": quando, "linhas": []}
            atual["eventos"].append(evento)
        elif evento is not None:
            evento["linhas"].append(txt)
    oss, problemas = {}, []
    for f in fichas:
        ini = next((e for e in f["eventos"] if e["tipo"].startswith("ABERTURA")), None)
        fim = next((e for e in reversed(f["eventos"]) if e["tipo"].startswith("FECHAMENTO")), None)
        final = f["status"].startswith("F")
        d = {"cliente": f["cliente"], "finalizada": final, "abertura_desc": _texto_abertura(ini["linhas"]) if ini else None,
             "tec_desc": None, "tec_por": None, "baixada_em": None}
        if final and fim:
            d.update(tec_desc="\n".join(fim["linhas"]).strip()[:8000] or None, tec_por=(f["tecnico"] or "")[:120] or None, baixada_em=fim["dia"])
        if not f["eventos"]:
            problemas.append({"os_id": f["os_id"], "motivo": "Sem nenhuma mensagem no PDF."})
        elif final and not d["tec_desc"]:
            problemas.append({"os_id": f["os_id"], "motivo": "Finalizada, mas sem o texto do técnico no PDF."})
        if f["os_id"] in oss:
            repetidas.append(f["os_id"])
            d = {k: oss[f["os_id"]].get(k) or v for k, v in d.items()}
        oss[f["os_id"]] = d
    if len(fichas) != blocos:
        problemas.append({"os_id": None, "motivo": f"O PDF tem {blocos} O.S., mas só consegui ler {len(fichas)}."})
    return {"os": oss, "blocos": len(fichas) - len(repetidas), "problemas": problemas}


# ------------------------------------------------------------ lista (planilha)

def _linhas_planilha(dados: bytes) -> list[list]:
    if dados[:4] == b"PK\x03\x04":
        import openpyxl
        try:
            wb = openpyxl.load_workbook(io.BytesIO(dados), read_only=True, data_only=True)
            return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
        except Exception:
            raise ArquivoInvalido("não consegui abrir esta planilha.") from None
    if dados[:4] == b"\xd0\xcf\x11\xe0":
        raise ArquivoInvalido("formato .xls antigo. Abra no Excel e salve como .xlsx ou CSV.")
    try:
        t = dados.decode("utf-16" if dados[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        t = dados.decode("cp1252", errors="replace")
    topo = "\n".join(t.splitlines()[:5])
    sep = max(";\t,", key=topo.count)
    return list(csv.reader(io.StringIO(t, newline=""), delimiter=sep))


def _dia(v) -> date | None:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    m = re.match(r"\s*(?:(\d{4})-(\d\d)-(\d\d)|(\d\d)/(\d\d)/(\d{4}))", str(v or ""))
    try:
        return None if not m else date(int(m[1]), int(m[2]), int(m[3])) if m[1] else date(int(m[6]), int(m[5]), int(m[4]))
    except ValueError:
        return None


def _ler_atendimentos(nomes: list[str], linhas: list[list]) -> dict:
    """O relatório de O.S. diz "Usuário Padrão" em quem abriu; o nome real está no atendimento."""
    c = {k: nomes.index(k) for k in ("ID", "CLIENTE", "ASSUNTO", "CRIADO EM", "USUARIO")}
    r = []
    for ln in linhas:
        v = {k: (ln[i] if i < len(ln) and ln[i] is not None else "") for k, i in c.items()}
        quem = str(v["USUARIO"]).strip()[:120]
        if quem and not plano(quem).startswith("USUARIO PADRAO"):
            r.append({"id": re.sub(r"\.0$", "", str(v["ID"]).strip()), "cliente": plano(v["CLIENTE"]), "assunto": plano(v["ASSUNTO"]), "dia": _dia(v["CRIADO EM"]), "quem": quem})
    if not r:
        raise ArquivoInvalido("não encontrei nenhum atendimento com usuário.")
    return {"os": {}, "atendimentos": r, "problemas": []}


def quem_abriu(o, id_atendimento: str | None, por_id: dict, por_cliente: dict) -> str | None:
    """Pelo ID do atendimento; sem ele, mesmo cliente e mesmo dia de abertura, sem dúvida entre pessoas."""
    if id_atendimento and id_atendimento in por_id:
        return por_id[id_atendimento]["quem"]
    achados = [a for a in por_cliente.get(plano(o.cliente), []) if a["dia"] and a["dia"] == o.data_abertura]
    iguais = [a for a in achados if a["assunto"] == plano(o.nomenclatura)] or achados
    nomes = {a["quem"] for a in iguais}
    return nomes.pop() if len(nomes) == 1 else None


def ler_lista(dados: bytes) -> dict:
    linhas = _linhas_planilha(dados)
    for i, cab in enumerate(linhas[:15]):
        nomes = [plano(c) for c in cab]
        if {"ID", "CLIENTE", "ASSUNTO", "CRIADO EM", "USUARIO"} <= set(nomes):
            return _ler_atendimentos(nomes, linhas[i + 1:])
    for i, cab in enumerate(linhas[:15]):
        nomes = [plano(c) for c in cab]
        if "ID" in nomes and "DIAGNOSTICO" in nomes:
            break
    else:
        raise ArquivoInvalido("não encontrei as colunas ID e Diagnóstico.")

    def col(*opcoes):
        return next((nomes.index(o) for o in opcoes if o in nomes), None)
    c_id, c_diag, c_st, c_col, c_cli, c_fim = col("ID"), col("DIAGNOSTICO"), col("STATUS"), col("COLABORADOR"), col("CLIENTE"), col("FECHAMENTO", "DATA FECHAMENTO", "DATA DE FECHAMENTO", "FINALIZACAO")
    c_at = col("ID ATENDIMENTO")
    oss, problemas = {}, []
    for ln in linhas[i + 1:]:
        def v(c):
            return str(ln[c]).strip() if c is not None and c < len(ln) and ln[c] is not None else ""
        os_id = re.sub(r"\.0$", "", v(c_id))
        if not os_id.isdigit():
            continue
        final = c_st is None or plano(v(c_st)).startswith("F")
        d = {"cliente": v(c_cli) or None, "finalizada": final, "atendimento": v(c_at) or None, "tec_diag": None, "tec_por": None, "baixada_em": None}
        if final:
            d.update(tec_diag=v(c_diag)[:200] or None, tec_por=v(c_col)[:120] or None, baixada_em=_dia(ln[c_fim]) if c_fim is not None and c_fim < len(ln) else None)
            if not d["tec_diag"]:
                problemas.append({"os_id": os_id, "motivo": "Finalizada sem diagnóstico no IXC."})
        oss[os_id] = d
    if not oss:
        raise ArquivoInvalido("não encontrei nenhuma O.S. nesta lista.")
    return {"os": oss, "problemas": problemas}


# ------------------------------------------------------------------ conferência

def mesmo_cliente(a: str | None, b: str | None) -> bool:
    """A agenda é digitada à mão: aceita nome abreviado, recusa pessoa diferente."""
    pa, pb = ([p for p in re.split(r"[^A-Z0-9]+", plano(x)) if len(p) > 2 and p not in ("DOS", "DAS")] for x in (a, b))
    if not pa or not pb:
        return True
    return pa[0] == pb[0] or len(set(pa) & set(pb)) >= 2


CAMPOS = ("abertura_por", "abertura_desc", "tec_desc", "tec_por", "tec_diag")


def juntar(leituras: list[dict]) -> dict:
    """Une PDF e lista pelo número da O.S.; o PDF manda nos campos que os dois têm."""
    r = {}
    for le in leituras:
        for os_id, d in le["os"].items():
            alvo = r.setdefault(os_id, {"clientes": []})
            if d.get("cliente"):
                alvo["clientes"].append(d["cliente"])
            for k in (*CAMPOS, "baixada_em", "atendimento"):
                if d.get(k) and not alvo.get(k):
                    alvo[k] = d[k]
            alvo["finalizada"] = alvo.get("finalizada") or d["finalizada"]
    return r


def aplicar(o, d: dict) -> dict:
    """Preenche em `o` só o que está vazio. {"novos": [...], "mantidos": [...]}"""
    novos, mantidos = [], []
    for k in CAMPOS:
        if not d.get(k) or (k == "tec_por" and not (d.get("tec_desc") or d.get("tec_diag") or o.tec_desc or o.tec_diag)):
            continue
        atual = getattr(o, k)
        if not atual:
            setattr(o, k, d[k])
            novos.append(k)
        elif plano(atual) != plano(d[k]) and k != "tec_por":
            mantidos.append(k)
    if d.get("finalizada") and (o.tec_desc or o.tec_diag):
        dia = d.get("baixada_em") or o.baixada_em or min(o.data_visita, hoje())
        if o.baixada_em != dia:
            o.baixada_em = dia
            novos.append("baixada_em")
    return {"novos": novos, "mantidos": mantidos}
