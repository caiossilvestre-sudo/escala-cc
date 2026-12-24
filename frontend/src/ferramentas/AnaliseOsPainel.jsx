import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Spinner, ErrorBox } from "../components/UI";
import AnaliseOsImportar from "./AnaliseOsImportar";
import { dataHora } from "./util";
import { CONTATO, Quem, Situacao, dataBR, resumoAbertura } from "./analiseOsUtil";

const PERIODOS = [[1, "Hoje"], [7, "7 dias"], [30, "30 dias"], [90, "90 dias"]];

function Periodo({ dias, setDias }) {
  return (
    <div className="ft-seg" role="group" aria-label="Período">
      {PERIODOS.map(([d, l]) => <button key={d} type="button" className={dias === d ? "on" : ""} aria-pressed={dias === d} onClick={() => setDias(d)}>{l}</button>)}
    </div>
  );
}

function useDados(caminho) {
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    let vale = true;
    setErro("");
    api.get(caminho).then((r) => vale && setDados(r)).catch((e) => vale && setErro(e.message));
    return () => { vale = false; };
  }, [caminho]);
  return [dados, erro];
}

function Barras({ itens, vazio = "Nada no período." }) {
  const max = Math.max(1, ...itens.map((i) => i.qtd));
  if (!itens.some((i) => i.qtd)) return <div className="empty">{vazio}</div>;
  return itens.map((i) => (
    <div className="ao-barra" key={i.nome}><span title={i.nome}>{i.nome.replace(/^ST - /, "")}</span><i><u style={{ width: `${((i.destaque ?? i.qtd) / max) * 100}%` }} />{i.destaque !== undefined && <s style={{ width: `${((i.qtd - i.destaque) / max) * 100}%` }} />}</i><b className="mono">{i.qtd}</b></div>
  ));
}

