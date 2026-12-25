# Pisos por Ambiente

- **O que faz:** cria um piso dentro de cada ambiente (Room) do nível da vista ativa, usando o contorno de **acabamento** do ambiente.
- **Onde roda:** pyRevit, motor IronPython.
- **Versão do Revit testada:** 2025.
- **Bibliotecas necessárias:** nenhuma além do pyRevit.

## Como usar

1. Abro uma planta de piso (precisa ter nível associado).
2. Seleciono os ambientes, ou rodo sem seleção e escolho na lista.
3. Escolho o tipo de piso.
4. Digito o deslocamento em relação ao nível, em cm (aceita vírgula).

No fim os pisos criados ficam selecionados. Se algum falhar, abre uma janela com o link pro ambiente e o motivo.

## Como funciona

- Lê o contorno do ambiente com `SpatialElementBoundaryLocation.Finish`, então o piso vai até a face de acabamento da parede.
- Ambiente com pilar ou shaft no meio: os contornos internos viram furo no piso.
- Cada piso roda numa sub-transação, então se um falhar os outros continuam.
- Grava `número - nome` do ambiente no parâmetro **Comentários** do piso.
- Funciona com a API nova (`Floor.Create`, Revit 2022+) e com a antiga.

## Limitações conhecidas

- Só pega ambientes do mesmo nível da vista ativa.
- Não evita duplicar: se rodar duas vezes no mesmo ambiente, cria dois pisos.
