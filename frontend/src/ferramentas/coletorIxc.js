export const IXC = "https://ixc.life.net.br";

/**
 * Roda DENTRO da página do IXC, quando a pessoa clica no favorito. Faz o que ela faria à mão:
 * lê a lista de O.S. finalizadas, os atendimentos de suporte (quem abriu) e gera o relatório Detalhado.
 * Antes de buscar, pergunta ao sistema o que falta (O.S. incompletas e última importação) e lê só isso.
 * As datas (últimos 5 dias) vêm do sistema e são postas no filtro da própria tela, sem salvar nada: não depende dos
 * filtros salvos da pessoa, que só entram se o IXC mudar o montador de filtros.
 * Para não pesar: mostra só as colunas que lê e pede 100 linhas por página em vez de 25 (o IXC leva o mesmo tempo).
 * Só roda com o "ok" do sistema, que responde apenas ao usuário dono do script (ANALISE_OS_SCRIPT_USUARIO).
 * Entrega na aba do sistema que abriu o IXC; se ela fechou no meio, mostra um botão para abrir a prévia
 * (abrir antes jogaria o IXC para segundo plano, e a lista dele não carrega escondida).
 * Não lê telefone, login nem senha, não altera nada no IXC e não grava aqui: abre a prévia.
 * Precisa ser uma função fechada: vira texto no atalho e não enxerga nada deste arquivo.
 */
