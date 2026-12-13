---
status: aceita
date: 2026-12-03
---

# A entrega contínua com um canário

## Contexto e problema

Cada versão lançada vai para o Cloud Run pelo workflow Deploy (ADR 0019): as imagens são publicadas, a API e o Gerador de Anúncios recebem a revisão nova, e um teste confere a API no ar. Mas a revisão nova atende todo mundo no momento em que sobe: um defeito que a integração contínua não pegou chega a quem usa a aplicação antes de qualquer conferência, e voltar atrás pede uma ação à mão. Como levar cada versão à produção com o risco controlado, conferida antes de atender alguém, com uma pessoa decidindo a liberação completa e com o caminho de volta definido?

## Opções consideradas

- O deploy direto, como até aqui, com o teste depois.
- O blue-green: a revisão nova sobe sem tráfego, é conferida e recebe todo o tráfego de uma vez.
- O canário: a revisão nova sobe sem tráfego, é conferida, recebe uma fração pequena do tráfego e, depois de uma aprovação, todo ele.
- Um serviço de entrega gerenciado, o Cloud Deploy, com o canário dele.

## Decisão

**O canário, no próprio workflow Deploy, depois do staging.** A tag `vX.Y.Z` continua sendo o gatilho: só uma versão lançada vai para a produção.

- **Canário:** as imagens de cada versão são construídas uma vez só, na tag, e publicadas com etiquetas imutáveis; um deploy de novo, pelo botão (`workflow_dispatch`), reaproveita as que existem. A revisão nova da API sobe sem tráfego (`--no-traffic`), com a etiqueta da versão (`--tag`), que lhe dá um endereço próprio. O teste de fumaça, em `scripts/smoke_test.sh`, confere a revisão por esse endereço: a API pronta, uma predição com o exemplo do contrato e a versão que responde, que barra a conferência de outra revisão. Se ele falha, a revisão perde a etiqueta e nunca recebe tráfego: o rollback automático. Se passa, ela recebe 10% do tráfego.
- **Produção:** o job usa o ambiente `production` do GitHub, com revisores obrigatórios, que aceita as tags de versão e a `main`, de onde roda o botão (que só implanta versões com as imagens publicadas): ele espera a aprovação de uma pessoa, que pode acompanhar a revisão nova no Cloud Logging antes de aprovar. Aprovado, todo o tráfego vai para a revisão nova, e o Gerador de Anúncios é implantado, direto: ele não guarda estado nem calcula nada, e um defeito nele se vê na primeira página.
- **Homologação** (desde o ADR 0023, com o staging): antes do canário, um job publica as imagens e implanta a API e o Gerador de Anúncios no staging, com as mesmas imagens, e roda o teste de fumaça na API do staging; se ele falha, nada chega à produção.
- **Retira o canário:** se a produção não é aprovada (recusada ou vencida) ou falha, um terceiro job devolve todo o tráfego à revisão que o tinha antes do deploy, guardada pelo Canário, e tira a etiqueta da revisão nova: sem ele, o canário ficaria com os 10% até o deploy seguinte.
- **O tráfego sempre explícito:** cada mudança de tráfego diz a revisão pela etiqueta. Depois de uma divisão ou de um rollback, o Cloud Run fixa o tráfego, e um deploy que não diz para onde ele vai deixaria a revisão nova sem tráfego, conferida por engano no lugar da anterior.
- **Um deploy de cada vez** (`concurrency`), sem cancelar o que começou.
- **O rollback à mão** é devolver o tráfego a uma revisão anterior, por um comando `gcloud` documentado no README, sem construir nada; a correção vem depois, pelo fluxo de sempre, como uma versão de correção que passa pelo mesmo canário.

O blue-green troca tudo de uma vez, sem a fração que mostra um defeito a poucos; o Cloud Deploy faria o mesmo com mais um serviço e outra configuração, quando o GitHub Actions e o `gcloud` já fazem cada passo.

### Consequências

- Bom: uma revisão que não responde, não carrega o modelo ou não é a versão esperada nunca recebe tráfego.
- Bom: a liberação completa é uma decisão de uma pessoa, registrada no histórico do ambiente.
- Bom: o rollback, automático ou à mão, só move o tráfego, em segundos.
- Ruim: o teste de fumaça confere o que é comum a toda versão; um defeito numa regra de negócio passa por ele e só aparece na fração do canário ou depois.
- Ruim: os revisores obrigatórios do ambiente são gratuitos só em repositórios públicos.
- Ruim: com 10% e pouco uso, o canário quase não recebe tráfego real; a aprovação vale pelo que o teste e os registros mostram.
