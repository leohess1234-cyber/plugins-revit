# Unir Camadas

- **O que faz:** dá Join Geometry entre paredes paralelas encostadas, que é o que eu preciso no método cebola (osso, reboco, revestimento e pintura como paredes separadas).
- **Onde roda:** pyRevit, motor IronPython.
- **Versão do Revit testada:** 2025.
- **Bibliotecas necessárias:** nenhuma além do pyRevit.

## Como usar

- Seleciono paredes ou grupos (pega os grupos aninhados também) e clico.
- Sem seleção, ele pega todas as paredes da vista ativa.
- No fim aparece quantas uniões foram criadas e quantas falharam.

## Como funciona

Pra cada parede, procura as vizinhas pela caixa envolvente (com uma folga de ~1,5 cm, `TOL` no topo do script). Une só se:

- forem paralelas;
- a distância entre os eixos for compatível com a soma das metades das espessuras (ou seja, estão encostadas);
- se sobrepuserem na altura (pra não unir parede de pavimentos diferentes);
- ainda não estiverem unidas.

Parede cortina fica de fora. Parede curva passa só pelo teste da caixa envolvente.

## Limitações conhecidas

- Parede curva não tem o teste de "encostada", então pode unir coisa que só está perto.
- Usa `ElementId.Value`, que só existe do Revit 2024 pra frente.
