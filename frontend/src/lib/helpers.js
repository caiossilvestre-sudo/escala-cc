export const WEEKDAYS = ["Dom", "Seg", "Ter", "Qua", "Qui", "Sex", "Sáb"];

const WEEKDAYS_FULL = ["Domingo", "Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado"];
export function weekdayFull(dateStr) {
  return WEEKDAYS_FULL[new Date(dateStr + "T00:00:00").getDay()];
}
export function weekdayAbbrev(dateStr) {
  return WEEKDAYS[new Date(dateStr + "T00:00:00").getDay()];
}
export function formatBR(dateStr) {
  if (!dateStr) return "—";
  const [y, m, d] = dateStr.split("-");
  return `${d}/${m}/${y}`;
}
export function formatBRDia(dateStr) {
  if (!dateStr) return "—";
  return `${formatBR(dateStr)} · ${weekdayAbbrev(dateStr)}`;
}
export function addDays(dateStr, n) {
  const d = new Date(dateStr + "T00:00:00");
  d.setDate(d.getDate() + n);
  return d.toISOString().slice(0, 10);
}
export function todayISO() {
  return new Date().toISOString().slice(0, 10);
}
export function daysInMonth(monthKey) {
  const [y, m] = monthKey.split("-").map(Number);
  return new Date(y, m, 0).getDate();
}
export function monthLabel(monthKey) {
  const [y, m] = monthKey.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("pt-BR", { month: "long", year: "numeric" });
}
export function shiftMonth(monthKey, delta) {
  const [y, m] = monthKey.split("-").map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}
export function currentMonthKey() {
  return todayISO().slice(0, 7);
}
export function rangeOverlapsDate(dateStr, ini, fim) {
  return dateStr >= ini && dateStr <= fim;
}
export function timesOverlap(aStart, aEnd, bStart, bEnd) {
  return aStart < bEnd && bStart < aEnd;
}

export const COTAS_SINDICATO = [
  { nome: "Maio", mesIni: 5, diaIni: 1, mesFim: 8, diaFim: 31 },
  { nome: "Agosto", mesIni: 8, diaIni: 1, mesFim: 10, diaFim: 31 },
  { nome: "Outubro", mesIni: 10, diaIni: 1, mesFim: 11, diaFim: 30 },
  { nome: "Dezembro", mesIni: 12, diaIni: 1, mesFim: 2, diaFim: 28 },
];

function ultimoDiaMes(ano, mes) {
  return new Date(ano, mes, 0).getDate();
}

function janelasQueContemData(dataStr) {
  const d = new Date(dataStr + "T00:00:00");
  const ano = d.getFullYear();
  const resultado = [];
  for (const cota of COTAS_SINDICATO) {
    const cruzaAno = cota.mesFim < cota.mesIni;
    if (!cruzaAno) {
      const ini = new Date(ano, cota.mesIni - 1, cota.diaIni);
      const fim = new Date(ano, cota.mesFim - 1, Math.min(cota.diaFim, ultimoDiaMes(ano, cota.mesFim)));
      if (d >= ini && d <= fim) resultado.push({ nome: cota.nome, ciclo: ano, fim });
    } else {
      const ini1 = new Date(ano, cota.mesIni - 1, cota.diaIni);
      const fim1 = new Date(ano + 1, cota.mesFim - 1, Math.min(cota.diaFim, ultimoDiaMes(ano + 1, cota.mesFim)));
      if (d >= ini1 && d <= fim1) resultado.push({ nome: cota.nome, ciclo: ano, fim: fim1 });
      const ini2 = new Date(ano - 1, cota.mesIni - 1, cota.diaIni);
      const fim2 = new Date(ano, cota.mesFim - 1, Math.min(cota.diaFim, ultimoDiaMes(ano, cota.mesFim)));
      if (d >= ini2 && d <= fim2) resultado.push({ nome: cota.nome, ciclo: ano - 1, fim: fim2 });
    }
  }
  return resultado;
}

/** Uso simples/informativo (ex: "qual janela está aberta hoje"). Quando há
 * mais de uma janela sobreposta, retorna a que vence primeiro. Pra saber
 * quais janelas uma pessoa já usou de verdade, use resolverCotasSindicato. */
export function identificarCotaSindicato(dataStr) {
  const candidatas = janelasQueContemData(dataStr);
  if (candidatas.length === 0) return null;
  return [...candidatas].sort((a, b) => a.fim - b.fim)[0];
}

