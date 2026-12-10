# Releases Windows: DEV e PRD

DEV e PRD usam o mesmo commit e a mesma versao do aplicativo, mas geram
instaladores e manifestos separados. PRD usa o identificador tecnico
`stable`. A assinatura Ed25519 autentica o manifesto e o hash do Setup;
ela nao e uma assinatura Authenticode do executavel.

## Configuracao unica no GitHub

- Preserve o workflow DEV e suas chaves atuais.
- Crie o ambiente `release-signing-prd` com a variavel
  `GIM_PRD_PUBLIC_KEY_B64` e o segredo `GIM_PRD_PRIVATE_KEY_B64` de um
  par exclusivo de PRD. A chave publica DEV `GIM_RELEASE_PUBLIC_KEY_B64`
  deve estar disponivel como variavel do repositorio ou nesse ambiente.
  Nunca copie a chave privada DEV nem versione chaves privadas.
- Configure `release-publish-prd` com revisores obrigatorios e
  restricao ao branch principal. Configure essas protecoes antes de habilitar
  a publicacao; so nomear o ambiente no YAML nao cria aprovacao humana.
- Proteja as tags DEV e stable contra alteracao ou exclusao apos a publicacao.
- O runner Windows usa Python 3.12 com Tcl/Tk e prepara o Inno Setup
  6.7.4 com hash fixado e assinatura Authenticode verificada.

Em 2026-12-10 foram configurados os dois ambientes PRD no GitHub,
restritos a `main`; a publicacao exige revisao. A chave PRD e exclusiva
e tem backup local criptografado, fora do checkout e dos dados do jogo.

## Promocao futura

1. Integre o codigo (incluindo suporte ao empacotamento PRD), gere uma tag
   `DEV-vX.Y.Z`, publique a DEV assinada e valide a versao.
2. Execute **Promover DEV assinada para PRD** no branch principal indicando
   a tag DEV e o SHA completo validado. Deixe **Publicar PRD** desmarcado
   para gerar somente o artefato interno do Actions.
3. Teste o Setup PRD. O mantenedor cria a tag leve `stable-vX.Y.Z`
   no SHA DEV aprovado (`git tag stable-vX.Y.Z SHA`, depois
   `git push origin refs/tags/stable-vX.Y.Z`). O workflow nao cria
   nem move tags.
4. Para publicar, execute o workflow com os mesmos parametros e habilite
   **Publicar PRD**. Esse disparo recompila e verifica o Setup novamente;
   confira o artefato desse proprio disparo antes de aprovar o ambiente
   de publicacao. O job confere a tag stable com o SHA DEV aprovado e
   publica o Setup, manifesto e assinatura.

O workflow verifica a assinatura DEV, a versao, a ancestralidade no branch
principal e o SHA informado. A linha PRD assinada comeca em 1.0.1.
Tags DEV anteriores ao suporte PRD no codigo
nao sao candidatas. Se a publicacao falhar, verifique se a tag continua
no SHA aprovado e se nao existe ja uma release, antes de repetir.

PRD usa Setup Inno com WebView2 como pre-requisito manual no workflow.
O candidato com oferta do WebView2 fica separado ate validar a instalacao
em uma maquina sem Runtime. O pacote PRD embute a chave publica PRD
para que seu launcher consulte apenas releases stable e verifique os
manifestos. O [primeiro Setup stable assinado](https://github.com/Vitor41/guild_idle_manager/releases/tag/stable-v1.0.1)
foi publicado no mesmo SHA da [DEV 1.0.1](https://github.com/Vitor41/guild_idle_manager/releases/tag/DEV-v1.0.1),
apos validacao no runner e fixture integrada em perfil descartavel.
A 1.0.0 local antiga nao traz essa chave e tem outro layout. Nesse caso,
desinstale apenas a stable 1.0.0 pelo desinstalador nativo (que preserva
as campanhas), e instale o Setup stable assinado. Ao abrir o atalho,
**Atualizar e jogar** oferece a instalacao verificada e abre a nova versao
quando o Setup termina com sucesso. DEV e PRD usam instalacoes e dados
separados.
