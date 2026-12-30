// node tools/testes/test_decisao.js — regras da aba Fluxo de decisão, com cards fictícios.
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
const raiz = path.join(__dirname, '..', '..');
const html = fs.readFileSync(path.join(raiz, 'index.html'), 'utf8');
const js = html.split('<!--AFI-START--><script>')[1].split('</script>')[0].replace(/\r/g, '');
const ini = js.indexOf('(function (root) {'), nucleo = js.slice(ini, js.indexOf('(function (root) {', ini + 5));
const g = {}; vm.runInNewContext(nucleo, { window: g, globalThis: g, console, module: undefined });
const C = g.AFI.core;
const cfg = C.parseConfig([['P', 'V'], ['Data de referência', '2026-12-30'], ['Estados concluídos', 'concluído'], ['Estados em andamento', 'em andamento, revisão técnica, em testes técnicos'],
  ['Estados não iniciados', 'to do'], ['Feriados', '2026-12-24;2026-12-25']]);
function ver(estado, f, ref) {
  const it = { id: '1', title: 't', type: 'Task', state: estado, owner: 'Ana', sprint: 'S', rem: 0, parent: '' };
  if (ref) cfg.refDate = C.date(ref); else cfg.refDate = C.date('2026-12-30');
  const ctx = C.buildContext({ items: [it], sprintInfo: { name: 'S' } }, cfg);
  return C.decidir(it, Object.assign({ mov: '', movTipo: '', imp: '', impFim: '', motivo: '', com: 'Não', pessoa: 'Não', data: 'Não', tri: '', head: '', revisor: '', leitura: 'OK' }, f), ctx);
}
const plano = { motivo: 'Aguardando Back', com: 'Sim', pessoa: 'Sim', data: 'Sim' };
const casos = [
  ['1 dia: dentro do prazo', ver('Em Andamento', { mov: '2026-12-29 10:00' }), null, 1],
  ['2 dias: triagem', ver('Em Andamento', { mov: '2026-12-28 10:00' }), 'triagem', 2],
  ['Natal e fim de semana não contam', ver('Em Andamento', { mov: '2026-12-23 10:00' }, '2026-12-28'), null, 1],
  ['30 dias sem triagem não pula para o Head', ver('Em Andamento', { mov: '2026-11-30 10:00' }), 'triagem'],
  ['To do impedida não entra', ver('To do', { mov: '2026-12-01 10:00', imp: '2026-12-22 09:00' }), null],
  ['To do já triada ou escalada não entra', ver('To do', { mov: '2026-12-01 10:00', tri: '2026-12-22 09:00', head: '2026-12-28 09:00' }), null],
  ['impedida no prazo: acompanhar', ver('Em Andamento', { mov: '2026-12-29 10:00', imp: '2026-12-29 09:00' }), 'imped', 1],
  ['impedida e incompleta após o prazo', ver('Em Andamento', { mov: '2026-12-23 10:00', imp: '2026-12-23 09:00' }), 'triagem', 3],
  ['completa em 2 dias: acompanhar', ver('Em Andamento', { mov: '2026-12-28 09:00', imp: '2026-12-28 09:00', ...plano }), 'imped', 2],
  ['completa em 4 dias: Líder Técnico confirma', ver('Em Andamento', { mov: '2026-12-22 09:00', imp: '2026-12-22 09:00', ...plano }), 'triagem', 4],
  ['triada há 1 dia: em tratamento', ver('Em Andamento', { mov: '2026-12-10 09:00', tri: '2026-12-29 09:00' }), 'triagem'],
  ['triada há 2 dias: Head', ver('Em Andamento', { mov: '2026-12-10 09:00', tri: '2026-12-28 09:00' }), 'head'],
  ['triada e avançou no mesmo dia: recomeça', ver('Em Andamento', { mov: '2026-12-28 15:00', tri: '2026-12-28 09:00' }), 'triagem', 2],
  ['já escalada', ver('Em Andamento', { mov: '2026-12-10 09:00', head: '2026-12-29 09:00' }), 'head'],
  ['sem histórico', ver('Em Andamento', { leitura: 'Falha ao ler o histórico' }), 'nc'],
  ['concluída sai do fluxo', ver('Concluído', { mov: '2026-11-01 09:00' }), null]];
casos.forEach(([nome, x, fila, dias]) => { assert.strictEqual(x.fila, fila, nome + ': ' + x.fila); if (dias != null) assert.strictEqual(x.dias, dias, nome + ': ' + x.dias + ' dias'); });
assert.strictEqual(ver('Revisão Técnica', { mov: '2026-12-10 09:00', revisor: 'Bia' }).quem, 'Quem revisa: Bia');
console.log(casos.length + ' casos de decisão OK');
if (process.argv[2] === '--dados') {
  const a = JSON.parse(fs.readFileSync(path.join(raiz, 'dados.json'), 'utf8')).abas;
  const c = C.parseConfig(a.Config); c.refDate = C.date('2026-12-30');
  const ctx = C.buildContext({ items: C.parseItems(a.Itens), sprintInfo: { name: a.Sprint[1][1] } }, c); ctx.fluxo = C.parseFluxo(a.Fluxo);
  const r = C.decisao(ctx);
  C.FILAS.forEach(q => { console.log(q[1] + ': ' + r.filas[q[0]].length); r.filas[q[0]].forEach(x => console.log('  ', x.item.id, x.item.state, x.dias + 'd', '|', x.quem, '|', x.etapa, '|', x.porque, '|', x.falta.join('; '), x.avisos.join(' '))); });
  console.log('dentro do prazo:', r.prazo, 'de', r.total);
}
