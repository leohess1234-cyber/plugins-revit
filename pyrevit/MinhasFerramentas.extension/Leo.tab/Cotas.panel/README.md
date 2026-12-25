# Cotas Auto (v2)

- **O que faz:** cota plantas no Revit pegando só as faces de acabamento aparentes. Feito pro método cebola (cada camada é uma parede separada), mas funciona também com parede de família única, parede cortina e IFC vinculado.
- **Onde roda:** pyRevit, motor IronPython (o padrão).
- **Versão do Revit:** escrito pra 2024 e 2025. Ainda não testado no Revit.
- **Bibliotecas necessárias:** nenhuma além do pyRevit.

## Os 3 botões

| Botão | Como usa |
|---|---|
| **Cotar Ambientes** | Seleciona ambientes (ou tags) e clica. Sem seleção, oferece cotar todos da planta. Cria uma cota horizontal e uma vertical por ambiente, de acabamento a acabamento. |
| **Cota Corrida** | Clica 2 pontos fora das paredes, atravessando elas. Cota todas as faces de acabamento no caminho e cria a cota total do lado de fora. Repete até apertar ESC. |
| **Cotar Aberturas** | Seleciona portas/janelas do mesmo alinhamento, clica em **Concluir** e depois onde a linha de cota deve passar. Repete até ESC. |

Na 1ª vez ele pergunta o tipo de cota e guarda. **Shift+clique** em qualquer botão pergunta de novo.

## Como funciona

O script lê a geometria das paredes e, ao longo da linha de cota, vê onde cada elemento começa e termina. Camadas encostadas (osso + reboco + revestimento + pintura) viram um bloco só, e só as pontas de cada bloco entram na cota. Ele procura as paredes em 3 alturas (plano de corte, 15 cm e 225 cm acima do nível), então janela ou porta no caminho não faz a cota pular a parede. Se o Revit recusar alguma face (comum em IFC), só aquela face sai da cota.

## Instalação

Ver o [README da extensão](../../README.md). Os 3 botões dependem do `lib/cotas_auto.py` da extensão.

## Ajustes (topo do `lib/cotas_auto.py`)

- `EXCLUIR_TIPOS`: trechos do nome do tipo que nunca são cotados (moldura, rodapé).
- `FOLGA_JUNTA_CM`: se aparecer cota de 0,5 cm ou 1 cm entre osso e acabamento, aumenta.
- `ALTURAS_EXTRAS_CM`: alturas extras onde procura as paredes.
- `CRIAR_TOTAL` e `DIST_TOTAL_MM`: cota total da corrida e a distância dela no papel.
- `DESLOC_AMBIENTE_CM`: posições que o Cotar Ambientes tenta, a partir do centro do ambiente.
- `INCLUIR_VINCULOS`: liga/desliga a leitura de vínculos e IFC.

## Limitações conhecidas

- Parede inclinada em relação à linha de cota (fora dos eixos) é ignorada.
- Cotar Ambientes faz uma cota por direção. Em ambiente em L, cota só um dos braços.
- Cotar Aberturas cota só os vãos (planos Esquerda/Direita da família). As faces das paredes nas pontas ficam pra Cota Corrida.

## Histórico

- **v1 (out/2026):** raio numa vista 3D `_COTA_AUTO_3D`. Cotas saíam faltando ou bagunçadas.
- **v2 (dez/2026):** reescrito lendo a geometria das paredes direto. A vista `_COTA_AUTO_3D` não é mais usada e pode ser apagada.
