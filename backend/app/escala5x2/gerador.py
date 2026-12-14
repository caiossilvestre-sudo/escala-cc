"""Gerador automático da escala 5x2 (N1 / N2) a partir das regras do histórico de decisões.

Trabalha semana a semana (seg–dom). Em cada semana escolhe, para cada pessoa, quais dias folgar,
minimizando um custo: cobertura abaixo do mínimo pesa muito; sábado/domingo acima do exato pesa pouco;
rodízio de FDS, domingos das mulheres e máx. de dias seguidos entram como regras. Determinístico
para uma mesma semente. Sempre devolve também a lista de violações encontradas."""
from __future__ import annotations

import itertools
import random
from datetime import date, datetime, timedelta

from sqlalchemy.orm import Session

from app.db.models import Colaborador, Plantao, SolicitacaoFolga
from app.escala5x2.models import EscalaDia
from app.escala5x2.regras import (
    FOLGAS, TRABALHA, carregar_grade, codigo_fixo_aprendiz, eh_aprendiz, eh_mulher, feriados_set, fmt, get_config, inicio_semana, minimo,
    norm, periodo_de, pessoas_da_escala, tipo_dia, _rotulo_dia,
)

FIXOS_NAO_GERADOS = {"FÉR", "AT", "FS"}  # vêm de outras tabelas (férias, atestados, folga sindicato)


def _d(i: date, k: int) -> date:
    return i + timedelta(days=k)


