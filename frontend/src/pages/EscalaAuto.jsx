import { useEffect, useState } from "react";
import { TopBar, Spinner, ErrorBox, Toast, ConfirmModal } from "../components/UI";
import { useToast, useConfirm } from "../lib/hooks";
import { api } from "../api/client";
import { formatBR, addDays, weekdayAbbrev, todayISO } from "../lib/helpers";

const EQUIPES = ["Suporte N1", "Suporte N2"];
const COR = {
  T: { bg: "transparent", fg: "#9AA1AC" },
  F: { bg: "#FBE3E5", fg: "#B23A4C" },
  FC: { bg: "#FBE3E5", fg: "#B23A4C" },
  FS: { bg: "#F6D3D8", fg: "#A32E42" },
  FE: { bg: "#2A2C30", fg: "#FFFFFF" },
  P: { bg: "#DCE8FB", fg: "#1E4FA0" },
  "FÉR": { bg: "#E5E7EB", fg: "#4B5563" },
  AT: { bg: "#FCEBD0", fg: "#8A5A10" },
  OFF: { bg: "#E5E7EB", fg: "#4B5563" },
};
const GRAV = { alta: "#D6455A", media: "#C98A2E", baixa: "#8A8F98" };

function proximaSegunda() {
  let d = addDays(todayISO(), 1);
  for (let i = 0; i < 7; i++) {
    if (new Date(d + "T12:00:00").getDay() === 1) return d;
    d = addDays(d, 1);
  }
  return d;
}

