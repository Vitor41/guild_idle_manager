# Histórico de alterações

## 1.0.2 — Ajustes de interface

- Exibe bordas por raridade na seleção de equipes da Vigília, mantendo o estado de indisponibilidade.
- Simplifica a leitura de refino, nível, atributos e comparação na seleção de equipamento.
- Padroniza a separação entre custos e benefícios em todos os cards de Construções.
- Alinha o cabeçalho dos mercantes e melhora os espaçamentos nas Docas.

## 1.0.1 — Canal Windows stable assinado

- Separa os canais DEV e stable e promove para PRD o mesmo código que passou pela DEV.
- Permite ao launcher stable verificar a assinatura e a integridade do instalador, oferecer a atualização e reabrir a seleção de campanhas depois da instalação.
- Mantém os dados das campanhas fora da pasta substituída pelo instalador.

## 0.12.0 — Equipamentos e interface

- Renova a seleção de equipamentos com prévia de troca e confirmação. Se houver perda de resposta, o jogo consulta o estado antes de permitir outra tentativa.
- Compacta os controles do Mercado, das Docas e do Alojamento. As Docas mostram quanto ouro falta para a quantidade selecionada quando o saldo é conhecido.
- Distingue preparo concluído de equipe apta a iniciar na Vigília e confirma a disponibilidade no servidor ao fim da contagem.
- Explica a próxima tentativa de portal no Guia e na exportação Markdown, com exemplo numérico. A Central exibe o tempo restante do cooldown.
- Corrige a criação concorrente de construções na primeira visita à campanha.

## 0.11.0 — Portais regionais e interface

- Acrescenta portais nas novas regras regionais com chance-base de 8%, acréscimos por falhas elegíveis até 20% e bônus dos Exploradores até o limite total de 25%; preserva ciclos legados já materializados.
- Centraliza portais e rebeliões regionais e permite participação da CPU conforme conteúdo e equipes realmente elegíveis, com prazos, reservas e efeitos aplicados uma única vez.
- Apresenta drops, requisitos, custos, disponibilidade, resultados e progresso com estados mais claros em atividades, inventário, oficinas, Docas, Mercado, construções, classes, profissões e Códex.
- Mantém o Guia, a consulta de atualizações e estimadores de oficina funcionais após navegação parcial, e impede que respostas atrasadas substituam a tela aberta mais recentemente.

## 0.10.0 — Eventos regionais, progressão e qualidade de vida

- Torna portais e rebeliões regionais mais fáceis de localizar e participar; usa 5% de chance por Vigília elegível nas novas regras de rebelião e preserva 2% nos ciclos legados. O prazo de entrada do portal continua correndo durante o processamento offline; acesso e cooldowns permanecem iguais.
- Permite resetar construções com prévia de custos, reembolso e bloqueios; exibe drops e chances nos detalhes das atividades.
- Ajusta a coleta para materiais comuns e reserva raridades superiores a fontes próprias, preservando a abertura e retomada funcional de campanhas existentes sem igualar sua economia à de campanhas novas.
- Melhora a busca de materiais no Guia, os requisitos de troca de classe e a leitura de equipamentos, da desmontagem e das ofertas regionais.
- Permite buscar outro Aprendiz sem contratar e demitir; ajusta ofertas internas da CPU sem torná-las acessíveis ao jogador.
- Ajusta as faixas de nível recomendado dos contratos da Vigília aos marcos de progressão da guilda.
- Registra o estudo de sustentabilidade do ranking; a fórmula e a pontuação atuais do ranking permanecem inalteradas.

## 0.9.0 — Progressão, oficinas e economia

