import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { ErrorBox } from "../components/UI";
import { atalhoIxc } from "./coletorIxc";

const NOME = { abertura_por: "Quem abriu", abertura_desc: "Descrição do atendente", tec_desc: "Texto do técnico", tec_por: "Quem executou", tec_diag: "Diagnóstico", baixada_em: "Data da baixa" };
const ler = (f) => new Promise((ok, falha) => {
  const r = new FileReader();
  r.onload = () => ok({ nome: f.name, base64: String(r.result).split(",")[1] || "" });
  r.onerror = () => falha(new Error(`Não consegui ler ${f.name}.`));
  r.readAsDataURL(f);
});

/** Relatórios baixados do IXC: mostra a prévia e só grava quando a pessoa confirma. O arquivo não fica guardado. */
export default function AnaliseOsImportar({ recebidos, podeScript, showToast, onFechar, onGravou }) {
  const [arquivos, setArquivos] = useState([]);
  const [previa, setPrevia] = useState(null);
  const [erro, setErro] = useState("");
  const [indo, setIndo] = useState(false);
  const [sobre, setSobre] = useState(false);

  const enviar = async (lista, gravar) => {
    setIndo(true);
    setErro("");
    try {
      const r = await api.post("/ferramentas/analise-os/importar", { arquivos: lista, gravar, pelo_script: !!recebidos && lista === recebidos.arquivos });
      if (gravar) { showToast(r.total ? `${r.total} O.S. atualizadas. Os arquivos foram descartados.` : "Conferência registrada. Nada novo para gravar."); onGravou(); return; }
      setPrevia(r);
    } catch (e) { setErro(e.message); if (!gravar) { setPrevia(null); setArquivos([]); } }
    setIndo(false);
  };
  useEffect(() => { if (recebidos) { setArquivos(recebidos.arquivos); enviar(recebidos.arquivos, false); } }, [recebidos]); // eslint-disable-line react-hooks/exhaustive-deps
  // o React não aceita link javascript:, por isso o endereço entra direto no elemento
  const favorito = useCallback((el) => { if (el) el.setAttribute("href", atalhoIxc()); }, []);
  const copiar = async () => {
    try { await navigator.clipboard.writeText(atalhoIxc()); showToast("Atalho copiado."); } catch (_) { showToast("O navegador não deixou copiar."); }
  };
  const escolher = async (files) => {
    const novos = [...files];
    if (!novos.length || indo) return;
    if (novos.reduce((t, f) => t + f.size, 0) > 8 * 1024 * 1024) { setErro("Os arquivos passam de 8 MB. Gere com menos dias."); return; }
    try {
      const lidos = await Promise.all(novos.map(ler));
      const todos = [...arquivos.filter((a) => !lidos.some((n) => n.nome === a.nome)), ...lidos];
      setArquivos(todos);
      await enviar(todos, false);
    } catch (e) { setErro(e.message); }
  };

  return (
    <div className="card" style={{ marginBottom: 16 }}>
      <div className="ao-l"><div className="section-title">Importar do IXC</div><button type="button" className="btn btn-ghost btn-sm" onClick={onFechar}>Fechar</button></div>
      <label className={`ao-soltar${sobre ? " on" : ""}`} onDragOver={(e) => { e.preventDefault(); setSobre(true); }} onDragLeave={() => setSobre(false)}
        onDrop={(e) => { e.preventDefault(); setSobre(false); escolher(e.dataTransfer.files); }}>
        <input type="file" multiple accept=".pdf,.csv,.xlsx" disabled={indo} onChange={(e) => { escolher(e.target.files); e.target.value = ""; }} />
        <b>{indo ? "Lendo…" : "Arraste ou escolha os arquivos"}</b>
        <span className="pp-dica">PDF do relatório Detalhado (textos) e lista de O.S. em CSV ou XLSX (diagnósticos). Pode ser um só ou os dois.</span>
        <span className="pp-dica">Os arquivos são lidos e descartados. Nada é gravado antes de você confirmar.</span>
      </label>
      {podeScript && <details className="ao-atalho"><summary>Buscar no IXC com um clique, sem baixar arquivo</summary>
        <ol>
          <li>Uma vez só: mostre a barra de favoritos (Ctrl+Shift+B) e <b>arraste este botão para ela</b>: <a ref={favorito} className="btn btn-primary btn-sm" draggable onClick={(e) => { e.preventDefault(); showToast("Não clique: arraste para a barra de favoritos."); }}>Enviar O.S.</a></li>
          <li>Se não der para arrastar, <button type="button" className="ft-link" onClick={copiar}>copie o atalho</button> e cole no endereço de um favorito novo.</li>
          <li>No dia a dia: clique em <b>Buscar no IXC</b>, no alto desta tela, e lá no favorito "Enviar O.S.". A prévia abre aqui, e só grava quando você confirmar.</li>
        </ol>
        <p className="pp-dica">Usa o filtro salvo "Retorno técnico" ou, se não existir, "OS Finalizadas". Busca só o que falta desde a última importação. Para ficar mais rápido, salve em Atendimentos um filtro "ID Atendimentos" com Assunto contendo "ST -" e Criado em = esta semana. Só o seu usuário vê e consegue usar esta busca. Se este atalho mudar numa atualização, apague o favorito antigo e arraste de novo.</p>
      </details>}
      <ErrorBox error={erro} />
      {previa && (
        <>
          <p className="pp-dica">{previa.arquivos.map((a) => `${a.tipo}: ${a.os} O.S.`).join(" · ")}</p>
          <div className="pp-stats">
            {[[previa.total, "vão ser atualizadas"], [previa.iguais, "já estavam completas"], [previa.fora, "fora da agenda (ignoradas)"], [previa.problemas.length, "para conferir"]].map(([n, r]) => <div key={r} className="card stat"><div className="num">{n}</div><div className="label">{r}</div></div>)}
          </div>
          {previa.mantidos > 0 && <p className="pp-dica">Em {previa.mantidos} O.S. já havia um texto diferente. Ele foi mantido.</p>}
          {previa.problemas.length > 0 && <div className="warn-box" style={{ display: "block" }}><b>Para conferir</b>{previa.problemas.slice(0, 30).map((p, i) => <div key={i}>{p.os_id && <span className="mono">{p.os_id} </span>}{p.motivo}</div>)}{previa.problemas.length > 30 && <div>e mais {previa.problemas.length - 30}.</div>}</div>}
          {previa.entram.length > 0 && (
            <div className="ft-tabela-wrap ao-previa"><table className="tbl" style={{ minWidth: 900 }}>
              <thead><tr><th>O.S.</th><th>O que entra</th><th>Quem abriu</th><th>Descrição do atendente</th><th>Texto do técnico</th><th>Diagnóstico</th></tr></thead>
              <tbody>{previa.entram.map((o) => (
                <tr key={o.os_id} className="ao-topo"><td><span className="mono">{o.os_id}</span><div className="pp-dica">{o.cliente}</div></td><td>{o.novos.map((k) => NOME[k]).join(", ")}</td>
                  <td>{o.abertura_por || "—"}</td><td><div className="ao-trecho">{o.abertura_desc || "—"}</div></td><td><div className="ao-trecho">{o.tec_desc || "—"}</div></td><td>{o.tec_diag || "—"}</td></tr>))}</tbody>
            </table></div>
          )}
          <div className="ao-acoes" style={{ marginTop: 12 }}>
            <button type="button" className="btn btn-primary" disabled={indo} onClick={() => enviar(arquivos, true)}>{previa.total ? `Gravar ${previa.total} O.S.` : "Nada novo: registrar que foi conferido"}</button>
            <button type="button" className="btn btn-ghost" disabled={indo} onClick={() => { setArquivos([]); setPrevia(null); }}>Descartar</button>
          </div>
        </>
      )}
    </div>
  );
}
