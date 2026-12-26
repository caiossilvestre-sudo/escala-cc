export const RESULTADO = { sem_visita: "Resolvida sem visita", manter_visita: "Manter visita", manter_insatisfeito: "Manter visita: cliente insatisfeito", massiva: "Rede / massiva" };
const COR = { sem_visita: "aprovada", manter_visita: "rejeitada", manter_insatisfeito: "pendente", massiva: "plantao" };

export const CONTATO = { normal: "Está normal", insatisfeito: "Normal, mas insatisfeito", com_problema: "Ainda com problema", sem_contato: "Não atendeu" };

/** Quem falou com o cliente por último (tentativa sem resposta não conta como contato). */
export const quemContatou = (o) => o.contatos.filter((c) => c.resultado !== "sem_contato").at(-1)?.por;

/** "Análise: Fulano · Contato: Ciclano" */
export function Quem({ o }) {
  const tentativas = o.contatos.filter((c) => c.resultado === "sem_contato").length;
  const contato = quemContatou(o) || (o.contato_pendente ? "pendente" : "");
  return <span className="ao-quemfez">Análise: <b>{o.analista}</b>{contato && <> · Contato: <b>{contato}</b></>}{o.contato_pendente && tentativas > 0 && ` (${tentativas} ${tentativas > 1 ? "tentativas" : "tentativa"})`}</span>;
}

/** Ainda depende de alguém: não concluída aqui nem encerrada pelo COP. */
export const aberta = (o) => o.situacao !== "concluida" && !o.encerrada_cop;

export const dataBR = (iso) => (iso ? iso.slice(0, 10).split("-").reverse().join("/") : "—");

export function Situacao({ o }) {
  if (o.contato_pendente) return <span className="pill pendente">Resolvida, falta contato</span>;
  if (o.situacao === "concluida") return <span className={`pill ${COR[o.resultado]}`}>{RESULTADO[o.resultado]}</span>;
  if (o.situacao === "em_analise") return <span className="pill plantao">Em análise: {o.analista}</span>;
  return o.encerrada_cop ? <span className="pill ft-desc">Não analisada</span> : <span className="pill pendente">Pendente</span>;
}

/** Parte útil da descrição do atendente: problema + procedimentos, sem o resto do modelo. */
export function resumoAbertura(texto) {
  const t = (texto || "").trim();
  const m = /DESCRI[CÇ][AÃ]O\s+(?:DO\s+)?PROBLEMA\s*:/i.exec(t);
  const parte = m ? t.slice(m.index + m[0].length).split(/AN[AÁ]LISE\s+T[EÉ]CNICA|AGENDAMENTO\s*:/i)[0] : t;
  return parte.replace(/={4,}/g, " ").replace(/PROCEDIMENTOS\s+REALIZADOS\s*:/i, "· Procedimentos:").replace(/\s+/g, " ").trim() || t;
}

/** Pré-análise automática: "falta" sai de um POP; "confira" é contradição, nota do POP ou campo em branco. */
export const incompleta = (o) => o.pre?.nivel === "falta";
export const NIVEL = { falta: "Falta informação", completa: "Completa", sem_texto: "Sem descrição do IXC", sem_regra: "Sem regra para este motivo" };

export function PreAnalise({ o }) {
  const p = o.pre;
  if (!p || p.nivel === "sem_texto" || (p.nivel === "sem_regra" && !p.confira.length && !p.escrita.length)) return null;
  const lista = (itens) => <ul>{itens.map((i) => <li key={i.id}>{i.texto}{i.porque && <span className="ao-porque">: {i.porque}</span>} <small>{i.pop}</small></li>)}</ul>;
  const t = p.tecnico;
  return (
    <div className={`ao-pre${p.falta.length ? " falta" : ""}`}>
      <b>Pré-análise automática: {p.falta.length ? `não encontrei ${p.falta.length} ${p.falta.length > 1 ? "informações" : "informação"} no texto` : p.nivel === "sem_regra" ? "sem regra para este motivo" : "tem o que o procedimento pede"}</b>
      {t && <p className="ao-visao"><span className={`pill ${{ sim: "aprovada", parte: "pendente", nao: "rejeitada" }[t.nota]}`}>Visão do técnico: {t.titulo}</span> {t.texto}</p>}
      {p.falta.length > 0 && <><b>Falta</b>{lista(p.falta)}</>}
      {p.confira.length > 0 && <><b>Confira</b>{lista(p.confira)}</>}
      {p.escrita.length > 0 && <><b>Escrita</b><ul>{p.escrita.map((e) => <li key={e.id}>"{e.trecho}" <small>{e.dica}</small></li>)}</ul></>}
      <p className="pp-dica">Só verifica se o assunto foi anotado, não se está certo. A revisão de escrita pega os erros mais comuns, não todos. A resposta é sua.</p>
    </div>
  );
}

/** Colunas da pré-análise nas planilhas exportadas. */
export const COLUNAS_PRE = ["Pré-análise", "O que faltou", "Confira", "Origem da regra", "Visão do técnico", "Escrita"];
export const celulasPre = ({ pre: p }) => (p ? [NIVEL[p.nivel], p.falta.map((i) => i.texto).join("; "), p.confira.map((i) => i.texto).join("; "), [...new Set(p.falta.map((i) => i.pop))].join("; "), p.tecnico ? `${p.tecnico.titulo}. ${p.tecnico.texto}`.trim() : "", p.escrita.map((e) => `"${e.trecho}": ${e.dica}`).join("; ")] : ["", "", "", "", "", ""]);

export function baixarCsv(nome, cabecalho, linhas) {
  const cel = (v) => { const t = String(v ?? ""); return `"${(/^[=+\-@\t\r]/.test(t) ? `'${t}` : t).replace(/"/g, '""')}"`; };
  const url = URL.createObjectURL(new Blob([`\ufeff${[cabecalho, ...linhas].map((l) => l.map(cel).join(";")).join("\r\n")}`], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `${nome}.csv`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