/** Espelha app/logic.py::resumo_cotas_sindicato — processa as solicitações
 * em ordem cronológica e escolhe, pra cada uma, a janela que ela consome:
 * prioriza uma janela ainda não usada (e, havendo mais de uma livre — meses
 * de transição como agosto/outubro —, a que vence primeiro). Evita que uma
 * folga de agosto "roube" sem querer a cota de maio.
 * `solicitacoesSindicato` já deve vir filtrada (tipo folga_sindicato, status != rejeitada, de uma pessoa só). */
export function resolverCotasSindicato(solicitacoesSindicato, ciclo) {
  const ordenadas = [...solicitacoesSindicato].sort((a, b) => a.data_solicitada.localeCompare(b.data_solicitada));
  const usadasPorCota = {};
  for (const s of ordenadas) {
    const candidatas = janelasQueContemData(s.data_solicitada).filter((j) => j.ciclo === ciclo);
    if (candidatas.length === 0) continue;
    const naoUsadas = candidatas.filter((c) => !usadasPorCota[c.nome]);
    const pool = naoUsadas.length > 0 ? naoUsadas : candidatas;
    const escolhida = [...pool].sort((a, b) => a.fim - b.fim)[0];
    usadasPorCota[escolhida.nome] = s;
  }
  return usadasPorCota;
}

/** Todas as janelas abertas hoje que ainda não foram usadas — pode ser mais
 * de uma nos meses de transição (útil pro lembrete no relatório). */
export function janelasAbertasNaoUsadas(hoje, usadasPorCota, ciclo) {
  return janelasQueContemData(hoje).filter((j) => j.ciclo === ciclo && !usadasPorCota[j.nome]);
}

export function cicloSindicatoAtual(hoje = new Date()) {
  const mes = hoje.getMonth() + 1;
  return mes <= 2 ? hoje.getFullYear() - 1 : hoje.getFullYear();
}

/** Espelha app/logic.py::prazo_folga_plantao — conta 8 dias úteis (pula
 * domingo E feriado, onde quer que apareçam na janela), a partir do dia
 * seguinte ao plantão. */
export function prazoFolgaPlantao(dataPlantaoStr, feriados) {
  const feriadosSet = new Set((feriados || []).map((f) => f.data));
  let contados = 0;
  let atual = dataPlantaoStr;
  while (contados < 8) {
    atual = addDays(atual, 1);
    const d = new Date(atual + "T00:00:00");
    const ehDomingo = d.getDay() === 0;
    const ehFeriado = feriadosSet.has(atual);
    if (!ehDomingo && !ehFeriado) contados += 1;
  }
  return atual;
}

export const DIAS_FERIAS_POR_CICLO = 30;
export const MESES_ALERTA_FERIAS = 4;

function somarMeses(dateStr, meses) {
  const [y, m, d] = dateStr.split("-").map(Number);
  const total = y * 12 + (m - 1) + meses;
  const ano = Math.floor(total / 12);
  const mes = (total % 12) + 1;
  const dia = Math.min(d, new Date(ano, mes, 0).getDate());
  return `${ano}-${String(mes).padStart(2, "0")}-${String(dia).padStart(2, "0")}`;
}

/** Espelha app/logic.py::ciclo_ferias — ciclo de férias (período concessivo
 * CLT) contado pela data de admissão: a cada 12 meses de casa nascem 30 dias,
 * com os 12 meses seguintes pra tirar. O ciclo que está fechando agora é
 * presumido quitado; só o PRÓXIMO ciclo (vence no ano seguinte) entra na conta; férias agendadas (aprovadas futuras ou em andamento) já
 * abatem do saldo. Retorna null se ainda não completou 1 ano de casa. */
export function cicloFerias(dataAdmissao, feriasDaPessoa, hoje) {
  if (!dataAdmissao) return null;
  let k = -1;
  while (somarMeses(dataAdmissao, 12 * (k + 2)) <= hoje) k += 1;
  if (k < 0) return null;
  const inicio = somarMeses(dataAdmissao, 12 * (k + 2));
  const fim = addDays(somarMeses(dataAdmissao, 12 * (k + 3)), -1);

  let retirados = 0, agendados = 0;
  for (const f of feriasDaPessoa) {
    if (!["solicitada", "enviado_rh", "aprovada"].includes(f.status)) continue;
    if (f.data_inicio < inicio || f.data_inicio > fim) continue;
    const dias = Math.round((new Date(f.data_fim) - new Date(f.data_inicio)) / 86400000) + 1;
    if (f.status === "aprovada" && f.data_fim <= hoje) retirados += dias;
    else agendados += dias;
  }
  const restam = Math.max(0, DIAS_FERIAS_POR_CICLO - retirados - agendados);
  const alerta = restam > 0 && fim <= somarMeses(hoje, MESES_ALERTA_FERIAS);
  const meses = Math.max(1, Math.ceil((new Date(fim) - new Date(hoje)) / 86400000 / 30.4));
  return { inicio, fim, retirados, agendados, restam, alerta, meses };
}

