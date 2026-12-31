import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import { ConfirmModal, ErrorBox, Spinner, Toast, TopBar } from "../components/UI";
import { useToast } from "../lib/hooks";
import { addDays, formatBR } from "../lib/helpers";
import { COMUNICA, IXC, ZAMMAD, atalhoFavorito, codigoFavorito } from "./coletorProdutividade";
import { dataHora, num } from "./util";
import "./produtividade.css";

const B = "/ferramentas/produtividade";
const LOTE = 1000;
const MESES3 = ["Janeiro a março", "Abril a junho", "Julho a setembro", "Outubro a dezembro"];
// de onde a mensagem chega decide a fonte
const FONTES = {
  [COMUNICA]: { id: "comunica", nome: "Comunica", itens: "atendimentos", campos: 13, quem: 10, url: `${COMUNICA}/analytics/customer-service` },
  [ZAMMAD]: { id: "zammad", nome: "Zammad", itens: "chamados", campos: 6, quem: 5, url: `${ZAMMAD}/#ticket/view/all_open` },
  [IXC]: { id: "ixc", nome: "IXC", itens: "O.S.", campos: 7, quem: 3, url: `${IXC}/adm.php` },
};
const mesDe = (iso) => new Date(new Date(iso).getTime() - 3 * 3600e3).toISOString().slice(0, 7);
const mesBR = (m) => m.split("-").reverse().join("/");
const mesMais = (m, n) => { const [a, x] = m.split("-").map(Number); return new Date(Date.UTC(a, x - 1 + n, 1)).toISOString().slice(0, 7); };