def gerar(db: Session, equipe: str, ini: date, fim: date, seed: int = 7, restarts: int = 14) -> dict:
    cfg = get_config(db)
    max_seq, k_base = cfg["max_dias_seguidos"], cfg["folgas_por_semana"]
    pessoas = pessoas_da_escala(db, equipe, cfg)
    todos = pessoas_da_escala(db, equipe, cfg, incluir_fixos=True)
    fixos = [p for p in todos if p not in pessoas]
    ini0 = inicio_semana(ini)
    semanas = (inicio_semana(fim) - ini0).days // 7 + 1
    fim0 = _d(ini0, semanas * 7 - 1)
    base = carregar_grade(db, todos, _d(ini0, -21), fim0)
    feriados = feriados_set(db, _d(ini0, -21), _d(fim0, 10))
    rng = random.Random(seed)

    # códigos manuais/derivados que ficam fixos dentro do período; o resto é gerado de novo
    manuais = {(r.colaborador_id, r.data) for r in db.query(EscalaDia).filter(EscalaDia.origem == "manual", EscalaDia.data >= ini0, EscalaDia.data <= fim0)}
    g: dict = {}
    for (cid, d), cod in base.items():
        if d < ini or cod in FIXOS_NAO_GERADOS or (cid, d) in manuais:
            g[(cid, d)] = cod
        elif cod in ("FC", "F") and d >= ini:
            pass  # folga gerada antes: regenerada
    # FC vindo de solicitação aprovada continua fixo
    for s in db.query(SolicitacaoFolga).filter(SolicitacaoFolga.status == "aprovada", SolicitacaoFolga.data_solicitada >= ini, SolicitacaoFolga.data_solicitada <= fim0):
        if any(p.id == s.colaborador_id for p in todos):
            g[(s.colaborador_id, s.data_solicitada)] = "FS" if s.tipo == "folga_sindicato" else "FC"

    for nome_fx, datas_fx in (cfg.get("folgas_fixas") or {}).items():
        for p in pessoas:
            if norm(p.nome).startswith(norm(nome_fx)):
                for iso in datas_fx:
                    dfx = date.fromisoformat(iso)
                    if ini <= dfx <= fim0 and (p.id, dfx) not in g:
                        g[(p.id, dfx)] = "F"

    corte_fc = date.fromisoformat(cfg.get("fc_ate_plantao") or "2026-12-13")
    fixos_fer = [norm(x) for x in cfg.get("fixos_trabalham_feriado", [])]

    st = {}
    for p in pessoas:
        seq = 0
        for k in range(1, 15):
            if g.get((p.id, _d(ini0, -k)), base.get((p.id, _d(ini0, -k)))) in TRABALHA:
                seq += 1
            else:
                break
        ult_dom = None
        for k in range(1, 8):
            d = _d(ini0, -k)
            if d.weekday() == 6:
                ult_dom = base.get((p.id, d)) in TRABALHA if (p.id, d) in base else True
        st[p.id] = {"seq": seq, "fds": {}, "dom": 0, "sab": 0, "fer": 0, "debitos": [], "desvio": 0, "ult_dom_trab": True if ult_dom is None else ult_dom}
        for (cid, d), cod in base.items():
            if cid == p.id and d < ini0 and d.weekday() == 5 and cod in FOLGAS and base.get((cid, _d(d, 1))) in FOLGAS:
                st[p.id]["fds"][(d.year, d.month)] = True
            if cid == p.id and d < ini0 and d >= _d(ini0, -56) and cod in TRABALHA:
                if d.weekday() == 6:
                    st[p.id]["dom"] += 1
                if d.weekday() == 5:
                    st[p.id]["sab"] += 1

    por_periodo = {per: [p for p in pessoas if periodo_de(p) == per] for per in ("Matutino", "Vespertino")}

    # --- planejamento do fim de semana completo: cada pessoa recebe, em cada mês, UM fim de semana (sáb+dom) de folga.
    # Isso é decidido antes de montar as semanas, porque com equipes pequenas (ex.: 3 no matutino) o ajuste semana a semana não acha sozinho.
    sabados = [(_d(ini0, w * 7 + 5), _d(ini0, w * 7 + 6)) for w in range(semanas) if _d(ini0, w * 7 + 5) >= ini]
    for per, grupo in por_periodo.items():
        if not grupo or not sabados:
            continue
        por_mes: dict[tuple, list] = {}
        for sab, dom in sabados:
            por_mes.setdefault((sab.year, sab.month), []).append((sab, dom))
        for mes, fins in por_mes.items():
            occ_sab = {sab: 0 for sab, _ in fins}
            occ_dom = {sab: 0 for sab, _ in fins}
            mulheres_g = [x for x in grupo if eh_mulher(x, cfg)]

            def dom_de_folga(x, dom):  # domingo sim, domingo não: este é um domingo de folga dela?
                idx_dom = (dom - _d(ini0, 6)).days // 7
                return idx_dom % 2 == (0 if st[x.id]["ult_dom_trab"] else 1)

            for sab, dom in fins:
                occ_dom[sab] = sum(1 for x in mulheres_g if dom_de_folga(x, dom) and base.get((x.id, dom)) not in ("FÉR", "AT"))
            pend = [p for p in grupo if not st[p.id]["fds"].get(mes)]
            rng.shuffle(pend)
            pend.sort(key=lambda p: 0 if eh_mulher(p, cfg) else 1)  # mulheres escolhem primeiro (o domingo precisa casar com o alternado)
            for p in pend:
                mulher = eh_mulher(p, cfg)
                ordem = list(fins)
                rot = rng.randrange(len(ordem))
                ordem = ordem[rot:] + ordem[:rot]
                for sab, dom in ordem:
                    if (p.id, sab) in g or (p.id, dom) in g or base.get((p.id, sab)) in ("FÉR", "AT") or base.get((p.id, dom)) in ("FÉR", "AT"):
                        continue
                    disp = [x for x in grupo if base.get((x.id, sab)) not in ("FÉR", "AT") and base.get((x.id, dom)) not in ("FÉR", "AT")]
                    ex_sab = minimo(cfg, equipe, per, sab, tipo_dia(sab, feriados), False)
                    ex_dom = minimo(cfg, equipe, per, dom, tipo_dia(dom, feriados), False)
                    ja_conta = mulher and dom_de_folga(p, dom)  # o domingo dela já estava contado como folga
                    if mulher and not ja_conta:
                        continue
                    if occ_sab[sab] >= len(disp) - ex_sab or occ_dom[sab] + (0 if ja_conta else 1) > len(disp) - ex_dom:
                        continue
                    g[(p.id, sab)] = g[(p.id, dom)] = "F"
                    occ_sab[sab] += 1
                    occ_dom[sab] += 0 if ja_conta else 1
                    st[p.id]["fds"][mes] = True
                    break

    for w in range(semanas):
        dias = [_d(ini0, w * 7 + k) for k in range(7)]
        tipos = [tipo_dia(d, feriados) for d in dias]
        # --- pessoas fixas (madrugada / jovem aprendiz): seg–sex T, sáb/dom F, feriado FE
        for p in fixos:
            apr = eh_aprendiz(p, cfg)
            for d, t in zip(dias, tipos):
                if (p.id, d) in g or d < ini:
                    continue
                if apr:
                    g[(p.id, d)] = codigo_fixo_aprendiz(p, d, cfg, t == "fer")
                    continue
                if t == "fer":
                    trab_fer = any(norm(p.nome).startswith(x) for x in fixos_fer)
                    g[(p.id, d)] = "T" if trab_fer else ("F" if d > corte_fc else "FE")
                else:
                    g[(p.id, d)] = "F" if d.weekday() >= 5 else "T"
        # --- feriados: quem trabalha (P) e quem fica de folga (FE)
        for d, t in zip(dias, tipos):
            if t != "fer" or d < ini:
                continue
            for per, grupo in por_periodo.items():
                livres = [p for p in grupo if (p.id, d) not in g]
                if not livres:
                    continue
                r = min(minimo(cfg, equipe, per, d, "fer", False), len(livres))
                livres.sort(key=lambda p: (st[p.id]["fer"], rng.random()))
                for i, p in enumerate(livres):
                    if i < r:
                        st[p.id]["fer"] += 1
                        if d <= corte_fc:  # regra antiga (até 13/12): plantão + FC em até 7 dias
                            g[(p.id, d)] = "P"
                            st[p.id]["debitos"].append({"ini": _d(d, 1), "fim": _d(d, 7)})
                        else:  # regra nova: trabalha como dia normal, sem P e sem FC
                            g[(p.id, d)] = "T"
                    else:
                        # feriado não trabalhado = F e conta como uma das 2 folgas da semana
                        g[(p.id, d)] = "F" if d > corte_fc else "FE"

        # --- candidatos de folga por pessoa
        info = {}
        for p in pessoas:
            fixos_sem = {d: g[(p.id, d)] for d in dias if (p.id, d) in g}
            ferias_dias = sum(1 for c in fixos_sem.values() if c in ("FÉR", "AT"))
            ja_folgas = sum(1 for c in fixos_sem.values() if c in ("FS", "FC", "F"))
            k = max(0, round(k_base * (7 - ferias_dias) / 7) - ja_folgas)
            livres = [d for d in dias if d not in fixos_sem and d >= ini]
            k = min(k, len(livres))
            deb = [x for x in st[p.id]["debitos"] if x["fim"] <= dias[-1] and x["ini"] <= dias[-1]]
            deb_exigidos = [x for x in deb if any(x["ini"] <= d <= x["fim"] for d in dias)]
            mulher = eh_mulher(p, cfg)
            cands = []
            uteis = {d for d, t in zip(dias, tipos) if t == "util"}
            ks = [k] + [x for x in (k - 1, k + 1) if 0 <= x <= len(livres)]  # semana com 1 ou 3 folgas é exceção, compensada nas outras (média de 2)
            comb_todas = [(kk, comb) for kk in ks for comb in itertools.combinations(livres, kk)]
            for kk, comb in comb_todas:
                off = set(comb)
                seq, pen = st[p.id]["seq"], 0
                dev = kk - k
                if dev:
                    pen += 150 + (400 if abs(st[p.id]["desvio"] + dev) > 1 else 0)
                pen += 40 * len(off & uteis)  # folga prioriza sáb, dom e feriado; dia de semana só se precisar
                for d in dias:
                    cod = fixos_sem.get(d)
                    trabalha = (cod in TRABALHA) if cod else (d not in off)
                    if trabalha:
                        seq += 1
                        if seq > max_seq:
                            pen += 3000
                    else:
                        seq = 0
                pen += 60 * max(0, seq - 3)
                dom = dias[6]
                if mulher and dom not in fixos_sem:
                    quer_folga = st[p.id]["ult_dom_trab"]
                    if quer_folga != (dom in off):
                        pen += 2500
                for x in deb_exigidos:
                    if x["fim"] <= dias[-1] and not any(x["ini"] <= d <= x["fim"] and d.weekday() < 5 and tipo_dia(d, feriados) != "fer" for d in off):
                        pen += 800
                s_off = dias[5] in off or fixos_sem.get(dias[5]) in FOLGAS
                d_off = dom in off or fixos_sem.get(dom) in FOLGAS
                if s_off and d_off:
                    ja_teve = st[p.id]["fds"].get((dias[5].year, dias[5].month))
                    ultimo_fds_do_mes = (dias[5] + timedelta(days=7)).month != dias[5].month
                    pen += 25 if ja_teve else (-250 if ultimo_fds_do_mes else -90) * (2.5 if mulher else 1)  # mulheres: domingo alternado, o FDS precisa casar com o domingo de folga
                elif (dias[5].month != (dias[5] + timedelta(days=7)).month) and not st[p.id]["fds"].get((dias[5].year, dias[5].month)):
                    pen += 120  # último fim de semana do mês e ainda sem FDS completo
                if dias[5] not in off and dias[5] not in fixos_sem:
                    pen += 4 * st[p.id]["sab"]
                if dom not in off and dom not in fixos_sem:
                    pen += 7 * st[p.id]["dom"]
                cands.append((pen, off, seq))
            if not cands:
                cands = [(0, set(), st[p.id]["seq"])]
            info[p.id] = {"cands": cands, "fixos": fixos_sem, "k": k}

        exatos = set((cfg.get("exatos") or {}).get(equipe, []))

        def custo_global(escolha: dict) -> float:
            total = 0.0
            n_fds = {per: 0 for per in por_periodo}
            for per, grupo in por_periodo.items():
                for d, t in zip(dias, tipos):
                    if d < ini or t == "fer":
                        continue
                    cont = 0
                    ferias_dia = False
                    for p in grupo:
                        cod = info[p.id]["fixos"].get(d)
                        if cod == "FÉR":
                            ferias_dia = True
                        trabalha = (cod in TRABALHA) if cod else (d not in escolha[p.id][1])
                        cont += 1 if trabalha else 0
                    mini = minimo(cfg, equipe, per, d, t, ferias_dia)
                    if cont < mini:
                        total += 1000 * (mini - cont)
                    elif t in ("sab", "dom") and cont > mini:
                        total += (400 if t in exatos else 12) * (cont - mini)
                for p in grupo:
                    off = escolha[p.id][1]
                    fx = info[p.id]["fixos"]
                    s_off = dias[5] in off or fx.get(dias[5]) in FOLGAS
                    d_off = dias[6] in off or fx.get(dias[6]) in FOLGAS
                    if s_off and d_off:
                        n_fds[per] += 1
            for per, n in n_fds.items():
                if por_periodo[per]:
                    total += 30 if n == 0 else 30 * max(0, n - 2)  # ideal: 1 ou 2 por período folgando o FDS inteiro
            return total

        melhor, melhor_custo = None, float("inf")
        for r in range(restarts):
            escolha = {}
            ordem = list(pessoas)
            rng.shuffle(ordem)
            for p in ordem:
                escolha[p.id] = min(info[p.id]["cands"], key=lambda c: c[0] + rng.random() * 5)
            for _ in range(8):
                mudou = False
                rng.shuffle(ordem)
                for p in ordem:
                    atual = escolha[p.id]
                    melhor_local, melhor_val = atual, custo_global(escolha) + atual[0]
                    for c in info[p.id]["cands"]:
                        escolha[p.id] = c
                        v = custo_global(escolha) + c[0]
                        if v < melhor_val - 1e-9:
                            melhor_local, melhor_val = c, v
                    escolha[p.id] = melhor_local
                    if melhor_local is not atual:
                        mudou = True
                if not mudou:
                    break
            total = custo_global(escolha) + sum(c[0] for c in escolha.values())
            if total < melhor_custo:
                melhor, melhor_custo = dict(escolha), total

        # --- grava a semana e atualiza o estado
        for p in pessoas:
            pen, off, seq_fim = melhor[p.id]
            st[p.id]["desvio"] += len(off) - info[p.id]["k"]
            fx = info[p.id]["fixos"]
            deb_abertos = [x for x in st[p.id]["debitos"] if any(x["ini"] <= d <= x["fim"] for d in dias)]
            fc_dia = None
            if deb_abertos:
                cand_fc = sorted(d for d in off if d.weekday() < 5 and tipo_dia(d, feriados) != "fer" and any(x["ini"] <= d <= x["fim"] for x in deb_abertos))
                fc_dia = cand_fc[0] if cand_fc else None
            for d in dias:
                if d < ini:
                    continue
                if (p.id, d) in g:
                    continue
                g[(p.id, d)] = ("FC" if d == fc_dia else "F") if d in off else "T"
            if fc_dia:
                st[p.id]["debitos"] = [x for x in st[p.id]["debitos"] if not (x in deb_abertos)]
            st[p.id]["debitos"] = [x for x in st[p.id]["debitos"] if x["fim"] >= dias[-1]]
            st[p.id]["seq"] = seq_fim
            sab_off = g.get((p.id, dias[5])) in FOLGAS
            dom_off = g.get((p.id, dias[6])) in FOLGAS
            if sab_off and dom_off:
                st[p.id]["fds"][(dias[5].year, dias[5].month)] = True
            if not sab_off:
                st[p.id]["sab"] += 1
            if not dom_off:
                st[p.id]["dom"] += 1
            st[p.id]["ult_dom_trab"] = not dom_off

    # recorte do resultado
    res_grade = {}
    for p in todos:
        res_grade[p.id] = {d.isoformat(): g.get((p.id, d), "T") for d in (_d(ini, k) for k in range((fim0 - ini).days + 1))}
    viol, stats = verificar(db, equipe, pessoas, g, ini, fim0, cfg, feriados)
    return {
        "equipe": equipe, "inicio": ini.isoformat(), "fim": fim0.isoformat(),
        "pessoas": [{"id": p.id, "nome": p.nome, "periodo": periodo_de(p), "fixo": p in fixos} for p in todos],
        "grade": res_grade, "violacoes": viol, "estatisticas": stats,
    }


