import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { ConfirmModal, ErrorBox, Spinner, Toast, TopBar } from "../components/UI";
import { useToast } from "../lib/hooks";
import { addDays, daysInMonth, formatBR, formatBRDia, monthLabel, shiftMonth, weekdayAbbrev } from "../lib/helpers";
import { dataHora } from "./util";
import "./produtividade.css";

const AUS = { F: "Folga", FS: "FS", FÉR: "Férias", AT: "Atestado", TR: "Treinamento", SOL: "Folga pedida" };
const SIT = {
  evitada: ["Visita evitada", "#2F6FE8"], resolvida: ["Resolvida, falta baixar", "#7FA6F2"], mantida: ["Visita mantida", "#37393E"], massiva: ["Rede ou massiva", "#A32E42"],
  em_analise: ["Em análise", "#8A6A3A"], resolvida_foi: ["Resolvida, mas o técnico foi", "#C98A2E"], nao_analisada: ["Não passou pela análise", "#7B818C"],
};
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const pct = (a, b) => (b ? `${((100 * a) / b).toFixed(1).replace(".", ",")}%` : "—");
const dec = (v) => (v === null || v === undefined ? "—" : String(v).replace(".", ","));

/** Período mostrado -> datas da consulta. O fim nunca passa de hoje. */
function intervalo(tipo, ref, hoje) {
  let ini = ref;
  let fim = ref;
  if (tipo === "mes") { const m = ref.slice(0, 7); ini = `${m}-01`; fim = `${m}-${String(daysInMonth(m)).padStart(2, "0")}`; }
  if (tipo === "ano") { ini = `${ref.slice(0, 4)}-01-01`; fim = `${ref.slice(0, 4)}-12-31`; }
  return [ini, fim > hoje ? hoje : fim];
}

function useDados(caminho, versao) {
  const [r, setR] = useState({ dados: null, erro: "" });
  useEffect(() => {
    if (!caminho) return undefined;
    let vale = true;
    api.get(caminho).then((dados) => vale && setR({ dados, erro: "" })).catch((e) => vale && setR({ dados: null, erro: e.message }));
    return () => { vale = false; };
  }, [caminho, versao]);
  return [r.dados, r.erro];
}

/** Várias consultas de uma vez (um ano por consulta, no gráfico de anos). */
function useVarios(caminhos, versao) {
  const chave = caminhos.join("|");
  const [r, setR] = useState(null);
  useEffect(() => {
    let vale = true;
    setR(null);
    Promise.all(chave.split("|").map((c) => api.get(c))).then((x) => vale && setR(x)).catch(() => vale && setR([]));
    return () => { vale = false; };
  }, [chave, versao]);
  return r;
}

function Etiquetas({ a }) {
  return (
    <div className="pr-etiquetas">
      <span className="pr-etiqueta">{plural(a.T, "dia trabalhado", "dias trabalhados")}</span>
      {a.F > 0 && <span className="pr-etiqueta">{plural(a.F, "folga", "folgas")}</span>}
      {a.FS > 0 && <span className="pr-etiqueta FS" title="Folga sindicato">{a.FS} FS</span>}
      {a["FÉR"] > 0 && <span className="pr-etiqueta FÉR">{plural(a["FÉR"], "dia de férias", "dias de férias")}</span>}
      {a.AT > 0 && <span className="pr-etiqueta AT">{plural(a.AT, "dia de atestado", "dias de atestado")}</span>}
      {a.TR > 0 && <span className="pr-etiqueta TR">{plural(a.TR, "dia de treinamento", "dias de treinamento")}</span>}
    </div>
  );
}

