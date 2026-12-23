import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import { TopBar, Spinner, ErrorBox, Toast, ConfirmModal } from "../components/UI";
import { useToast, useConfirm } from "../lib/hooks";
import { dataHora } from "./util";
import AnaliseOsFicha from "./AnaliseOsFicha";
import { AnaliseOsPainel, AnaliseOsRetorno } from "./AnaliseOsPainel";
import { Situacao, dataBR, resumoAbertura } from "./analiseOsUtil";
import Permissoes from "./Permissoes";
import "./ferramentas.css";

const B = "/ferramentas/analise-os";
const ABAS = [["painel", "Painel"], ["fila", "Fila"], ["retorno", "Retorno do técnico"]];
const FILTROS = [["pendente", "Pendentes"], ["em_analise", "Em análise"], ["concluida", "Concluídas"], ["", "Todas"]];
const aberta = (o) => o.situacao !== "concluida" && !o.encerrada_cop;

/** Ferramentas › Setor › Análise de O.S. (antes da visita do técnico). */
export default function AnaliseOs({ acesso }) {
  const { toast, showToast } = useToast();
  const { confirm, confirmState, resolveConfirm } = useConfirm();
  const [aba, setAba] = useState("painel");
  const [permissoes, setPermissoes] = useState(false);
  const [dados, setDados] = useState(null);
  const [erro, setErro] = useState("");
  const [lendo, setLendo] = useState(false);
  const [sit, setSit] = useState("pendente");
  const [mesmo, setMesmo] = useState(false);
  const [regiao, setRegiao] = useState("");
  const [busca, setBusca] = useState("");
  const [sel, setSel] = useState(null);

  const carregar = useCallback((forcar) => {
    setLendo(true);
    return api.get(`${B}/fila${forcar ? "?atualizar=true" : ""}`).then((r) => { setDados(r); setErro(""); })
      .catch((e) => setErro(e.message)).finally(() => setLendo(false));
  }, []);
  // a agenda muda o dia todo: relê sozinha a cada 2 min enquanto a tela está visível
  useEffect(() => {
    carregar();
    const t = setInterval(() => { if (!document.hidden) carregar(); }, 120000);
    return () => clearInterval(t);
  }, [carregar]);

  const lista = dados?.os || [];
  // Caixas com 2 ou mais O.S. de conexão ainda abertas
  const caixas = useMemo(() => {
    const m = new Map();
    lista.filter((o) => o.conexao && o.ftth_chave && aberta(o)).forEach((o) => m.set(o.ftth_chave, [...(m.get(o.ftth_chave) || []), o]));
    return new Map([...m].filter(([, v]) => v.length > 1));
  }, [lista]);
  const noFiltro = (o, s) => (s === "" ? true : s === "pendente" ? o.situacao === "pendente" && !o.encerrada_cop : o.situacao === s);
  const visiveis = useMemo(() => {
    const q = busca.trim().toLowerCase();
    return lista.filter((o) => noFiltro(o, sit) && (!regiao || o.regiao === regiao) && (!mesmo || caixas.has(o.ftth_chave))
      && (!q || `${o.os_id} ${o.cliente} ${o.ftth} ${o.nomenclatura}`.toLowerCase().includes(q)));
  }, [lista, sit, regiao, mesmo, caixas, busca]);
  const atual = lista.find((o) => o.os_id === sel) || null;

  const trocar = (nova) => setDados((d) => ({ ...d, os: d.os.map((o) => (o.os_id === nova.os_id ? nova : o)) }));
  /** Envia uma ação da ficha; se outra pessoa mexeu antes, relê a fila. */
  const agir = async (metodo, caminho, corpo, msg) => {
    try {
      const r = await api[metodo](`${B}/${caminho}`, corpo);
      trocar(r);
      if (msg) showToast(msg);
      return r;
    } catch (e) { showToast(e.message); carregar(); return null; }
  };
  const massiva = async (chave, itens) => {
    if (!(await confirm(`Concluir ${itens.length} O.S. do ${chave} como Rede / massiva? Confirme antes que a massiva existe.`, { danger: false, confirmLabel: "Concluir todas" }))) return;
    try { const r = await api.post(`${B}/massiva`, { ftth_chave: chave }); showToast(`${r.concluidas} O.S. concluídas como massiva.`); } catch (e) { showToast(e.message); }
    carregar();
  };

  const extras = (<><Toast toast={toast} /><ConfirmModal state={confirmState} onResolve={resolveConfirm} /></>);
  if (permissoes) return (<><Permissoes onVoltar={() => setPermissoes(false)} showToast={showToast} />{extras}</>);

  const cartao = (o) => (
    <button key={o.os_id} type="button" className={`card ao-os${sel === o.os_id ? " on" : ""}`} aria-pressed={sel === o.os_id} onClick={() => setSel(o.os_id)}>
      <span className="ao-l"><b>{o.nomenclatura || "Sem nomenclatura"}</b><span className="mono">{o.os_id}</span></span>
      <span className="ao-l ao-m"><span>{o.cliente || "Sem nome"}</span><span>{dataBR(o.data_visita)}</span></span>
      <span className="ao-l ao-m"><span>{o.ftth || "FTTH em branco"}</span><span>{o.periodo}</span></span>
      {o.observacao_agenda && <span className="ao-obs">{o.observacao_agenda}</span>}
      {(o.abertura_por || o.abertura_desc) && <span className="ao-atendente">{o.abertura_por && <b>{o.abertura_por}{o.abertura_desc && ": "}</b>}{resumoAbertura(o.abertura_desc)}</span>}
      <span className="ao-tags">
        <Situacao o={o} />
        {caixas.has(o.ftth_chave) && aberta(o) && o.conexao && <span className="pill rejeitada">{caixas.get(o.ftth_chave).length} no mesmo FTTH</span>}
        {o.falta_agenda && <span className="pill pendente">Falta marcar na agenda</span>}
        {o.status_cop && <span className="pill ft-desc">{o.status_cop}</span>}
      </span>
    </button>
  );

  const ixc = dados?.ixc;
  const situacaoIxc = ixc && (!ixc.configurado ? "IXC: descrições coladas à mão" : `IXC às ${ixc.horarios.join(" e ")}${ixc.ultima ? ` · última ${dataHora(ixc.ultima.em)}${ixc.ultima.ok ? "" : " com erro"}` : ""}`);

  return (
    <>
      <TopBar
        title="Análise de O.S."
        subtitle={dados ? `Agenda ${dados.agenda.quando ? `lida em ${dataHora(dados.agenda.quando)}` : "ainda não lida"} · ${situacaoIxc}` : "Validação antes da visita do técnico"}
        right={(
          <div style={{ display: "flex", gap: 8 }}>
            {acesso?.tem("ft.admin") && <button type="button" className="btn btn-ghost" onClick={() => setPermissoes(true)}>Permissões</button>}
            <button type="button" className="btn btn-ghost" disabled={lendo} onClick={() => carregar(true)}>{lendo ? "Lendo…" : "Atualizar agenda"}</button>
          </div>
        )}
      />
      <div className="content">
        <ErrorBox error={erro} />
        {dados?.agenda.erro && <div className="warn-box">{dados.agenda.erro} {lista.length > 0 && "Mostrando a última leitura guardada."}</div>}
        <div className="pp-abas">
          <div className="ft-seg" role="tablist" aria-label="Seções">
            {ABAS.map(([id, nome]) => (
              <button key={id} type="button" role="tab" aria-selected={aba === id} className={aba === id ? "on" : ""} onClick={() => setAba(id)}>
                {nome}{id === "fila" && <> <span className="qtd">{lista.filter((o) => noFiltro(o, "pendente")).length}</span></>}
              </button>
            ))}
          </div>
        </div>

        {aba === "painel" && <AnaliseOsPainel />}
        {aba === "retorno" && <AnaliseOsRetorno />}
        {aba === "fila" && (!dados ? (!erro && <Spinner />) : (
          <div className={`ao-dois${atual ? " aberta" : ""}`}>
            <div className="ao-lista">
              <div className="ft-filtros" style={{ marginBottom: 8 }}>
                <input type="search" style={{ flexBasis: 180 }} placeholder="Buscar O.S., cliente ou FTTH" aria-label="Buscar O.S." value={busca} onChange={(e) => setBusca(e.target.value)} />
                <select value={regiao} onChange={(e) => setRegiao(e.target.value)} aria-label="Agenda">
                  <option value="">Todas as agendas</option>
                  {[...new Set(lista.map((o) => o.regiao))].sort().map((r) => <option key={r}>{r}</option>)}
                </select>
              </div>
              <div className="pp-filtros" style={{ margin: "0 0 12px" }}>
                {FILTROS.map(([id, nome]) => (
                  <button key={id} type="button" className={`ft-chip${sit === id ? " on" : ""}`} aria-pressed={sit === id} onClick={() => setSit(id)}>{nome} <span className="qtd">{lista.filter((o) => noFiltro(o, id)).length}</span></button>
                ))}
                <button type="button" className={`ft-chip${mesmo ? " on" : ""}`} aria-pressed={mesmo} onClick={() => setMesmo((m) => !m)}>Mesmo FTTH <span className="qtd">{caixas.size}</span></button>
              </div>
              {!visiveis.length && <div className="card"><div className="empty">Nenhuma O.S. neste filtro.</div></div>}
              {!mesmo ? <div className="pp-lista">{visiveis.map(cartao)}</div> : [...caixas].map(([chave, itens]) => {
                const v = visiveis.filter((o) => o.ftth_chave === chave);
                return v.length > 0 && (
                  <div key={chave} className="ao-caixa">
                    <div className="ao-caixa-topo"><b>{chave}</b><span className="pp-dica">{itens.length} O.S. de conexão abertas</span>
                      {dados.pode_analisar && <button type="button" className="btn btn-ghost btn-sm" onClick={() => massiva(chave, itens)}>Concluir todas como massiva</button>}
                    </div>
                    <div className="pp-lista">{v.map(cartao)}</div>
                  </div>
                );
              })}
            </div>
            <div className="ao-ficha" key={sel || "vazia"}>
              {atual ? (
                <>
                  <button type="button" className="btn btn-ghost btn-sm ao-voltar" onClick={() => setSel(null)}>← Voltar à fila</button>
                  <AnaliseOsFicha o={atual} eu={dados.eu} pode={dados.pode_analisar} manual={!ixc.configurado} horarios={ixc.horarios}
                    vizinhas={aberta(atual) && atual.conexao ? (caixas.get(atual.ftth_chave)?.length || 1) - 1 : 0} agir={agir} confirm={confirm}
                    onVerCaixa={() => { setMesmo(true); setSit(""); setSel(null); }} />
                </>
              ) : <div className="card"><div className="empty">Escolha uma O.S. na lista para ver os dados e fazer a análise.</div></div>}
            </div>
          </div>
        ))}
      </div>
      {extras}
    </>
  );
}
