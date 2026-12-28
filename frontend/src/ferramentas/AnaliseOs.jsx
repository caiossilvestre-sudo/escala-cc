import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../api/client";
import { TopBar, Spinner, ErrorBox, Toast, ConfirmModal } from "../components/UI";
import { useToast, useConfirm } from "../lib/hooks";
import { dataHora } from "./util";
import AnaliseOsFicha from "./AnaliseOsFicha";
import { AnaliseOsRetorno } from "./AnaliseOsPainel";
import AnaliseOsVisao from "./AnaliseOsVisao";
import { COLUNAS_PRE, Quem, RESULTADO, Situacao, aberta, baixarCsv, celulasPre, dataBR, incompleta, resumoAbertura } from "./analiseOsUtil";
import { IXC } from "./coletorIxc";
import Permissoes from "./Permissoes";
import "./ferramentas.css";
import "./analiseOs.css";

const B = "/ferramentas/analise-os";
const ABAS = [["painel", "Painel"], ["fila", "Fila"], ["retorno", "Retorno do técnico"]];
const FILTROS = [["pendente", "Pendentes"], ["em_analise", "Em análise"], ["contato", "Falta contato"], ["concluida", "Concluídas"], ["", "Todas"]];
const QUEM = "ao:quem"; // lembra "Apenas minhas" ou "Toda a equipe" neste navegador
const lerQuem = () => { try { return localStorage.getItem(QUEM) || "minhas"; } catch (_) { return "minhas"; } };
const agrupar = (itens) => {
  const m = new Map();
  itens.filter((o) => o.conexao && o.ftth_chave).forEach((o) => m.set(o.ftth_chave, [...(m.get(o.ftth_chave) || []), o]));
  return new Map([...m].filter(([, v]) => v.length > 1));
};
const DIAS = ["domingo", "segunda", "terça", "quarta", "quinta", "sexta", "sábado"];
const isoLocal = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const nomeDia = (iso) => {
  const hoje = new Date(), amanha = new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() + 1);
  const [a, m, d] = iso.split("-").map(Number);
  const nome = iso < isoLocal(hoje) ? "Atrasada" : iso === isoLocal(hoje) ? "Hoje" : iso === isoLocal(amanha) ? "Amanhã" : DIAS[new Date(a, m - 1, d).getDay()];
  return `${nome[0].toUpperCase()}${nome.slice(1)}, ${dataBR(iso).slice(0, 5)}`;
};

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
  const [faltou, setFaltou] = useState(false);
  const [regiao, setRegiao] = useState("");
  const [tipo, setTipo] = useState("st"); // só ST | todos
  const [dia, setDia] = useState("");
  const [quem, setQuemEstado] = useState(lerQuem);
  const setQuem = (q) => { setQuemEstado(q); try { localStorage.setItem(QUEM, q); } catch (_) { /* sem armazenamento */ } };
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

  // favorito "Enviar O.S." clicado na página do IXC: só aceita de lá e só abre a prévia
  const [recebidos, setRecebidos] = useState(null);
  const podeScript = !!dados?.pode_script; // um usuário só (.env do servidor)
  useEffect(() => {
    if (!podeScript) return undefined;
    const ouvir = (e) => {
      if (e.origin !== IXC || !e.source || !e.data) return;
      if (e.data.tipo === "ao-ola") e.source.postMessage({ tipo: "ao-pronto" }, IXC);
      if (e.data.tipo === "ao-falta") { const quem = e.source; api.get(`${B}/importar/falta`).then((plano) => quem.postMessage({ tipo: "ao-plano", plano }, IXC)).catch(() => {}); }
      if (e.data.tipo === "ao-arquivos" && Array.isArray(e.data.arquivos)) {
        const arquivos = e.data.arquivos.slice(0, 6).map((a) => ({ nome: String(a?.nome || "").slice(0, 100), base64: String(a?.base64 || "") }));
        setPermissoes(false);
        setAba("retorno");
        setRecebidos({ arquivos });
        e.source.postMessage({ tipo: "ao-recebido" }, IXC);
      }
    };
    window.addEventListener("message", ouvir);
    return () => window.removeEventListener("message", ouvir);
  }, [podeScript]);

  // o navegador não deixa um site executar comandos em outro: aqui abre o IXC, e o favorito faz a busca lá
  const buscarIxc = () => {
    window.name = "suporte_tecnico"; // para o favorito devolver os dados nesta mesma aba
    window.open(`${IXC}/adm.php`, "ixc_life");
    setAba("retorno"); // ao voltar, a pessoa cai onde a prévia aparece
    showToast('IXC aberto em outra aba. Lá, clique no favorito "Enviar O.S.".');
  };

  const lista = dados?.os || [];
  // Mesmo FTTH: caixas com 2 ou mais O.S. de conexão, em qualquer situação. O alerta usa só as abertas.
  const caixas = useMemo(() => agrupar(lista), [lista]);
  const abertas = useMemo(() => agrupar(lista.filter(aberta)), [lista]);
  const noFiltro = (o, s) => (s === "" ? true : s === "pendente" ? o.situacao === "pendente" && !o.encerrada_cop : s === "contato" ? o.contato_pendente : o.situacao === s);
  // tudo menos a situação: é sobre isto que os botões contam
  const base = useMemo(() => {
    const q = busca.trim().toLowerCase();
    return lista.filter((o) => (!tipo || o.st) && (!regiao || o.regiao === regiao) && (!dia || o.data_visita === dia) && (!mesmo || caixas.has(o.ftth_chave) && o.conexao) && (!faltou || incompleta(o))
      && (!q || `${o.os_id} ${o.cliente} ${o.ftth} ${o.nomenclatura}`.toLowerCase().includes(q)));
  }, [lista, tipo, regiao, dia, mesmo, faltou, caixas, busca]);
  const eu = dados?.eu;
  const soMinhas = sit === "em_analise" && dados?.pode_analisar && quem === "minhas";
  const visiveis = base.filter((o) => noFiltro(o, sit) && (!soMinhas || o.analista_id === eu));
  const porDia = [...new Set(visiveis.map((o) => o.data_visita))].map((d) => [d, visiveis.filter((o) => o.data_visita === d)]);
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
  /** Salvamento automático: não mostra aviso; quem chamou decide se tenta de novo. */
  const guardar = async (metodo, caminho, corpo) => {
    try { trocar(await api[metodo](`${B}/${caminho}`, corpo)); return { ok: true }; }
    catch (e) {
      const queda = e instanceof TypeError; // sem conexão com o servidor
      return { ok: false, repetir: queda, motivo: queda ? "sem conexão, tentando de novo. Não feche a página." : e.message };
    }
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
      {o.situacao === "concluida" && <Quem o={o} />}
      <span className="ao-tags">
        <Situacao o={o} />
        {o.reagendar && <span className="pill rejeitada">Reagendar com o COP</span>}
        {abertas.has(o.ftth_chave) && aberta(o) && o.conexao && <span className="pill rejeitada">{abertas.get(o.ftth_chave).length} no mesmo FTTH</span>}
        {incompleta(o) && aberta(o) && <span className="pill ft-desc" title={o.pre.falta.map((i) => i.texto).join("\n")}>{o.pre.falta.length > 1 ? `Faltam ${o.pre.falta.length} informações` : "Falta 1 informação"}</span>}
        {o.falta_agenda && <span className="pill pendente">Falta marcar na agenda</span>}
        {o.status_cop && <span className="pill ft-desc" title={o.planilha_atrasada ? "Baixada no IXC; a planilha ainda não foi atualizada" : undefined}>{o.status_cop}</span>}
      </span>
    </button>
  );

  const exportar = () => baixarCsv("analise-os-fila", ["O.S.", "Data da visita", "Período", "Região", "Cliente", "FTTH", "Motivo", "Quem abriu", ...COLUNAS_PRE, "Situação", "Analista", "Descrição do atendente"],
    visiveis.map((o) => [o.os_id, dataBR(o.data_visita), o.periodo, o.regiao, o.cliente, o.ftth, o.abertura_motivo || o.nomenclatura, o.abertura_por, ...celulasPre(o),
      o.contato_pendente ? "Resolvida, falta contato" : RESULTADO[o.resultado] || (o.situacao === "em_analise" ? "Em análise" : o.encerrada_cop ? "Não analisada" : "Pendente"), o.analista, o.abertura_desc]));

  // vindo do painel: mostra a O.S. na fila, sem filtro que a esconda
  const abrirNaFila = (os_id) => { setAba("fila"); setSit(""); setTipo(""); setRegiao(""); setDia(""); setBusca(os_id); setMesmo(false); setFaltou(false); setSel(os_id); };

  const ixc = dados?.ixc;
  const situacaoIxc = ixc && (!ixc.configurado ? (ixc.importacao ? `IXC importado em ${dataHora(ixc.importacao.em)} por ${ixc.importacao.por}` : "IXC: ainda não importado") : `IXC às ${ixc.horarios.join(" e ")}${ixc.ultima ? ` · última ${dataHora(ixc.ultima.em)}${ixc.ultima.ok ? "" : " com erro"}` : ""}`);

  return (
    <>
      <TopBar
        title="Análise de O.S."
        subtitle={dados ? `Agenda ${dados.agenda.quando ? `lida em ${dataHora(dados.agenda.quando)}` : "ainda não lida"} · ${situacaoIxc}` : "Validação antes da visita do técnico"}
        right={(
          <div style={{ display: "flex", gap: 8 }}>
            {acesso?.tem("ft.admin") && <button type="button" className="btn btn-ghost" onClick={() => setPermissoes(true)}>Permissões</button>}
            {podeScript && <button type="button" className="btn btn-ghost" onClick={buscarIxc}>Buscar no IXC</button>}
            {dados?.admin && <button type="button" className="btn btn-ghost" disabled={lendo} onClick={() => carregar(true)}>{lendo ? "Lendo…" : "Atualizar agenda"}</button>}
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
                {nome}{id === "fila" && <> <span className="qtd">{lista.filter((o) => o.st && noFiltro(o, "pendente")).length}</span></>}
              </button>
            ))}
          </div>
        </div>

        {aba === "painel" && <AnaliseOsVisao abrirNaFila={abrirNaFila} />}
        {aba === "retorno" && <AnaliseOsRetorno recebidos={recebidos} aoUsar={() => setRecebidos(null)} showToast={showToast} aoImportar={() => carregar()} />}
        {aba === "fila" && (!dados ? (!erro && <Spinner />) : (
          <div className={`ao-dois${atual ? " aberta" : ""}`}>
            <div className="ao-lista">
              <div className="ft-filtros ao-linha">
                <input type="search" placeholder="Buscar O.S., cliente ou FTTH" aria-label="Buscar O.S." value={busca} onChange={(e) => setBusca(e.target.value)} />
                <select value={regiao} onChange={(e) => setRegiao(e.target.value)} aria-label="Agenda">
                  <option value="">Todas as agendas</option>
                  {[...new Set(lista.map((o) => o.regiao))].sort().map((r) => <option key={r}>{r}</option>)}
                </select>
                <select value={dia} onChange={(e) => setDia(e.target.value)} aria-label="Data da visita">
                  <option value="">Todas as datas</option>
                  {[...new Set(lista.map((o) => o.data_visita))].sort().map((d) => <option key={d} value={d}>{nomeDia(d)}</option>)}
                </select>
              </div>
              <div className="ft-filtros ao-linha">
                <select value={tipo} onChange={(e) => setTipo(e.target.value)} aria-label="Tipo de O.S.">
                  <option value="st">Só ST</option>
                  <option value="">Todos os tipos</option>
                </select>
                <button type="button" className={`ft-chip${mesmo ? " on" : ""}${abertas.size ? " ao-alerta" : ""}`} title={abertas.size ? "Caixas com mais de uma O.S. de conexão em aberto: pode ser massiva" : "Nenhuma caixa com O.S. repetida em aberto"} aria-pressed={mesmo} onClick={() => { if (!mesmo) setSit(""); setMesmo(!mesmo); }}>Mesmo FTTH <span className="qtd">{abertas.size}</span></button>
                <button type="button" className={`ft-chip${faltou ? " on" : ""}`} aria-pressed={faltou} title="Pré-análise automática: o texto não tem algo que o procedimento pede" onClick={() => setFaltou(!faltou)}>Falta informação <span className="qtd">{(faltou ? visiveis : visiveis.filter(incompleta)).length}</span></button>
                {dados.admin && <button type="button" className="ft-chip" disabled={!visiveis.length} title="Baixa a lista que está na tela em planilha" onClick={exportar}>Exportar</button>}
              </div>
              <div className="ft-filtros ao-linha ao-situacoes">
                {FILTROS.map(([id, nome]) => (
                  <button key={id} type="button" className={`ft-chip${sit === id ? " on" : ""}`} aria-pressed={sit === id} onClick={() => setSit(id)}>{nome} <span className="qtd">{base.filter((o) => noFiltro(o, id)).length}</span></button>
                ))}
              </div>
              {sit === "em_analise" && dados.pode_analisar && (
                <div className="ft-seg ao-quem" role="group" aria-label="De quem">
                  {[["minhas", "Apenas minhas", (o) => o.analista_id === eu], ["equipe", "Toda a equipe", () => true]].map(([id, nome, f]) => (
                    <button key={id} type="button" className={quem === id ? "on" : ""} aria-pressed={quem === id} onClick={() => setQuem(id)}>{nome} <span className="qtd">{base.filter((o) => o.situacao === "em_analise" && f(o)).length}</span></button>
                  ))}
                </div>
              )}
              {!visiveis.length && <div className="card"><div className="empty">{soMinhas ? "Você não tem O.S. em análise neste filtro." : "Nenhuma O.S. neste filtro."}</div></div>}
              {!mesmo ? porDia.map(([d, itens]) => (
                <div key={d}><h3 className="ao-dia">{nomeDia(d)} <span>· {itens.length} O.S.</span></h3><div className="pp-lista">{itens.map(cartao)}</div></div>
              )) : [...caixas].map(([chave, itens]) => {
                const v = visiveis.filter((o) => o.ftth_chave === chave);
                return v.length > 0 && (
                  <div key={chave} className="ao-caixa">
                    <div className="ao-caixa-topo"><b>{chave}</b><span className="pp-dica">{itens.length} O.S. de conexão, {itens.filter(aberta).length} em aberto</span>
                      {dados.pode_analisar && itens.some(aberta) && <button type="button" className="btn btn-ghost btn-sm" onClick={() => massiva(chave, itens.filter(aberta))}>Concluir todas como massiva</button>}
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
                    vizinhas={aberta(atual) && atual.conexao ? (abertas.get(atual.ftth_chave)?.length || 1) - 1 : 0} agir={agir} guardar={guardar} confirm={confirm} showToast={showToast}
                    onVerCaixa={() => { setMesmo(true); setFaltou(false); setSit(""); setDia(""); setRegiao(""); setBusca(""); setSel(null); }} />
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
