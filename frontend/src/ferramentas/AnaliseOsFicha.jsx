import { useState } from "react";
import useAutosave, { EstadoSalvo } from "./useAutosave";
import { dataHora } from "./util";
import { CONTATO as NOME_CONTATO, Quem, Situacao, blocosVazios, dataBR, RESULTADO } from "./analiseOsUtil";

const SIM_NAO = [["sim", "Sim"], ["nao", "Não"]];
const PERGUNTAS = [
  ["preenchimento", "A abertura está preenchida corretamente?", SIM_NAO],
  ["normalizou", "O cliente normalizou?", [...SIM_NAO, ["duvida", "Em dúvida"]]],
  ["massiva", "Há massiva no local?", [...SIM_NAO, ["duvida", "Em dúvida"]]],
];
const CONTATO = ["contato", "Contato com o cliente para testar", [["normal", "Testou, está normal"], ["com_problema", "Ainda com problema"], ["sem_contato", "Sem contato"], ["pendente", "Ligar depois (horário)"]]];

function Dados({ itens }) {
  return <dl className="ao-dl">{itens.map(([t, v]) => <div key={t}><dt>{t}</dt><dd>{v || "Em branco"}</dd></div>)}</dl>;
}

/** Colar do IXC ou corrigir o texto. Salva sozinho enquanto a pessoa digita. */
function Colar({ campos, o, eu, guardar, onFim }) {
  const [indo, setIndo] = useState(false);
  const { v, mudar: setV, estado, erro, salvarJa } = useAutosave({
    chave: `${eu}:${o.os_id}:${campos[0][0]}`, inicial: Object.fromEntries(campos.map(([k]) => [k, o[k] || ""])),
    // manda só o que mudou, para não passar por cima de outro campo
    salvar: (novo, antes) => guardar("put", `${o.os_id}/textos`, Object.fromEntries(Object.entries(novo).filter(([k, x]) => x !== antes[k]))),
  });
  const pronto = async () => { setIndo(true); const ok = await salvarJa(); setIndo(false); if (ok) onFim(); };
  return (
    <div className="ao-colar">
      {campos.map(([k, rotulo, longo]) => (
        <div className="field" key={k}>
          <label htmlFor={`ao-${k}`}>{rotulo}</label>
          {longo ? <textarea id={`ao-${k}`} rows={5} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
            : <input id={`ao-${k}`} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />}
        </div>
      ))}
      <div className="ao-acoes" style={{ alignItems: "center" }}><button type="button" className="btn btn-primary btn-sm" disabled={indo} onClick={pronto}>Pronto</button><EstadoSalvo estado={estado} erro={erro} /></div>
    </div>
  );
}

/** Contato feito depois da análise, em geral por outra pessoa (a madrugada valida, o dia liga). */
function ContatoDepois({ o, eu, agir, showToast }) {
  const k = `ao:${eu}:${o.os_id}:contato`; // rascunho: não perde se trocar de O.S. ou recarregar
  const [obs, setObs] = useState(() => { try { return sessionStorage.getItem(k) || ""; } catch (_) { return ""; } });
  const [indo, setIndo] = useState(false);
  const escrever = (t) => { setObs(t); try { sessionStorage.setItem(k, t); } catch (_) { /* sem armazenamento */ } };
  const registrar = async (resultado) => {
    if (resultado === "insatisfeito" && !obs.trim()) {
      showToast("Conte na observação por que o cliente está insatisfeito.");
      document.getElementById("ao-obs-contato")?.focus();
      return;
    }
    setIndo(true);
    const r = await agir("post", `${o.os_id}/contato`, { resultado, observacao: obs }, `Contato da O.S. ${o.os_id} registrado.`);
    setIndo(false);
    if (r) escrever("");
  };
  return (
    <div className="ao-contato">
      <h4>Falta falar com o cliente</h4>
      <p className="pp-dica">{o.analista} validou e está tudo ok. Ligue para o cliente e registre aqui: o contato fica no seu nome e a análise continua no nome de {o.analista}.</p>
      <div className="field"><label htmlFor="ao-obs-contato">Observação do contato</label>
        <textarea id="ao-obs-contato" rows={2} maxLength={2000} value={obs} onChange={(e) => escrever(e.target.value)} /></div>
      <div className="ao-acoes">{Object.entries(NOME_CONTATO).map(([id, nome]) => <button key={id} type="button" className={`btn ${id === "normal" ? "btn-primary" : "btn-ghost"}`} disabled={indo} onClick={() => registrar(id)}>{nome}</button>)}</div>
      <p className="pp-dica">"Não atendeu" anota a tentativa e a O.S. continua em Falta contato.</p>
    </div>
  );
}