/** Barras por dia ou por mês. No dia sem trabalho entra o motivo no lugar da barra. */
function Colunas({ itens, onAbrir }) {
  const max = Math.max(1, ...itens.map((i) => Math.max(i.valor, i.media || 0)));
  const alt = (v) => (150 * v) / max;
  return (
    <>
      <div className="pr-colunas">
        {itens.map((i, k) => {
          const parado = i.ausencia && !i.valor;
          const texto = `${i.titulo}: ${parado ? AUS[i.ausencia] : `${i.valor} O.S.`}${!parado && i.media ? `, média da equipe ${dec(i.media)}` : ""}${i.nota ? ", com anotação" : ""}`;
          return (
            <button key={i.id} type="button" title={texto} aria-label={texto} aria-pressed={!!i.ativo} onClick={() => onAbrir(i.id)}>
              <div className="pr-area">
                {parado ? <span className={`pr-aus ${i.ausencia}`}>{AUS[i.ausencia]}</span> : (
                  <>
                    {i.valor > 0 && <span className="pr-valor">{i.valor}</span>}
                    <span className="pr-barra" style={{ height: alt(i.valor) }} />
                    {i.media > 0 && <span className="pr-media" style={{ bottom: alt(i.media) }} />}
                  </>
                )}
              </div>
              <span className={`pr-rotulo${i.nota ? " nota" : ""}${itens.length > 20 && k % 3 ? " some" : ""}`}>{i.rotulo}</span>
              <span className="pr-ponto">{i.nota ? "●" : ""}</span>
              {i.extra !== undefined && <span className="pr-extra">{i.extra}</span>}
            </button>
          );
        })}
      </div>
      <p className="pr-mudo" style={{ margin: "8px 0 0" }}>Linha tracejada: média por pessoa da equipe. ● marca dia com anotação. FS é folga sindicato.</p>
    </>
  );
}

const porDia = (dias, ativo) => dias.map((d) => ({ id: d.data, titulo: `${formatBR(d.data)}, ${weekdayAbbrev(d.data).toLowerCase()}`, rotulo: String(Number(d.data.slice(8))), valor: d.os, media: d.media, ausencia: d.ausencia, nota: d.nota, ativo: d.data === ativo }));

function porMes({ dias, meses: medias }, ativo) {
  const ano = dias[0].data.slice(0, 4);
  const meses = {};
  // os 12 meses aparecem sempre, mesmo os que ainda não têm dado
  MESES.forEach((nome, i) => { const m = `${ano}-${String(i + 1).padStart(2, "0")}`; meses[m] = { id: `${m}-01`, titulo: monthLabel(m), rotulo: nome, valor: 0, fora: 0, nota: false, media: medias.find((x) => x.mes === m)?.media, ativo: m === ativo }; });
  dias.forEach((d) => {
    const m = d.data.slice(0, 7);
    meses[m].valor += d.os;
    if (d.ausencia === "FÉR" || d.ausencia === "AT") meses[m].fora += 1;
    if (d.nota) meses[m].nota = true;
  });
  return Object.values(meses).map((m) => ({ ...m, extra: m.fora ? `-${m.fora}d` : "" }));
}

/** Uma barra por ano, a partir do primeiro ano com O.S. */
const porAno = (anos, ativo) => anos.map((d) => { const a = d.ini.slice(0, 4); return { id: `${a}-01-01`, titulo: a, rotulo: a, valor: d.os.abertas, media: d.media?.abertas, nota: d.anotacoes.length > 0, ativo: a === ativo }; });

function QuadroOs({ d }) {
  const { os, lista } = d;
  const [aberta, setAberta] = useState(false);
  const presentes = Object.keys(SIT).filter((k) => os.situacoes[k]);
  return (
    <div className="card">
      <h3 className="pr-titulo">O.S. abertas: {os.abertas}</h3>
      <p className="pr-mudo" style={{ margin: 0 }}>Vem da Análise de O.S. O histórico começa em {formatBR(d.inicio_os)}.</p>
      {!os.abertas ? <div className="empty">Nenhuma O.S. aberta no período.</div> : (
        <>
          <div className="pr-faixa">{presentes.map((k) => <i key={k} title={`${SIT[k][0]}: ${os.situacoes[k]}`} style={{ width: `${(100 * os.situacoes[k]) / os.abertas}%`, background: SIT[k][1] }}>{os.situacoes[k]}</i>)}</div>
          <div className="pr-legenda">{presentes.map((k) => <span key={k}><i style={{ background: SIT[k][1] }} />{SIT[k][0]} {os.situacoes[k]}</span>)}</div>
          <button type="button" className="ft-link" style={{ marginTop: 12 }} aria-expanded={aberta} onClick={() => setAberta((a) => !a)}>{aberta ? "Esconder a lista" : "Ver a lista de O.S."}</button>
          {aberta && (
            <div className="ft-tabela-wrap"><table className="pr-tabela"><thead><tr><th>O.S.</th><th>Aberta em</th><th>Motivo</th><th>Situação</th><th>O que faltou</th></tr></thead>
              <tbody>{lista.map((o) => <tr key={o.os_id}><td className="mono">{o.os_id}</td><td>{formatBRDia(o.dia)}</td><td>{o.motivo || "—"}</td><td>{SIT[o.situacao][0]}{o.errada && <><br /><span className="pill rejeitada">Aberta errada</span></>}</td><td>{o.falta.join("; ") || "—"}</td></tr>)}</tbody></table></div>
          )}
        </>
      )}
    </div>
  );
}

