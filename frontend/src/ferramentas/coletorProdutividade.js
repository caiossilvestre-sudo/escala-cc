export const COMUNICA = "https://comunica.life.net.br";
export const ZAMMAD = "https://zammad.life.net.br";

/**
 * Roda DENTRO da página do Comunica ou do Zammad, quando a pessoa clica no favorito "Enviar produtividade".
 * Só leitura, com o login de quem clicou. O período vem do sistema. Quem grava é só o usuário autorizado no servidor.
 * Comunica: a mesma consulta da tela Análises > Atendimentos, mês a mês e fila a fila, só com as 13 colunas usadas.
 * Zammad: a busca de chamados do grupo N2, 100 por vez. Usa número, estado, datas e e-mail do responsável; não abre e-mail.
 * Nada de nome, telefone ou conversa do cliente sai daqui. O Zammad entrega na aba do sistema; o Comunica bloqueia isso,
 * então baixa um arquivo, que a pessoa solta na tela. Nos dois, abre a prévia e só grava quando ela confirma. Precisa ser uma função fechada: vira texto no favorito.
 */
function coletor(destino) {
  if (window.__coletorAt) return;
  window.__coletorAt = true;
  const FILAS = { "Atendimento N1": "5d1629315e74a002308aa262", "Atendimento N2": "65e87af428f0111405b21082", "N2 - Monitoramento": "6984dec2ef4bdbcca07f471f", "Suporte Técnico N1": "6b05d2138c8841dc7f5168f8", "Transbordo N1": "6838addd130ea103edbeae3a", "Transbordo N1 - Provisório": "6b06c900cb283732cb6fb185" };
  const COLUNAS = ["protocol", "status", "openedDate", "finishedDate", "communicationChannel", "openedBy", "evaluation", "customerIntegrationId", "reasons", "tags", "attendantName", "waitingTimeInLastDepartment", "timeOfCustomerService"];
  const LIMITE = 1000;
  const espera = (ms) => new Promise((r) => { setTimeout(r, ms); });
  const faixa = document.createElement("div");
  faixa.style.cssText = "position:fixed;z-index:2147483647;left:50%;top:12px;transform:translateX(-50%);background:#2B2D31;color:#fff;font:600 14px sans-serif;padding:12px 18px;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.4);max-width:80vw";
  document.body.appendChild(faixa);
  const noZammad = window.location.host.startsWith("zammad");
  const diz = (t) => { faixa.textContent = `Suporte Técnico: ${t}`; };
  const seg = (s) => { let t = 0; let achou = false; const re = /(\d+)\s*([dhms])/g; let m = re.exec(s || ""); while (m) { achou = true; t += +m[1] * { d: 86400, h: 3600, m: 60, s: 1 }[m[2]]; m = re.exec(s); } return achou ? t : null; };
  const lista = (v) => (Array.isArray(v) ? v : v ? [v] : []).join("|");
  const linha = (x) => [x.protocol, x.status, x.openedDate, x.finishedDate || null, x.communicationChannel, x.openedBy, x.evaluation ?? null, x.customerIntegrationId ?? null, lista(x.reasons), lista(x.tags), x.attendantName || null, seg(x.waitingTimeInLastDepartment), seg(x.timeOfCustomerService)];
  const pedir = async (fila, de, ate, page) => {
    const corpo = { page, query: "", columnsFilter: COLUNAS, limit: LIMITE, advancedFilters: [{ field: "openedDate", operator: "between", value: { from: de, to: ate } }, { field: "department", operator: "equal", value: [fila] }] };
    for (let i = 0; ; i += 1) {
      try {
        const r = await fetch("/analytics/customer-service/list/customer-services", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(corpo) });
        if (r.status === 401 || r.status === 403 || (r.ok && !/json/.test(r.headers.get("content-type") || ""))) throw new Error("LOGIN");
        if (!r.ok) throw new Error(`o Comunica respondeu ${r.status}.`);
        const j = await r.json();
        if (!Array.isArray(j.results) || typeof j.total !== "number") throw new Error("a resposta do Comunica mudou de formato.");
        return j;
      } catch (e) {
        if (e.message === "LOGIN") throw new Error("entre no Comunica e clique no favorito de novo.");
        if (i >= 2) throw e;
        await espera(3000 * (i + 1));
      }
    }
  };
  /** Meses entre as duas datas, com a meia-noite de São Paulo (03:00 em UTC). */
  const partes = (de, ate) => {
    const [a, m, d] = de.split("-").map(Number); const [fa, fm, fd] = ate.split("-").map(Number);
    const fim = Date.UTC(fa, fm - 1, fd + 1, 3); const out = []; let ini = Date.UTC(a, m - 1, d, 3);
    while (ini < fim) { const x = new Date(ini); const prox = Math.min(Date.UTC(x.getUTCFullYear(), x.getUTCMonth() + 1, 1, 3), fim); out.push([ini, prox]); ini = prox; }
    return out;
  };
  const mesBr = (t) => new Date(t).toISOString().slice(0, 7).split("-").reverse().join("/");
  const lerComunica = async (plano) => {
    const vistos = new Set(); const linhas = [];
    for (const [de, ate] of partes(plano.de, plano.ate)) {
      for (const [nome, fila] of Object.entries(FILAS)) {
        let lidas = 0;
        for (let page = 1; ; page += 1) {
          diz(`lendo ${mesBr(de)}, ${nome}: ${linhas.length.toLocaleString("pt-BR")} atendimentos. Não feche esta aba.`);
          // o fim é o último milissegundo do dia: o começo do dia seguinte fica para o próximo trecho
          const j = await pedir(fila, new Date(de).toISOString(), new Date(ate - 1).toISOString(), page);
          j.results.forEach((x) => { if (!vistos.has(x.protocol)) { vistos.add(x.protocol); linhas.push(linha(x)); } });
          lidas += j.results.length;
          if (lidas >= j.total) break;
          if (!j.results.length) throw new Error(`a leitura de ${nome} em ${mesBr(de)} veio incompleta (${lidas} de ${j.total}). Clique de novo.`);
          await espera(150);
        }
      }
    }
    return linhas;
  };
  const lerZammad = async (plano) => {
    const api = async (u) => { const r = await fetch(`/api/v1/${u}`, { headers: { Accept: "application/json" } }); if (r.status === 401 || r.status === 403) throw new Error("entre no Zammad e clique no favorito de novo."); if (!r.ok) throw new Error(`o Zammad respondeu ${r.status}.`); return r.json(); };
    const linhas = new Map(); const iso = (t) => new Date(t).toISOString().slice(0, 19);
    for (const [de, ate] of partes(plano.de, plano.ate)) {
      const busca = encodeURIComponent(`group.name:"N2" AND created_at:[${iso(de)}Z TO ${iso(ate - 1000)}Z]`);
      for (let page = 1; ; page += 1) {
        diz(`lendo ${mesBr(de)}: ${linhas.size} chamados. Não feche esta aba.`);
        const j = await api(`tickets/search?query=${busca}&limit=100&page=${page}&expand=true&sort_by=created_at&order_by=asc`);
        if (!Array.isArray(j)) throw new Error("a resposta do Zammad mudou de formato.");
        for (const t of j) linhas.set(t.number, [t.number, t.state, t.created_at, t.first_response_at || null, t.close_at || null, t.owner_id > 1 ? t.owner : null]);
        if (j.length < 100) break;
        await espera(150);
      }
    }
    return [...linhas.values()];
  };
  const conversar = async (janela, envio, resposta, segundos) => {
    let dado = null;
    const ouvir = (e) => { if (e.origin === destino && e.data && e.data.tipo === resposta) dado = e.data; };
    window.addEventListener("message", ouvir);
    try { for (let i = 0; i < segundos * 2 && !dado; i += 1) { janela.postMessage(envio, destino); for (let k = 0; k < 5 && !dado; k += 1) await espera(100); } } finally { window.removeEventListener("message", ouvir); }
    return dado;
  };
  /** O Comunica impede qualquer conversa com outra aba (Cross-Origin-Opener-Policy). O período vem no endereço que o
   * sistema abriu (?pr=de.ate); se ele se perdeu, pergunta aqui. */
  const periodo = async () => {
    const enderecos = [window.location.href, ...performance.getEntriesByType("navigation").map((n) => n.name)];
    const m = enderecos.map((u) => /[?&]pr=(\d{4}-\d\d-\d\d)\.(\d{4}-\d\d-\d\d)/.exec(u)).find(Boolean);
    if (m) return { de: m[1], ate: m[2] };
    const ontem = new Date(Date.now() - 27 * 3600e3).toISOString().slice(0, 10);
    diz("qual período? ");
    const campo = (v) => { const i = document.createElement("input"); i.type = "date"; i.max = ontem; i.value = v; i.style.cssText = "margin:0 6px;padding:6px;border-radius:6px;border:0;color:#222;background:#fff"; faixa.appendChild(i); return i; };
    const [de, ate] = [campo(`${ontem.slice(0, 8)}01`), campo(ontem)];
    const b = document.createElement("button");
    b.textContent = "Buscar";
    b.style.cssText = "background:#E8762D;color:#fff;border:0;border-radius:8px;padding:8px 14px;font:600 14px sans-serif;cursor:pointer";
    faixa.appendChild(b);
    await new Promise((ok) => { b.onclick = () => { if (de.value && ate.value && de.value <= ate.value && ate.value <= ontem) ok(); }; });
    return { de: de.value, ate: ate.value };
  };
  const baixar = (dados) => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(dados)], { type: "application/json" }));
    a.download = `${dados.fonte}_${dados.de}_a_${dados.ate}.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 60000);
  };
  (async () => {
    let some = 15000;
    try {
      diz("vendo o que falta…");
      const janela = noZammad && window.opener && !window.opener.closed ? window.opener : null;
      const plano = (janela && await conversar(janela, { tipo: "pr-plano" }, "pr-plano-ok", 6)) || await periodo();
      const linhas = await (noZammad ? lerZammad(plano) : lerComunica(plano));
      if (!linhas.length) throw new Error("não veio nada no período.");
      const quantos = `${linhas.length.toLocaleString("pt-BR")} ${noZammad ? "chamados" : "atendimentos"} lidos`;
      const id = String(Date.now());
      if (janela) diz("entregando na tela Atualizar dados…");
      const ok = janela && (await conversar(janela, { tipo: "pr-dados", id, de: plano.de, ate: plano.ate, linhas }, "pr-recebido", 1) || await conversar(janela, { tipo: "pr-chegou", id }, "pr-recebido", 60));
      if (ok) diz(`pronto! ${quantos}. Volte para o Suporte Técnico e confira a prévia.`);
      else { baixar({ fonte: noZammad ? "zammad" : "comunica", de: plano.de, ate: plano.ate, linhas }); diz(`pronto! ${quantos}. O arquivo foi baixado: solte ele na tela Atualizar dados do Suporte Técnico.`); some = 60000; }
    } catch (e) { diz(`parou: ${e.message}`); some = 30000; }
    window.__coletorAt = false;
    setTimeout(() => faixa.remove(), some);
  })();
}

/** Código do favorito, já apontando para o endereço deste sistema. */
export const codigoFavorito = () => `(${coletor.toString()})(${JSON.stringify(window.location.origin)})`;
export const atalhoFavorito = () => `javascript:${encodeURIComponent(codigoFavorito())}`;
