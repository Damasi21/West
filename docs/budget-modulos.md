# Budget por módulo

Compras mantém as configurações e os controles por família de produtos (com os produtos dentro de cada família) e fornecedor. Financeiro recebe o dashboard Budget e as configurações por projeto, departamento e categoria. As chaves e os limites existentes são preservados nas mesmas tabelas; não há migração de dados nem duplicação de orçamentos. As ações de cada tela só alteram as vertentes daquele módulo.

## Consumo financeiro

O período usa exclusivamente a data de previsão de pagamento da conta a pagar. Títulos sem essa data não são reposicionados para emissão ou vencimento. O realizado usa somente o valor efetivamente pago dos movimentos financeiros ativos de natureza pagar, com data de pagamento e vínculo pelo código do título na mesma empresa. O pagamento pode ocorrer em outro mês: sua parcela paga compõe o período da previsão do título, conforme a regra solicitada. Pagamentos parciais usam somente o valor pago. Não há inferência de quitação por saldo zero ou status do título; sem pagamento confirmado sincronizado, não há consumo.

Títulos e movimentos cancelados, excluídos ou estornados não participam. As regras financeiras de contas ocultas e transferências são respeitadas. Projetos, departamentos e categorias usam os filtros do Financeiro, incluindo compartilhamento “Usar no módulo”. Rateios de categoria e departamento são aplicados à parcela efetivamente paga. A consolidação mantém a empresa junto aos códigos para não cruzar títulos ou duplicar gastos entre bases.

Os limites mensais explícitos são somados somente para os meses do período e exibidos numa linha por referência, sem repetir o gasto em cada mês. Os limites mensais antigos com mês zero mantêm a regra de meses configurados, até existirem limites mensais explícitos para a referência.

## Acesso e configuração

O novo dashboard usa a permissão `financeiro:budget`; a visualização exige o acesso correspondente, e a edição dos limites continua restrita ao gestor, Adm White Label e superuser. O Budget do Financeiro é configurado em `parametros/budget/financeiro/`; a rota antiga `parametros/budget/` permanece para Compras. Ambos têm atalho “Configurar Budget” no dashboard para quem pode administrar. As configurações gerais mostram os atalhos de Compras e Financeiro.


## Alertas no sininho

O Financeiro registra eventos por empresa e dimensão, para cada referência configurada e para o total dos itens monitorados. A atenção começa em **80% inclusive**; estouro começa em **100% inclusive**, sem arredondar o valor para decidir a faixa. Limites iguais a zero não geram percentuais nem alertas. Cada faixa tem um único evento por referência e período, mesmo com consultas simultâneas. Quando a primeira leitura já está em 100% ou acima, as duas faixas são registradas; leituras posteriores não duplicam os eventos.

A verificação usa o ano atual nos controles anuais e verifica tanto o mês atual quanto o acumulado do ano nos mensais, respeitando os meses e limites configurados. Usa a mesma seleção de dimensões do dashboard, inclusive o fallback de projetos dos cadastros antigos, para não omitir orçamentos que estão visíveis na tela. Não usa filtros pessoais do dashboard para decidir o alerta. Ela roda após a conclusão/commit da sincronização financeira ou completa, após mudanças na configuração do Budget Financeiro e na abertura desse dashboard para inicializar os avisos dos dados já existentes. Falhas nessa verificação são registradas no log e não invalidam uma sincronização concluída.

Todos os usuários que atualmente podem acessar `financeiro:budget` na empresa recebem acesso aos eventos. O sininho aparece somente dentro da empresa aberta. O contador, os avisos e as ações de leitura usam apenas essa empresa, com revalidação do acesso e do domínio White Label atual, inclusive para superusers. Não há uma caixa global no menu inicial. Os avisos não lidos de 100% têm prioridade na lista. Cada usuário tem sua própria confirmação de leitura. A lista carrega até 30 avisos, priorizando não lidos, e atualiza a cada minuto enquanto a página está visível, ao recuperar o foco e ao abrir o sininho. Marcar leitura exige POST e CSRF.

## Ranking e composição do gasto

O ranking financeiro começa com os seis primeiros e permite buscar em todos os itens configurados, por nome, código e empresa, desconsiderando acentos. A pesquisa não altera o cálculo nem os filtros do dashboard. Projetos, departamentos e categorias abrem um modal com fornecedor, documento fiscal, previsão de pagamento, última data de pagamento e valor efetivamente apropriado ao item. Pagamentos parciais e rateios usam o mesmo iterador que calcula o ranking; o total do modal é calculado sobre todas as contas, independentemente da página exibida. A listagem carrega 50 contas por vez.

A consulta de detalhes recebe um estado assinado, válido por uma hora, vinculado ao usuário, à empresa do dashboard, ao período e aos filtros exibidos. O servidor revalida o acesso e o grupo de empresas a cada consulta, e não aceita uma empresa de fora desse estado. O modal não consulta ou altera a OMIE: utiliza apenas os dados financeiros já sincronizados.

Os percentuais financeiros exibidos são limitados a duas casas decimais sem arredondar para cima: um consumo de 99,99% não aparece como 100%, evitando divergência visual com os limiares dos avisos.