function Anotacoes({ d, ref_, onMudou, showToast }) {
  const [dia, setDia] = useState(ref_);
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [confirma, setConfirma] = useState(null);
  useEffect(() => { setDia(ref_); }, [ref_]);
  useEffect(() => { setTexto(""); }, [d.pessoa.id]);
  if (!d.gestor && !d.anotacoes.length) return null;
  const nome = d.pessoa.nome.split(" ")[0];
  const salvar = async () => {
    setEnviando(true);
    try {
      const r = await api.post("/ferramentas/produtividade/anotacoes", { colaborador_id: d.pessoa.id, data: dia, texto });
      setTexto("");
      showToast(r.avisada ? `Salvo. ${nome} será avisado(a) no sistema e no Teams.` : "Salvo, sem aviso: a tela ainda não está aberta para a pessoa.");
      onMudou();
    } catch (e) { showToast(e.message); } finally { setEnviando(false); }
  };
  const excluir = async (id) => {
    try { await api.delete(`/ferramentas/produtividade/anotacoes/${id}`); onMudou(); } catch (e) { showToast(e.message); }
  };
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <h3 className="pr-titulo">Anotações da supervisão</h3>
      <p className="pr-mudo" style={{ margin: 0 }}>{d.gestor ? "A pessoa vê o texto aqui no sistema. No Teams vai só o alerta de que houve atualização." : "Informações que a supervisão incluiu na sua produtividade."}</p>
      {d.gestor && (
        <div style={{ display: "grid", gap: 10, marginTop: 12 }}>
          <div className="field" style={{ maxWidth: 180 }}><label htmlFor="pr-dia">Dia</label><input id="pr-dia" type="date" value={dia} max={d.hoje} onChange={(e) => setDia(e.target.value)} /></div>
          <div className="field"><label htmlFor="pr-texto">Informação</label><textarea id="pr-texto" rows={3} maxLength={2000} value={texto} placeholder="Ex.: treinamento das 9h às 12h, por isso o volume menor." onChange={(e) => setTexto(e.target.value)} /></div>
          <div><button type="button" className="btn btn-primary" disabled={enviando || texto.trim().length < 3 || !dia} onClick={salvar}>Salvar e avisar</button></div>
        </div>
      )}
      {d.anotacoes.map((n) => (
        <div key={n.id} className="pr-nota">
          <div className="pr-nota-topo"><b>{formatBR(n.data)}</b>
            {d.gestor && <span className={`pill ${n.lida_em ? "aprovada" : n.avisada ? "pendente" : "ft-desc"}`}>{n.lida_em ? `Lida em ${dataHora(n.lida_em)}` : n.avisada ? "Avisada, não lida" : "Sem aviso"}</span>}
            {d.gestor && <span className="pr-mudo">{n.autor}</span>}
            {d.gestor && <button type="button" className="ft-link" onClick={() => setConfirma(n.id)}>Excluir</button>}
          </div>
          <p>{n.texto}</p>
          {confirma === n.id && <div className="pr-nota-topo"><span>Excluir esta anotação?</span><button type="button" className="btn btn-danger btn-sm" onClick={() => excluir(n.id)}>Excluir</button><button type="button" className="btn btn-ghost btn-sm" onClick={() => setConfirma(null)}>Cancelar</button></div>}
        </div>
      ))}
    </div>
  );
}

