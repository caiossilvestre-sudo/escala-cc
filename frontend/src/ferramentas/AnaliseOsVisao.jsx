import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import { Spinner, ErrorBox } from "../components/UI";
import { dataHora } from "./util";
import { Analise, CATEGORIA, TextoLongo } from "./AnaliseOsPainel";
import { COLUNAS_PRE, PreAnalise, RESULTADO, Situacao, baixarCsv, celulasPre, dataBR, incompleta } from "./analiseOsUtil";

const B = "/ferramentas/analise-os";
const PERIODOS = [["1", "Hoje"], ["7", "7 dias"], ["30", "30 dias"], ["90", "90 dias"], ["datas", "Escolher datas"]];
const FILTROS = [["regiao", "Região"], ["motivo", "Motivo"], ["quem_abriu", "Quem abriu"], ["analista", "Analista"]];
const VAZIO = { regiao: "", motivo: "", quem_abriu: "", analista: "" };
const SEM = "Não informado";
const SEM_DIAG = "Sem diagnóstico no IXC";
const ULTIMOS = ["Outros", SEM_DIAG];
const semSt = (m) => (m || SEM).replace(/^ST - /, "");
const pct = (n, t) => (t ? Math.round((n / t) * 100) : 0);
const somarDias = (iso, n) => { const d = new Date(`${iso}T12:00:00`); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const conta = (lista, f) => {
  const m = new Map();
  lista.forEach((o) => { const k = f(o) || SEM; m.set(k, [...(m.get(k) || []), o]); });
  return [...m].map(([nome, os]) => ({ nome, os, n: os.length })).sort((a, b) => b.n - a.n || a.nome.localeCompare(b.nome));
};

const manter = (o) => o.resultado === "manter_visita" || o.resultado === "manter_insatisfeito";
const resolvida = (o) => o.resultado === "sem_visita";
/** Quem baixou no IXC foi o técnico (o que a equipe baixa é visita evitada). */
const doTecnico = (o) => !o.evitada;
const dia = (o) => o.baixada || o.concluida || o.data_visita;
/** O que aconteceu, no IXC, com a O.S. que a análise deu como resolvida. */
const DEPOIS = [
  ["Evitada: equipe baixou", (o) => o.evitada, ""],
  ["Técnico foi e achou defeito", (o) => doTecnico(o) && o.categoria === "com_intervencao", "ruim"],
  ["Não executou ou ausente", (o) => doTecnico(o) && o.categoria === "sem_execucao", "neutra"],
  ["Técnico foi, estava normal", (o) => doTecnico(o) && o.categoria === "sem_intervencao", "neutra"],
  ["Auditoria ou sem diagnóstico", (o) => doTecnico(o) && ["auditoria", "sem_diagnostico"].includes(o.categoria), "neutra"],
];

const exportar = (nome, lista) => baixarCsv(nome, ["O.S.", "Cliente", "Região", "Motivo", "Quem abriu", "Data da visita", ...COLUNAS_PRE, "Analista", "Resultado da análise", "Abertura incorreta", "Contato por", "Baixada em", "Visita evitada", "Retorno", "Diagnóstico", "Quem executou"],
  lista.map((o) => [o.os_id, o.cliente, o.regiao, o.motivo, o.quem_abriu, dataBR(o.data_visita), ...celulasPre(o), o.analista, RESULTADO[o.resultado] || (o.situacao === "em_analise" ? "Em análise" : ""), o.incorreta ? "Sim" : "", o.contato_por, o.baixada ? dataBR(o.baixada) : "", o.evitada ? "Sim" : "", o.categoria ? CATEGORIA[o.categoria][0] : "", o.tec_diag, o.tec_por]));

/** Uma O.S. na gaveta; os textos completos só são buscados quando a pessoa abre. */
function Item({ o, abrirNaFila }) {
  const [d, setD] = useState(null);
  const [erro, setErro] = useState("");
  const [aberto, setAberto] = useState(false);
  const abrir = () => {
    setAberto(!aberto);
    if (!aberto && !d) { setErro(""); api.get(`${B}/os/${o.os_id}`).then(setD).catch((e) => setErro(e.message)); }
  };
  return (
    <div className="av-item">
      <div className="ao-l"><b><span className="mono">{o.os_id}</span> · {o.cliente || "Sem nome"}</b><span className="pp-dica">{o.baixada ? `baixada ${dataBR(o.baixada).slice(0, 5)}` : `visita ${dataBR(o.data_visita).slice(0, 5)}`}</span></div>
      <div className="pp-dica">{semSt(o.motivo)}{o.quem_abriu && ` · Aberta por ${o.quem_abriu}`}</div>
      {(o.tec_diag || o.evitada) && <div>{o.evitada ? "Baixada pela equipe" : "Técnico"}: {o.tec_diag || "sem diagnóstico"}{o.tec_por && <span className="pp-dica"> · {o.tec_por}</span>}</div>}
      {o.observacao && <div>{o.observacao}</div>}
      {incompleta(o) && <div className="pp-dica">Faltou: {o.pre.falta.map((i) => i.texto.toLowerCase()).join("; ")}</div>}
      <div className="ao-tags">
        <Situacao o={o} />{o.incorreta && <span className="pill pendente">Abertura incorreta</span>}
        {o.evitada && <span className="pill aprovada">Visita evitada</span>}
        {o.categoria && !o.evitada && <span className={`pill ${CATEGORIA[o.categoria][1]}`}>{CATEGORIA[o.categoria][0]}</span>}
      </div>
      <div className="av-acoes">
        <button type="button" className="ft-link" aria-expanded={aberto} onClick={abrir}>{aberto ? "Fechar detalhes" : "Ver detalhes"}</button>
        {o.na_fila && <button type="button" className="ft-link" onClick={() => abrirNaFila(o.os_id)}>Abrir na fila</button>}
      </div>
      {aberto && (
        <div className="av-detalhe">
          <ErrorBox error={erro} />
          {!d ? (!erro && <Spinner />) : (
            <>
              <h4>Atendente</h4><TextoLongo curto={(d.abertura_desc || "").trim()} inteiro={d.abertura_desc} />
              <PreAnalise o={d} />
              <h4>Análise do suporte</h4><Analise o={d} />
              <h4>Técnico</h4><TextoLongo curto={(d.tec_desc || "").trim()} inteiro={d.tec_desc} />
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Gaveta({ g, fechar, filtrar, abrirNaFila }) {
  const ref = useRef(null);
  const [quantas, setQuantas] = useState(50);
  useEffect(() => {
    const antes = document.activeElement;
    ref.current?.focus();
    const tecla = (e) => { if (e.key === "Escape") fechar(); };
    window.addEventListener("keydown", tecla);
    return () => { window.removeEventListener("keydown", tecla); antes?.focus?.(); };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="av-fundo" onClick={fechar}>
      <aside className="av-gaveta" role="dialog" aria-modal="true" aria-label={g.titulo} tabIndex={-1} ref={ref} onClick={(e) => e.stopPropagation()}>
        <div className="ao-l"><h2>{g.titulo}</h2><button type="button" className="btn btn-ghost btn-sm" onClick={fechar}>Fechar</button></div>
        <div className="av-acoes" style={{ margin: "8px 0 4px" }}>
          <span className="pp-dica">{g.os.length} O.S.</span>
          {g.os.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => exportar("analise-os-lista", g.os)}>Exportar</button>}
          {g.filtro && <button type="button" className="btn btn-ghost btn-sm" onClick={() => { filtrar(g.filtro); fechar(); }}>Filtrar o painel por isto</button>}
        </div>
        {!g.os.length && <div className="empty">Nenhuma O.S.</div>}
        {g.os.slice(0, quantas).map((o) => <Item key={o.os_id} o={o} abrirNaFila={abrirNaFila} />)}
        {g.os.length > quantas && <button type="button" className="btn btn-ghost" onClick={() => setQuantas(quantas + 50)}>Mostrar mais {Math.min(50, g.os.length - quantas)}</button>}
      </aside>
    </div>
  );
}

/** Linha de barra clicável. `parte` pinta só um pedaço de `total` (taxa). */
function Barra({ nome, n, max, cor = "", extra, onClick }) {
  return (
    <button type="button" className={`av-barra${extra !== undefined ? " com-extra" : ""}`} title={nome} onClick={onClick}>
      <span>{nome}</span><i><u className={cor} style={{ width: `${max ? (n / max) * 100 : 0}%` }} /></i>{extra !== undefined ? <><b>{n}%</b><em>{extra}</em></> : <b>{n}</b>}
    </button>
  );
}

function Quadro({ titulo, dica, children }) {
  return <section className="card av-quadro"><h3>{titulo}</h3><p className="pp-dica">{dica}</p>{children}</section>;
}

/** Colunas por dia (até 31) ou por semana. */
function PorDia({ total, ini, fim, abrir }) {
  const primeiro = total.reduce((m, o) => (dia(o) < m ? dia(o) : m), fim);
  const de = primeiro > ini ? primeiro : ini;
  const dias = Math.round((new Date(`${fim}T12:00:00`) - new Date(`${de}T12:00:00`)) / 864e5) + 1;
  const passo = dias > 31 ? 7 : 1;
  const colunas = [];
  for (let d = de; d <= fim; d = somarDias(d, passo)) {
    const ate = somarDias(d, passo - 1);
    const os = total.filter((o) => dia(o) >= d && dia(o) <= ate);
    colunas.push({ d, os, com: os.filter((o) => o.situacao !== "pendente").length, nome: passo === 1 ? dataBR(d).slice(0, 5) : `semana de ${dataBR(d).slice(0, 5)}` });
  }
  const max = Math.max(1, ...colunas.map((c) => c.os.length));
  const poucos = colunas.length <= 8;
  const salto = Math.ceil(colunas.length / 8);
  return (
    <>
      <div className="av-colunas">
        {colunas.map((c, i) => (
          <button key={c.d} type="button" disabled={!c.os.length} title={`${c.nome}: ${c.com} de ${c.os.length} passaram pela análise`} aria-label={`${c.nome}: ${c.com} de ${c.os.length} passaram pela análise`} onClick={() => abrir(`O.S. de ${c.nome}`, [...c.os].sort((a, b) => (a.situacao === "pendente") - (b.situacao === "pendente")))}>
            {poucos && <b>{c.os.length ? `${c.com}/${c.os.length}` : "0"}</b>}
            <span className="av-torre"><s style={{ height: `${((c.os.length - c.com) / max) * 100}%` }} /><u style={{ height: `${(c.com / max) * 100}%` }} /></span>
            <small>{i % salto === 0 ? dataBR(c.d).slice(0, 5) : "\u00a0"}</small>
          </button>
        ))}
      </div>
      <div className="legend"><span className="item"><span className="sw" style={{ background: "var(--primary)" }} />Com análise</span><span className="item"><span className="sw" style={{ background: "#AEB4C0" }} />Sem análise</span></div>
    </>
  );
}

function QuemAbriu({ baixadas, abrir }) {
  const [ordem, setOrdem] = useState("n");
  const [todos, setTodos] = useState(false);
  const linhas = conta(baixadas, (o) => o.quem_abriu).map((l) => ({ ...l, norm: l.os.filter((o) => o.categoria === "sem_intervencao"), inc: l.os.filter((o) => o.incorreta), falta: l.os.filter(incompleta) }));
  const valor = { n: (l) => l.n, norm: (l) => l.norm.length, inc: (l) => l.inc.length, falta: (l) => l.falta.length }[ordem];
  linhas.sort((a, b) => (a.nome === SEM) - (b.nome === SEM) || valor(b) - valor(a) || b.n - a.n);
  const Num = ({ l, os, t }) => <td className="num"><button type="button" disabled={!os.length} onClick={() => abrir(`${l.nome}: ${t}`, os, l.nome === SEM ? null : { quem_abriu: l.nome })}>{os.length}</button></td>;
  if (!linhas.length) return <div className="empty">Nenhuma O.S. baixada no período.</div>;
  return (
    <>
      <div className="ft-tabela-wrap"><table className="av-tabela">
        <thead><tr><th>Atendente</th>{[["n", "O.S."], ["norm", "Norm.", "Normalizadas"], ["inc", "Incor.", "Aberturas incorretas (analista)"], ["falta", "Falta", "Falta informação (pré-análise)"]].map(([id, t, longo]) => <th key={id} className="num" title={longo} aria-sort={ordem === id ? "descending" : "none"}><button type="button" onClick={() => setOrdem(id)}>{t}{ordem === id && " ▾"}</button></th>)}</tr></thead>
        <tbody>{(todos ? linhas : linhas.slice(0, 8)).map((l) => <tr key={l.nome}><td>{l.nome}</td><Num l={l} os={l.os} t="O.S. baixadas" /><Num l={l} os={l.norm} t="normalizadas" /><Num l={l} os={l.inc} t="aberturas incorretas" /><Num l={l} os={l.falta} t="falta informação" /></tr>)}</tbody>
      </table></div>
      {linhas.length > 8 && <button type="button" className="ft-link" onClick={() => setTodos(!todos)}>{todos ? "Mostrar menos" : `Ver todos (${linhas.length})`}</button>}
    </>
  );
}

export default function AnaliseOsVisao({ abrirNaFila }) {
  const [periodo, setPeriodo] = useState("7");
  const [datas, setDatas] = useState({ ini: "", fim: "" });
  const [filtro, setFiltro] = useState(VAZIO);
  const [d, setD] = useState(null);
  const [erro, setErro] = useState("");
  const [lendo, setLendo] = useState(false);
  const [gaveta, setGaveta] = useState(null);

  const caminho = periodo !== "datas" ? `${B}/painel?dias=${periodo}` : datas.ini && datas.fim ? `${B}/painel?ini=${datas.ini}&fim=${datas.fim}` : null;
  useEffect(() => {
    if (!caminho) return undefined;
    let vale = true;
    const ler = () => {
      setLendo(true);
      api.get(caminho).then((r) => { if (vale) { setD(r); setErro(""); } }).catch((e) => vale && setErro(e.message)).finally(() => vale && setLendo(false));
    };
    ler();
    const t = setInterval(() => { if (!document.hidden) ler(); }, 300000);
    return () => { vale = false; clearInterval(t); };
  }, [caminho]);

  const escolherPeriodo = (p) => {
    if (p === "datas" && d) setDatas({ ini: d.ini, fim: d.fim });
    setPeriodo(p);
  };
  const filtrar = (f) => setFiltro((v) => ({ ...v, ...f }));
  const abrir = (titulo, os, f) => setGaveta({ titulo, os, filtro: f || null });

  const c = useMemo(() => {
    if (!d) return null;
    const casa = (o, menos) => FILTROS.every(([k]) => k === menos || !filtro[k] || (o[k] || SEM) === filtro[k]);
    const os = d.os.filter((o) => casa(o));
    // cada lista mostra só o que ainda existe com os outros filtros escolhidos
    const opcoes = Object.fromEntries(FILTROS.map(([k]) => [k, [...new Set(d.os.filter((o) => casa(o, k) && (k !== "analista" || o.analista)).map((o) => o[k] || SEM))].sort((a, b) => a.localeCompare(b))]));
    const ids = new Set(os.map((o) => o.os_id));
    const amanha = somarDias(d.hoje, 1);
    const baixadas = os.filter((o) => o.baixada);
    const feitas = os.filter((o) => o.concluida);
    const pend = os.filter((o) => o.na_fila && o.st && o.situacao === "pendente" && !o.encerrada_cop);
    // total do período: baixadas, analisadas ou com visita marcada até o fim dele
    const total = os.filter((o) => o.baixada || o.concluida || (o.data_visita >= d.ini && o.data_visita <= d.fim));
    const tecnico = baixadas.filter(doTecnico);
    const comRetorno = tecnico.filter((o) => o.categoria !== "sem_diagnostico");
    const mantidas = comRetorno.filter(manter);
    const resolvidas = baixadas.filter(resolvida);
    const lidas = os.filter((o) => ["falta", "completa"].includes(o.pre?.nivel));
    const faltas = new Map();
    lidas.forEach((o) => o.pre.falta.forEach((i) => { const f = faltas.get(i.texto) || { nome: i.texto, pop: i.pop, os: [] }; f.os.push(o); faltas.set(i.texto, f); }));
    const equipe = new Map();
    const pessoa = (n) => { if (!equipe.has(n)) equipe.set(n, { nome: n, feitas: [], contatos: 0 }); return equipe.get(n); };
    feitas.forEach((o) => pessoa(o.analista || SEM).feitas.push(o));
    d.contatos.forEach((x) => { if (ids.has(x.os_id) || !Object.values(filtro).some(Boolean)) pessoa(x.por || SEM).contatos += 1; });
    return {
      os, opcoes, lidas, comErro: os.filter((o) => o.pre?.escrita.length), semTeste: lidas.filter((o) => o.pre.tecnico?.nota === "nao"), faltas: [...faltas.values()].sort((a, b) => b.os.length - a.os.length), incompletas: pend.filter(incompleta), baixadas, feitas, mantidas, resolvidas,
      hoje: pend.filter((o) => o.data_visita <= d.hoje), amanha: pend.filter((o) => o.data_visita === amanha),
      contato: os.filter((o) => o.contato_pendente), agenda: os.filter((o) => o.falta_agenda), reagendar: os.filter((o) => o.reagendar),
      paradas: os.filter((o) => o.situacao === "em_analise" && o.encerrada_cop),
      total, tecnico, analisadas: total.filter((o) => o.situacao !== "pendente"), semAnalise: total.filter((o) => o.situacao === "pendente"), acertos: mantidas.filter((o) => o.categoria === "com_intervencao"),
      aToa: tecnico.filter((o) => o.categoria === "sem_intervencao"), evitadas: baixadas.filter((o) => o.evitada), aguardando: feitas.filter((o) => resolvida(o) && !o.baixada),
      incorretas: feitas.filter((o) => o.incorreta), insatisfeitos: feitas.filter((o) => o.resultado === "manter_insatisfeito"),
      motivos: conta(baixadas, (o) => o.motivo).filter((m) => m.n >= 3).map((m) => ({ ...m, norm: m.os.filter((o) => o.categoria === "sem_intervencao").length })).sort((a, b) => b.norm / b.n - a.norm / a.n || b.n - a.n).slice(0, 8),
      grupos: conta(tecnico, (o) => o.grupo || SEM_DIAG).sort((a, b) => ULTIMOS.indexOf(a.nome) - ULTIMOS.indexOf(b.nome) || b.n - a.n),
      equipe: [...equipe.values()].sort((a, b) => b.feitas.length - a.feitas.length || b.contatos - a.contatos),
    };
  }, [d, filtro]);

  const ativos = FILTROS.filter(([k]) => filtro[k]);
  const Kpi = ({ titulo, valor, de, dica, bom, os }) => (
    <button type="button" className="card av-kpi" onClick={() => abrir(titulo, os)}><span>{titulo}</span><strong className={bom ? "bom" : ""}>{valor} {de !== undefined && <small>{de}</small>}</strong><span>{dica}</span></button>
  );
  const maxGrupo = c ? Math.max(1, ...c.grupos.map((g) => g.n)) : 1;
  const depois = c ? DEPOIS.map(([nome, f, cor]) => ({ nome, cor, os: c.resolvidas.filter(f) })) : [];

  return (
    <>
      <div className="av-filtros">
        <div className="ft-seg" role="group" aria-label="Período">{PERIODOS.map(([id, nome]) => <button key={id} type="button" className={periodo === id ? "on" : ""} aria-pressed={periodo === id} onClick={() => escolherPeriodo(id)}>{nome}</button>)}</div>
        {periodo === "datas" && <><input type="date" aria-label="De" value={datas.ini} max={datas.fim || undefined} onChange={(e) => setDatas({ ...datas, ini: e.target.value })} /><input type="date" aria-label="Até" value={datas.fim} min={datas.ini || undefined} onChange={(e) => setDatas({ ...datas, fim: e.target.value })} /></>}
        {c && FILTROS.map(([k, nome]) => (
          <select key={k} aria-label={nome} className={filtro[k] ? "ativo" : ""} value={filtro[k]} onChange={(e) => filtrar({ [k]: e.target.value })}>
            <option value="">{nome}: {k === "regiao" ? "todas" : "todos"}</option>
            {[...new Set([...c.opcoes[k], filtro[k]])].filter(Boolean).map((v) => <option key={v} value={v}>{k === "motivo" ? semSt(v) : v}</option>)}
          </select>
        ))}
        {ativos.length > 0 && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setFiltro(VAZIO)}>Limpar filtros</button>}
        {c && <button type="button" className="btn btn-ghost btn-sm av-fim" disabled={!c.os.length} onClick={() => exportar(`analise-os-${d.ini}-a-${d.fim}`, c.os)}>Exportar planilha</button>}
      </div>
      <ErrorBox error={erro} />
      {!c ? (!erro && <Spinner />) : (
        <div className={`av-painel${lendo ? " lendo" : ""}`}>
          {d.importacao?.atrasada && <div className="warn-box">Ninguém importou os relatórios do IXC desde {dataHora(d.importacao.em)}. Importe em Retorno do técnico.</div>}
          <section className="card av-acao" aria-label="Precisa de ação">
            <div><h3>Precisa de ação</h3><span className="pp-dica">Clique para abrir a lista</span></div>
            {[["pendentes para hoje", c.hoje], ["pendentes para amanhã", c.amanha], ["pendentes com informação faltando", c.incompletas], ["falta falar com o cliente", c.contato], ['falta "Normalizada" na agenda', c.agenda], ["em análise, já baixadas", c.paradas], ...(c.reagendar.length ? [["para reagendar com o COP", c.reagendar]] : [])].map(([t, os]) => (
              <button key={t} type="button" onClick={() => abrir(t[0].toUpperCase() + t.slice(1), os)}><strong className={os.length ? "" : "zero"}>{os.length}</strong><span>{t}</span></button>
            ))}
          </section>
          <div className="av-kpis">
            <Kpi titulo="Passaram pela análise" valor={c.total.length ? `${pct(c.analisadas.length, c.total.length)}%` : "—"} de={`${c.analisadas.length} de ${c.total.length}`} dica={`${c.semAnalise.length} sem análise`} os={[...c.analisadas, ...c.semAnalise]} />
            <Kpi titulo='Acerto em "Manter visita"' valor={c.mantidas.length ? `${pct(c.acertos.length, c.mantidas.length)}%` : "—"} de={`${c.acertos.length} de ${c.mantidas.length}`} dica="o técnico precisou mesmo intervir" os={c.acertos} />
            <Kpi titulo="Técnico foi e estava normal" valor={c.aToa.length} de={`${pct(c.aToa.length, c.baixadas.length)}% de ${c.baixadas.length}`} dica="visita perdida: não precisava ir" os={c.aToa} />
            <Kpi titulo="Visitas evitadas" valor={c.evitadas.length} de={`${pct(c.evitadas.length, c.baixadas.length)}% de ${c.baixadas.length}`} bom dica={`baixadas pela equipe, sem técnico${c.aguardando.length ? ` · + ${c.aguardando.length} esperando baixa` : ""}`} os={c.evitadas} />
            <Kpi titulo="Aberturas incorretas" valor={c.incorretas.length} de={`${pct(c.incorretas.length, c.feitas.length)}% de ${c.feitas.length}`} dica={`das análises concluídas · ${pct(c.incorretas.length, c.total.length)}% do total de O.S.`} os={c.incorretas} />
          </div>
          <div className="av-quadros">
            <Quadro titulo="Quantas passaram pela análise" dica="Com análise / total de O.S., por dia">
              {!c.total.length ? <div className="empty">Nenhuma O.S. no período.</div> : <PorDia total={c.total} ini={d.ini} fim={d.fim} abrir={abrir} />}
            </Quadro>
            <Quadro titulo="Onde vale mais a pena analisar" dica="De cada motivo, quantas foram baixadas como normalizadas (3 O.S. ou mais)">
              {!c.motivos.length ? <div className="empty">Ainda há poucas O.S. por motivo neste filtro.</div> : c.motivos.map((m) => <Barra key={m.nome} nome={semSt(m.nome)} n={pct(m.norm, m.n)} max={100} extra={`${m.norm} de ${m.n}`} onClick={() => abrir(semSt(m.nome), [...m.os].sort((a, b) => (b.categoria === "sem_intervencao") - (a.categoria === "sem_intervencao")), { motivo: m.nome })} />)}
            </Quadro>
            <Quadro titulo="Resolvidas sem visita: o que houve depois" dica={`${c.resolvidas.length} O.S. já baixadas no IXC`}>
              {!c.resolvidas.length ? <div className="empty">Nenhuma baixada no período.</div> : depois.filter((x, i) => i < 4 || x.os.length).map((x) => <Barra key={x.nome} nome={x.nome} n={x.os.length} max={Math.max(...depois.map((y) => y.os.length))} cor={x.cor} onClick={() => abrir(x.nome, x.os)} />)}
              {depois[1]?.os.length > 0 && <p className="pp-dica">Se o técnico foi, a O.S. pode não ter saído da agenda a tempo, ou a análise não viu o defeito.</p>}
              <button type="button" className="av-linha" onClick={() => abrir("Visita mantida: cliente insatisfeito", c.insatisfeitos)}><span>Visita mantida: cliente insatisfeito</span><b>{c.insatisfeitos.length}</b></button>
            </Quadro>
            <Quadro titulo="O que o técnico encontrou" dica={`${c.tecnico.length} O.S. baixadas pelo técnico, por diagnóstico do IXC`}>
              {!c.grupos.length ? <div className="empty">Nenhum diagnóstico no período.</div> : c.grupos.map((g) => <Barra key={g.nome} nome={g.nome} n={g.n} max={maxGrupo} cor={g.nome === "Normalizado" ? "" : "neutra"} onClick={() => abrir(`Diagnóstico: ${g.nome}`, g.os)} />)}
              <button type="button" className="av-linha" onClick={() => abrir("Baixadas pela equipe, sem técnico", c.evitadas)}><span>Baixadas pela equipe, sem técnico (evitadas)</span><b>{c.evitadas.length}</b></button>
              <button type="button" className="av-linha junta" onClick={() => abrir("Todas as baixadas", c.baixadas)}><span>Total de baixadas</span><b>{c.baixadas.length}</b></button>
            </Quadro>
            <Quadro titulo="O que mais falta na abertura" dica={`Pré-análise automática de ${c.lidas.length} O.S. do período e da fila: procedimentos e visão do técnico`}>
              {!c.faltas.length ? <div className="empty">{c.lidas.length ? "Nada faltando." : "Nenhuma descrição do IXC no período."}</div> : c.faltas.slice(0, 9).map((f) => <Barra key={f.nome} nome={f.nome} n={f.os.length} max={c.faltas[0].os.length} onClick={() => abrir(`Faltou: ${f.nome}`, f.os)} />)}
              {c.lidas.length > 0 && <button type="button" className="av-linha" onClick={() => abrir("Abertura completa na pré-análise", c.lidas.filter((o) => !incompleta(o)))}><span>Completas</span><b>{c.lidas.filter((o) => !incompleta(o)).length} de {c.lidas.length}</b></button>}
              {c.lidas.length > 0 && <button type="button" className="av-linha junta" onClick={() => abrir("O técnico não consegue testar nada", c.semTeste)}><span>O técnico não consegue testar nada</span><b>{c.semTeste.length}</b></button>}
              {c.lidas.length > 0 && <button type="button" className="av-linha junta" onClick={() => abrir("Com erro de escrita", c.comErro)}><span>Com erro de escrita</span><b>{c.comErro.length}</b></button>}
            </Quadro>
            <Quadro titulo="Por quem abriu" dica="Normalizadas, incorretas (analista) e com informação faltando (pré-análise)"><QuemAbriu baixadas={c.baixadas} abrir={abrir} /></Quadro>
            <Quadro titulo="Produção da equipe" dica="Análises concluídas e contatos com o cliente">
              {!c.equipe.length ? <div className="empty">Nada no período.</div> : (
                <div className="ft-tabela-wrap"><table className="av-tabela"><thead><tr><th>Analista</th><th className="num">Análises</th><th className="num">Contatos</th></tr></thead>
                  <tbody>{c.equipe.map((p) => <tr key={p.nome}><td>{p.nome}</td><td className="num"><button type="button" disabled={!p.feitas.length} onClick={() => abrir(`Análises de ${p.nome}`, p.feitas, { analista: p.nome })}>{p.feitas.length}</button></td><td className="num">{p.contatos}</td></tr>)}</tbody></table></div>
              )}
            </Quadro>
          </div>
        </div>
      )}
      {gaveta && <Gaveta g={gaveta} fechar={() => setGaveta(null)} filtrar={filtrar} abrirNaFila={abrirNaFila} />}
    </>
  );
}