function Grade({ dados }) {
  const dias = Object.keys(dados.grade[dados.pessoas[0]?.id] || {});
  return (
    <div style={{ overflow: "auto", maxHeight: 460, border: "1px solid var(--border)", borderRadius: 10 }}>
      <table style={{ borderCollapse: "collapse", fontSize: 10.5 }}>
        <thead>
          <tr>
            <th style={{ position: "sticky", left: 0, top: 0, background: "#fff", zIndex: 2, textAlign: "left", padding: "4px 8px", minWidth: 120 }}>Colaborador</th>
            {dias.map((d) => {
              const dow = weekdayAbbrev(d);
              const fds = dow === "Sáb" || dow === "Dom";
              return <th key={d} title={formatBR(d)} style={{ position: "sticky", top: 0, background: fds ? "#F4F5F7" : "#fff", padding: "2px 3px", fontWeight: 500, color: "#6B7280" }}>{d.slice(8)}<div style={{ fontSize: 8 }}>{dow[0]}</div></th>;
            })}
          </tr>
        </thead>
        <tbody>
          {dados.pessoas.map((p) => (
            <tr key={p.id}>
              <td style={{ position: "sticky", left: 0, background: "#fff", padding: "2px 8px", whiteSpace: "nowrap", fontWeight: 600 }}>{p.nome}</td>
              {dias.map((d) => {
                const c = dados.grade[p.id][d] || "T";
                const k = COR[c] || COR.T;
                return <td key={d} title={`${p.nome} — ${formatBR(d)}: ${c}`} style={{ background: k.bg, color: k.fg, textAlign: "center", padding: "2px 3px", minWidth: 20, fontWeight: 600 }}>{c === "T" ? "·" : c}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Resultado({ dados, titulo }) {
  const v = dados.violacoes || [];
  const alta = v.filter((x) => x.gravidade === "alta").length;
  return (
    <div style={{ marginTop: 14 }}>
      <div style={{ fontWeight: 700, marginBottom: 6 }}>{titulo} — {formatBR(dados.inicio)} a {formatBR(dados.fim)}</div>
      <div className="info-box">
        {v.length === 0 ? "Nenhuma violação das regras encontrada." : `${v.length} ponto(s) para conferir (${alta} de gravidade alta).`}
      </div>
      {v.length > 0 && (
        <div style={{ maxHeight: 160, overflow: "auto", marginBottom: 10 }}>
          {v.map((x, i) => (
            <div key={i} style={{ fontSize: 12, padding: "3px 0", borderBottom: "1px solid var(--border)" }}>
              <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: 4, background: GRAV[x.gravidade] || "#8A8F98", marginRight: 6 }} />{x.msg}
            </div>
          ))}
        </div>
      )}
      <Grade dados={dados} />
      <div style={{ fontSize: 11, color: "var(--text-muted)", marginTop: 6 }}>
        F = folga (FC = compensatória) · FE = feriado sem plantão · P = plantão · TR = treinamento CIEE (aprendiz) · FÉR = férias · AT = atestado · · = trabalho
      </div>
    </div>
  );
}

function Importar({ showToast }) {
  const [aPartir, setAPartir] = useState("2026-12-14");
  const [atualizar, setAtualizar] = useState(true);
  const [rel, setRel] = useState(null);
  const [busy, setBusy] = useState(false);
  const [xlsx, setXlsx] = useState(null); // { nome, b64 }
  const [conf, setConf] = useState(null);
  const { confirm, confirmState, resolveConfirm } = useConfirm();

  const escolherArquivo = (e) => {
    const f = e.target.files?.[0];
    if (!f) { setXlsx(null); return; }
    const rd = new FileReader();
    rd.onload = () => setXlsx({ nome: f.name, b64: String(rd.result).split(",")[1] });
    rd.readAsDataURL(f);
  };

  const conferir = async () => {
    setBusy(true);
    try {
      setConf(await api.post("/escala5x2/conferir", { a_partir: aPartir, xlsx_base64: xlsx?.b64 || null }));
    } catch (e) { showToast(e.message || "Erro ao conferir."); }
    setBusy(false);
  };

  const rodar = async (aplicar) => {
    if (aplicar && !(await confirm(`Aplicar a planilha 5x2 a partir de ${formatBR(aPartir)}? Isso grava a escala, plantões, folgas e férias da planilha no sistema.`))) return;
    setBusy(true);
    try {
      setRel(await api.post("/escala5x2/importar", { a_partir: aPartir, aplicar, atualizar_cadastro: atualizar, xlsx_base64: xlsx?.b64 || null }));
      showToast(aplicar ? "Planilha importada." : "Simulação concluída (nada foi gravado).");
    } catch (e) { showToast(e.message || "Erro ao importar."); }
    setBusy(false);
  };

  return (
    <div className="card" style={{ marginTop: 16 }}>
      <div className="section-title">Importar planilha 5x2 (admin)</div>
      <div className="form-grid">
        <div className="field"><label>A partir de</label><input type="date" value={aPartir} onChange={(e) => setAPartir(e.target.value)} /></div>
        <div className="field"><label>&nbsp;</label>
          <label style={{ fontSize: 12.5 }}><input type="checkbox" checked={atualizar} onChange={(e) => setAtualizar(e.target.checked)} /> Atualizar cadastro (escala 5x2, horário e período)</label>
        </div>
      </div>
      <div className="field" style={{ marginBottom: 10 }}>
        <label>Planilha (.xlsx) — opcional; sem ela usa a planilha que está no servidor</label>
        <input type="file" accept=".xlsx" onChange={escolherArquivo} />
        {xlsx && <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>Usando: {xlsx.nome}</div>}
      </div>
      <div style={{ display: "flex", gap: 8 }}>
        <button className="btn btn-ghost" disabled={busy} onClick={conferir}>Conferir com o sistema</button>
        <button className="btn btn-ghost" disabled={busy} onClick={() => rodar(false)}>Simular</button>
        <button className="btn btn-primary" disabled={busy} onClick={() => rodar(true)}>Aplicar</button>
      </div>
      {conf && (
        <div style={{ marginTop: 12, fontSize: 12.5 }}>
          <div className="info-box">Conferência a partir de {formatBR(conf.a_partir)}: {conf.iguais} dia(s) iguais à planilha, {conf.diferencas.length} diferença(s).</div>
          {conf.pessoas.filter((p) => !p.sistema).map((p, i) => <div key={i} style={{ color: "#A32E42" }}>{p.planilha}: {p.motivo}</div>)}
          <div style={{ maxHeight: 220, overflow: "auto" }}>
            {conf.diferencas.map((x, i) => (
              <div key={i} style={{ padding: "3px 0", borderBottom: "1px solid var(--border)" }}>
                <b>{x.pessoa}</b> · {formatBR(x.data)} · planilha {x.planilha}, sistema {x.sistema || "—"} <span style={{ color: "var(--text-muted)" }}>({x.motivo})</span>
              </div>
            ))}
          </div>
        </div>
      )}
      {rel && (
        <div style={{ marginTop: 12, fontSize: 12.5 }}>
          <div className="info-box">{rel.aplicado ? "Aplicado" : "Simulação"} a partir de {formatBR(rel.a_partir)} — {rel.pessoas.length} pessoa(s) casadas.
            {" "}{Object.entries(rel.totais || {}).map(([k, v]) => `${k}: ${v}`).join(" · ")}</div>
          <div style={{ marginTop: 4 }}>
            <details><summary style={{ cursor: "pointer" }}>Nomes: planilha → sistema ({rel.pessoas.length})</summary>
              {rel.pessoas.map((p, i) => <div key={i}>• {p.planilha} → {p.sistema} ({p.equipe})</div>)}
            </details>
          </div>
          {(rel.aprendizes || []).length > 0 && <div style={{ color: "var(--text-muted)" }}>Aprendizes (escala fixa, TR = treinamento): {rel.aprendizes.map((a) => a.nome).join(", ")}</div>}
          {rel.nao_encontradas.length > 0 && <div style={{ color: "#A32E42" }}>Não encontradas: {rel.nao_encontradas.map((n) => n.planilha).join(", ")}</div>}
          {rel.ignoradas.length > 0 && <div style={{ color: "var(--text-muted)" }}>Ignoradas (liderança/aprendiz, cobertura): {rel.ignoradas.map((n) => n.nome).join(", ")}</div>}
          {rel.avisos.map((a, i) => <div key={i}>• {a}</div>)}
          {rel.feriados && <div style={{ marginTop: 6 }}><b>Feriados:</b> {rel.feriados.criados.length} novos, {rel.feriados.ja_existiam.length} já cadastrados (pontos facultativos ficam de fora).</div>}
          {rel.intervalos && (
            <div style={{ marginTop: 6 }}>
              <b>Intervalos (almoço):</b> {rel.intervalos.atualizados.length} {rel.aplicado ? "atualizados" : "a atualizar"}
              {rel.intervalos.nao_encontrados.length > 0 && <div style={{ color: "#A32E42" }}>Não encontrados: {rel.intervalos.nao_encontrados.join(", ")}</div>}
              {rel.intervalos.ambiguos.length > 0 && <div style={{ color: "#C98A2E" }}>Mais de um nome possível (ajustar à mão): {rel.intervalos.ambiguos.join("; ")}</div>}
              <details><summary style={{ cursor: "pointer" }}>Ver lista</summary>{rel.intervalos.atualizados.map((t, i) => <div key={i}>• {t}</div>)}</details>
            </div>
          )}
        </div>
      )}
      <ConfirmModal state={confirmState} onResolve={resolveConfirm} />
    </div>
  );
}

export default function EscalaAuto({ user }) {
  const { toast, showToast } = useToast();
  const { confirm, confirmState, resolveConfirm } = useConfirm();
  const [equipe, setEquipe] = useState(user?.role === "supervisor" && user.equipes_gerenciadas?.[0] ? user.equipes_gerenciadas[0] : "Suporte N1");
  const [inicio, setInicio] = useState(proximaSegunda());
  const [meses, setMeses] = useState(3);
  const [seed, setSeed] = useState(7);
  const [rasc, setRasc] = useState(null);
  const [revs, setRevs] = useState([]);
  const [busy, setBusy] = useState(false);
  const [erro, setErro] = useState(null);

  const carregar = async () => {
    setErro(null);
    try {
      setRasc(await api.get(`/escala5x2/rascunho?equipe=${encodeURIComponent(equipe)}`));
      setRevs(await api.get("/escala5x2/revisoes"));
    } catch (e) { setErro(e.message); }
  };
  useEffect(() => { carregar(); }, [equipe]);

  const gerar = async (novaSeed) => {
    if (rasc?.existe && !(await confirm("Já existe um rascunho dessa equipe. Gerar de novo substitui o rascunho atual (a escala publicada não muda)."))) return;
    setBusy(true);
    try {
      const s = novaSeed ?? seed;
      setSeed(s);
      await api.post("/escala5x2/gerar", { equipe, inicio, meses, aplicar: true, seed: s });
      showToast("Rascunho gerado. Só supervisor/admin enxergam até publicar.");
      await carregar();
    } catch (e) { showToast(e.message || "Erro ao gerar."); }
    setBusy(false);
  };

  const publicar = async () => {
    if (!(await confirm("Publicar a escala? A equipe passa a ver o cronograma e recebe um aviso. Confira antes se há plantão, atestado ou férias ainda não lançados."))) return;
    setBusy(true);
    try {
      const r = await api.post("/escala5x2/publicar", { equipe });
      showToast(`Escala publicada (${r.publicados} dias).`);
      await carregar();
    } catch (e) { showToast(e.message || "Erro ao publicar."); }
    setBusy(false);
  };

  const descartar = async () => {
    if (!(await confirm("Descartar o rascunho? A escala publicada continua como está."))) return;
    setBusy(true);
    try { await api.post("/escala5x2/descartar", { equipe }); showToast("Rascunho descartado."); await carregar(); }
    catch (e) { showToast(e.message || "Erro."); }
    setBusy(false);
  };

  const resolver = async (id) => {
    try { await api.post(`/escala5x2/revisoes/${id}/resolver`); await carregar(); } catch (e) { showToast(e.message); }
  };

  const minhasRevs = revs.filter((r) => r.equipe === equipe);

  return (
    <>
      <TopBar title="Escala automática 5x2" subtitle="Gera a escala a partir das regras, fica em rascunho para o supervisor conferir e só então é publicada" />
      <div className="content">
        <ErrorBox error={erro} />
        <div className="card">
          <div className="form-grid">
            <div className="field"><label>Equipe</label>
              <select value={equipe} onChange={(e) => setEquipe(e.target.value)}>{EQUIPES.map((e) => <option key={e}>{e}</option>)}</select>
            </div>
            <div className="field"><label>Início (ajustado para segunda)</label><input type="date" value={inicio} onChange={(e) => setInicio(e.target.value)} /></div>
            <div className="field"><label>Meses</label><input type="number" min="1" max="4" value={meses} onChange={(e) => setMeses(Number(e.target.value))} /></div>
          </div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button className="btn btn-primary" disabled={busy} onClick={() => gerar()}>Gerar rascunho</button>
            {rasc?.existe && <button className="btn btn-ghost" disabled={busy} onClick={() => gerar(seed + 1)}>Outra variação</button>}
            {rasc?.existe && <button className="btn btn-primary" disabled={busy} onClick={publicar}>Publicar escala</button>}
            {rasc?.existe && <button className="btn btn-ghost" disabled={busy} onClick={descartar}>Descartar rascunho</button>}
          </div>
          {busy && <div style={{ marginTop: 10 }}><Spinner /></div>}
        </div>

        {minhasRevs.length > 0 && (
          <div className="card" style={{ marginTop: 16 }}>
            <div className="section-title">Escala a revisar (férias aprovadas)</div>
            {minhasRevs.map((r) => (
              <div key={r.id} style={{ display: "flex", alignItems: "center", gap: 8, padding: "6px 0", borderBottom: "1px solid var(--border)", fontSize: 12.5 }}>
                <span style={{ flex: 1 }}>{formatBR(r.data_inicio)} a {formatBR(r.data_fim)} — {r.motivo}</span>
                <button className="btn btn-ghost btn-sm" onClick={() => resolver(r.id)}>Marcar como revisada</button>
              </div>
            ))}
            <div style={{ fontSize: 11.5, color: "var(--text-muted)", marginTop: 6 }}>Gere um novo rascunho para esse período e publique; a revisão é resolvida sozinha ao publicar.</div>
          </div>
        )}

        {rasc?.existe && (
          <div className="card" style={{ marginTop: 16 }}>
            <div className="section-title">Rascunho aguardando aprovação</div>
            <Resultado dados={rasc} titulo="Rascunho" />
            {rasc.estatisticas?.length > 0 && (
              <details style={{ marginTop: 10 }}>
                <summary style={{ cursor: "pointer", fontSize: 12.5 }}>Resumo por pessoa</summary>
                <table className="tbl" style={{ marginTop: 6 }}>
                  <thead><tr><th>Nome</th><th>Dias trab.</th><th>Sáb.</th><th>Dom.</th><th>FDS completos</th><th>Maior sequência</th></tr></thead>
                  <tbody>{rasc.estatisticas.map((s) => <tr key={s.nome}><td>{s.nome}</td><td>{s.dias_trabalhados}</td><td>{s.sabados}</td><td>{s.domingos}</td><td>{s.fds_completos}</td><td>{s.maior_sequencia}</td></tr>)}</tbody>
                </table>
              </details>
            )}
          </div>
        )}
        {rasc && !rasc.existe && <div className="info-box" style={{ marginTop: 16 }}>Não há rascunho para {equipe}. Gere um acima.</div>}

        {user?.role === "admin" && <Importar showToast={showToast} />}
      </div>
      <ConfirmModal state={confirmState} onResolve={resolveConfirm} />
      <Toast toast={toast} />
    </>
  );
}