export function AnaliseOsPainel() {
  const [dias, setDias] = useState(7);
  const [d, erro] = useDados(`/ferramentas/analise-os/painel?dias=${dias}`);
  const Numero = ({ n, rotulo, cor }) => <div className="card stat"><div className="num" style={{ color: cor }}>{n}</div><div className="label">{rotulo}</div></div>;
  return (
    <>
      <div style={{ marginBottom: 12 }}><Periodo dias={dias} setDias={setDias} /></div>
      <ErrorBox error={erro} />
      {!d ? (!erro && <Spinner />) : (
        <>
          {d.falta_agenda > 0 && <div className="warn-box">{d.falta_agenda} O.S. resolvida(s) sem visita ainda não está(ão) como "Normalizada" na agenda. Avise o COP.</div>}
          {d.reagendar > 0 && <div className="warn-box">{d.reagendar} O.S. já saiu/saíram da agenda, mas o cliente precisa do técnico. Peça ao COP para reagendar.</div>}
          {d.importacao?.atrasada && <div className="warn-box">Ninguém importou os relatórios do IXC desde {dataHora(d.importacao.em)}. Importe em Retorno do técnico.</div>}
          <div className="pp-stats">
            <Numero n={d.evitadas} rotulo="visitas evitadas" cor="var(--primary-ink)" />
            <Numero n={d.analisadas} rotulo="O.S. analisadas" />
            <Numero n={d.pendentes} rotulo="pendentes agora" cor={d.pendentes ? "var(--pendente)" : undefined} />
            <Numero n={d.contato_pendente} rotulo="faltam contato com o cliente" cor={d.contato_pendente ? "var(--pendente)" : undefined} />
            <Numero n={d.incorretas} rotulo="aberturas incorretas" />
            <Numero n={d.baixadas ? `${d.sem_intervencao} de ${d.baixadas}` : "—"} rotulo="visitas sem intervenção" cor={d.sem_intervencao ? "var(--danger)" : undefined} />
          </div>
          <div className="ao-paineis">
            {dias > 1 && d.por_dia.length > 0 && (
              <div className="card"><div className="section-title">Análises por dia</div>
                <Barras itens={d.por_dia.filter((x, i, a) => a.length <= 7 || x.total).map((x) => ({ nome: dataBR(x.dia).slice(0, 5), qtd: x.total, destaque: x.evitadas }))} vazio="Nenhuma análise no período." />
                <div className="legend"><span className="item"><span className="sw" style={{ background: "var(--primary)" }} />Resolvidas sem visita</span><span className="item"><span className="sw" style={{ background: "#B9BEC8" }} />Demais resultados</span></div>
              </div>
            )}
            <div className="card"><div className="section-title">Resultado das análises</div><Barras itens={d.resultados} vazio="Nenhuma análise no período." /></div>
            <div className="card"><div className="section-title">Retorno das visitas</div><Barras itens={d.retornos} vazio="Nenhuma O.S. baixada no período." /></div>
            <div className="card"><div className="section-title">Visitas sem intervenção, por motivo</div><Barras itens={d.sem_por_motivo} vazio="Nenhuma no período." /></div>
            <div className="card"><div className="section-title">Visitas sem intervenção, por quem abriu</div><Barras itens={d.sem_por_quem_abriu} vazio="Nenhuma no período." /></div>
            <div className="card"><div className="section-title">Visita mantida: cliente insatisfeito ({d.insatisfeitos.length})</div>
              {!d.insatisfeitos.length ? <div className="empty">Nenhum no período.</div> : <div className="ao-insat">{d.insatisfeitos.map((i) => (
                <div key={i.os_id}><span className="mono">{i.os_id}</span> <b>{i.cliente}</b><div>{i.observacao}</div><div className="pp-dica">{i.nomenclatura} · Análise: {i.analista}{i.contato_por && ` · Contato: ${i.contato_por}`} · {dataBR(i.dia)}</div></div>))}</div>}
            </div>
            <div className="card"><div className="section-title">Análises por pessoa</div><Barras itens={d.por_analista} vazio="Nenhuma análise no período." /></div>
            <div className="card"><div className="section-title">Contatos com o cliente, por pessoa</div><Barras itens={d.por_contato} vazio="Nenhum contato no período." /></div>
          </div>
        </>
      )}
    </>
  );
}

/** Texto longo na tabela: começa curto e abre inteiro ao clicar. */
function TextoLongo({ curto, inteiro }) {
  const [aberto, setAberto] = useState(false);
  if (!inteiro) return "—";
  const tem = inteiro.trim() !== curto || curto.length > 80;
  return (
    <>
      <div className={aberto ? "ao-inteiro" : "ao-curto"}>{aberto ? inteiro : curto}</div>
      {tem && <button type="button" className="ft-link" onClick={() => setAberto((a) => !a)}>{aberto ? "Ver menos" : "Ver tudo"}</button>}
    </>
  );
}

const CATEGORIA = { com_intervencao: ["Com intervenção", "aprovada"], sem_intervencao: ["Sem intervenção", "rejeitada"], sem_execucao: ["Sem execução", "pendente"], sem_diagnostico: ["Sem diagnóstico", "ft-desc"] };

const RESPOSTA = { sim: "Sim", nao: "Não", duvida: "Em dúvida" };
const NO_CONTATO = { normal: "Testou, está normal", com_problema: "Ainda com problema", sem_contato: "Sem contato", pendente: "Ligar depois" };