function Individual({ base, pessoa, setPessoa, tipo, dia, abrir, controles, showToast }) {
  const [versao, setVersao] = useState(0);
  const [ini, fim] = intervalo(tipo, dia, base.hoje);
  const url = (a, b) => `/ferramentas/produtividade/individual?colaborador_id=${encodeURIComponent(pessoa)}&ini=${a}&fim=${b}`;
  const [d, erro] = useDados(url(ini, fim), versao);
  // Gráfico: em "Dia" uma barra por dia do mês, em "Mês" uma por mês do ano, em "Ano" uma por ano.
  const anos = [];
  for (let a = 2026; a <= Number(base.hoje.slice(0, 4)); a += 1) anos.push(String(a));
  const janela = useVarios(tipo === "ano" ? anos.map((a) => url(...intervalo("ano", `${a}-01-01`, base.hoje))) : [url(...intervalo(tipo === "dia" ? "mes" : "ano", dia, base.hoje))], versao);
  const mudou = useCallback(() => setVersao((v) => v + 1), []);
  if (erro) return <ErrorBox error={erro} />;
  if (!d) return <Spinner />;
  const { os, media } = d;
  const hojeAus = tipo === "dia" ? d.dias[0]?.ausencia : null;
  const doGrafico = !janela?.length ? null : tipo === "ano" ? porAno(janela, dia.slice(0, 4)) : tipo === "mes" ? porMes(janela[0], dia.slice(0, 7)) : porDia(janela[0].dias, dia);
  const eq = (v, sufixo = "") => (media && v !== null && v !== undefined ? `equipe ${dec(v)}${sufixo}` : "");
  return (
    <>
      <div className="card">
        <div className="pr-topo">
          <div>
            <span className="pr-etiqueta" style={{ background: "#FCEBDD", color: "#B4531A" }}>{d.pessoa.setor} · {d.pessoa.horario} · {d.pessoa.escala}</span>
            <h2>{d.pessoa.nome}</h2>
            <span className="pr-mudo">{tipo === "ano" ? dia.slice(0, 4) : tipo === "mes" ? monthLabel(dia.slice(0, 7)) : formatBR(dia)}{!base.gestor && " · só você e a supervisão veem esta tela"}</span>
            {tipo !== "dia" ? <Etiquetas a={d.ausencias} /> : hojeAus && <div className="pr-etiquetas"><span className={`pr-etiqueta ${hojeAus}`}>{AUS[hojeAus]}</span></div>}
          </div>
          <div className="pr-controles">
            {base.gestor && <select aria-label="Pessoa" value={pessoa} onChange={(e) => setPessoa(e.target.value)}>
              {["N1", "N2", "Monitoramento"].map((s) => base.pessoas.some((p) => p.setor === s) && <optgroup key={s} label={s}>{base.pessoas.filter((p) => p.setor === s).map((p) => <option key={p.id} value={p.id}>{p.nome}</option>)}</optgroup>)}
            </select>}
            {controles}
          </div>
        </div>
        <div className="pr-nums">
          <div><b>{os.abertas}</b><span>O.S. abertas</span><small>{eq(media?.abertas)}</small></div>
          <div><b>{os.situacoes.evitada}</b><span>visitas evitadas</span><small>{eq(media?.evitadas)}</small></div>
          <div><b>{os.situacoes.mantida}</b><span>visitas mantidas</span></div>
          <div><b>{os.erradas}</b><span>abertas erradas</span><small>{os.avaliadas ? `${pct(os.erradas, os.avaliadas)} de ${os.avaliadas} avaliadas` : "nenhuma avaliada"}{media?.erradas_pct != null && ` · ${eq(media.erradas_pct, "%")}`}</small></div>
          <div><b>{os.com_falta}</b><span>faltou informação</span><small>{os.conferidas ? `${pct(os.com_falta, os.conferidas)} de ${os.conferidas} conferidas` : "nenhuma conferida"}{media?.falta_pct != null && ` · ${eq(media.falta_pct, "%")}`}</small></div>
        </div>
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <h3 className="pr-titulo">{tipo === "ano" ? "O.S. abertas por ano" : tipo === "mes" ? `O.S. abertas por mês em ${dia.slice(0, 4)}` : `O.S. abertas por dia em ${monthLabel(dia.slice(0, 7))}`}</h3>
        <p className="pr-mudo" style={{ margin: 0 }}>{tipo === "ano" ? "Clique no ano para ver o resumo dele." : tipo === "mes" ? "Clique no mês para ver o resumo dele. Em azul, os dias de férias ou atestado." : "Clique no dia para ver o resumo dele."} O histórico de O.S. começa em {formatBR(d.inicio_os)}.</p>
        {doGrafico ? <Colunas itens={doGrafico} onAbrir={abrir} /> : <Spinner />}
      </div>
      <div className="pr-grade">
        <QuadroOs key={`${pessoa}${ini}${fim}`} d={d} />
        <div className="card">
          <h3 className="pr-titulo">O que mais faltou na abertura</h3>
          <p className="pr-mudo" style={{ margin: "0 0 8px" }}>Pela pré-análise automática. Uma O.S. pode ter mais de um item.</p>
          {!os.o_que_faltou.length ? <div className="empty">Nada faltando no período.</div> : os.o_que_faltou.map((f) => (
            <div key={f.texto} className="pr-linha"><span>{f.texto}</span><div className="pr-trilho"><i style={{ width: `${(100 * f.n) / os.o_que_faltou[0].n}%` }} /></div><b>{f.n}</b></div>
          ))}
        </div>
      </div>
      <Anotacoes d={{ ...d, hoje: base.hoje }} ref_={tipo === "dia" ? dia : addDays(base.hoje, -1)} onMudou={mudou} showToast={showToast} />
    </>
  );
}