def verificar(db, equipe, pessoas, g, ini, fim, cfg, feriados):
    viol, stats = [], []
    por_periodo = {per: [p for p in pessoas if periodo_de(p) == per] for per in ("Matutino", "Vespertino")}
    d = ini
    while d <= fim:
        t = tipo_dia(d, feriados)
        for per, grupo in por_periodo.items():
            if not grupo:
                continue
            cont = sum(1 for p in grupo if g.get((p.id, d)) in TRABALHA)
            ferias = any(g.get((p.id, d)) == "FÉR" for p in grupo)
            mini = minimo(cfg, equipe, per, d, t, ferias)
            if cont < mini:
                viol.append({"tipo": "cobertura", "gravidade": "alta", "data": d.isoformat(), "msg": f"{_rotulo_dia(d)}: {per} com {cont} (mínimo {mini})."})
            elif t in ("sab", "dom", "fer") and cont > mini:
                viol.append({"tipo": "excesso", "gravidade": "media" if t in set((cfg.get("exatos") or {}).get(equipe, [])) else "baixa", "data": d.isoformat(), "msg": f"{_rotulo_dia(d)}: {per} com {cont} (o previsto é {mini})."})
        d += timedelta(days=1)
    meses = {}
    for p in pessoas:
        seq = mx = 0
        d = ini
        dias_trab = dom_trab = sab_trab = 0
        while d <= fim:
            cod = g.get((p.id, d))
            if cod in TRABALHA:
                seq += 1
                dias_trab += 1
                dom_trab += d.weekday() == 6
                sab_trab += d.weekday() == 5
                if seq > cfg["max_dias_seguidos"]:
                    viol.append({"tipo": "seguidos", "gravidade": "alta", "data": d.isoformat(), "msg": f"{p.nome}: {seq} dias seguidos de trabalho até {_rotulo_dia(d)}."})
            else:
                seq = 0
            mx = max(mx, seq)
            if d.weekday() == 5 and cod in FOLGAS and g.get((p.id, d + timedelta(days=1))) in FOLGAS:
                meses.setdefault(p.id, set()).add((d.year, d.month))
            d += timedelta(days=1)
        stats.append({"nome": p.nome, "dias_trabalhados": dias_trab, "sabados": sab_trab, "domingos": dom_trab, "fds_completos": len(meses.get(p.id, set())), "maior_sequencia": mx})
        meses_periodo = {(x.year, x.month) for x in (ini + timedelta(days=k) for k in range((fim - ini).days + 1)) if x.weekday() == 5 and x + timedelta(days=1) <= fim}
        ja_inteiro = {m for m in meses_periodo if sum(1 for k in range((fim - ini).days + 1) if (ini + timedelta(days=k)).month == m[1] and (ini + timedelta(days=k)).year == m[0]) >= 28}
        for m in sorted(ja_inteiro - meses.get(p.id, set())):
            viol.append({"tipo": "fds", "gravidade": "media", "data": date(m[0], m[1], 1).isoformat(), "msg": f"{p.nome}: sem FDS completo de folga em {m[1]:02d}/{m[0]}."})
        # exatamente 2 folgas por semana (seg–dom), exceto semanas com férias/atestado
        sem = inicio_semana(ini)
        if sem < ini:
            sem += timedelta(days=7)
        while sem + timedelta(days=6) <= fim:
            cods = [g.get((p.id, sem + timedelta(days=k))) for k in range(7)]
            if not any(c in ("FÉR", "AT") for c in cods) and all(c is not None for c in cods):
                n_f = sum(1 for c in cods if c in ("F", "FC", "FS", "FE"))
                if n_f != cfg["folgas_por_semana"]:
                    viol.append({"tipo": "folgas", "gravidade": "baixa" if abs(n_f - cfg["folgas_por_semana"]) == 1 else "media", "data": sem.isoformat(), "msg": f"{p.nome}: {n_f} folga(s) na semana de {fmt(sem)} (o previsto é {cfg['folgas_por_semana']})."})
            sem += timedelta(days=7)
        if eh_mulher(p, cfg):
            d = ini
            ant = None
            while d <= fim:
                if d.weekday() == 6:
                    trab = g.get((p.id, d)) in TRABALHA
                    if ant is True and trab:
                        viol.append({"tipo": "domingo", "gravidade": "media", "data": d.isoformat(), "msg": f"{p.nome}: trabalha dois domingos seguidos (até {fmt(d)})."})
                    ant = trab
                d += timedelta(days=1)
    return viol, stats


