# dashboard-outbound

Painel de acompanhamento das sprints: https://lemgsp1918.github.io/dashboard-outbound/

```
Azure DevOps → rotina do Claude → dados.json (este repositório) → dashboard
```

| Arquivo | Função |
|---|---|
| `index.html` | A dashboard. Lê `dados.json` ao abrir e nos botões "Recarregar dados" e "Atualizar indicadores". |
| `dados.json` | Dados atuais, histórico e data da última atualização. Gerado; não edite à mão. |
| `tools/gerar_dados.py` | Calcula os indicadores e grava `dados.json`. Só usa a biblioteca padrão do Python 3.9+. |

## Atualizar os dados

A rotina do Claude faz tudo: lê o Azure DevOps, monta um `entrada.json` fora do repositório, gera, publica e confere a página.
A parte que roda aqui é:

```
git pull --ff-only
python tools/gerar_dados.py CAMINHO/entrada.json
git add dados.json
git commit -m "Dados da sprint"
git push
```

O formato do `entrada.json` está no início de `tools/gerar_dados.py`. Se alguma validação falhar, nada é gravado.
O GitHub Pages leva cerca de um minuto para publicar.

## Valores informados por pessoas

Não há regra que os calcule a partir do Azure DevOps. Informe o valor à rotina, que o grava pela chave `manuais`:
Cycle Time e Lead Time até dez/2026, meta de Features Entregues no Trimestre, Motivo do Carry-over, Alertas_Status, Config
(limites e feriados) e Horas Planejadas (sem valor informado, uma sprint nova começa com a soma das estimativas).

```json
"manuais": { "CycleTime": { "Dez": [54] }, "Sprint": { "Horas Planejadas": [324] } }
```

## Regras

- O histórico (Snapshots, Velocity, Cycle Time, Lead Time) vem do `dados.json` anterior. Não apague o arquivo.
- Sprints Anteriores (carry-over) é calculado na virada, comparando com o `dados.json` anterior.
- Dias em Config > Feriados não contam como dia útil. O campo `folgas_time` do `entrada.json` acrescenta os days off do time.
- Dia útil sem execução fica sem ponto no burndown: a medição de um dia passado não é recriada.
- O repositório é público. O gerador remove e-mails e recusa gravar se sobrar algum; termos a esconder vão em `ocultar`.
- Para testar no computador: `python -m http.server` e abra `http://localhost:8000`.

## Features (aba Produto)

A atualização de hora em hora lê as Features da área do time e os cards filhos diretos. Completude da Feature = cards encerrados ÷ cards filhos, sem os removidos. Completude total = Features concluídas ÷ total. Entregues no trimestre = concluídas com data de conclusão no trimestre atual. Só a meta é informada à mão.

## Cycle Time e Lead Time

Desde jan/2027, a atualização de hora em hora calcula a média, em dias corridos, dos cards de fluxo (User Story, Product Backlog Item, US Front, Demand) da área do time encerrados no mês. Lead Time: da criação ao encerramento. Cycle Time: da ativação ao encerramento. Mês com menos de 5 cards fica sem valor; dia com mais de 50 encerramentos é arrumação do board e não conta. A página mostra os últimos 12 meses.

## Capacidade

Vem da Capacity da sprint atual no Azure DevOps: horas por dia viram % da jornada da Config, e só contam as ausências futuras. Quem não está na Capacity é tratado como 100% disponível.

## Dependências

Vêm dos vínculos Predecessor/Sucessor do Azure DevOps com ao menos um card na sprint atual; "Relacionado" não entra. Card de fora da sprint só aparece enquanto está aberto e não gera alerta.

## Aba Fluxo de decisão (em Análises)

Lê a seção `Fluxo` do `dados.json`, que a atualização de hora em hora monta com o histórico dos cards (`tools/fluxo.py`).
Só entram Tasks e Bugs com o desenvolvimento iniciado; os que estão em "To do" ficam de fora, mesmo impedidos.

- Prazos, na Config: `Dias até a triagem` e `Dias após a triagem até o Head` (sem valor, 2 e 2 dias úteis).
- Tags lidas no card: `Triagem LT`, `Escalado Head` e, como motivo do impedimento, as que começam com "Aguardando" ou "Motivo". O campo Motivo do Impedimento também vale, onde existir.
- Os comentários são lidos só para saber se citam pessoa e data; o texto não é gravado.
- Testar as regras: `python tools/testes/test_fluxo.py` e `node tools/testes/test_decisao.js`.