function Equipe({ base, tipo, dia, abrir, controles, showToast }) {
  const [versao, setVersao] = useState(0);
  const [ini, fim] = intervalo(tipo, dia, base.hoje);
  const [d, erro] = useDados(`/ferramentas/produtividade/equipe?ini=${ini}&fim=${fim}`, versao);
  const vincular = async (nome, colaborador_id) => {
    try { await api.put("/ferramentas/produtividade/vinculo", { nome, colaborador_id }); showToast("Nome vinculado."); setVersao((v) => v + 1); } catch (e) { showToast(e.message); }
  };
  const aus = (a) => [a.F && plural(a.F, "folga", "folgas"), a.FS && `${a.FS} FS`, a["FÉR"] && `${a["FÉR"]}d férias`, a.AT && `${a.AT}d atestado`, a.TR && `${a.TR}d treinamento`].filter(Boolean).join(", ") || "—";
  return (
    <>
      <div className="pr-controles" style={{ marginBottom: 14 }}>{controles}<span className="pr-mudo">{formatBR(ini)}{fim !== ini && ` a ${formatBR(fim)}`}</span></div>
      <ErrorBox error={erro} />
      {!d && !erro && <Spinner />}
      {d && ["N1", "N2", "Monitoramento"].map((s) => {
        const gente = d.pessoas.filter((p) => p.setor === s);
        return gente.length > 0 && (
          <div key={s} className="card" style={{ marginBottom: 16 }}>
            <h3 className="pr-titulo">{s}</h3>
            <div className="ft-tabela-wrap"><table className="pr-tabela">
              <thead><tr><th>Pessoa</th><th className="n">Dias trab.</th><th>Ausências</th><th className="n">O.S. abertas</th><th className="n">Evitadas</th><th className="n">Mantidas</th><th className="n">Sem análise</th><th className="n">Erradas</th><th className="n">Faltou informação</th></tr></thead>
              <tbody>{gente.map((p) => (
                <tr key={p.id}><td><button type="button" className="ft-link" onClick={() => abrir(p.id)}>{p.nome}</button></td><td className="n">{p.ausencias.T}</td><td>{aus(p.ausencias)}</td><td className="n">{p.os.abertas}</td><td className="n">{p.os.situacoes.evitada}</td><td className="n">{p.os.situacoes.mantida}</td><td className="n">{p.os.situacoes.nao_analisada}</td>
                  <td className="n">{p.os.erradas}{p.os.avaliadas > 0 && ` de ${p.os.avaliadas}`}</td><td className="n">{p.os.com_falta}{p.os.conferidas > 0 && ` (${pct(p.os.com_falta, p.os.conferidas)})`}</td></tr>
              ))}</tbody>
            </table></div>
          </div>
        );
      })}
      {d && d.sem_quem_abriu > 0 && <p className="pr-mudo">{plural(d.sem_quem_abriu, "O.S. do período está", "O.S. do período estão")} sem "quem abriu" e não entra{d.sem_quem_abriu === 1 ? "" : "m"} na conta de ninguém. A importação do IXC preenche.</p>}
      {d && d.sem_vinculo.length > 0 && (
        <details className="card">
          <summary style={{ cursor: "pointer", fontWeight: 600 }}>Nomes do IXC sem pessoa correspondente ({d.sem_vinculo.length})</summary>
          <p className="pr-mudo">Pode ser gente de outro setor. Se for da sua equipe com o nome abreviado diferente, escolha a pessoa.</p>
          {d.sem_vinculo.map((v) => (
            <div key={v.nome} className="pr-linha"><span>{v.nome} ({v.n} O.S.)</span>
              <select aria-label={`Pessoa de ${v.nome}`} value="" onChange={(e) => vincular(v.nome, e.target.value)}><option value="">Não é da equipe</option>{base.pessoas.map((p) => <option key={p.id} value={p.id}>{p.nome}</option>)}</select><span /></div>
          ))}
        </details>
      )}
    </>
  );
}

