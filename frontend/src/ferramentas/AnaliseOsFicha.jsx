import { useState } from "react";
import { Situacao, blocosVazios, dataBR, RESULTADO } from "./analiseOsUtil";

const SIM_NAO = [["sim", "Sim"], ["nao", "Não"]];
const PERGUNTAS = [
  ["preenchimento", "A abertura está preenchida corretamente?", SIM_NAO],
  ["normalizou", "O cliente normalizou?", [...SIM_NAO, ["duvida", "Em dúvida"]]],
  ["massiva", "Há massiva no local?", [...SIM_NAO, ["duvida", "Em dúvida"]]],
];
const CONTATO = ["contato", "Contato com o cliente para testar", [["normal", "Testou, está normal"], ["com_problema", "Ainda com problema"], ["sem_contato", "Sem contato"]]];

function Dados({ itens }) {
  return <dl className="ao-dl">{itens.map(([t, v]) => <div key={t}><dt>{t}</dt><dd>{v || "Em branco"}</dd></div>)}</dl>;
}

/** Colar do IXC (enquanto não há busca automática) ou corrigir o texto. */
function Colar({ campos, o, agir, onFim }) {
  const [v, setV] = useState(() => Object.fromEntries(campos.map(([k]) => [k, o[k] || ""])));
  const [indo, setIndo] = useState(false);
  const salvar = async () => { setIndo(true); const r = await agir("put", `${o.os_id}/textos`, v, "Texto salvo."); setIndo(false); if (r) onFim(); };
  return (
    <div className="ao-colar">
      {campos.map(([k, rotulo, longo]) => (
        <div className="field" key={k}>
          <label htmlFor={`ao-${k}`}>{rotulo}</label>
          {longo ? <textarea id={`ao-${k}`} rows={5} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />
            : <input id={`ao-${k}`} value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />}
        </div>
      ))}
      <div className="ao-acoes"><button type="button" className="btn btn-primary btn-sm" disabled={indo} onClick={salvar}>Salvar</button><button type="button" className="btn btn-ghost btn-sm" onClick={onFim}>Cancelar</button></div>
    </div>
  );
}

export default function AnaliseOsFicha({ o, eu, pode, manual, horarios, vizinhas, agir, confirm, onVerCaixa }) {
  const [colar, setColar] = useState(null); // abertura | tecnico
  const [obs, setObs] = useState(o.observacao || "");
  const [indo, setIndo] = useState(false);
  const minha = pode && o.situacao === "em_analise" && o.analista_id === eu;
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
  const concluir = async (resultado) => {
    setIndo(true);
    // garante que a observação digitada vai junto
    const salvou = obs === (o.observacao || "") || await responder({ observacao: obs });
    if (salvou) await agir("post", `${o.os_id}/concluir`, { resultado }, `O.S. ${o.os_id}: ${RESULTADO[resultado].toLowerCase()}.`);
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
          ["Período", o.periodo], ["Técnico", o.tecnico_agenda], ["Reincidência em 30 dias", o.reincidencia], ["Acompanhamento COP", o.status_cop], ["Observação", o.observacao_agenda]]} />
      </section>

      <section className="ao-sec">
        <h3>2. Descrição do atendente <span className="pill ft-desc">IXC</span></h3>
        {colar === "abertura" ? <Colar o={o} agir={agir} onFim={() => setColar(null)} campos={[["abertura_por", "Quem abriu"], ["abertura_desc", "Descrição do atendente", true]]} /> : (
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
              <textarea id="ao-obs" rows={2} maxLength={2000} value={obs} disabled={!minha} onChange={(e) => setObs(e.target.value)} onBlur={() => { if (minha && obs !== (o.observacao || "")) responder({ observacao: obs }); }} />
            </div>
            {minha && (
              <>
                <div className="ao-rotulo">Concluir como</div>
                <div className="ao-acoes">
                  {Object.entries(RESULTADO).map(([k, nome]) => <button key={k} type="button" className={`btn ${o.liberados.includes(k) ? "btn-primary" : "btn-ghost"}`} disabled={indo || !o.liberados.includes(k)} onClick={() => concluir(k)}>{nome}</button>)}
                </div>
                <p className="pp-dica">Os botões liberam conforme as respostas. "Resolvida sem visita" exige que o cliente tenha testado.</p>
              </>
            )}
            {o.situacao === "concluida" && (
              <>
                {o.falta_agenda && <div className="warn-box ao-aviso">Falta a agenda: peça para marcar esta O.S. como "Normalizada", senão o técnico vai.</div>}
                <div className="ao-acoes" style={{ alignItems: "center" }}><span className="pp-dica">Concluída por {o.analista}</span>{pode && <button type="button" className="btn btn-ghost btn-sm" onClick={() => agir("post", `${o.os_id}/reabrir`)}>Reabrir análise</button>}</div>
              </>
            )}
          </>
        )}
      </section>

      <section className="ao-sec">
        <h3>4. Retorno do técnico <span className="pill ft-desc">IXC</span></h3>
        {colar === "tecnico" ? <Colar o={o} agir={agir} onFim={() => setColar(null)} campos={[["tec_por", "Quem executou"], ["tec_diag", "Diagnóstico"], ["tec_desc", "Descrição do técnico", true]]} /> : (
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