function coletor(destino) {
  if (window.__coletorOs) return;
  window.__coletorOs = true;
  const FILTRO_ATENDIMENTOS = "ID Atendimentos"; // se tiver data, limita a busca de quem abriu
  const FILTROS = ["Retorno técnico", "OS Finalizadas"];
  const espera = (ms) => new Promise((r) => { setTimeout(r, ms); });
  const ate = async (f, seg, erro) => { for (let i = 0; i < seg * 4; i += 1) { const v = f(); if (v) return v; await espera(250); } throw new Error(erro); };
  const faixa = document.createElement("div");
  faixa.style.cssText = "position:fixed;z-index:2147483647;left:50%;top:12px;transform:translateX(-50%);background:#2B2D31;color:#fff;font:600 14px sans-serif;padding:12px 18px;border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.4);max-width:80vw";
  document.body.appendChild(faixa);
  const diz = (t) => { faixa.textContent = `Suporte Técnico: ${t}`; };
  const br = (d) => `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}/${d.getFullYear()}`;
  const hoje = new Date();
  const menu = (n) => { const a = [...document.querySelectorAll("a")].filter((x) => x.textContent.trim() === "Ordens de serviço")[n]; if (!a) throw new Error("não achei o menu Ordens de serviço."); a.click(); };
  const b64 = async (blob) => { const r = new FileReader(); await new Promise((ok, no) => { r.onload = ok; r.onerror = no; r.readAsDataURL(blob); }); return String(r.result).split(",")[1]; };

  // 100 linhas por página, só nas duas listas e só enquanto a busca roda. A tela continua contando de 25 em 25:
  // por isso o fim da lista é pelo total de linhas lidas, e não pelo contador.
  const enviar = XMLHttpRequest.prototype.send;
  const abrirPedido = XMLHttpRequest.prototype.open;
  XMLHttpRequest.prototype.open = function open(m, u, ...resto) { this.__lista = /su_oss_chamado|su_ticket/.test(String(u)); return abrirPedido.call(this, m, u, ...resto); };
  XMLHttpRequest.prototype.send = function send(corpo) { return enviar.call(this, this.__lista && typeof corpo === "string" ? corpo.replace(/(^|&)rp=(\d\d?)(?=&|$)/, "$1rp=100") : corpo); };
  const COL_OS = ["su_oss_chamado.id", "su_oss_chamado.status", "cliente.razao", "funcionarios.funcionario", "su_diagnostico.descricao", "su_oss_chamado.data_fechamento", "su_oss_chamado.id_ticket"];
  const COL_AT = ["su_ticket.id", "cliente.razao", "su_oss_assunto.assunto", "su_ticket.data_criacao", "usuarios.nome"];

  const csv = (nome, cab, linhas) => ({ nome, blob: new Blob([[cab, ...linhas].map((l) => l.map((c) => `"${c.replace(/"/g, '""')}"`).join(";")).join("\r\n")], { type: "text/csv" }) });
  const posicao = (g) => { const m = /^(\d+)\s*-\s*(\d+)\s*\/\s*([\d.]+)$/.exec(g.querySelector(".pPageStat").textContent.trim()); return m && { de: +m[1], total: +m[3].replace(/\./g, "") }; };
  const linhasDe = (g, colunas) => [...g.querySelectorAll("tr.tableRow")].map((r) => colunas.map((n) => { const c = r.querySelector(`td[abbr="${n}"]`); return c ? c.textContent.trim() : ""; })).filter((l) => /^\d+$/.test(l[0]));
  /** Monta o filtro na tela ("personalizar" para datas) e aplica. Não salva. Devolve false se a tela não for a esperada. */
  const filtrar = async (g, regras, colunas) => {
    const muda = (e, v) => { e.value = v; ["input", "change"].forEach((t) => e.dispatchEvent(new Event(t, { bubbles: true }))); };
    const aberto = () => [...document.querySelectorAll('nav.ixc-popovers[variant="gridFilters"]')].find((x) => x.offsetParent);
    const abrir = async () => { if (!aberto()) g.querySelector(".gridFiltersTriggerIcon").click(); const c = await ate(aberto, 8, "o filtro não abriu."); await espera(400); return c; };
    const pega = (sel) => ate(() => { const c = aberto(); return c && [...c.querySelectorAll(sel)].find((e) => e.offsetParent); }, 5, `o filtro mudou (${sel}).`);
    try {
      let c = await abrir();
      if (c.querySelector(".filterTag")) { c.querySelector(".resetFiltersButton").click(); await espera(1000); await ate(() => posicao(g), 60, "a lista não voltou."); c = await abrir(); }
      if (c.querySelector(".filterTag")) throw new Error("não limpou.");
      for (const [i, [campo, sinal, valor, data]] of regras.entries()) {
        muda(await pega(".filterFieldSelector"), campo);
        await espera(500);
        if (data) {
          muda(await pega(".consultaSelect"), "personalizar");
          muda(await pega(".dataPersonalizadaSelect"), sinal);
          muda(await pega(".dataPersonalizadaInput"), valor);
        } else {
          muda(await pega(".operatorSelect"), sinal);
          muda(await pega(".consultaInput"), valor);
        }
        await espera(200);
        [...aberto().querySelectorAll(".filtersBox button")].find((b) => b.textContent.trim() === "OK").click();
        await ate(() => aberto() && aberto().querySelectorAll(".filterTag").length === i + 1, 5, "a condição não entrou.");
      }
      try { // só as colunas usadas; vale até recarregar a página, sem salvar. Se faltar alguma, deixa todas
        const lis = [...aberto().querySelectorAll("li.columnItem")];
        const minhas = lis.filter((l) => colunas.includes(l.dataset.name));
        if (colunas.every((n) => minhas.some((l) => l.dataset.name === n))) {
          aberto().querySelector(".filtersColumnsListDisableAll").click();
          await espera(200);
          minhas.forEach((l) => { if (!l.querySelector(".fa-square-check")) l.querySelector(".checkboxIcon").click(); });
        }
      } catch (_) { /* a busca funciona com todas as colunas */ }
      const antes = posicao(g) && posicao(g).total;
      const inicio = Date.now();
      (await pega(".applyFiltersButton")).click();
      await espera(1000);
      // espera o total mudar; se já era este mesmo filtro, o total fica igual e 8 s bastam
      await ate(() => posicao(g) && (posicao(g).total !== antes || (antes <= 5000 && Date.now() - inicio > 8000)), 60, "o filtro não respondeu.");
      await espera(500);
      return posicao(g).total <= 5000;
    } catch (_) {
      const x = aberto() && aberto().querySelector(".gridFiltersCloseIcon");
      if (x) x.click();
      return false;
    }
  };
  /** Passa para a próxima página; devolve false quando acabou. */
  const proxima = async (g) => {
    const { de } = posicao(g);
    g.querySelector(".pPageButtons .fa-forward").click();
    await espera(400);
    const andou = await ate(() => posicao(g) && (posicao(g).de !== de ? "sim" : "nao"), 60, "a lista parou de responder.");
    if (andou === "nao") { await espera(2500); if (posicao(g) && posicao(g).de === de) return false; }
    await espera(500);
    return true;
  };

  /** Quem abriu: atendimentos com assunto "ST - ", criados nos últimos 5 dias. Se falhar, segue sem isso. */
  const atendimentos = async (desde, criado) => {
    diz("vendo quem abriu as O.S…");
    const link = [...document.querySelectorAll("a")].find((x) => x.textContent.trim() === "Atendimentos");
    if (!link) return null;
    link.click();
    const g = await ate(() => [...document.querySelectorAll(".ixc-grids")].find((x) => x.querySelector('td[abbr="su_ticket.id"]') && posicao(x)), 40, "os atendimentos não abriram.");
    await espera(500);
    const antes = posicao(g).total;
    const pronto = await filtrar(g, [["su_ticket.data_criacao", ">=", criado, true], ["su_oss_assunto.assunto", "~", "ST - "], ["su_ticket.id_wfl_processo", "!=", "0"]], COL_AT); // sem processo não gera O.S.
    // reserva, se o IXC mudar o montador: filtro salvo ou busca por assunto
    const abrir = !pronto && g.querySelector(".savedFiltersListTriggerIcon");
    if (abrir) { abrir.click(); await espera(900); }
    const salvo = !pronto && [...g.querySelectorAll("li.gridFiltersDropdownListItem"), ...document.querySelectorAll("li.gridFiltersDropdownListItem")].find((li) => li.textContent.trim() === FILTRO_ATENDIMENTOS);
    if (salvo) { salvo.click(); await espera(1200); await ate(() => posicao(g), 60, "o filtro de atendimentos não respondeu."); }
    if (!pronto && (!salvo || posicao(g).total > 5000)) {
      g.querySelector(".selectedColumn").click();
      await espera(400);
      (await ate(() => [...g.querySelectorAll(".columnsDropdownList li")].find((l) => l.textContent.trim() === "Assunto"), 5, "sem a busca por assunto.")).click();
      await espera(400);
      const campo = g.querySelector(".gridActionsSearchInput");
      campo.focus();
      campo.value = "ST - ";
      campo.dispatchEvent(new Event("input", { bubbles: true }));
      ["keydown", "keypress", "keyup"].forEach((t) => campo.dispatchEvent(new KeyboardEvent(t, { key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true })));
      await espera(600);
      await ate(() => posicao(g) && posicao(g).total < antes, 60, "a busca de atendimentos não respondeu.");
    }
    await espera(500);
    const dia = (t) => { const m = /^(\d\d)\/(\d\d)\/(\d{4})/.exec(t); return m ? new Date(+m[3], m[2] - 1, +m[1]) : hoje; };
    const limite = desde ? dia(desde) : new Date(hoje.getFullYear(), hoje.getMonth(), hoje.getDate() - 2);
    const todos = new Map();
    for (let p = 0; p < 40; p += 1) {
      const ls = linhasDe(g, COL_AT);
      ls.forEach((l) => todos.set(l[0], l));
      diz(`vendo quem abriu: ${todos.size} atendimentos`);
      if (!ls.length || dia(ls[ls.length - 1][3]) < limite || todos.size >= posicao(g).total || !(await proxima(g))) break;
    }
    return todos.size ? csv("ixc-atendimentos.csv", ["ID", "Cliente", "Assunto", "Criado em", "Usuário"], [...todos.values()]) : null;
  };

  const lista = async (faltam, fechado) => {
    const querem = new Set(faltam || []);
    const menor = Math.min(...[...querem].map(Number));
    diz("abrindo a lista de O.S…");
    const achar = () => [...document.querySelectorAll(".ixc-grids")].find((x) => x.querySelector('td[abbr="su_oss_chamado.id"]') && x.querySelector(".pPageStat"));
    if (!achar()) menu(0);
    // às vezes a lista do IXC fica presa em "Aguarde...": manda atualizar e tenta de novo
    for (let i = 0; i < 3 && !achar(); i += 1) {
      try { await ate(achar, 20, "x"); } catch (_) { const r = document.querySelector(".ixc-grids .pPageButtons .fa-arrows-rotate"); if (r) r.click(); else menu(0); }
    }
    const g = await ate(achar, 20, "a lista de O.S. não carregou. Atualize a página do IXC (F5) e clique de novo.");
    const pos = () => posicao(g);
    const linhas = () => linhasDe(g, COL_OS);
    await ate(pos, 60, "a lista demorou demais.");
    if (!(await filtrar(g, [["empresa_setor.setor", "~", "téc"], ["su_oss_chamado.data_fechamento", ">=", fechado, true]], COL_OS))) {
      g.querySelector(".savedFiltersListTriggerIcon").click();
      const opcao = await ate(() => FILTROS.map((f) => [...document.querySelectorAll("li.gridFiltersDropdownListItem")].find((li) => li.textContent.trim() === f)).find(Boolean), 10, `não achei o filtro salvo "${FILTROS[0]}" nem "${FILTROS[1]}".`);
      opcao.click();
      await espera(1500);
      await ate(() => pos() && pos().total <= 2000, 60, "o filtro não carregou ou tem mais de 2.000 O.S.");
    }
    const todas = new Map();
    for (let p = 0; p < 100; p += 1) {
      if (!p) await espera(500);
      const lidas = todas.size;
      linhas().forEach((l) => todas.set(l[0], l));
      if (p && todas.size === lidas) break; // passou do fim
      const { total } = pos();
      diz(`lendo diagnósticos: ${Math.min(todas.size, total)} de ${total}`);
      // a lista vem da O.S. mais nova para a mais antiga: para quando já passou de todas as que faltam
      const ids = linhas().map((l) => +l[0]);
      if (querem.size && (Math.min(...ids) < menor || [...querem].every((x) => todas.has(x)))) break;
      if (todas.size >= total || !(await proxima(g))) break;
    }
    if (querem.size) [...todas.keys()].forEach((k) => { if (!querem.has(k)) todas.delete(k); });
    if (!todas.size) return null;
    return csv("ixc-diagnosticos.csv", ["ID", "Status", "Cliente", "Colaborador", "Diagnóstico", "Fechamento", "ID Atendimento"], [...todas.values()]);
  };

  const relatorio = async (nome, rotulo, campos) => {
    diz(`gerando ${rotulo}…`);
    const form = () => [...document.forms].find((f) => f.elements.data_ini_fechamento && f.elements.status);
    if (!form()) menu(1);
    const f = await ate(form, 30, "o relatório de O.S. não abriu.");
    await espera(800);
    Object.entries({ status: "", data_ini_fechamento: "", data_fin_fechamento: "", data_ini_abertura: "", data_fin_abertura: "", ...campos }).forEach(([n, v]) => {
      const e = f.elements[n];
      e.value = v;
      e.dispatchEvent(new Event("input", { bubbles: true }));
      e.dispatchEvent(new Event("change", { bubbles: true }));
    });
    if (Object.entries(campos).some(([n, v]) => f.elements[n].value !== v)) throw new Error("o IXC não aceitou as datas do relatório.");
    const antes = new Set([...document.querySelectorAll("iframe")]);
    document.getElementById("btn_teste").click();
    const quadro = await ate(() => [...document.querySelectorAll("iframe")].find((x) => !antes.has(x) && x.src && !x.src.startsWith("about:")), 90, "o relatório não abriu.");
    const r = await fetch(quadro.src, { credentials: "include" });
    const blob = await r.blob();
    const fechar = document.querySelector("a.fa.fa-times");
    if (fechar) fechar.click();
    if (!r.ok || !/pdf/i.test(blob.type)) return null; // sem nenhuma O.S. no período
    await espera(600);
    return { nome, blob };
  };

  const baixar = (arqs) => arqs.forEach((a) => { const l = document.createElement("a"); l.href = URL.createObjectURL(a.blob); l.download = a.nome; l.click(); setTimeout(() => URL.revokeObjectURL(l.href), 60000); });
  const botao = (texto) => new Promise((ok) => {
    diz("busca concluída. ");
    const b = document.createElement("button");
    b.textContent = texto;
    b.style.cssText = "margin-left:10px;background:#E8762D;color:#fff;border:0;border-radius:8px;padding:8px 14px;font:600 14px sans-serif;cursor:pointer";
    b.onclick = () => ok(window.open(`${destino}/#ft-analise-os`, "suporte_tecnico"));
    faixa.appendChild(b);
  });
  /** O que o sistema ainda não tem. Sem resposta, a busca não roda: o usuário não está liberado ou o IXC foi aberto por fora. */
  const pedirPlano = async (janela) => {
    let plano = null;
    const ouvir = (e) => { if (e.origin === destino && e.data && e.data.tipo === "ao-plano") plano = e.data.plano; };
    window.addEventListener("message", ouvir);
    try { for (let i = 0; i < 8 && !plano; i += 1) { janela.postMessage({ tipo: "ao-falta" }, destino); await espera(1000); } } finally { window.removeEventListener("message", ouvir); }
    return plano;
  };
  const entregar = async (janela, arqs, segundos) => {
    const arquivos = await Promise.all(arqs.map(async (a) => ({ nome: a.nome, base64: await b64(a.blob) })));
    let estado = "";
    const ouvir = (e) => { if (e.origin === destino && e.data && /^ao-(pronto|recebido)$/.test(e.data.tipo)) estado = e.data.tipo; };
    window.addEventListener("message", ouvir);
    try {
      diz("entregando na Análise de O.S. (entre no sistema, se pedir)…");
      for (let i = 0; i < segundos && !estado; i += 1) { janela.postMessage({ tipo: "ao-ola" }, destino); await espera(1000); }
      if (!estado) return false;
      janela.postMessage({ tipo: "ao-arquivos", arquivos }, destino);
      for (let i = 0; i < 40 && estado !== "ao-recebido"; i += 1) await espera(250);
      return estado === "ao-recebido";
    } finally { window.removeEventListener("message", ouvir); }
  };

  (async () => {
    try {
      const origem = window.opener && !window.opener.closed ? window.opener : null;
      diz("vendo o que falta…");
      const f = `${br(hoje)} 23:59:59`;
      const plano = origem && await pedirPlano(origem);
      if (!plano) throw new Error('não liberado. Abra o IXC pelo botão "Buscar no IXC" da Análise de O.S., com o usuário autorizado.');
      const desde = plano.desde.slice(0, 10);
      let abriu = null;
      const osLista = plano.diagnostico && !plano.diagnostico.length ? null : await lista(plano.diagnostico, desde);
      try { if (plano.quem) abriu = await atendimentos(plano.quem_desde, desde); } catch (_) { /* sem quem abriu; o resto continua */ }
      const arqs = [osLista, abriu,
        plano.retorno_desde && await relatorio("ixc-finalizadas.pdf", `as finalizadas desde ${plano.retorno_desde.slice(0, 16)}`, { status: "F", data_ini_fechamento: plano.retorno_desde, data_fin_fechamento: f }),
        plano.abertura_desde && await relatorio("ixc-abertas.pdf", `as abertas desde ${plano.abertura_desde.slice(0, 10)}`, { data_ini_abertura: plano.abertura_desde, data_fin_abertura: f })].filter(Boolean);
      if (!arqs.length) throw new Error("não há nada novo para buscar.");
      let foi = origem ? await entregar(origem, arqs, 6) : false;
      if (!foi) { const nova = await botao("Abrir a prévia"); foi = nova ? await entregar(nova, arqs, 180) : false; }
      if (foi) diz("pronto! Volte para a aba do Suporte Técnico e confira a prévia."); else { baixar(arqs); diz("não consegui falar com a outra aba. Baixei os arquivos: arraste em Importar do IXC."); }
    } catch (e) { diz(`parou: ${e.message}`); }
    XMLHttpRequest.prototype.send = enviar;
    XMLHttpRequest.prototype.open = abrirPedido;
    window.__coletorOs = false;
    setTimeout(() => faixa.remove(), 12000);
  })();
}

/** Texto do favorito (javascript:…), já apontando para o endereço deste sistema. */
export const atalhoIxc = () => `javascript:${encodeURIComponent(`(${coletor.toString()})(${JSON.stringify(window.location.origin)})`)}`;