def aplicar(db: Session, resultado: dict, usuario_id: str | None = None) -> dict:
    """Grava o resultado como RASCUNHO (EscalaDia status=rascunho). Nada vira plantão/folga nem aparece
    para o colaborador até o supervisor publicar (ver publicar())."""
    ini, fim = date.fromisoformat(resultado["inicio"]), date.fromisoformat(resultado["fim"])
    ids = [p["id"] for p in resultado["pessoas"]]
    gravados = 0
    for cid, dias in resultado["grade"].items():
        for iso, cod in dias.items():
            if cod in FIXOS_NAO_GERADOS:
                continue
            d = date.fromisoformat(iso)
            existe = db.query(EscalaDia).filter(EscalaDia.colaborador_id == cid, EscalaDia.data == d).first()
            if existe:
                if existe.origem == "manual":
                    continue
                if existe.status == "publicada":
                    existe.codigo_publicado = existe.codigo
                existe.codigo, existe.origem, existe.status = cod, "gerada", "rascunho"
            else:
                db.add(EscalaDia(colaborador_id=cid, data=d, codigo=cod, origem="gerada", status="rascunho"))
            gravados += 1
    db.commit()
    return {"dias_gravados": gravados, "status": "rascunho"}


def rascunho_existente(db: Session, ids: list[str]):
    return db.query(EscalaDia).filter(EscalaDia.colaborador_id.in_(ids), EscalaDia.status == "rascunho")