export default function AnaliseOsFicha({ o, eu, pode, manual, horarios, vizinhas, agir, guardar, confirm, showToast, onVerCaixa }) {
  const [colar, setColar] = useState(null); // abertura | tecnico
  const [indo, setIndo] = useState(false);
  const minha = pode && o.situacao === "em_analise" && o.analista_id === eu;
  const obs = useAutosave({ chave: `${eu}:${o.os_id}:observacao`, inicial: o.observacao || "", ativo: minha, salvar: (t) => guardar("patch", o.os_id, { observacao: t }) });
  const vazios = blocosVazios(o.abertura_desc);
  const responder = (corpo) => agir("patch", o.os_id, corpo);

  const pergunta = ([campo, texto, opcoes]) => (
    <fieldset key={campo} className="ao-pergunta" disabled={!minha}>
      <legend>{texto}</legend>
      <div className="ao-opcoes">
        {opcoes.map(([v, nome]) => (
          <label key={v} className={o[campo] === v ? "on" : ""}><input type="radio" name={`${o.os_id}-${campo}`} checked={o[campo] === v} onChange={() => responder({ [campo]: v })} />{nome}</label>
        ))}
      </div>
    </fieldset>
  );
  const assumir = async () => {
    const de_outro = o.situacao === "em_analise";
    if (de_outro && !(await confirm(`${o.analista} está com esta análise. Assumir no lugar?`, { danger: false, confirmLabel: "Assumir" }))) return;
    agir("post", `${o.os_id}/assumir`, { de_outro });
  };
  const reabrir = async () => {
    if (o.analista_id !== eu && !(await confirm(`A análise deixa de ser de ${o.analista} e passa para o seu nome. Reabrir?${o.contato_pendente ? " Para registrar só o contato, use o quadro Falta falar com o cliente." : ""}`, { danger: false, confirmLabel: "Reabrir" }))) return;
    agir("post", `${o.os_id}/reabrir`);
  };
  const nomeResultado = (k) => (k === "sem_visita" && o.contato === "pendente" ? "Resolvida, falta contato" : RESULTADO[k]);
  const concluir = async (resultado) => {
    if (resultado === "manter_insatisfeito" && !obs.v.trim()) {
      showToast("Conte na Observação por que o cliente está insatisfeito.");
      document.getElementById("ao-obs")?.focus();
      return;
    }
    setIndo(true);
    // a observação digitada vai junto
    if (await obs.salvarJa()) await agir("post", `${o.os_id}/concluir`, { resultado }, `O.S. ${o.os_id}: ${nomeResultado(resultado).toLowerCase()}.`);
    setIndo(false);
  };

  return (
    <div className="card">
      <div className="ao-l"><h2 className="display ao-titulo">O.S. {o.os_id}</h2><Situacao o={o} /></div>
      <div className="pp-dica">{o.cliente}</div>
      {/^encaminhada|^em execu/i.test(o.status_cop || "") && o.situacao !== "concluida" && <div className="warn-box ao-aviso">Já está com o técnico ({o.status_cop}). Para cancelar a visita, fale com o COP.</div>}

      <section className="ao-sec">
        <h3>1. Dados da agenda <span className="pill ft-desc">Planilha</span></h3>
        <Dados itens={[["Nomenclatura da O.S.", o.nomenclatura], ["Cidade e FTTH", o.ftth], ["Data da abertura", o.data_abertura && dataBR(o.data_abertura)], ["Data da visita", dataBR(o.data_visita)],
          ["Período", o.periodo], ["Técnico", o.tecnico_agenda], ["Reincidência em 30 dias", o.reincidencia], ["Acompanhamento COP", o.planilha_atrasada ? `${o.status_cop} no IXC (a planilha ainda diz: ${o.status_planilha || "em branco"})` : o.status_cop], ["Observação", o.observacao_agenda]]} />
      </section>

      <section className="ao-sec">
        <h3>2. Descrição do atendente <span className="pill ft-desc">IXC</span></h3>
        {colar === "abertura" ? <Colar o={o} eu={eu} guardar={guardar} onFim={() => setColar(null)} campos={[["abertura_por", "Quem abriu"], ["abertura_desc", "Descrição do atendente", true]]} /> : (
          <>
            <Dados itens={[["Motivo", o.abertura_motivo || o.nomenclatura], ["Quem abriu", o.abertura_por]]} />
            {o.abertura_desc ? <div className="ao-texto">{o.abertura_desc}</div>
              : <p className="pp-dica">{manual ? "Abra a O.S. no IXC e cole aqui a descrição." : `Ainda não veio do IXC (busca às ${horarios.join(" e ")}). Se tiver pressa, cole aqui.`}</p>}
            {vazios.length > 0 && <div className="warn-box ao-aviso">Parece em branco: {vazios.join(" e ")}. Confira antes de responder se está preenchida corretamente.</div>}
            {pode && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setColar("abertura")}>{o.abertura_desc ? "Corrigir texto" : "Colar descrição"}</button>}
          </>
        )}
      </section>

      <section className="ao-sec">
        <h3>3. Análise da auditoria</h3>
        {o.situacao === "pendente" ? (pode ? <button type="button" className="btn btn-primary" onClick={assumir}>Assumir análise</button> : <p className="pp-dica">Ainda não analisada.</p>) : (
          <>
            {o.situacao === "em_analise" && !minha && <p className="pp-dica" style={{ marginBottom: 10 }}>Em análise por {o.analista}. {pode && <button type="button" className="ft-link" onClick={assumir}>Assumir no lugar</button>}</p>}
            {PERGUNTAS.map(pergunta)}
            {vizinhas > 0 && <div className="warn-box ao-aviso"><span>Há mais {vizinhas} O.S. de conexão neste FTTH. Pode ser massiva. <button type="button" className="ft-link" onClick={onVerCaixa}>Ver na fila</button></span></div>}
            {(o.precisa_contato || o.contato) && pergunta(CONTATO)}
            <div className="field"><label htmlFor="ao-obs">Observação</label>
              <textarea id="ao-obs" rows={2} maxLength={2000} value={obs.v} disabled={!minha} onChange={(e) => obs.mudar(e.target.value)} onBlur={obs.salvarJa} />
              {minha && <EstadoSalvo estado={obs.estado} erro={obs.erro} />}
            </div>
            {minha && (
              <>
                <div className="ao-rotulo">Concluir como</div>
                <div className="ao-acoes">
                  {Object.entries(RESULTADO).map(([k, nome]) => <button key={k} type="button" className={`btn ${o.liberados.includes(k) ? "btn-primary" : "btn-ghost"}`} disabled={indo || !o.liberados.includes(k)} onClick={() => concluir(k)}>{nomeResultado(k) || nome}</button>)}
                </div>
                <p className="pp-dica">Os botões liberam conforme as respostas. "Resolvida sem visita" e "cliente insatisfeito" exigem que o cliente tenha testado e esteja normal. Sem horário para ligar, marque "Ligar depois": se normalizou, dá para concluir e o contato fica pendente. Tudo o que você responde é salvo na hora.</p>
              </>
            )}
            {o.situacao === "concluida" && (
              <>
                {o.contato_pendente && pode && <ContatoDepois key={o.os_id} o={o} eu={eu} agir={agir} showToast={showToast} />}
                {o.contatos.length > 0 && <div className="ao-historico"><b>Contatos com o cliente</b>{o.contatos.map((c) => <div key={c.em}>{dataHora(c.em)} · <b>{c.por}</b>: {NOME_CONTATO[c.resultado]}{c.observacao && <div className="pp-dica">{c.observacao}</div>}</div>)}</div>}
                {o.reagendar && <div className="warn-box ao-aviso">Esta O.S. já saiu da agenda, mas o cliente precisa do técnico. Peça ao COP para reagendar.</div>}
                {o.resultado === "manter_insatisfeito" && !o.reagendar && <div className="warn-box ao-aviso">Está tudo normal, mas o cliente quer a visita. A O.S. continua na agenda.</div>}
                {o.falta_agenda && <div className="warn-box ao-aviso">Falta a agenda: peça para marcar esta O.S. como "Normalizada", senão o técnico vai.</div>}
                <div className="ao-acoes" style={{ alignItems: "center" }}><Quem o={o} />{pode && <button type="button" className="btn btn-ghost btn-sm" onClick={reabrir}>Reabrir análise</button>}</div>
              </>
            )}
          </>
        )}
      </section>

      <section className="ao-sec">
        <h3>4. Retorno do técnico <span className="pill ft-desc">IXC</span></h3>
        {colar === "tecnico" ? <Colar o={o} eu={eu} guardar={guardar} onFim={() => setColar(null)} campos={[["tec_por", "Quem executou"], ["tec_diag", "Diagnóstico"], ["tec_desc", "Descrição do técnico", true]]} /> : (
          <>
            {o.tec_desc || o.tec_diag ? <><Dados itens={[["Quem executou", o.tec_por], ["Diagnóstico", o.tec_diag]]} />{o.tec_desc && <div className="ao-texto">{o.tec_desc}</div>}</>
              : <p className="pp-dica">Aparece depois que a O.S. for baixada.</p>}
            {pode && <button type="button" className="btn btn-ghost btn-sm" onClick={() => setColar("tecnico")}>{o.tec_desc || o.tec_diag ? "Corrigir texto" : "Colar retorno"}</button>}
          </>
        )}
      </section>
    </div>
  );
}