- Consolida melhorias aprovadas para eventos regionais, busca/exportação do Guia, indicadores de trabalho, oficinas e fluxo de atualização.
- Corrige a conclusão de trabalho das Oficinas em campanhas legadas sem fuso horário e mantém referências de diagnóstico correlacionadas.
- Permite substituir equipamento no mesmo gesto e escolher explicitamente entre anéis ou brincos quando ambos os espaços estão ocupados.
- Trata o nível de mercenário como recomendação em missões, masmorras e chefes, preservando os demais requisitos.
- Fecha os ciclos lucrativos entre Docas, desmontagem, crafting e Market; mantém as taxas de desmontagem de 50/150/300 ouro.
- Risco de balanceamento a avaliar em jogo: os pisos contra arbitragem podem elevar bastante os preços de equipamentos avançados e de algumas receitas.

## 0.8.0 — Launcher, Mercado e equipamentos

- Abre um launcher independente antes da seleção de campanhas, com verificação de atualização assinada, progresso e opções para adiar ou usar a versão instalada quando compatível.
- Restringe Atualizações dentro da campanha à consulta de versão e encaminha a instalação ao launcher.
- Move os prazos-base de venda para o Guia, melhora os cards do Mercado e confirma o estado e nome do arquivo na exportação Markdown.
- Exibe detalhes do equipamento equipado em painel contextual acessível, sem recalcular bônus.

## 0.7.1 — Correção da inicialização desktop

- Inclui `python-multipart` no pacote para processar formulários das Oficinas sem falha na abertura.
- Bloqueia a publicação de releases cujo executável não passe no teste de inicialização empacotada.

## 0.7.0 — Lotes de economia, oficinas, guia e equilíbrio regional

- Adiciona novas opções de mercado e coleta, com cancelamento de ofertas e fontes de materiais integradas à progressão; remove a cota móvel de venda de materiais.
- Permite preparar lotes temporizados nas oficinas e consultar as fontes de materiais no jogo.
- Amplia o Guia do Jogo com catálogo pesquisável de equipamentos e materiais e exportação em Markdown.
- Ajusta equipamentos e contratos regionais para equilibrar bônus, poder e risco da estratégia da CPU; corrige a elegibilidade de eventos regionais.
- Inclui correções e ajustes de interface nos fluxos de suprimentos, navegação, Vigília e atualizações.

## 0.3.1 — Hotfix de ações de gameplay e diagnóstico

- Reativa cotações e timers de suprimento após navegação assíncrona para a Vigília; preserva `formaction` ao preparar e mostra erro com referência quando uma requisição falha.
- Registra ações de coleta e ofertas regionais em `%LOCALAPPDATA%\GuildIdleManager\logs\gameplay-actions.log`, com rotação e redação de dados sensíveis.
- Confirma início de missões, contratos regionais, masmorras e chefes sem prédios construídos; construções continuam concedendo bônus, sem bloquear os inícios.
- Define `Vitor41/guild_idle_manager` como origem padrão do canal DEV, mantendo atualização desativada enquanto não houver chave pública Ed25519 confiável e release assinada.
- Empacota owner/repo e chave pública opcional no config de distribuição; builds DEV aceitam overrides explícitos e slugs inválidos são recusados, com compatibilidade para bundles 0.3.1 anteriores.
- A build 0.3.0 sem chave pública precisa de um Setup bootstrap instalado manualmente antes de receber atualizações assinadas.

## 0.3.0 — Lote de melhorias 2

- Corrige a leitura de timestamps UTC sem fuso no navegador e mantém a duração da Vigília em seis horas.
- Mantém selecionável o suprimento opcional durante a consulta de equipe, permitindo iniciar sem suprimento quando a cotação não está disponível.
- Exibe saldo de estamina, teto, taxa e progresso confirmado de recarga junto à ação Modo Offline, com ajuda por foco, clique/toque e hover.
- Alinha o índice de Classes ao Guia do Jogo, com âncoras focáveis, estado ativo e suporte a movimento reduzido.
- Preserva a atribuição de trabalhadores de coleta e seus estados de capacidade.

Esta rodada não gerou build nem instalador e não alterou a instalação ou os saves do jogador. Use a validação automatizada registrada na matriz; a inspeção visual e a instalação ficam para a etapa manual do usuário.