/** Gestão › Produtividade › Atualizar dados: favorito do Comunica e do Zammad, prévia, gravação e resumo da semana. */
export default function ProdutividadeDados() {
  const { toast, showToast } = useToast();
  const [d, setD] = useState(null);
  const [erro, setErro] = useState("");
  const [lote, setLote] = useState(null); // o que chegou do Comunica ou do Zammad, ainda sem gravar
  const [passo, setPasso] = useState(null); // { texto, feito, de }
  const [confirma, setConfirma] = useState(null);
  const [multi, setMulti] = useState(null);
  const [previa, setPrevia] = useState(null);
  const [alvoPrevia, setAlvoPrevia] = useState("");
  const [pessoas, setPessoas] = useState([]);
  const [sobre, setSobre] = useState(false);
  const plano = useRef(null);
  const etapa = useRef(null); // trimestre pedido ao IXC

  const carregar = useCallback(() => api.get(`${B}/dados`).then((r) => { setD(r); plano.current = r.pode_script ? { [COMUNICA]: { de: r.comunica.de, ate: r.comunica.ate }, [ZAMMAD]: { de: r.zammad.de, ate: r.zammad.ate }} : null; setErro(""); }).catch((e) => setErro(e.message)), []);
  useEffect(() => { carregar(); api.get(`${B}/pessoas`).then((r) => setPessoas(r.pessoas)).catch(() => {}); }, [carregar]);

  // só aceita mensagem vinda do Comunica, do Zammad ou do IXC e só abre a prévia: quem grava é a pessoa
  useEffect(() => {
    let ultimo = null;
    const ouvir = (e) => {
      const fonte = FONTES[e.origin];
      if (!fonte || !e.source || !e.data || !plano.current) return;
      if (e.data.tipo === "pr-plano" && (e.origin !== IXC || etapa.current)) e.source.postMessage({ tipo: "pr-plano-ok", ...(e.origin === IXC ? etapa.current : plano.current[e.origin]) }, e.origin);
      if (e.data.tipo === "pr-dados" && Array.isArray(e.data.linhas) && e.data.id !== ultimo) { ultimo = e.data.id; setErro(""); setLote({ fonte, de: String(e.data.de), ate: String(e.data.ate), linhas: e.data.linhas.filter((l) => Array.isArray(l) && l.length === fonte.campos) }); }
      if ((e.data.tipo === "pr-dados" || e.data.tipo === "pr-chegou") && e.data.id === ultimo) e.source.postMessage({ tipo: "pr-recebido" }, e.origin);
    };
    window.addEventListener("message", ouvir);
    return () => window.removeEventListener("message", ouvir);
  }, []);
  // sair no meio da gravação deixaria o período incompleto
  useEffect(() => {
    if (!passo) return undefined;
    const segura = (e) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", segura);
    return () => window.removeEventListener("beforeunload", segura);
  }, [passo]);

  const conta = useMemo(() => {
    if (!lote) return null;
    const meses = {}; const gente = new Set(); let sem = 0;
    lote.linhas.forEach((l) => { const m = mesDe(l[2]); meses[m] = (meses[m] || 0) + 1; const quem = l[lote.fonte.quem]; if (quem) gente.add(quem); if (lote.fonte.id === "comunica" ? !l[8] : !quem) sem += 1; });
    return { meses: Object.entries(meses).sort(), sem, gente: gente.size };
  }, [lote]);

  const gravar = async () => {
    setErro("");
    try {
      const { linhas, de, ate, fonte } = lote;
      for (let i = 0; i < linhas.length; i += LOTE) {
        setPasso({ texto: `Gravando ${fonte.itens}`, feito: i, de: linhas.length });
        await api.post(`${B}/${fonte.id}/lote`, { linhas: linhas.slice(i, i + LOTE) });
      }
      // quem chegou agora pode ser o retorno de alguém do mês anterior
      const meses = []; const fim = conta.meses[conta.meses.length - 1][0];
      for (let m = mesMais(conta.meses[0][0], -1); fonte.id === "comunica" && m <= fim; m = mesMais(m, 1)) meses.push(m);
      for (let i = 0; i < meses.length; i += 1) {
        setPasso({ texto: `Calculando quem voltou em 30 dias (${mesBR(meses[i])})`, feito: i, de: meses.length });
        await api.post(`${B}/comunica/retorno`, { mes: meses[i] });
      }
      await api.post(`${B}/${fonte.id}/concluir`, { de, ate, total: linhas.length });
      setLote(null);
      showToast(`Dados do ${fonte.nome} atualizados.`);
    } catch (e) { setErro(`${e.message} Nada se perdeu: clique em Gravar de novo.`); }
    setPasso(null);
    carregar();
  };

  /** Arquivo que o favorito baixa quando não consegue falar com esta aba (sempre, no Comunica). */
  const lerArquivo = async (arquivo) => {
    if (!arquivo || passo) return;
    setErro("");
    try {
      const x = JSON.parse(await arquivo.text());
      const fonte = Object.values(FONTES).find((f) => f.id === x.fonte);
      const dia = /^\d{4}-\d\d-\d\d$/;
      if (!fonte || !Array.isArray(x.linhas) || !dia.test(x.de) || !dia.test(x.ate)) throw new Error("formato");
      const linhas = x.linhas.filter((l) => Array.isArray(l) && l.length === fonte.campos);
      if (!linhas.length) throw new Error("formato");
      // um buraco no meio passaria despercebido, porque o sistema guarda só até que dia está completo
      if (fonte.id !== "ixc" && x.de > d[fonte.id].de && (d[fonte.id].primeira || x.de > addDays(d[fonte.id].importado_ate, 1))) { setErro(`Este arquivo começa em ${formatBR(x.de)}, mas falta desde ${formatBR(d[fonte.id].de)}. Clique em "Buscar no ${fonte.nome}" para abrir com o período certo.`); return; }
      setLote({ fonte, de: x.de, ate: x.ate, linhas });
    } catch (_) { setErro('Não reconheci este arquivo. Use o que o favorito "Enviar produtividade" baixou.'); }
  };
  const favorito = useCallback((el) => { if (el) el.setAttribute("href", atalhoFavorito()); }, []);
  const copiar = async (texto, ok) => { try { await navigator.clipboard.writeText(texto); showToast(ok); } catch (_) { showToast("O navegador não deixou copiar."); } };
  const abrir = (fonte, trimestre) => { etapa.current = trimestre || null; window.name = "suporte_tecnico"; const p = trimestre || d[fonte.id];
    window.open(fonte.id !== "zammad" ? `${fonte.url}?pr=${p.de}.${p.ate}` : fonte.url, `${fonte.id}_life`); showToast(`${fonte.nome} aberto em outra aba. Lá, clique no favorito "Enviar produtividade".`); };
  const ligar = async (ok) => {
    setConfirma(null);
    if (!ok) return;
    try { await api.put(`${B}/envio`, { ligado: !d.envio }); showToast(d.envio ? "Envio desligado." : "Envio ligado."); carregar(); } catch (e) { showToast(e.message); }
  };
  const salvarMulti = async () => {
    try { const r = await api.put(`${B}/multiponto`, { codigos: multi }); setMulti(null); showToast(`${r.codigos.length} códigos salvos. Vale a partir da próxima atualização.`); carregar(); } catch (e) { showToast(e.message); }
  };
  const mandarTeste = async () => { try { await api.post(`${B}/teste-semana`, { colaborador_id: alvoPrevia }); showToast("Teste enviado. Chega no seu Teams em até 5 minutos."); } catch (e) { showToast(e.message); } };
  const verPrevia = (id) => { setAlvoPrevia(id); if (!id) { setPrevia(null); return; } api.get(`${B}/previa-semana?colaborador_id=${encodeURIComponent(id)}`).then((r) => setPrevia(r.mensagem || "Esta pessoa não trabalhou na semana, então não recebe mensagem.")).catch((e) => showToast(e.message)); };

  if (!d) return (<><TopBar title="Atualizar dados" /><div className="content"><ErrorBox error={erro} />{!erro && <Spinner />}</div></>);
  const s = d.semana;
  return (
    <>
      <TopBar title="Atualizar dados" subtitle="Uma vez por dia. Os dados vão sempre até ontem." />
      <div className="content">
        <ErrorBox error={erro} />
        {lote && conta && (
          <div className="info-box" style={{ display: "block" }}>
            <b>Prévia do {lote.fonte.nome}: {num(lote.linhas.length)} {lote.fonte.itens}, de {formatBR(lote.de)} a {formatBR(lote.ate)}.</b> Nada foi gravado ainda.
            <div style={{ margin: "6px 0" }}>{conta.meses.map(([m, n]) => `${mesBR(m)}: ${num(n)}`).join(" · ")}</div>
            <div>{lote.fonte.id === "comunica" ? `${num(conta.gente)} atendentes · ${num(conta.sem)} sem motivo` : lote.fonte.id === "ixc" ? `${num(conta.gente)} pessoas abriram · ${num(conta.sem)} sem quem abriu` : `${num(conta.gente)} responsáveis · ${num(conta.sem)} sem responsável`}</div>
            {passo ? <div style={{ marginTop: 10 }}><div className="pr-trilho"><i style={{ width: `${(100 * passo.feito) / passo.de}%` }} /></div><span role="status">{passo.texto}: {num(passo.feito)} de {num(passo.de)}. Não feche esta aba.</span></div>
              : <div style={{ marginTop: 10, display: "flex", gap: 8 }}><button type="button" className="btn btn-primary" onClick={gravar}>Gravar</button><button type="button" className="btn btn-ghost" onClick={() => setLote(null)}>Descartar</button></div>}
          </div>
        )}
        <div className="card">
          {Object.values(FONTES).filter((f) => f.id !== "ixc").map((f) => {
            const x = d[f.id];
            return (
              <div key={f.id} className="pr-topo" style={{ marginBottom: 14, alignItems: "center" }}>
                <div><h3 className="pr-titulo">{f.nome}</h3>
                  <span className="pr-mudo">{x.importado_ate ? `Atualizado até ${formatBR(x.importado_ate)} · ${num(x.registros)} ${f.itens}. A próxima busca relê desde ${formatBR(x.de)}.` : `Ainda não importado. A primeira busca traz 2026 inteiro${f.id === "comunica" ? " e pode levar de 6 a 10 minutos" : ", em menos de 2 minutos"}.`}</span></div>
                {d.pode_script && <button type="button" className="btn btn-primary" disabled={!!passo} onClick={() => abrir(f)}>Buscar no {f.nome}</button>}
              </div>
            );
          })}
          {d.pode_script && (
            <label className={`pr-soltar${sobre ? " sobre" : ""}`} onDragOver={(e) => { e.preventDefault(); setSobre(true); }} onDragLeave={() => setSobre(false)} onDrop={(e) => { e.preventDefault(); setSobre(false); lerArquivo(e.dataTransfer.files[0]); }}>
              <input type="file" accept=".json" disabled={!!passo} onChange={(e) => { lerArquivo(e.target.files[0]); e.target.value = ""; }} />
              <b>Solte aqui o arquivo baixado pelo favorito</b> ou clique para escolher<span className="pr-mudo">No Comunica é sempre assim: comunica_…json, em Downloads</span>
            </label>
          )}
          {!d.pode_script ? <p className="pr-mudo">Só o usuário autorizado no servidor faz esta busca.</p> : (
            <details className="ao-atalho" open={d.comunica.primeira}><summary style={{ cursor: "pointer", fontWeight: 600, fontSize: 13 }}>Como instalar o favorito (uma vez só, serve para todos)</summary>
              <ol style={{ fontSize: 13, lineHeight: 1.7 }}>
                <li>Mostre a barra de favoritos (Ctrl+Shift+B) e <b>arraste este botão para ela</b>: <a ref={favorito} className="btn btn-primary btn-sm" draggable onClick={(e) => { e.preventDefault(); showToast("Não clique: arraste para a barra de favoritos."); }}>Enviar produtividade</a></li>
                <li>Se não der para arrastar, <button type="button" className="ft-link" onClick={() => copiar(atalhoFavorito(), "Atalho copiado.")}>copie o atalho</button> e cole no endereço de um favorito novo.</li>
                <li>No dia a dia: clique em <b>Buscar</b>, aqui, e no favorito, na página que abrir. No Zammad, a prévia aparece sozinha nesta tela. No Comunica, o favorito baixa um arquivo: solte ele aqui em cima. Grave uma fonte antes de buscar a outra.</li>
                <li>Se o favorito não fizer nada, <button type="button" className="ft-link" onClick={() => copiar(codigoFavorito(), "Código copiado.")}>copie o código</button> e cole no Console da página (F12).</li>
              </ol>
            </details>
          )}
        </div>
        <div className="pr-grade">
          <div className="card">
            <h3 className="pr-titulo">Resumo da semana no Teams</h3>
            <p style={{ fontSize: 13 }}>Semana de {formatBR(s.ini)} a {formatBR(s.fim)}. Vai no privado de cada um, a partir das 8h, depois que os dados até domingo entrarem. Quem está de folga ou fora do turno recebe quando voltar a trabalhar.</p>
            <p style={{ fontSize: 13 }}><span className={`pill ${d.envio ? "aprovada" : "ft-desc"}`}>{d.envio ? "Envio ligado" : "Envio desligado"}</span>{" "}
              {!d.liberada ? <span className="pill pendente">Tela fechada para a equipe: ninguém recebe</span> : s.falta.length ? <span className="pill pendente">Falta atualizar: {s.falta.join(" e ")}</span> : <span className="pill aprovada">Dados completos</span>}</p>
            {d.envio && <p className="pr-mudo">Já enviados: {s.enviados} de {s.pessoas}.</p>}
            <button type="button" className="btn btn-ghost" onClick={() => setConfirma({ danger: d.envio, confirmLabel: d.envio ? "Desligar" : "Ligar", message: d.envio ? "Desligar o envio do resumo da semana?" : s.falta.length || !d.liberada ? "Ligar o envio? As mensagens começam a sair quando os dados até domingo estiverem completos e a tela estiver aberta para a equipe." : `Ligar o envio? Os dados já estão completos, então o resumo de ${formatBR(s.ini)} a ${formatBR(s.fim)} começa a sair em até 5 minutos.` })}>{d.envio ? "Desligar envio" : "Ligar envio"}</button>
            <div className="field" style={{ marginTop: 14, maxWidth: 320 }}><label htmlFor="pr-previa">Ver a mensagem de</label><select id="pr-previa" defaultValue="" onChange={(e) => verPrevia(e.target.value)}><option value="">Escolha a pessoa</option>{pessoas.map((p) => <option key={p.id} value={p.id}>{p.nome}</option>)}</select></div>
            {previa && <pre className="pr-previa">{previa}</pre>}
            {previa && alvoPrevia && <button type="button" className="btn btn-ghost btn-sm" style={{ marginTop: 8 }} onClick={mandarTeste}>Mandar teste para mim no Teams</button>}
          </div>
          <div className="card">
            <h3 className="pr-titulo">Outras fontes</h3>
            <div className="pr-linha" style={{ gridTemplateColumns: "1fr auto" }}><span><b>IXC</b> · O.S., pela Análise de O.S.</span><span>{d.ixc_em ? dataHora(d.ixc_em) : "sem importação"}</span></div>
            <div className="pr-linha" style={{ gridTemplateColumns: "1fr auto" }}><span><b>PRTG</b> · alarmes</span><span className="pr-mudo">a construir</span></div>
            <h3 className="pr-titulo" style={{ marginTop: 18 }}>O.S. de 2026, antes da Análise</h3>
            <p className="pr-mudo">Completa o ano com as O.S. do IXC: quantas cada um abriu, o motivo e o desfecho. São 4 etapas de uns 6 minutos: busque, confira a prévia, grave e passe para a próxima. A aba do IXC precisa ficar na tela.</p>
            {[...d.ixc.etapas].reverse().map((t) => (
              <div key={t.n} className="pr-linha" style={{ gridTemplateColumns: "1fr auto auto", alignItems: "center" }}>
                <span><b>{MESES3[t.n - 1]}</b><br /><small className="pr-mudo">{formatBR(t.de)} a {formatBR(t.ate)}</small></span>
                {t.pronto ? <span className="pill aprovada">{num(t.registros)} O.S.</span> : <span className="pill ft-desc">falta</span>}
                {d.pode_script ? <button type="button" className={`btn btn-sm ${t.pronto ? "btn-ghost" : "btn-primary"}`} disabled={!!passo || !!lote} onClick={() => abrir(FONTES[IXC], { de: t.de, ate: t.ate })}>{t.pronto ? "Refazer" : "Buscar"}</button> : <span />}
              </div>
            ))}
            {d.ixc.etapas.some((t) => t.pronto) && !d.ixc.etapas.every((t) => t.pronto) && <p className="pr-mudo" style={{ marginTop: 8 }}>Comece pelo trimestre mais recente: os números só usam o que está completo e emendado até hoje.</p>}
            <h3 className="pr-titulo" style={{ marginTop: 18 }}>Clientes com muitos pontos</h3>
            <p className="pr-mudo">Órgãos públicos e outros clientes com vários pontos ligam por problemas diferentes e distorcem o retorno em 30 dias. Os códigos do IXC listados aqui ficam fora dessa conta.</p>
            {multi === null ? <p style={{ fontSize: 13 }}>{d.multiponto.length ? d.multiponto.join(", ") : "Nenhum código."} <button type="button" className="ft-link" onClick={() => setMulti(d.multiponto.join(", "))}>Editar</button></p> : (
              <div className="field"><label htmlFor="pr-multi">Códigos, separados por vírgula</label><textarea id="pr-multi" rows={3} value={multi} onChange={(e) => setMulti(e.target.value)} /><div style={{ display: "flex", gap: 8 }}><button type="button" className="btn btn-primary btn-sm" onClick={salvarMulti}>Salvar</button><button type="button" className="btn btn-ghost btn-sm" onClick={() => setMulti(null)}>Cancelar</button></div></div>
            )}
          </div>
        </div>
      </div>
      <ConfirmModal state={confirma} onResolve={ligar} />
      <Toast toast={toast} />
    </>
  );
}