/** Gestão › Produtividade (Individual e Equipe). O colaborador vê só a própria, em "Minha produtividade". */
export default function Produtividade({ aba }) {
  const { toast, showToast } = useToast();
  const [versao, setVersao] = useState(0);
  const [base, erro] = useDados("/ferramentas/produtividade/pessoas", versao);
  const [tipo, setTipo] = useState("dia");
  const [dia, setDia] = useState(null);
  const [pessoa, setPessoa] = useState(null);
  const [confirma, setConfirma] = useState(null);

  if (!base) return (<><TopBar title="Produtividade" /><div className="content"><ErrorBox error={erro} />{!erro && <Spinner />}</div></>);
  const ontem = addDays(base.hoje, -1); // os dados são sempre do dia anterior
  const ref = dia || ontem;
  const quem = pessoa || base.pessoas[0]?.id;
  const mover = (n) => {
    const novo = tipo === "dia" ? addDays(ref, n) : tipo === "mes" ? `${shiftMonth(ref.slice(0, 7), n)}-01` : `${Number(ref.slice(0, 4)) + n}-01-01`;
    if (novo <= base.hoje) setDia(novo);
  };
  const noFim = tipo === "dia" ? ref >= base.hoje : tipo === "mes" ? ref.slice(0, 7) >= base.hoje.slice(0, 7) : ref.slice(0, 4) >= base.hoje.slice(0, 4);
  const trocar = (t) => { if (t !== tipo) { setTipo(t); setDia(null); } };
  const controles = (
    <>
      <div className="ft-seg" role="group" aria-label="Período">{[["dia", "Dia"], ["mes", "Mês"], ["ano", "Ano"]].map(([k, l]) => <button key={k} type="button" className={tipo === k ? "on" : ""} aria-pressed={tipo === k} onClick={() => trocar(k)}>{l}</button>)}</div>
      <button type="button" className="btn btn-ghost" aria-label="Período anterior" onClick={() => mover(-1)}>‹</button>
      <button type="button" className="btn btn-ghost" aria-label="Próximo período" disabled={noFim} onClick={() => mover(1)}>›</button>
    </>
  );
  const liberar = async (ok) => {
    setConfirma(null);
    if (!ok) return;
    try { await api.put("/ferramentas/produtividade/liberar", { liberada: !base.liberada }); setVersao((v) => v + 1); showToast(base.liberada ? "Tela fechada para a equipe." : "Tela aberta para a equipe."); } catch (e) { showToast(e.message); }
  };
  return (
    <>
      <TopBar title={aba === "equipe" ? "Produtividade da equipe" : base.gestor ? "Produtividade individual" : "Minha produtividade"} subtitle="N1, N2 e Monitoramento. Dados até o dia anterior." right={base.admin && (
        <button type="button" className="btn btn-ghost" onClick={() => setConfirma({ message: base.liberada ? "Fechar a tela para a equipe? Só a gestão continua vendo." : "Abrir a tela para a equipe? Cada pessoa passa a ver a própria produtividade e as anotações já feitas, sem nomes de colegas.", danger: base.liberada, confirmLabel: base.liberada ? "Fechar" : "Abrir" })}>{base.liberada ? "Aberta para a equipe" : "Só a gestão vê · abrir para a equipe"}</button>
      )} />
      <div className="content">
        {!quem ? <div className="card"><div className="empty">Nenhuma pessoa de N1, N2 ou Monitoramento nos seus setores.</div></div>
          : aba === "equipe" && base.gestor ? <Equipe base={base} tipo={tipo} dia={ref} controles={controles} showToast={showToast} abrir={(id) => { setPessoa(id); window.location.hash = "ft-produtividade"; }} />
            : <Individual base={base} pessoa={quem} setPessoa={setPessoa} tipo={tipo} dia={ref} controles={controles} showToast={showToast} abrir={setDia} />}
      </div>
      <ConfirmModal state={confirma} onResolve={liberar} />
      <Toast toast={toast} />
    </>
  );
}
