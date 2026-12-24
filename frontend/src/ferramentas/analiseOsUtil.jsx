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

/** Blocos do modelo de abertura que ficaram vazios ("DESCRIÇÃO PROBLEMA:", "PROCEDIMENTOS REALIZADOS:"). */
export function blocosVazios(texto) {
  if (!texto) return [];
  return [["Descrição do problema", /DESCRI[CÇ][AÃ]O\s+(?:DO\s+)?PROBLEMA\s*:/i], ["Procedimentos realizados", /PROCEDIMENTOS\s+REALIZADOS\s*:/i]].filter(([, re]) => {
    const m = re.exec(texto);
    if (!m) return true;
    return texto.slice(m.index + m[0].length).split(/={4,}|\n\s*(?:PROCEDIMENTOS|AN[AÁ]LISE|AGENDAMENTO)/i)[0].trim().length < 5;
  }).map(([nome]) => nome);
}
