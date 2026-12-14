import { useEffect, useState } from "react";
import { api } from "../api/client";
import { formatBR, weekdayAbbrev } from "../lib/helpers";

/** Ajuste manual de um dia da escala 5x2 (T <-> F), com conferência das regras antes de salvar. */
export function AjusteDiaModal({ alvo, onClose, onSalvo }) {
  const { colaborador, dateStr, atual } = alvo;
  const inicial = atual === "F" || atual === "TR" ? atual : "T";
  const [codigo, setCodigo] = useState(inicial);
  const [res, setRes] = useState(null);
  const [erro, setErro] = useState("");
  const [salvando, setSalvando] = useState(false);
  const mudou = codigo !== inicial;

  useEffect(() => {
    let vivo = true;
    setRes(null);
    setErro("");
    if (!mudou) return undefined;
    api.post("/escala5x2/ajuste", { colaborador_id: colaborador.id, data: dateStr, codigo, aplicar: false })
      .then((r) => { if (vivo) setRes(r); })
      .catch((e) => { if (vivo) setErro(e.message || "Não foi possível conferir."); });
    return () => { vivo = false; };
  }, [codigo]); // eslint-disable-line react-hooks/exhaustive-deps

  const salvar = async () => {
    setSalvando(true);
    try {
      await api.post("/escala5x2/ajuste", { colaborador_id: colaborador.id, data: dateStr, codigo, aplicar: true });
      onSalvo(`Escala de ${colaborador.nome.split(" ")[0]} em ${formatBR(dateStr)} ajustada para ${codigo === "T" ? "trabalho" : "folga"}.`);
    } catch (e) {
      setErro(e.message || "Erro ao salvar.");
      setSalvando(false);
    }
  };

  const opt = (c, titulo, sub) => (
    <button type="button" onClick={() => setCodigo(c)} className="btn"
      style={{ flex: 1, padding: "10px 4px", fontSize: 12.5, border: `2px solid ${codigo === c ? "var(--primary)" : "var(--border)"}`, background: codigo === c ? "var(--primary-soft, #FFF3EA)" : "white", textAlign: "center", lineHeight: 1.3 }}>
      <div style={{ fontWeight: 700 }}>{c} — {titulo}</div>
      <div style={{ fontSize: 11, color: "var(--text-muted)" }}>{sub}</div>
    </button>
  );
  const avisos = res?.avisos || [];

  return (
    <div style={{ position: "fixed", inset: 0, background: "rgba(20,22,28,.5)", display: "flex", alignItems: "center", justifyContent: "center", zIndex: 300, padding: 16 }}>
      <div style={{ background: "white", borderRadius: 14, padding: 22, maxWidth: 460, width: "100%", boxShadow: "0 20px 60px rgba(0,0,0,.25)" }}>
        <div style={{ fontWeight: 700, fontSize: 15 }}>Ajustar escala</div>
        <div style={{ fontSize: 13, color: "var(--text-muted)", margin: "4px 0 14px" }}>
          {colaborador.nome} · {weekdayAbbrev(dateStr)} {formatBR(dateStr)} · hoje: <b>{inicial === "F" ? "Folga" : inicial === "TR" ? "Treinamento CIEE" : "Trabalha"}</b>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          {opt("T", "Trabalha", "dia normal de trabalho")}
          {opt("F", "Folga", "conta como uma das 2 da semana")}
          {opt("TR", "Treino", "CIEE (só aprendiz)")}
        </div>
        {mudou && !erro && !res && <div style={{ fontSize: 12, color: "var(--text-muted)", marginTop: 12 }}>Conferindo as regras…</div>}
        {mudou && avisos.length > 0 && (
          <div style={{ marginTop: 12, display: "flex", flexDirection: "column", gap: 6 }}>
            {avisos.map((a, i) => (
              <div key={i} style={{ fontSize: 12.5, padding: "7px 10px", borderRadius: 8, background: a.nivel === "atencao" ? "#FFF1E4" : "#EEF4FF", color: a.nivel === "atencao" ? "#9A5F14" : "#1E4FA0" }}>
                {a.nivel === "atencao" ? "⚠ " : "ℹ "}{a.texto}
              </div>
            ))}
          </div>
        )}
        {mudou && res && avisos.length === 0 && <div style={{ fontSize: 12.5, marginTop: 12, color: "#1F7A4D" }}>✓ Sem conflito com as regras da escala.</div>}
        {erro && <div style={{ fontSize: 12.5, marginTop: 12, padding: "7px 10px", borderRadius: 8, background: "#FBE3E5", color: "#B23A4C" }}>{erro}</div>}
        <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 12 }}>
          O ajuste vale na hora e fica registrado como manual. Se precisar compensar outro dia, ajuste-o também (os avisos acompanham). Avise o colaborador.
        </div>
        <div style={{ display: "flex", gap: 8, justifyContent: "flex-end", marginTop: 16 }}>
          <button className="btn btn-ghost" onClick={onClose}>Cancelar</button>
          <button className="btn btn-primary" disabled={!mudou || !res || salvando} onClick={salvar}>{salvando ? "Salvando…" : "Salvar ajuste"}</button>
        </div>
      </div>
    </div>
  );
}