/** O que o analista respondeu e escreveu antes da visita. */
function Analise({ o }) {
  if (o.situacao === "pendente") return <span className="pp-dica">Não analisada</span>;
  const respostas = [["Abertura correta", RESPOSTA[o.preenchimento]], ["Normalizou", RESPOSTA[o.normalizou]], ["Massiva", RESPOSTA[o.massiva]], ["Contato", NO_CONTATO[o.contato]]].filter(([, v]) => v);
  const doContato = o.contatos.filter((c) => c.observacao);
  return (
    <div className="ao-analise">
      <Situacao o={o} />{o.preenchimento === "nao" && <> <span className="pill pendente">Abertura incorreta</span></>}
      {o.situacao === "concluida" && <div><Quem o={o} /></div>}
      {o.observacao ? <TextoLongo curto={o.observacao.trim()} inteiro={o.observacao} /> : <div className="pp-dica">Sem observação.</div>}
      {respostas.length > 0 && <div className="pp-dica">{respostas.map(([n, v]) => `${n}: ${v}`).join(" · ")}</div>}
      {doContato.map((c) => <div key={c.em} className="pp-dica"><b>{c.por}</b> no contato ({CONTATO[c.resultado]}): {c.observacao}</div>)}
    </div>
  );
}

export function AnaliseOsRetorno({ recebidos, aoUsar, aoImportar, showToast }) {
  const [dias, setDias] = useState(30);
  const [so, setSo] = useState(false);
  const [vez, setVez] = useState(0); // relê depois de importar
  const [importando, setImportando] = useState(!!recebidos);
  useEffect(() => { if (recebidos) setImportando(true); }, [recebidos]);
  const [d, erro] = useDados(`/ferramentas/analise-os/retorno?dias=${dias}&so_sem=${so}&v=${vez}`);
  return (
    <>
    {importando && <AnaliseOsImportar recebidos={recebidos} showToast={showToast} onFechar={() => { setImportando(false); aoUsar(); }} onGravou={() => { setImportando(false); aoUsar(); setVez((v) => v + 1); aoImportar(); }} />}
    <div className="card">
      <div className="pp-cat-topo" style={{ marginBottom: 12, alignItems: "center" }}>
        <Periodo dias={dias} setDias={setDias} />
        <button type="button" className={`ft-chip${so ? " on" : ""}`} aria-pressed={so} onClick={() => setSo((s) => !s)}>Só sem intervenção</button>
        {d?.importacao && <span className="pp-dica">IXC importado em {dataHora(d.importacao.em)} por {d.importacao.por}</span>}
        {d?.pode_importar && !importando && <button type="button" className="btn btn-primary btn-sm" onClick={() => setImportando(true)}>Importar do IXC</button>}
      </div>
      <ErrorBox error={erro} />
      {!d ? (!erro && <Spinner />) : !d.os.length ? <div className="empty">Nenhuma O.S. baixada no período.</div> : (
        <>
          <div className="ft-tabela-wrap">
            <table className="tbl" style={{ minWidth: 1240 }}>
              <thead><tr><th>O.S.</th><th>Resultado</th><th>Motivo</th><th>Quem abriu</th><th>Descrição do atendente</th><th>Análise do suporte</th><th>Descrição do técnico</th><th>Quem executou</th><th>Diagnóstico</th></tr></thead>
              <tbody>
                {d.os.map((o) => (
                  <tr key={o.os_id} className="ao-topo">
                    <td><span className="mono">{o.os_id}</span><div className="pp-dica">{dataBR(o.baixada_em)}</div></td>
                    <td><span className={`pill ${CATEGORIA[o.categoria][1]}`}>{CATEGORIA[o.categoria][0]}</span></td>
                    <td>{o.abertura_motivo || o.nomenclatura}</td>
                    <td>{o.abertura_por || "—"}</td>
                    <td className="ao-desc"><TextoLongo curto={resumoAbertura(o.abertura_desc)} inteiro={o.abertura_desc} /></td>
                    <td><Analise o={o} /></td>
                    <td className="ao-desc"><TextoLongo curto={(o.tec_desc || "").trim()} inteiro={o.tec_desc} /></td>
                    <td>{o.tec_por || "—"}</td>
                    <td>{o.tec_diag || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {d.total > d.os.length && <p className="pp-dica">Mostrando as {d.os.length} mais recentes de {d.total}.</p>}
        </>
      )}
    </div>
    </>
  );
}