def publicar(db: Session, ids: list[str]) -> dict:
    """Publica o rascunho: o colaborador passa a ver a escala; P vira plantão e FC vira folga de plantão."""
    rows = rascunho_existente(db, ids).order_by(EscalaDia.data).all()
    for r in rows:
        r.status, r.codigo_publicado = "publicada", None
    db.flush()
    for r in rows:
        if r.codigo in ("P", "FC"):
            registrar_dominio(db, r.colaborador_id, r.data, r.codigo)
    db.commit()
    return {"publicados": len(rows), "inicio": min((r.data for r in rows), default=None), "fim": max((r.data for r in rows), default=None)}


def descartar(db: Session, ids: list[str]) -> int:
    rows = rascunho_existente(db, ids).all()
    for r in rows:
        if r.codigo_publicado:
            r.codigo, r.codigo_publicado, r.status = r.codigo_publicado, None, "publicada"
        else:
            db.delete(r)
    db.commit()
    return len(rows)


def registrar_dominio(db: Session, cid: str, d: date, cod: str) -> None:
    """P vira Plantao e FC vira folga de plantão aprovada ligada ao plantão — assim as telas
    de Plantões, Cronograma e Solicitar folga enxergam a mesma coisa."""
    c = db.get(Colaborador, cid)
    if not c:
        return
    if cod == "P":
        if not db.query(Plantao).filter(Plantao.colaborador_id == cid, Plantao.data == d).first():
            db.add(Plantao(colaborador_id=cid, data=d, horario_inicio=c.horario_inicio, horario_fim=c.horario_fim, tipo="feriado/domingo", origem="escala5x2", sugerido=False))
            db.flush()
    elif cod in ("FC", "FS"):
        tipo = "folga_sindicato" if cod == "FS" else "folga_plantao"
        if db.query(SolicitacaoFolga).filter(SolicitacaoFolga.colaborador_id == cid, SolicitacaoFolga.data_solicitada == d, SolicitacaoFolga.status != "rejeitada").first():
            return
        plantao_id = None
        if cod == "FC":
            for p in db.query(Plantao).filter(Plantao.colaborador_id == cid, Plantao.data < d, Plantao.data >= d - timedelta(days=10)).order_by(Plantao.data.desc()).all():
                if not db.query(SolicitacaoFolga).filter(SolicitacaoFolga.plantao_id == p.id).first():
                    plantao_id = p.id
                    break
        db.add(SolicitacaoFolga(colaborador_id=cid, tipo=tipo, plantao_id=plantao_id, data_solicitada=d, status="aprovada", resolved_at=datetime.utcnow()))
        db.flush()
