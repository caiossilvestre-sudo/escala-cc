import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Spinner, ErrorBox } from "../components/UI";
import AnaliseOsImportar from "./AnaliseOsImportar";
import { dataHora } from "./util";
import { CONTATO, Quem, Situacao, dataBR, resumoAbertura } from "./analiseOsUtil";

const PERIODOS = [[1, "Hoje"], [7, "7 dias"], [30, "30 dias"], [90, "90 dias"]];

/** Aba Retorno do técnico. O painel fica em AnaliseOsVisao.jsx. */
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

/** Texto longo na tabela: começa curto e abre inteiro ao clicar. */
export function TextoLongo({ curto, inteiro }) {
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

export const CATEGORIA = { com_intervencao: ["Com intervenção", "aprovada"], sem_intervencao: ["Sem intervenção", "rejeitada"], sem_execucao: ["Sem execução", "pendente"], sem_diagnostico: ["Sem diagnóstico", "ft-desc"], auditoria: ["Auditoria", "ft-desc"] };

const RESPOSTA = { sim: "Sim", nao: "Não", duvida: "Em dúvida" };
const NO_CONTATO = { normal: "Testou, está normal", com_problema: "Ainda com problema", sem_contato: "Sem contato", pendente: "Ligar depois" };

/** O que o analista respondeu e escreveu antes da visita. */
export function Analise({ o }) {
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
    {importando && <AnaliseOsImportar podeScript={!!d?.pode_script} recebidos={recebidos} showToast={showToast} onFechar={() => { setImportando(false); aoUsar(); }} onGravou={() => { setImportando(false); aoUsar(); setVez((v) => v + 1); aoImportar(); }} />}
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
                    <td>{o.evitada ? <span className="pill aprovada" title="Baixada pela equipe, sem o técnico executar">Visita evitada</span> : <span className={`pill ${CATEGORIA[o.categoria][1]}`}>{CATEGORIA[o.categoria][0]}</span>}</td>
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
