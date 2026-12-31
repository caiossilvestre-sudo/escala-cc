export const COMUNICA = "https://comunica.life.net.br";
export const ZAMMAD = "https://zammad.life.net.br";
export const IXC = "https://ixc.life.net.br";

/**
 * Roda DENTRO da página do Comunica, do Zammad ou do IXC, quando a pessoa clica no favorito "Enviar produtividade".
 * Só leitura, com o login de quem clicou. O período vem do sistema. Quem grava é só o usuário autorizado no servidor.
 * Comunica: a mesma consulta da tela Análises > Atendimentos, mês a mês e fila a fila, só com as 13 colunas usadas.
 * Zammad: a busca de chamados do grupo N2, 100 por vez. Usa número, estado, datas e e-mail do responsável; não abre e-mail.
 * IXC: só o histórico de O.S. de antes da Análise. Filtra as listas de Atendimentos e de O.S. da própria tela, mês a mês,
 * 500 linhas por página, e junta as duas pelo número do atendimento. Nada é salvo nem alterado no IXC.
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
  const fonte = ["zammad", "ixc"].find((x) => window.location.host.startsWith(x)) || "comunica";
  const noZammad = fonte === "zammad";
  const itens = { zammad: "chamados", ixc: "O.S.", comunica: "atendimentos" }[fonte];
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
  const guardado = () => caches.open("suporte_tecnico_produtividade");
  const lerIxc = async (plano) => {
    // guarda no navegador cada mês lido: se parar ou o IXC deslogar, clicar de novo continua do mês em que parou
    const lido = await guardado().then((c) => c.match("/lido")).then((x) => x && x.json()).catch(() => null);
    const g0 = lido && Date.now() - (lido.em || Date.now()) < 48 * 3600e3 ? { quem: new Map(lido.quem), os: new Map(lido.os), feitos: new Set(lido.feitos) } : { quem: new Map(), os: new Map(), feitos: new Set() };
    const ate = async (f, s, erro) => { for (let i = 0; i < s * 4; i += 1) { const v = f(); if (v) return v; await espera(250); } throw new Error(erro); };
    const enviar = XMLHttpRequest.prototype.send;
    const abrirPedido = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function open(m, u, ...resto) { this.__lista = /su_oss_chamado|su_ticket/.test(String(u)); return abrirPedido.call(this, m, u, ...resto); };
    XMLHttpRequest.prototype.send = function send(c) { return enviar.call(this, this.__lista && typeof c === "string" ? c.replace(/(^|&)rp=(\d\d?)(?=&|$)/, "$1rp=500") : c); };
    const pos = (g) => { const m = /^(\d+)\s*-\s*(\d+)\s*\/\s*([\d.]+)$/.exec(g.querySelector(".pPageStat").textContent.trim()); return m && { de: +m[1], total: +m[3].replace(/\./g, "") }; };
    const muda = (e, v) => { e.value = v; ["input", "change"].forEach((t) => e.dispatchEvent(new Event(t, { bubbles: true }))); };
    const painel = () => [...document.querySelectorAll('nav.ixc-popovers[variant="gridFilters"]')].find((x) => x.offsetParent);
    const pega = (sel) => ate(() => painel() && [...painel().querySelectorAll(sel)].find((e) => e.offsetParent), 5, `o filtro do IXC mudou (${sel}).`);
    const marcas = () => [...painel().querySelectorAll(".filterTag")].map((t) => t.textContent).join();
    const listar = async (menu, regras, colunas, rotulo) => {
      const achar = () => [...document.querySelectorAll(".ixc-grids")].find((x) => x.querySelector(`td[abbr="${colunas[0]}"]`) && x.querySelector(".pPageStat") && pos(x));
      if (!achar()) { const a = [...document.querySelectorAll("a")].find((x) => x.textContent.trim() === menu); if (!a) throw new Error(`não achei o menu ${menu}.`); a.click(); }
      const g = await ate(achar, 60, `a lista ${menu} não carregou. Atualize a página do IXC (F5) e clique de novo.`);
      const abrir = async () => { if (!painel()) g.querySelector(".gridFiltersTriggerIcon").click(); await ate(painel, 8, "o filtro não abriu."); await espera(400); };
      await espera(500);
      await abrir();
      if (painel().querySelector(".filterTag")) { painel().querySelector(".resetFiltersButton").click(); await espera(1500); await ate(() => pos(g), 60, "a lista não voltou."); await abrir(); }
      if (painel().querySelector(".filterTag")) throw new Error("não consegui limpar o filtro.");
      for (const [campo, sinal, valor, data] of regras) {
        const antes = marcas();
        muda(await pega(".filterFieldSelector"), campo);
        await espera(500);
        if (data) { muda(await pega(".consultaSelect"), "personalizar"); muda(await pega(".dataPersonalizadaSelect"), sinal); muda(await pega(".dataPersonalizadaInput"), valor); } else { muda(await pega(".operatorSelect"), sinal); muda(await pega(".consultaInput"), valor); }
        await espera(200);
        [...painel().querySelectorAll(".filtersBox button")].find((b) => b.textContent.trim() === "OK").click();
        await ate(() => painel() && marcas() !== antes, 5, "a condição do filtro não entrou.");
      }
      const lis = [...painel().querySelectorAll("li.columnItem")].filter((l) => colunas.includes(l.dataset.name));
      if (colunas.every((c) => lis.some((l) => l.dataset.name === c))) { painel().querySelector(".filtersColumnsListDisableAll").click(); await espera(200); lis.forEach((l) => { if (!l.querySelector(".fa-square-check")) l.querySelector(".checkboxIcon").click(); }); }
      const tinha = pos(g).total;
      const inicio = Date.now();
      (await pega(".applyFiltersButton")).click();
      await espera(1000);
      await ate(() => pos(g) && (pos(g).total !== tinha || (tinha <= 20000 && Date.now() - inicio > 15000)), 90, "o filtro não respondeu.");
      await espera(500);
      if (pos(g).total > 20000) throw new Error("o filtro do IXC não valeu.");
      const todas = new Map();
      for (let p = 0; p < 60; p += 1) {
        const antes = todas.size;
        [...g.querySelectorAll("tr.tableRow")].forEach((r) => { const l = colunas.map((c) => { const x = r.querySelector(`td[abbr="${c}"]`); return x ? x.textContent.trim() : ""; }); if (/^\d+$/.test(l[0])) todas.set(l[0], l); });
        diz(`lendo ${rotulo}: ${todas.size} de ${pos(g).total}. ${g0.os.size} O.S. prontas. Meses prontos: ${meses.filter((m) => g0.feitos.has(m)).length} de ${meses.length}. Deixe esta aba na tela.`);
        if (todas.size >= pos(g).total || (p && todas.size === antes)) break;
        const { de } = pos(g);
        g.querySelector(".pPageButtons .fa-forward").click();
        await espera(400);
        await ate(() => pos(g) && pos(g).de !== de, 90, "a lista parou de responder.");
        await espera(500);
      }
      if (todas.size < pos(g).total) throw new Error(`${rotulo} veio incompleto (${todas.size} de ${pos(g).total}).`);
      return [...todas.values()];
    };
    const dia = (t) => new Date(t).toISOString().slice(0, 10).split("-").reverse().join("/");
    const meses = partes(plano.de, plano.ate).map(([ini, fim]) => `${mesBr(ini)}-${dia(fim)}`);
    try {
      for (const [ini, fim] of partes(plano.de, plano.ate)) {
        const mes = `${mesBr(ini)}-${dia(fim)}`;
        for (let vez = 1; !g0.feitos.has(mes); vez += 1) {
          try {
            // 3 dias antes: a O.S. do dia 1º pode vir de um atendimento do mês anterior
            const quem = await listar("Atendimentos", [["su_ticket.data_criacao", ">=", dia(ini - 3 * 86400e3), true], ["su_ticket.data_criacao", "<", dia(fim), true], ["su_oss_assunto.assunto", "~", "ST - "], ["su_ticket.id_wfl_processo", "!=", "0"]], ["su_ticket.id", "su_oss_assunto.assunto", "usuarios.nome"], `quem abriu em ${mesBr(ini)}`);
            quem.forEach(([id, assunto, nome]) => g0.quem.set(id, [assunto, nome]));
            const oss = await listar("Ordens de serviço", [["empresa_setor.setor", "~", "téc"], ["su_oss_chamado.data_abertura", ">=", dia(ini), true], ["su_oss_chamado.data_abertura", "<", dia(fim), true]], ["su_oss_chamado.id", "su_oss_chamado.status", "su_oss_chamado.data_abertura", "funcionarios.funcionario", "su_diagnostico.descricao", "su_oss_chamado.id_ticket"], `O.S. de ${mesBr(ini)}`);
            oss.forEach(([id, status, abertura, executor, diagnostico, ticket]) => {
              const q = g0.quem.get(ticket); const d = /^(\d\d)\/(\d\d)\/(\d{4})/.exec(abertura);
              if (q && d) g0.os.set(id, [id, status, `${d[3]}-${d[2]}-${d[1]}T12:00:00Z`, q[1] || null, executor || null, diagnostico || null, q[0] || null]);
            });
            g0.feitos.add(mes);
            await guardado().then((c) => c.put("/lido", new Response(JSON.stringify({ em: Date.now(), quem: [...g0.quem], os: [...g0.os], feitos: [...g0.feitos] })))).catch(() => {});
          } catch (e) { if (vez >= 3) throw new Error(`${e.message} Já li ${meses.filter((m) => g0.feitos.has(m)).length} de ${meses.length} meses: clique no favorito de novo para continuar. Se o IXC deslogou, entre primeiro.`); await espera(4000); }
        }
      }
    } finally { XMLHttpRequest.prototype.send = enviar; XMLHttpRequest.prototype.open = abrirPedido; }
    // o que foi lido fica guardado por 2 dias: se a entrega falhar, clicar de novo entrega na hora
    return [...g0.os.values()].filter((l) => l[2].slice(0, 10) >= plano.de && l[2].slice(0, 10) <= plano.ate);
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
    const [de, ate] = fonte === "ixc" ? [campo("2026-10-01"), campo("2026-12-22")] : [campo(`${ontem.slice(0, 8)}01`), campo(ontem)];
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
      const janela = fonte !== "comunica" && window.opener && !window.opener.closed ? window.opener : null;
      const plano = (janela && await conversar(janela, { tipo: "pr-plano" }, "pr-plano-ok", 6)) || await periodo();
      const linhas = await ({ zammad: lerZammad, ixc: lerIxc, comunica: lerComunica }[fonte])(plano);
      if (!linhas.length) throw new Error("não veio nada no período.");
      const quantos = `${linhas.length.toLocaleString("pt-BR")} ${itens} lidos`;
      const id = String(Date.now());
      if (janela) diz("entregando na tela Atualizar dados…");
      const ok = janela && (await conversar(janela, { tipo: "pr-dados", id, de: plano.de, ate: plano.ate, linhas }, "pr-recebido", 1) || await conversar(janela, { tipo: "pr-chegou", id }, "pr-recebido", 60));
      if (ok) diz(`pronto! ${quantos}. Volte para o Suporte Técnico e confira a prévia.`);
      else { baixar({ fonte, de: plano.de, ate: plano.ate, linhas }); diz(`pronto! ${quantos}. O arquivo foi baixado: solte ele na tela Atualizar dados do Suporte Técnico.`); some = 60000; }
    } catch (e) { diz(`parou: ${e.message}`); some = 30000; }
    window.__coletorAt = false;
    setTimeout(() => faixa.remove(), some);
  })();
}

/** Código do favorito, já apontando para o endereço deste sistema. */
export const codigoFavorito = () => `(${coletor.toString()})(${JSON.stringify(window.location.origin)})`;
export const atalhoFavorito = () => `javascript:${encodeURIComponent(codigoFavorito())}`;
