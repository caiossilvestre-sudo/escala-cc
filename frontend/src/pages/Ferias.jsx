import { useEffect, useState } from "react";
import { CoberturaBox } from "../components/CoberturaBox";
import { TopBar, Pill, Spinner, ErrorBox, Toast, ConfirmModal } from "../components/UI";
import { useApiList, useToast, useConfirm } from "../lib/hooks";
import { api } from "../api/client";
import { todayISO, formatBR, addDays } from "../lib/helpers";

const STAGES = ["solicitada", "enviado_rh", "aprovada"];
const STAGE_LABEL = { solicitada: "Solicitado", enviado_rh: "Enviado ao RH", aprovada: "Retorno recebido" };

function gerarTextoRH(f, nome) {
  const dias = Math.round((new Date(f.data_fim) - new Date(f.data_inicio)) / 86400000) + 1;
  return `Prezados RH,

Solicito o agendamento de férias do(a) colaborador(a) abaixo:

Nome: ${nome}
Início: ${formatBR(f.data_inicio)}
Fim: ${formatBR(f.data_fim)}
Total de dias: ${dias}
Retorno ao trabalho: ${formatBR(addDays(f.data_fim, 1))}

Aguardo confirmação.`;
}

function BotaoTextoRH({ f, nome, showToast }) {
  const [aberto, setAberto] = useState(false);
  const texto = gerarTextoRH(f, nome);

  const copiar = async () => {
    try {
      await navigator.clipboard.writeText(texto);
      showToast("Texto copiado — já pode colar no e-mail.");
    } catch {
      showToast("Não consegui copiar automaticamente, seleciona o texto manualmente.");
    }
  };

  return (
    <>
      <button className="btn btn-ghost btn-sm" onClick={() => setAberto((a) => !a)}>{aberto ? "Fechar texto" : "Gerar texto pro RH"}</button>
      {aberto && (
        <div style={{ marginTop: 8 }}>
          <textarea readOnly rows={8} value={texto} style={{ width: "100%", border: "1px solid var(--border)", borderRadius: 8, padding: 10, fontSize: 12.5, fontFamily: "inherit", background: "#FAFBFC" }} onFocus={(e) => e.target.select()} />
          <button className="btn btn-primary btn-sm" style={{ marginTop: 6 }} onClick={copiar}>Copiar texto</button>
        </div>
      )}
    </>
  );
}

function AnaliseCobertura({ feriasId }) {
  const [a, setA] = useState(null);
  useEffect(() => {
    let vivo = true;
    api.get(`/escala5x2/ferias/${feriasId}/analise`).then((r) => { if (vivo) setA(r); }).catch(() => {});
    return () => { vivo = false; };
  }, [feriasId]);
  if (!a) return null;
  const det = a.detalhes || {};
  const msgs = [];
  (det.sobrepostas || []).forEach((s) => msgs.push(typeof s === "string" ? s : `${s.nome || s} também de férias no período`));
  return <div style={{ marginTop: 8 }}><CoberturaBox nivel={a.nivel} resumo={a.resumo} mensagens={msgs} /></div>;
}