export function dataCompletaUmAno(dataAdmissao) {
  return dataAdmissao ? somarMeses(dataAdmissao, 12) : null;
}

export const TIPO_LABEL = { folga_plantao: "Folga de plantão", folga_sindicato: "Folga (sindicato)" };

/** Determina o que mostrar numa célula do cronograma para um colaborador+dia. */
export function eventoDoDia(colaboradorId, dateStr, plantoes, solicitacoes, atestados, ferias, colaboradoresById, feriadosPorData, escalaDia) {
  // Ciclo 12x36 (Monitoramento): quem está nesse ciclo não mostra "P" de
  // plantão nos dias de trabalho — fica em branco mesmo (só aparece algo se
  // tiver folga/atestado/férias de verdade registrado nesse dia, o que é
  // checado mais abaixo). Só o dia de folga do próprio ciclo aparece, como "OFF".
  const colaborador = colaboradoresById ? colaboradoresById[colaboradorId] : null;
  const noCiclo12x36 = colaborador && colaborador.equipe === "Monitoramento" && colaborador.escala_tipo === "12x36" && colaborador.ciclo_12x36_inicio;

  if (!noCiclo12x36) {
    const plantao = plantoes.find((p) => p.colaborador_id === colaboradorId && p.data === dateStr);
    if (plantao) {
      return { label: "P", bg: "#DCE8FB", fg: "#1E4FA0", title: `Plantão ${plantao.horario_inicio}–${plantao.horario_fim} (${plantao.tipo || ""})` };
    }
  }
  const feriasHit = ferias.find((f) => f.colaborador_id === colaboradorId && f.status === "aprovada" && rangeOverlapsDate(dateStr, f.data_inicio, f.data_fim));
  if (feriasHit) return { label: "FÉR", bg: "#E4E5E8", fg: "#4B4F58", title: "Férias" };
  const folga = solicitacoes.find((s) => s.colaborador_id === colaboradorId && s.status === "aprovada" && s.data_solicitada === dateStr);
  if (folga && folga.tipo === "folga_sindicato") return { label: "FS", bg: "#A32E42", fg: "#FFFFFF", title: "Folga (sindicato)" };
  if (folga) return { label: "F", bg: "#FBE3E5", fg: "#B23A4C", title: TIPO_LABEL[folga.tipo] };
  const atestado = atestados.find((a) => a.colaborador_id === colaboradorId && rangeOverlapsDate(dateStr, a.data_inicio, a.data_fim));
  if (atestado) return { label: "AT", bg: "#FCEEDC", fg: "#9A5F14", title: "Atestado" };

  // Escala 5x2 dia a dia (planilha importada / gerador). Rascunho só chega para supervisor/admin.
  const esc = !noCiclo12x36 && escalaDia ? escalaDia[`${colaboradorId}|${dateStr}`] : null;
  if (esc) {
    const rasc = esc.status === "rascunho" ? " (rascunho, ainda não publicada)" : "";
    const borda = esc.status === "rascunho" ? "1px dashed #E8752E" : undefined;
    if (esc.codigo === "F") return { label: "F", bg: "#FBE3E5", fg: "#B23A4C", border: borda, title: `Folga${rasc}` };
    if (esc.codigo === "FC") return { label: "F", bg: "#FBE3E5", fg: "#B23A4C", border: borda, title: `Folga de plantão (compensação)${rasc}` };
    if (esc.codigo === "TR") return { label: "TR", bg: "#DDF2EA", fg: "#1F6F5C", border: borda, title: `Treinamento CIEE${rasc}` };
    if (esc.codigo === "FE") return { label: "F", bg: "#EAECEF", fg: "#5B5F6B", border: borda, title: `Feriado — sem plantão${rasc}` };
    if (esc.codigo === "P") return { label: "P", bg: "#DCE8FB", fg: "#1E4FA0", border: borda, title: `Plantão${rasc}` };
    if (esc.codigo === "T" && esc.status === "rascunho") return { label: "·", bg: "transparent", fg: "#E8752E", border: borda, title: `Trabalho${rasc}` };
    // T publicado = dia trabalhado (inclusive feriado trabalhado): célula em branco, sem o "F" cinza de feriado.
    if (esc.codigo === "T") return null;
  }

  if (!noCiclo12x36) {
    const feriado = feriadosPorData ? feriadosPorData[dateStr] : null;
    if (feriado) return { label: "F", bg: "#EAECEF", fg: "#5B5F6B", title: `Feriado: ${feriado.nome} — sem plantão neste dia` };
  }

  if (noCiclo12x36 && dateStr >= colaborador.ciclo_12x36_inicio) {
    const diasDesdeInicio = Math.round((new Date(dateStr + "T00:00:00") - new Date(colaborador.ciclo_12x36_inicio + "T00:00:00")) / 86400000);
    if (diasDesdeInicio % 2 !== 0) {
      return { label: "OFF", bg: "#EEF0F3", fg: "#6B7280", title: "Folga do ciclo 12x36" };
    }
    // Dia de trabalho pelo ciclo — fica em branco de propósito, sem "P".
    return null;
  }
  return null;
}

