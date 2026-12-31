import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { ConfirmModal, ErrorBox, Spinner, Toast, TopBar } from "../components/UI";
import { useToast } from "../lib/hooks";
import { addDays, daysInMonth, formatBR, monthLabel, shiftMonth, weekdayAbbrev } from "../lib/helpers";
import { dataHora, num } from "./util";
import "./produtividade.css";

const AUS = { F: "Folga", FS: "FS", FÉR: "Férias", AT: "Atestado", TR: "Treinamento", SOL: "Folga pedida" };
const SIT = {
  evitada: ["Visita evitada", "#2F6FE8"], resolvida: ["Resolvida, falta baixar", "#7FA6F2"], mantida: ["Visita mantida", "#37393E"], massiva: ["Rede ou massiva", "#A32E42"],
  em_analise: ["Em análise", "#8A6A3A"], resolvida_foi: ["Resolvida, mas o técnico foi", "#B5651D"], nao_analisada: ["Não passou pela análise", "#7B818C"],
  tecnico_foi: ["Técnico foi", "#4A5160"], foi_normal: ["Técnico foi e estava normal", "#C98A2E"], sem_diagnostico: ["Sem diagnóstico", "#A9AFB9"],
};
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const plural = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
const pct = (a, b) => (b ? `${((100 * a) / b).toFixed(1).replace(".", ",")}%` : "—");
const TIPOS = [["tel", "Telefone", "#2F6FE8"], ["wa", "WhatsApp", "#1E8E5A"], ["tec", "Técnicos", "#EDBE3B"], ["ativos", "Feitos por ele(a)", "#7B818C"]];
const somaAt = (a) => (a ? a.tel + a.wa + a.tec + a.ativos : 0);
const porc = (v) => (v === null || v === undefined ? "—" : `${String(v).replace(".", ",")}%`);
/** Segundos -> 45s, 2min05s, 14min, 1h20 */
const tempo = (t) => (t === null || t === undefined ? "—" : t < 60 ? `${t}s` : t < 600 ? `${Math.floor(t / 60)}min${String(t % 60).padStart(2, "0")}s` : t < 3600 ? `${Math.floor(t / 60)}min` : t < 172800 ? `${Math.floor(t / 3600)}h${String(Math.floor((t % 3600) / 60)).padStart(2, "0")}` : `${dec(Math.round(t / 8640) / 10)} dias`);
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
  // duas colunas por período, cada uma com a sua escala: há muito menos O.S. do que atendimento
  const duas = itens.some((i) => i.os !== undefined);
  const teto = (v, m) => Math.max(1, ...itens.map((i) => Math.max(i[v] || 0, i[m] || 0)));
  const max = teto("valor", "media");
  const maxOs = teto("os", "osMedia");
  const alt = (v) => (150 * v) / max;
  const altOs = (v) => (105 * v) / maxOs; // mais baixa que a de atendimentos
  const curto = (v) => (v > 9999 ? `${Math.round(v / 1000)}k` : v);
  const media = (v) => (v ? `, média da equipe ${dec(v)}` : "");
  return (
    <>
      <div className={`pr-colunas${itens.length > 20 ? " muitas" : ""}`}>
        {itens.map((i, k) => {
          const parado = i.ausencia && !i.valor && !i.os;
          const lido = i.partes ? `${num(i.valor)} atendimentos${i.valor ? ` (${TIPOS.filter(([t]) => i.partes[t]).map(([t, n]) => `${n.toLowerCase()} ${i.partes[t]}`).join(", ")})` : ""}` : `${i.valor} O.S.`;
          const texto = `${i.titulo}: ${parado ? AUS[i.ausencia] : `${lido}${media(i.media)}${duas ? `; ${num(i.os)} O.S.${media(i.osMedia)}` : ""}`}${i.nota ? ", com anotação" : ""}`;
          return (
            <button key={i.id} type="button" title={texto} aria-label={texto} aria-pressed={!!i.ativo} onClick={() => onAbrir(i.id)}>
              <div className={`pr-area${duas && !parado ? " duas" : ""}`}>
                {parado ? <span className={`pr-aus ${i.ausencia}`}>{AUS[i.ausencia]}</span> : (
                  <>
                    <div className="pr-col">
                      {i.valor > 0 && <span className="pr-valor">{curto(i.valor)}</span>}
                      {i.partes ? <span className="pr-pilha">{TIPOS.map(([t, , cor]) => i.partes[t] > 0 && <i key={t} style={{ height: alt(i.partes[t]), background: cor }} />)}</span> : <span className="pr-barra" style={{ height: alt(i.valor) }} />}
                      {i.media > 0 && <span className="pr-media" style={{ bottom: alt(i.media) }} />}
                    </div>
                    {duas && (
                      <div className="pr-col os">
                        {i.os > 0 && <span className="pr-valor">{curto(i.os)}</span>}
                        <span className="pr-barra" style={{ height: altOs(i.os) }} />
                        {i.osMedia > 0 && <span className="pr-media" style={{ bottom: altOs(i.osMedia) }} />}
                      </div>
                    )}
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
      {itens.some((i) => i.partes) && <div className="pr-legenda" style={{ marginTop: 8 }}>{TIPOS.map(([k, n, cor]) => <span key={k}><i style={{ background: cor }} />{n}</span>)}{duas && <span><i style={{ background: "var(--primary-ink)" }} />O.S. abertas</span>}</div>}
      <p className="pr-mudo" style={{ margin: "8px 0 0" }}>{duas && "A coluna das O.S. tem escala própria: compare pelo número em cima. "}Linha tracejada: média por pessoa da equipe. ● marca dia com anotação. FS é folga sindicato.</p>
    </>
  );
}

const ZERO = { tel: 0, wa: 0, tec: 0, ativos: 0 };
const mais = (a, b) => (b ? { tel: a.tel + b.tel, wa: a.wa + b.wa, tec: a.tec + b.tec, ativos: a.ativos + b.ativos } : a);
/** Colunas do período: atendimentos (empilhados por canal) e O.S. Sem Comunica, só as O.S. */
const medida = (at, partes, media, os, osMedia) => (at ? { valor: somaAt(partes), partes: partes || ZERO, media, os, osMedia } : { valor: os, media: osMedia, os: undefined });

const porDia = (dias, ativo, at) => dias.map((d) => ({ id: d.data, titulo: `${formatBR(d.data)}, ${weekdayAbbrev(d.data).toLowerCase()}`, rotulo: String(Number(d.data.slice(8))), ...medida(at, d.at, d.at_media, d.os, d.media), ausencia: d.ausencia, nota: d.nota, ativo: d.data === ativo }));

function porMes({ dias, meses: medias }, ativo, at) {
  const ano = dias[0].data.slice(0, 4);
  const meses = {};
  // os 12 meses aparecem sempre, mesmo os que ainda não têm dado
  MESES.forEach((nome, i) => { const m = `${ano}-${String(i + 1).padStart(2, "0")}`; const md = medias.find((x) => x.mes === m); meses[m] = { id: `${m}-01`, titulo: monthLabel(m), rotulo: nome, os: 0, at: ZERO, fora: 0, nota: false, atMedia: md?.at_media, osMedia: md?.media, ativo: m === ativo }; });
  dias.forEach((d) => {
    const m = meses[d.data.slice(0, 7)];
    m.os += d.os;
    m.at = mais(m.at, d.at);
    if (d.ausencia === "FÉR" || d.ausencia === "AT") m.fora += 1;
    if (d.nota) m.nota = true;
  });
  return Object.values(meses).map((m) => ({ ...m, ...medida(at, m.at, m.atMedia, m.os, m.osMedia), extra: m.fora ? `-${m.fora}d` : "" }));
}

/** Uma barra por ano, a partir de 2026. */
const porAno = (anos, ativo, at) => anos.map((d) => { const a = d.ini.slice(0, 4); return { id: `${a}-01-01`, titulo: a, rotulo: a, ...medida(at, d.dias.reduce((t, x) => mais(t, x.at), ZERO), d.atend?.media_total, d.os.abertas, d.media?.abertas), nota: d.anotacoes.length > 0, ativo: a === ativo }; });

/** Números do Comunica no período: WhatsApp, telefone, satisfação, motivo, retorno e técnicos. */
function Atendimentos({ d }) {
  const { eu, equipe, meta } = d.atend;
  const bom = (v, m, menor) => (v === null || v === undefined || !m ? "" : (menor ? v <= m : v >= m) ? " bom" : " ruim");
  const canal = (nome, k, prazo) => (
    <div className="card">
      <h3 className="pr-titulo">{nome}: {num(eu[k].n)}</h3>
      {k === "wa" && <p className="pr-mudo" style={{ margin: 0 }}>Inclui o webchat.</p>}
      <div className="pr-kpis">
        <div><b>{tempo(eu[k].tme)}</b><span>TME · espera</span><small>equipe {tempo(equipe[k].tme)}</small></div>
        <div><b>{tempo(eu[k].tma)}</b><span>TMA · atendimento</span><small>equipe {tempo(equipe[k].tma)}</small></div>
        <div><b>{porc(eu[k].no_prazo)}</b><span>atendido em até {prazo}</span><small>{meta[k] ? `meta ${meta[k]}% · ` : ""}equipe {porc(equipe[k].no_prazo)}</small></div>
      </div>
    </div>
  );
  const v = eu.volta;
  return (
    <>
      <div className="pr-grade">{canal("WhatsApp", "wa", "5 min")}{canal("Telefone", "tel", "60 s")}</div>
      <div className="card" style={{ marginTop: 16 }}>
        <h3 className="pr-titulo">Qualidade</h3>
        <div className="pr-kpis cinco">
          <div><b className={`pr-cor${bom(eu.satisfacao, meta.sat)}`}>{porc(eu.satisfacao)}</b><span>satisfação do cliente</span><small>{meta.sat ? `meta ${meta.sat}% · ` : ""}{plural(eu.avaliacoes, "avaliação", "avaliações")} · equipe {porc(equipe.satisfacao)}</small></div>
          <div><b className={`pr-cor${bom(eu.motivo, meta.motivo)}`}>{porc(eu.motivo)}</b><span>encerrado com motivo</span><small>meta {meta.motivo}% · equipe {porc(equipe.motivo)}</small></div>
          <div><b className={`pr-cor${v.base_fechada === v.base || v.mesmo > meta.volta ? bom(v.mesmo, meta.volta, true) : ""}`}>{porc(v.mesmo)}</b><span>cliente voltou em 30 dias, mesmo assunto</span><small>{meta.volta ? `meta até ${meta.volta}% · ` : ""}equipe {porc(equipe.volta.mesmo)}</small></div>
          <div><b>{porc(v.outro)}</b><span>cliente voltou em 30 dias, outro assunto</span><small>sem meta · equipe {porc(equipe.volta.outro)}</small></div>
          {d.remota && <div><b className={`pr-cor${bom(d.remota.eu?.pct, d.remota.meta)}`}>{porc(d.remota.eu?.pct)}{d.remota.eu?.evitadas > 0 && <em className={`pr-real${bom(d.remota.eu.real, d.remota.meta)}`}>real {porc(d.remota.eu.real)}</em>}</b><span>resolução remota, sem abrir O.S.</span><small>{d.remota.eu ? `${num(d.remota.eu.sem_os)} de ${num(d.remota.eu.base)} · ` : ""}{d.remota.meta ? `meta ${d.remota.meta}% · ` : ""}equipe {porc(d.remota.equipe?.pct)}{d.remota.equipe?.evitadas > 0 && `, real ${porc(d.remota.equipe.real)}`}</small>{d.remota.eu?.evitadas > 0 && <small> · real conta {plural(d.remota.eu.evitadas, "visita evitada", "visitas evitadas")}</small>}</div>}
          <div><b>{num(eu.tecnicos.n)}</b><span>atendimentos a técnicos</span><small>TMA {tempo(eu.tecnicos.tma)}</small></div>
        </div>
        {d.remota && <p className="pr-mudo" style={{ margin: "10px 0 0" }}>Resolução remota: atendimentos de suporte do cliente (motivo ST) menos as O.S. que a pessoa abriu. O real soma de volta as visitas evitadas: a O.S. foi aberta, mas a equipe resolveu sem o técnico ir.{(d.ini < d.remota.de || d.fim > d.remota.ate) && (d.remota.ate < d.remota.de ? " Aparece depois da importação do IXC." : d.ini > d.remota.ate || d.fim < d.remota.de ? ` Só há dados de ${formatBR(d.remota.de)} a ${formatBR(d.remota.ate)}.` : ` Aqui conta de ${formatBR(d.ini > d.remota.de ? d.ini : d.remota.de)} a ${formatBR(d.fim < d.remota.ate ? d.fim : d.remota.ate)}, que é onde há O.S. importada.`)}</p>}
        {v.base > v.base_fechada && <p className="pr-alerta"><b>Retorno em 30 dias ainda aberto, pode subir.</b> A conta olha os 30 dias depois de cada atendimento. Esse prazo só terminou para atendimentos até {formatBR(d.atend.fechado_ate)}. {v.base_fechada ? `Só com os completos: ${porc(v.mesmo_fechado)} no mesmo assunto.` : "Por enquanto não entra nos pontos."}</p>}
      </div>
    </>
  );
}

/** Chamados do N2. O tempo por ligação e WhatsApp é o TMA do Comunica: o Zammad só registra e-mail. */
function Zammad({ d }) {
  const { eu, equipe, meta } = d.zammad;
  const a = d.atend?.eu;
  return (
    <div className="card" style={{ marginTop: 16 }}>
      <h3 className="pr-titulo">Chamados do Zammad: {num(eu.n)}</h3>
      <p className="pr-mudo" style={{ margin: 0 }}>Conta para o responsável, no dia da abertura. Dados até {formatBR(d.zammad.ate)}.</p>
      <div className="pr-kpis cinco">
        <div><b className={`pr-cor${eu.no_prazo === null ? "" : eu.no_prazo >= meta ? " bom" : " ruim"}`}>{porc(eu.no_prazo)}</b><span>1ª tratativa em até 4 h</span><small>meta {meta}% · equipe {porc(equipe.no_prazo)}</small></div>
        <div><b>{tempo(eu.primeira)}</b><span>tempo típico até a 1ª tratativa</span><small>equipe {tempo(equipe.primeira)}</small></div>
        <div><b>{tempo(eu.fechamento)}</b><span>tempo típico até fechar</span><small>equipe {tempo(equipe.fechamento)}</small></div>
        <div><b>{num(eu.abertos)}</b><span>ainda abertos</span><small>{equipe.media === null ? "" : `média de chamados por pessoa: ${dec(equipe.media)}`}</small></div>
      </div>
      {a && <p className="pr-mudo" style={{ margin: "12px 0 0" }}>Tempo por tipo de tratativa: WhatsApp {tempo(a.wa.tma)} · ligação {tempo(a.tel.tma)} · chamado {tempo(eu.fechamento)} até fechar. No chamado o prazo corre dia e noite.</p>}
    </div>
  );
}

const faixa = (n) => (n >= 90 ? ["Destaque", "aprovada"] : n >= 80 ? ["No caminho", "pendente"] : ["Precisa de apoio", "rejeitada"]);

function Pontos({ p, tipo }) {
  if (!p) return <div className="card"><h3 className="pr-titulo">Pontos</h3><div className="empty">Sem pontuação neste período. No Monitoramento, os pontos começam quando o PRTG entrar.</div></div>;
  const [nome, cor] = faixa(p.total);
  return (
    <div className="card">
      <h3 className="pr-titulo">Pontos: {p.total} de 100 <span className={`pill ${cor}`}>{nome}</span></h3>
      <p className="pr-mudo" style={{ margin: "0 0 8px" }}>{p.posicao}ª posição de {p.de} no setor · média da equipe {p.media}.{tipo !== "mes" && " A posição que vale é a do mês."}</p>
      {p.itens.map((i) => (
        <div key={i.nome} className="pr-linha" title={i.regra}><span>{i.nome}<br /><small className="pr-mudo">{i.regra}</small></span><div className="pr-trilho"><i style={{ width: `${i.feito === null ? 0 : (100 * i.feito) / i.peso}%` }} /></div><b>{i.feito === null ? "sem dado" : `${dec(i.feito)} de ${i.peso}`}</b></div>
      ))}
      <p className="pr-mudo" style={{ margin: "8px 0 0" }}>Item sem dado sai da conta. Folga, férias e atestado não tiram pontos.</p>
    </div>
  );
}

/** Uma barra por hora do dia escolhido, da primeira à última hora com movimento na equipe. */
function porHora({ horas, media_horas: medias }, ativa) {
  const todas = [...horas.map((h) => h.hora), ...medias.map((m) => m.hora)];
  if (!todas.length) return [];
  const ini = Math.min(...todas);
  return Array.from({ length: Math.max(...todas) - ini + 1 }, (_, k) => {
    const hora = ini + k;
    const h = horas.find((x) => x.hora === hora);
    return { id: hora, titulo: `${hora}h às ${hora + 1}h`, rotulo: `${hora}h`, ...medida(true, h, medias.find((m) => m.hora === hora)?.media), ativo: hora === ativa };
  });
}

function QuadroOs({ d }) {
  const { os, lista } = d;
  const [aberta, setAberta] = useState(false);
  const presentes = Object.keys(SIT).filter((k) => os.situacoes[k]);
  return (
    <div className="card">
      <h3 className="pr-titulo">O.S. abertas: {os.abertas}</h3>
      <p className="pr-mudo" style={{ margin: 0 }}>{d.ini < d.inicio_analise && d.inicio_os < d.inicio_analise ? `Até ${formatBR(addDays(d.inicio_analise, -1))} vem do IXC: quantidade, motivo e desfecho, sem conferência da abertura. Depois, da Análise de O.S.` : `Vem da Análise de O.S. O histórico começa em ${formatBR(d.inicio_os)}.`}</p>
      {!os.abertas ? <div className="empty">Nenhuma O.S. aberta no período.</div> : (
        <>
          <div className="pr-faixa">{presentes.map((k) => <i key={k} title={`${SIT[k][0]}: ${os.situacoes[k]}`} style={{ width: `${(100 * os.situacoes[k]) / os.abertas}%`, background: SIT[k][1] }}>{os.situacoes[k]}</i>)}</div>
          <div className="pr-legenda">{presentes.map((k) => <span key={k}><i style={{ background: SIT[k][1] }} />{SIT[k][0]} {os.situacoes[k]}</span>)}</div>
          <button type="button" className="ft-link" style={{ marginTop: 12 }} aria-expanded={aberta} onClick={() => setAberta((a) => !a)}>{aberta ? "Esconder a lista" : "Ver a lista de O.S."}</button>
          {aberta && (
            <div className="ft-tabela-wrap"><table className="pr-tabela"><thead><tr><th>O.S.</th><th>Aberta em</th><th>Motivo</th><th>Situação</th><th>O que faltou</th></tr></thead>
              <tbody>{lista.map((o) => <tr key={o.os_id}><td className="mono">{o.os_id}</td><td>{formatBR(o.dia)}</td><td>{o.motivo || "—"}</td><td>{SIT[o.situacao][0]}{o.errada && <><br /><span className="pill rejeitada">Aberta errada</span></>}</td><td>{o.falta.join("; ") || "—"}</td></tr>)}</tbody></table></div>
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

/** Período que vale para o relatório inteiro, com a data (e a hora) para escolher direto. */
function Periodo({ tipo, ini, fim, dia, hoje, abrir, hora, setHora }) {
  const ontem = addDays(hoje, -1);
  const ultimo = fim > ontem && ini <= ontem ? ontem : fim; // os dados vão até ontem
  const hh = (n) => String(n).padStart(2, "0");
  return (
    <div className="pr-periodo">
      {(tipo === "dia" || tipo === "hora") && <input type="date" aria-label="Data do relatório" value={dia} min="2026-01-01" max={hoje} onChange={(e) => e.target.value >= "2026-01-01" && e.target.value <= hoje && abrir(e.target.value)} />}
      {tipo === "hora" && <select aria-label="Hora do relatório" value={hora ?? ""} onChange={(e) => setHora(e.target.value === "" ? null : Number(e.target.value))}><option value="">Dia inteiro</option>{Array.from({ length: 24 }, (_, i) => <option key={i} value={i}>{hh(i)}:00 às {hh(i)}:59</option>)}</select>}
      {tipo === "mes" && <input type="month" aria-label="Mês do relatório" value={dia.slice(0, 7)} min="2026-01" max={hoje.slice(0, 7)} onChange={(e) => /^\d{4}-\d\d$/.test(e.target.value) && e.target.value >= "2026-01" && e.target.value <= hoje.slice(0, 7) && abrir(`${e.target.value}-01`)} />}
      <span>Relatório de <b>{formatBR(ini)} {hora === null ? "00:00" : `${hh(hora)}:00`}</b> a <b>{formatBR(ultimo)} {hora === null ? "23:59" : `${hh(hora)}:59`}</b></span>
      {hora !== null && <small>O.S. não têm horário: aparecem as do dia.</small>}
    </div>
  );
}

function Individual({ base, pessoa, setPessoa, tipo, hora, dia, abrir, controles, showToast }) {
  const [versao, setVersao] = useState(0);
  const [ini, fim] = intervalo(tipo, dia, base.hoje);
  const url = (a, b) => `/ferramentas/produtividade/individual?colaborador_id=${encodeURIComponent(pessoa)}&ini=${a}&fim=${b}`;
  const [horaSel, setHoraSel] = useState(null); // na visão Hora, null = dia inteiro
  const h = hora ? horaSel : null;
  const [d, erro] = useDados(url(ini, fim) + (h === null ? "" : `&hora=${h}`), versao);
  // Gráfico: em "Dia" uma barra por dia do mês, em "Mês" uma por mês do ano, em "Ano" uma por ano.
  const anos = [];
  for (let a = 2026; a <= Number(base.hoje.slice(0, 4)); a += 1) anos.push(String(a));
  const janela = useVarios(tipo === "ano" ? anos.map((a) => url(...intervalo("ano", `${a}-01-01`, base.hoje))) : [url(...intervalo(tipo === "dia" ? "mes" : "ano", dia, base.hoje))], versao);
  const mudou = useCallback(() => setVersao((v) => v + 1), []);
  if (erro) return <ErrorBox error={erro} />;
  if (!d) return <Spinner />;
  const { os, media, atend } = d;
  const at = !!atend;
  const hojeAus = tipo === "dia" ? d.dias[0]?.ausencia : null;
  const doGrafico = hora ? (atend ? porHora(atend, h) : []) : !janela?.length ? null : tipo === "ano" ? porAno(janela, dia.slice(0, 4), at) : tipo === "mes" ? porMes(janela[0], dia.slice(0, 7), at) : porDia(janela[0].dias, dia, at);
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
            <Periodo tipo={hora ? "hora" : tipo} ini={ini} fim={fim} dia={dia} hoje={base.hoje} abrir={abrir} hora={h} setHora={setHoraSel} />
          </div>
        </div>
        <div className="pr-nums">
          {atend && <div><b>{num(atend.eu.total)}</b><span>atendimentos</span><small>{atend.media_total ? `equipe ${dec(atend.media_total)}` : ""}</small></div>}
          <div><b>{os.abertas}</b><span>O.S. abertas</span><small>{eq(media?.abertas)}</small></div>
          <div><b>{os.situacoes.evitada}</b><span>visitas evitadas</span><small>{eq(media?.evitadas)}</small></div>
          <div><b>{os.situacoes.mantida}</b><span>visitas mantidas</span></div>
          {os.situacoes.tecnico_foi + os.situacoes.foi_normal > 0 && <div><b>{num(os.situacoes.foi_normal)}</b><span>técnico foi e estava normal</span><small>{pct(os.situacoes.foi_normal, os.situacoes.foi_normal + os.situacoes.tecnico_foi)} das visitas feitas</small></div>}
          <div><b>{os.erradas}</b><span>abertas erradas</span><small>{os.avaliadas ? `${pct(os.erradas, os.avaliadas)} de ${os.avaliadas} avaliadas` : "nenhuma avaliada"}{media?.erradas_pct != null && ` · ${eq(media.erradas_pct, "%")}`}</small></div>
          <div><b>{os.com_falta}</b><span>faltou informação</span><small>{os.conferidas ? `${pct(os.com_falta, os.conferidas)} de ${os.conferidas} conferidas` : "nenhuma conferida"}{media?.falta_pct != null && ` · ${eq(media.falta_pct, "%")}`}</small></div>
        </div>
      </div>
      <div className="card" style={{ marginTop: 16 }}>
        <div className="pr-topo">
          <h3 className="pr-titulo">{hora ? "Atendimentos" : at ? "Atendimentos e O.S." : "O.S. abertas"} {hora ? `por hora em ${formatBR(dia)}` : tipo === "ano" ? "por ano" : tipo === "mes" ? `por mês em ${dia.slice(0, 4)}` : `por dia em ${monthLabel(dia.slice(0, 7))}`}</h3>
        </div>
        <p className="pr-mudo" style={{ margin: 0 }}>{hora ? "Pela hora em que o atendimento foi aberto. Clique na hora para ver o relatório só dela; clique de novo para voltar ao dia inteiro." : tipo === "ano" ? "Clique no ano para ver o resumo dele." : tipo === "mes" ? "Clique no mês para ver o resumo dele. Em azul, os dias de férias ou atestado." : "Clique no dia para ver o resumo dele."} {hora && !atend ? "Aparece depois da importação do Comunica." : at ? `Dados do Comunica até ${formatBR(atend.ate)}.${hora ? "" : ` O.S. desde ${formatBR(d.inicio_os)}.`}` : `O histórico de O.S. começa em ${formatBR(d.inicio_os)}.`}</p>
        {!doGrafico ? <Spinner /> : !doGrafico.length ? <div className="empty">Nenhum atendimento da equipe neste dia.</div> : <Colunas itens={doGrafico} onAbrir={hora ? (x) => setHoraSel(x === h ? null : x) : abrir} />}
      </div>
      {atend && <Atendimentos d={d} />}
      {d.zammad && <Zammad d={d} />}
      {atend && h === null && <div style={{ marginTop: 16 }}><Pontos p={atend.pontos} tipo={tipo} /></div>}
      <div className="pr-grade">
        <QuadroOs key={`${pessoa}${ini}${fim}`} d={d} />
        <div className="card">
          <h3 className="pr-titulo">O que mais faltou na abertura</h3>
          <p className="pr-mudo" style={{ margin: "0 0 8px" }}>Pela pré-análise automática. Uma O.S. pode ter mais de um item.{d.ini < d.inicio_analise && ` Só há conferência a partir de ${formatBR(d.inicio_analise)}.`}</p>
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
              <thead><tr><th>Pessoa</th><th className="n">Dias trab.</th><th>Ausências</th>{d.comunica_ate && <><th className="n">WhatsApp</th><th className="n">Telefone</th><th className="n">Técnicos</th><th className="n">Satisfação</th><th className="n">Com motivo</th><th className="n">Voltou, mesmo assunto</th><th className="n">Resolução remota</th><th className="n">Pontos</th></>}{d.zammad_ate && s !== "N1" && <><th className="n">Chamados</th><th className="n">Tratados em 4 h</th></>}<th className="n">O.S. abertas</th><th className="n">Evitadas</th><th className="n">Mantidas</th><th className="n">Sem análise</th><th className="n">Erradas</th><th className="n">Faltou informação</th></tr></thead>
              <tbody>{gente.map((p) => (
                <tr key={p.id}><td><button type="button" className="btn btn-ghost btn-sm pr-pessoa" title="Abrir a produtividade individual" onClick={() => abrir(p.id)}>{p.nome}<span aria-hidden="true">›</span></button></td><td className="n">{p.ausencias.T}</td><td>{aus(p.ausencias)}</td>{d.comunica_ate && <><td className="n">{num(p.atend.wa.n)}</td><td className="n">{num(p.atend.tel.n)}</td><td className="n">{num(p.atend.tecnicos.n)}</td><td className="n">{porc(p.atend.satisfacao)}</td><td className="n">{porc(p.atend.motivo)}</td><td className="n">{porc(p.atend.volta.mesmo)}{p.atend.volta.base > p.atend.volta.base_fechada && "*"}</td><td className="n" title={p.remota ? `${p.remota.sem_os} de ${p.remota.base} sem abrir O.S.` : undefined}>{porc(p.remota?.pct)}{p.remota?.evitadas > 0 && <><br /><small className="pr-mudo">real {porc(p.remota.real)}</small></>}</td><td className="n"><b>{p.pontos ?? "—"}</b></td></>}{d.zammad_ate && s !== "N1" && <><td className="n">{p.zammad?.n ?? 0}</td><td className="n">{porc(p.zammad?.no_prazo)}</td></>}<td className="n">{p.os.abertas}</td><td className="n">{p.os.situacoes.evitada}</td><td className="n">{p.os.situacoes.mantida}</td><td className="n">{p.os.situacoes.nao_analisada}</td>
                  <td className="n">{p.os.erradas}{p.os.avaliadas > 0 && ` de ${p.os.avaliadas}`}</td><td className="n">{p.os.com_falta}{p.os.conferidas > 0 && ` (${pct(p.os.com_falta, p.os.conferidas)})`}</td></tr>
              ))}</tbody>
            </table></div>
          </div>
        );
      })}
      {d && d.comunica_ate && <p className="pr-mudo">* Retorno parcial: os 30 dias só estão completos para atendimentos até {formatBR(d.fechado_ate)}. Comunica atualizado até {formatBR(d.comunica_ate)}.</p>}
      {d && d.sem_quem_abriu > 0 && <p className="pr-mudo">{plural(d.sem_quem_abriu, "O.S. do período está", "O.S. do período estão")} sem "quem abriu" e não entra{d.sem_quem_abriu === 1 ? "" : "m"} na conta de ninguém. A importação do IXC preenche.</p>}
      {d && d.sem_vinculo.length > 0 && (
        <details className="card">
          <summary style={{ cursor: "pointer", fontWeight: 600 }}>Nomes do IXC, do Comunica e do Zammad sem pessoa correspondente ({d.sem_vinculo.length})</summary>
          <p className="pr-mudo">Pode ser gente de outro setor. Se for da sua equipe com o nome abreviado diferente, escolha a pessoa.</p>
          {d.sem_vinculo.map((v) => (
            <div key={v.nome} className="pr-linha"><span>{v.nome} ({num(v.n)})</span>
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
  const porDiaOuHora = tipo === "dia" || tipo === "hora";
  const base_ = porDiaOuHora ? "dia" : tipo; // Hora usa os dados do dia
  const mover = (n) => {
    const novo = porDiaOuHora ? addDays(ref, n) : tipo === "mes" ? `${shiftMonth(ref.slice(0, 7), n)}-01` : `${Number(ref.slice(0, 4)) + n}-01-01`;
    if (novo <= base.hoje) setDia(novo);
  };
  const noFim = porDiaOuHora ? ref >= base.hoje : tipo === "mes" ? ref.slice(0, 7) >= base.hoje.slice(0, 7) : ref.slice(0, 4) >= base.hoje.slice(0, 4);
  const trocar = (t) => { if (t !== tipo) { if (!(porDiaOuHora && (t === "dia" || t === "hora"))) setDia(null); setTipo(t); } };
  const controles = (
    <>
      <div className="ft-seg" role="group" aria-label="Período">{[...(aba === "equipe" ? [] : [["hora", "Hora"]]), ["dia", "Dia"], ["mes", "Mês"], ["ano", "Ano"]].map(([k, l]) => <button key={k} type="button" className={(aba === "equipe" ? base_ : tipo) === k ? "on" : ""} aria-pressed={(aba === "equipe" ? base_ : tipo) === k} onClick={() => trocar(k)}>{l}</button>)}</div>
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
          : aba === "equipe" && base.gestor ? <Equipe base={base} tipo={base_} dia={ref} controles={controles} showToast={showToast} abrir={(id) => { setPessoa(id); window.location.hash = "ft-produtividade"; }} />
            : <Individual base={base} pessoa={quem} setPessoa={setPessoa} tipo={base_} hora={tipo === "hora"} dia={ref} controles={controles} showToast={showToast} abrir={setDia} />}
      </div>
      <ConfirmModal state={confirma} onResolve={liberar} />
      <Toast toast={toast} />
    </>
  );
}
