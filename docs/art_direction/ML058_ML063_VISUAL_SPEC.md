# DEV 0.12 — especificação visual ML-058–063

9 de dezembro de 2026. Referências lidas na ordem do ML-BUGS. Aplicar ao tema desktop da branch `feature/dev-0.12-windows-1.0`. Reutilizar componentes, sprites, tipografia e tokens existentes.

## ML-058 — Mercado · 180136

O Kit de Suprimentos ocupa uma faixa ampla com identidade à esquerda e controles e estimativa dispersos à direita. Reduzir o card à altura natural. Agrupar sprite, nome, raridade e estoque como identidade; agrupar quantidade rotulada, MAX e Vender na mesma linha quando couber. Colocar preço efetivo por unidade, total para a quantidade escolhida e prazo estimado juntos, antes da decisão. Mostrar “Prazo estimado” uma vez. Em largura estreita, identidade → quantidade/MAX → estimativa → Vender, sem deslocar a estimativa para depois da ação.

Validar quantidade 1, mudança, MAX, vazio, zero, fração, acima do estoque, preço ausente, estoque zero e venda indisponível. Total e prazo acompanham entradas válidas pela fonte atual; entrada inválida não produz estimativa fictícia. Motivo perto da ação desabilitada. Conferir reentrada por navegação parcial e estado de venda em andamento, pronta e coletada.

## ML-059 — Docas · 180138

O arco hoje ocupa uma linha horizontal inteira. Usar grade de até duas colunas pela largura útil: ponto inicial de 640 px úteis para duas, guardando pelo menos 312 px por card com gap de 16 px. Abaixo disso, uma coluna. Cabeçalho de sprite/nome e selo de raridade. Estoque, preço unitário e nível mínimo em pares rotulados. Detalhes do equipamento como ação de consulta separada do selo; manter mercante e prazo/rotação no agrupamento de origem. Quantidade e Comprar alinhados na base dos controles, total imediatamente antes da ação ou na mesma faixa de decisão. Se estreito, quebrar por grupos e preservar a ordem de leitura.

Validar nome longo, material e equipamento, estoque 1/0, quantidade inválida, saldo insuficiente/ausente e cotação disponível. Detalhes e Escape preservam foco e posição, sem compra. Manter prazo, estoque, requisitos e total autoritativos.

## ML-060 — Construções · 180140

No Alojamento a linha de Madeira encosta no benefício e sobra altura antes de Evoluir. Manter nível, estado, requisito base e próximo requisito com rótulos distintos. Agrupar Ouro e Madeira sob “Custo para evoluir”, com valor e falta em cada linha. Finalizar o bloco de custos antes da área de “Benefício atual” e “Próximo marco”, com pelo menos 12 px ou separador acompanhado de espaço. Mostrar capacidade atual e próxima, impacto e botão em sequência, sem espaço empurrado por altura mínima ornamental ou alinhamento de card vizinho. Em reduzida, empilhar pares completos. Testar falta de Madeira, saldo desconhecido, marco alcançado, nível máximo e ação bloqueada com motivo. Em máximo não apresentar custo de melhoria inexistente.

## ML-061 — Vigílias · 180142

Na referência, Seiya, Lucius e Sora estão indisponíveis, embora a preparação esteja concluída. Aplicar a borda da raridade autoritativa de cada mercenário também quando indisponível, com fallback neutro se ausente. Nome, etiqueta “Indisponível” e motivo permanecem legíveis. Não usar a cor da raridade como estado operacional. Respeitar âncora visual do preparado e separar reforços elegíveis.

Quando ambos existirem, “Iniciar com suprimento preparado” é primário e “Iniciar sem suprimento” é secundário de contorno. Gap mínimo 8 px, lado a lado apenas se ambos os rótulos couberem sem corte, senão empilhar na mesma ordem. Vincular a cada ação o estado e as condições existentes. Exibir kits já consumidos e bônus registrado no bloco de preparo. “Preparação concluída” descreve o preparo, não habilita uma equipe bloqueada. Validar em andamento, pronto com originais presentes, original removido/ocupado, reforço permitido e mínimo/máximo. Preservar os submits/modos e a autorização do serviço. Título/Fechar permanecem visíveis com corpo único rolável.

## ML-062 — Guia · 180144

Adicionar entrada “Próxima tentativa de portal” ao índice de Vigília e eventos do Guia, com âncora estável, chegada abaixo do cabeçalho e referência cruzada desde a Central. Consolidar lá elegibilidade, chance base, parcelas por falhas/Exploradores, tetos, exemplo e distinção entre janela, ciclo e cooldown. Conferir a regra vigente antes de publicar os números. Usar a fonte canônica existente e a mesma seção na exportação Markdown. Revisar explicações semelhantes na Vigília e nos avisos para trocar duplicação instrucional por link contextual, preservando instruções indispensáveis para agir.