export function mapaFeriadosPorData(feriados) {
  const mapa = {};
  (feriados || []).forEach((f) => {
    if (f.tipo === "obrigatorio" || f.trabalha) mapa[f.data] = f;
  });
  return mapa;
}

export const EQUIPES = ["Suporte N1", "Suporte N2", "Monitoramento"];
export const ESCALAS = ["6x2", "5x2", "12x36", "4x2"];
export const TURNOS = ["Manhã", "Tarde", "Noite", "Madrugada", "Supervisor"];

/** Setores de liderança — não são um time operacional de verdade, então no
 * Cronograma eles aparecem agrupados sob o filtro único "Liderança" em vez
 * de cada um poluir a lista separado. O rótulo individual (Líder,
 * Supervisão, etc.) continua salvo e visível na linha de cada pessoa —
 * agrupar é só pro filtro, não apaga a identificação de quem é o quê. */
export const EQUIPES_LIDERANCA = ["Supervisão", "Líder", "Coordenador", "Gerência"];
export const LIDERANCA_LABEL = "Liderança";
export function ehEquipeLideranca(equipe) {
  return EQUIPES_LIDERANCA.includes(equipe);
}

export function checarElegibilidade(colaborador, criterio, plantoes, ferias, atestados, solicitacoes) {
  const motivos = [];
  if (colaborador.equipe !== criterio.equipe) motivos.push("Setor diferente do solicitado");
  if (ferias.some((f) => f.colaborador_id === colaborador.id && f.status === "aprovada" && rangeOverlapsDate(criterio.data, f.data_inicio, f.data_fim))) motivos.push("Em férias aprovadas nesta data");
  if (atestados.some((a) => a.colaborador_id === colaborador.id && rangeOverlapsDate(criterio.data, a.data_inicio, a.data_fim))) motivos.push("Atestado nesta data");
  if (solicitacoes.some((s) => s.colaborador_id === colaborador.id && s.status === "aprovada" && s.data_solicitada === criterio.data)) motivos.push("Folga aprovada nesta data");
  if (plantoes.some((p) => p.colaborador_id === colaborador.id && p.data === criterio.data && timesOverlap(p.horario_inicio, p.horario_fim, criterio.horario_inicio, criterio.horario_fim))) motivos.push("Já tem plantão nesse horário");
  return { elegivel: motivos.length === 0, motivos };
}
function contarPlantoesRecentes(colaboradorId, plantoes, refDate, janelaDias = 60) {
  const limite = addDays(refDate, -janelaDias);
  return plantoes.filter((p) => p.colaborador_id === colaboradorId && p.data < refDate && p.data >= limite).length;
}
function diasDesdeUltimoPlantao(colaboradorId, plantoes, refDate) {
  const anteriores = plantoes.filter((p) => p.colaborador_id === colaboradorId && p.data < refDate).map((p) => p.data).sort();
  if (anteriores.length === 0) return Infinity;
  return (new Date(refDate + "T00:00:00") - new Date(anteriores[anteriores.length - 1] + "T00:00:00")) / 86400000;
}
export function ordenarPorJustica(elegiveis, plantoes, refDate) {
  return [...elegiveis].sort((a, b) => {
    const ca = contarPlantoesRecentes(a.colaborador.id, plantoes, refDate);
    const cb = contarPlantoesRecentes(b.colaborador.id, plantoes, refDate);
    if (ca !== cb) return ca - cb;
    return diasDesdeUltimoPlantao(b.colaborador.id, plantoes, refDate) - diasDesdeUltimoPlantao(a.colaborador.id, plantoes, refDate);
  });
}
export { contarPlantoesRecentes };