export function FeriasAdmin() {
  const { data, loading, error, reload } = useApiList("/ferias");
  const colaboradores = useApiList("/colaboradores");
  const { toast, showToast } = useToast();
  const { confirm, confirmState, resolveConfirm } = useConfirm();
  const [nota, setNota] = useState({});

  const nome = (id) => colaboradores.data.find((c) => c.id === id)?.nome || "—";
  const abertas = data.filter((f) => f.status === "solicitada" || f.status === "enviado_rh");
  const concluidas = data.filter((f) => ["aprovada", "ajustar", "rejeitada"].includes(f.status));

  const avancar = async (id, status) => {
    try {
      await api.post(`/ferias/${id}/avancar`, { status, nota_admin: nota[id] || null });
      showToast("Atualizado.");
      reload();
    } catch (e) { showToast(e.message); }
  };

  const remover = async (id) => {
    if (!(await confirm("Excluir esta solicitação de férias? Essa ação não pode ser desfeita."))) return;
    try {
      await api.delete(`/ferias/${id}`);
      showToast("Solicitação de férias excluída.");
      reload();
    } catch (e) { showToast(e.message || "Erro ao excluir."); }
  };

  return (
    <>
      <TopBar title="Férias" subtitle="Fluxo em 3 etapas: solicitação → envio ao RH → retorno ao colaborador" />
      <div className="content">
        <ErrorBox error={error} />
        {loading ? <Spinner /> : (
          <>
            <div className="card" style={{ marginBottom: 16 }}>
              <div className="section-title">Em andamento ({abertas.length})</div>
              {abertas.length === 0 ? <div className="empty">Nenhuma solicitação em aberto.</div> : (
                <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
                  {abertas.map((f) => {
                    const dias = Math.round((new Date(f.data_fim) - new Date(f.data_inicio)) / 86400000) + 1;
                    return (
                      <div key={f.id} style={{ border: "1px solid var(--border)", borderRadius: 10, padding: 12 }}>
                        <div style={{ display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 8 }}>
                          <div>
                            <b>{nome(f.colaborador_id)}</b>
                            <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                              {formatBR(f.data_inicio)} – {formatBR(f.data_fim)} ({dias} dias) · retorno em {formatBR(addDays(f.data_fim, 1))}
                            </div>
                          </div>
                          <Pill status={f.status}>{STAGE_LABEL[f.status]}</Pill>
                        </div>
                        <AnaliseCobertura feriasId={f.id} />
                        <textarea rows={2} placeholder="Observação (opcional)" defaultValue={f.nota_admin || ""} onChange={(e) => setNota({ ...nota, [f.id]: e.target.value })} style={{ width: "100%", marginTop: 8, border: "1px solid var(--border)", borderRadius: 8, padding: 8, fontSize: 12.5, fontFamily: "inherit" }} />
                        <div style={{ display: "flex", gap: 6, marginTop: 8 }}>
                          {f.status === "solicitada" && (
                            <>
                              <button className="btn btn-primary btn-sm" onClick={() => avancar(f.id, "enviado_rh")}>Marcar como enviado ao RH</button>
                              <button className="btn btn-danger btn-sm" onClick={() => avancar(f.id, "rejeitada")}>Rejeitar já</button>
                            </>
                          )}
                          {f.status === "enviado_rh" && (
                            <>
                              <button className="btn btn-success btn-sm" onClick={() => avancar(f.id, "aprovada")}>Aprovar e avisar colaborador</button>
                              <button className="btn btn-danger btn-sm" onClick={() => avancar(f.id, "ajustar")}>Retornar pedindo ajuste</button>
                            </>
                          )}
                          <button className="btn btn-ghost btn-sm" onClick={() => remover(f.id)}>Excluir</button>
                        </div>
                        <div style={{ marginTop: 8 }}>
                          <BotaoTextoRH f={f} nome={nome(f.colaborador_id)} showToast={showToast} />
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
            <div className="card">
              <div className="section-title">Concluídas</div>
              {concluidas.length === 0 ? <div className="empty">Sem histórico ainda.</div> : (
                <table className="tbl">
                  <thead><tr><th>Colaborador</th><th>Período</th><th>Status</th><th>Observação</th><th></th></tr></thead>
                  <tbody>{concluidas.map((f) => (
                    <tr key={f.id}><td>{nome(f.colaborador_id)}</td><td className="mono">{formatBR(f.data_inicio)}–{formatBR(f.data_fim)}</td>
                      <td><Pill status={f.status === "aprovada" ? "aprovada" : f.status === "ajustar" ? "ajustar" : "rejeitada"}>{f.status === "aprovada" ? "Aprovada" : f.status === "ajustar" ? "Ajuste solicitado" : "Rejeitada"}</Pill></td>
                      <td style={{ color: "var(--text-muted)" }}>{f.nota_admin || "—"}</td>
                      <td><button className="btn btn-ghost btn-sm" onClick={() => remover(f.id)}>Excluir</button></td></tr>
                  ))}</tbody>
                </table>
              )}
            </div>
          </>
        )}
      </div>
      <Toast toast={toast} />
      <ConfirmModal state={confirmState} onResolve={resolveConfirm} />
    </>
  );
}

export default function MinhasFerias({ user }) {
  const { data, loading, error, reload } = useApiList("/ferias");
  const { toast, showToast } = useToast();
  const { confirm, confirmState, resolveConfirm } = useConfirm();
  const [dataInicio, setDataInicio] = useState(todayISO());
  const [dias, setDias] = useState(30);

  const [previa, setPrevia] = useState(null);
  const dataFimPrev = dias > 0 ? addDays(dataInicio, dias - 1) : dataInicio;
  useEffect(() => {
    let vivo = true;
    setPrevia(null);
    if (!dataInicio || !dias || dias < 1) return;
    const t = setTimeout(() => {
      api.post("/escala5x2/ferias/previa", { data_inicio: dataInicio, data_fim: dataFimPrev })
        .then((r) => { if (vivo) setPrevia(r); }).catch(() => {});
    }, 400);
    return () => { vivo = false; clearTimeout(t); };
  }, [dataInicio, dias]);

  const dataFimCalculada = dias > 0 ? addDays(dataInicio, dias - 1) : dataInicio;
  const dataRetorno = dias > 0 ? addDays(dataInicio, dias) : dataInicio;

  const enviar = async () => {
    if (!dataInicio || !dias || dias < 1) { showToast("Informe a data de início e a quantidade de dias."); return; }
    try {
      await api.post("/ferias", { data_inicio: dataInicio, data_fim: dataFimCalculada });
      showToast("Solicitação de férias enviada.");
      reload();
    } catch (e) { showToast(e.message); }
  };

  const excluir = async (id) => {
    if (!(await confirm("Excluir esta solicitação de férias? Essa ação não pode ser desfeita."))) return;
    try {
      await api.delete(`/ferias/${id}`);
      showToast("Solicitação excluída.");
      reload();
    } catch (e) { showToast(e.message || "Erro ao excluir."); }
  };

  const stageIndex = (status) => (status === "ajustar" || status === "rejeitada" ? -1 : STAGES.indexOf(status));
  const minhas = data.filter((f) => f.colaborador_id === user.colaborador_id).sort((a, b) => (b.created_at || "").localeCompare(a.created_at || ""));

  return (
    <>
      <TopBar title="Minhas férias" subtitle="Solicitação em 3 etapas: você pede → o admin analisa e envia ao RH → você recebe o retorno" />
      <div className="content">
        <ErrorBox error={error} />
        <div className="card" style={{ marginBottom: 16 }}>
          <div className="section-title">Nova solicitação</div>
          <div className="form-grid">
            <div className="field"><label>Data de início</label><input type="date" value={dataInicio} onChange={(e) => setDataInicio(e.target.value)} /></div>
            <div className="field"><label>Quantidade de dias</label><input type="number" min="1" max="90" value={dias} onChange={(e) => setDias(Number(e.target.value))} /></div>
          </div>
          <div className="info-box">
            Período: <b>{formatBR(dataInicio)}</b> até <b>{formatBR(dataFimCalculada)}</b> ({dias} dias) — retorno ao trabalho em <b>{formatBR(dataRetorno)}</b>.
          </div>
          {previa && previa.nivel !== "sem_escala" && <CoberturaBox nivel={previa.nivel} resumo={previa.resumo} />}
          <div className="info-box">Sua solicitação vai direto para o supervisor validar a cobertura da escala.</div>
          <button className="btn btn-primary" onClick={enviar}>Solicitar férias</button>
        </div>
        <div className="card">
          <div className="section-title">Andamento das solicitações</div>
          {loading ? <Spinner /> : minhas.length === 0 ? <div className="empty">Você ainda não solicitou férias.</div> : (
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              {minhas.map((f) => {
                const idx = stageIndex(f.status);
                const rejeitadoOuAjuste = f.status === "ajustar" || f.status === "rejeitada";
                return (
                  <div key={f.id} style={{ border: "1px solid var(--border)", borderRadius: 10, padding: 12 }}>
                    <div style={{ display: "flex", justifyContent: "space-between" }}>
                      <div style={{ fontWeight: 600, fontSize: 12.5 }}>{formatBR(f.data_inicio)} – {formatBR(f.data_fim)}</div>
                      {rejeitadoOuAjuste && <Pill status={f.status === "ajustar" ? "ajustar" : "rejeitada"}>{f.status === "ajustar" ? "Precisa ajustar" : "Não aprovado"}</Pill>}
                    </div>
                    {!rejeitadoOuAjuste && (
                      <>
                        <div className="stage-track">
                          {STAGES.map((st, i) => (
                            <span key={st} style={{ display: "contents" }}>
                              <span className={`dot ${i <= idx ? "done" : ""}`}>{i + 1}</span>
                              {i < STAGES.length - 1 && <span className={`line ${i < idx ? "done" : ""}`} />}
                            </span>
                          ))}
                        </div>
                        <div className="stage-labels"><span>Solicitado</span><span>Enviado ao RH</span><span>Retorno</span></div>
                      </>
                    )}
                    {f.nota_admin && <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: rejeitadoOuAjuste ? 8 : 0 }}>Observação do admin: {f.nota_admin}</div>}
                    {f.status === "solicitada" && <button className="btn btn-ghost btn-sm" style={{ marginTop: 8 }} onClick={() => excluir(f.id)}>Excluir solicitação</button>}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
      <Toast toast={toast} />
      <ConfirmModal state={confirmState} onResolve={resolveConfirm} />
    </>
  );
}