Na Central manter “Próxima tentativa”, estado e tempo restante quando registrados, chance efetiva quando aplicável e rótulo curto do bloqueio. Dados ausentes recebem texto explícito, sem fabricar 0 nem contador. Preservar ação, prazo de entrada, atividade em andamento e acesso ao resultado. Validar elegível, cooldown, teto, ausente, atualização automática, retorno e zoom. A captura com 9% ilustra um estado, não um valor fixo.

## ML-063 — Equipar item · 180147

Trocar o seletor de largura inteira por “Escolher equipamento” no mesmo bloco do mercenário. Abrir diálogo com nome/classe/nível do destinatário e lista selecionável de instâncias. Cada opção tem sprite, nome, raridade, slot, nível exigido, refino e resumo de atributos úteis. Preservar instâncias homônimas distinguíveis por dados existentes e ID interno. Mostrar compatíveis em primeiro lugar; caso haja incompatíveis expostos, tornam-se opções indisponíveis com motivo textual. Exibir estados distintos para inventário vazio, nenhum compatível, mercenário ocupado e erro. Busca/filtro local opcional só se necessário para percorrer acervo extenso.

1. Selecionar uma opção com radio real. Mostrar seleção por marca, contorno e texto. Seleção ou consulta não envia POST. Mostrar a família de slot e a ocupação atual no resumo, usando o serviço como autoridade.
2. Com vaga, confirmar “Equipar [item]”; não enviar substituto. Em slot unitário cheio, exibir atual → novo, com aviso de que o atual volta a ficar livre, e CTA “Substituir equipamento”. Em slot de capacidade múltipla cheio, exigir escolha explícita de qual instância sai, sem seleção padrão. Com vaga em slot múltiplo, simplesmente ocupar a vaga. Respeitar a capacidade atual e a ocupação compartilhada de escudo/arma secundária conforme o serviço.
3. Revisar destinatário, novo item, slot e eventual substituto junto ao único botão final. Um POST com `item_instance_id` e, quando aplicável, `replacement_item_instance_id`; conferir o contrato existente em `mercenary_routes.py` e `equipment_service.py`. Desabilitar segundo envio durante a confirmação. Em sucesso, refletir slot, atributos e estado das instâncias após resposta e anunciar o resultado. Em erro, anunciar o motivo, reler o estado autoritativo e preservar a escolha só se ainda válida. Nenhuma remoção separada antes de equipar.
4. Cancelar, Fechar ou Escape antes do envio não alteram inventário. Devolver foco ao botão de abertura; ao concluir, focar resultado ou slot atualizado. Ao abrir, focar título ou primeiro controle útil, conter Tab/Shift+Tab no modal, usar setas/Space nos radios e manter foco visível enquanto o corpo rola. Enter na seleção não pula a revisão. Ao trocar item, limpar substituto incompatível. Em ampla, lista e revisão lado a lado se houver espaço; em reduzida, empilhar no mesmo diálogo e manter título/Fechar acessíveis sem encobrir controles. Nome longo quebra linha.

Validar na cópia descartável: livre compatível, nível/classe incompatíveis, ocupado, mão secundária/escudo, slot unitário vazio/cheio, múltiplo com vaga/cheio e substituto explícito, cancelar em cada estágio, duplicata nominal, item indisponível entre revisão e envio e resposta com erro. Comparar IDs/slots antes e depois. Troca em slot cheio libera apenas a instância prevista.

## Aceite comum e Taverna

Testar 390, 980, 1100, 1101 e 1440 px CSS e zoom real 200% quando disponível, identificando a superfície. Sem rolagem horizontal global. Alvos ≥40 px, foco dourado 3 px com offset 3 px sem corte, texto comum ≥4,5:1 e contorno essencial ≥3:1. Conferir normal, hover, foco, bloqueado e toque. Usar nomes longos, fixtures descartáveis e medidas de largura útil. Registrar por item o candidato, estado, evidência e limite.

Referência 180149 mostra Taverna sem oferta especial e contador 11:25:14. É registro de investigação, sem redesenho. Comparar vencimento persistido antes e depois da ausência e de duas reaberturas do mesmo perfil descartável, registrando relógio e ciclo regional separadamente. A captura isolada não prova reinício. ML-064 usa os resultados de DA/CR como insumo da validação Windows.
