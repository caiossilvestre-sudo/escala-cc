import { formatBR } from "../lib/helpers";

const COR = {
  ok: { bg: "#E8F6EE", bd: "#9AD3B0", fg: "#1F6B3E", t: "Pode" },
  aviso: { bg: "#FFF4E0", bd: "#F0C27A", fg: "#8A5A10", t: "Atenção" },
  atencao: { bg: "#FFF4E0", bd: "#F0C27A", fg: "#8A5A10", t: "Atenção" },
  bloqueio: { bg: "#FDE8EB", bd: "#E8A0AB", fg: "#A32E42", t: "Não pode" },
  inviavel: { bg: "#FDE8EB", bd: "#E8A0AB", fg: "#A32E42", t: "Inviável" },
  sem_escala: { bg: "#F1F2F4", bd: "#D6D9DE", fg: "#4B5563", t: "Sem escala" },
};

export function CoberturaBox({ nivel, mensagens = [], sugestoes = [], resumo }) {
  const c = COR[nivel] || COR.sem_escala;
  return (
    <div style={{ background: c.bg, border: `1px solid ${c.bd}`, color: c.fg, borderRadius: 10, padding: "10px 12px", fontSize: 12.5, marginBottom: 12 }}>
      <b>{c.t}</b>{resumo ? ` — ${resumo}` : ""}
      {mensagens.map((m, i) => <div key={i} style={{ marginTop: 4 }}>{m}</div>)}
      {sugestoes.length > 0 && <div style={{ marginTop: 6 }}>Dias com folga possível: {sugestoes.map((d) => formatBR(d)).join(" · ")}</div>}
    </div>
  );
}
