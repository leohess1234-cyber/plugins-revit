# Viabilidade: Massa de Estudo (v0.2), Planta Esquemática (v0.3) e Pavimento Tipo (v0.5)

O painel tem três botões, usados nessa ordem: **Massa de Estudo**, **Planta Esquemática** e **Pavimento Tipo** (os dois últimos explicados no fim).

## O que mudou nessa versão (23/12/2026)

Correções depois de uma auditoria dos três botões (feita com IA). Plantas e pavimentos feitos na versão anterior não se corrigem sozinhos: gera a massa, a planta e o pavimento de novo.

- **Massa de Estudo:** um menu só, com o desenho do lote pra escolher a frente (e a segunda rua, se for esquina). O embasamento passou a respeitar recuo, taxa de ocupação e permeabilidade. A leitura do CAD entende arcos e blocos e usa o contorno de maior área.
- **Dados do lote dentro do modelo:** a massa guarda o que veio da guia, e os outros dois botões leem dali em vez de procurar o arquivo.
- **Planta Esquemática:** o caminho até a escada é medido pelo percurso certo, então algumas opções que pareciam atender agora passam de 40 m. Dá pra marcar detecção de fumaça e chuveiros automáticos. Portas da escada e dutos corrigidos, e aviso de ático com uso.
- **Pavimento Tipo:** janela da escada protegida no patamar do andar e com o tamanho da norma, banheiro com no mínimo 1,30 m de largura, laje no menu, etiqueta de ambiente de verdade (a área acompanha a parede), osso e laje fora das tabelas por ambiente e barra de progresso.

## Massa de Estudo

- **O que faz:** lê o contorno do lote e os parâmetros da guia amarela, e cria a massa de estudo no Revit: embasamento ocupando o lote e torre com os afastamentos, um bloco por pavimento, mais o ático, a caixa d'água e o quadro de áreas.
- **Onde roda:** pyRevit, motor IronPython (o padrão). Escrito pra Revit 2024 e 2025. Testado no Revit 2024 com um lote real do Centro de Curitiba (pelos vértices do .json, CA 5 e CA 7) e com um CAD de teste com arco. Falta testar com o DXF do lote vinculado e no Revit 2025. O lote de exemplo deste repositório é fictício e só foi conferido nas contas, fora do Revit.
- **Bibliotecas necessárias:** nenhuma além do pyRevit.

## Instalação

Já vem tudo nesta extensão. As peças do painel ficam assim:

```
C:\pyRevit\MinhasFerramentas.extension\
├── lib\
│   ├── viab_geometria.py
│   ├── viab_dados.py
│   ├── viab_menu.py
│   ├── viab_massa_revit.py
│   ├── viab_norma.py
│   ├── viab_poligono.py
│   ├── viab_planta.py
│   ├── viab_planta_menu.py
│   ├── viab_planta_revit.py
│   ├── viab_moveis.py
│   ├── viab_layout.py
│   ├── viab_pavimento.py
│   ├── viab_acabamento.py
│   ├── viab_familias.py
│   ├── viab_acab_revit.py
│   ├── viab_tipo_menu.py
│   └── viab_tipo_revit.py
├── dados\                 (pode ficar em qualquer lugar, o botão pergunta)
│   └── lote_exemplo.json
└── Leo.tab\
    └── Viabilidade.panel\
        ├── MassaEstudo.pushbutton\
        ├── PlantaEsquematica.pushbutton\
        └── PavimentoTipo.pushbutton\
```

Depois: **pyRevit → Reload**.

## Como usar

1. Se tiver o DXF do lote, vincula: **Inserir → Vincular CAD**, unidade **metros**, posicionamento **Automático - Centro a centro**. Não usa Origem a origem, porque a coordenada UTM fica longe demais pro Revit.
2. Clica em **Massa de Estudo**, em qualquer vista.
3. Escolhe o arquivo do lote (`dados\lote_exemplo.json`).
4. Escolhe de onde vem o contorno: **CAD vinculado** (clica no CAD) ou **vértices do .json** (cria a massa centrada na origem do projeto, sem precisar do CAD).
5. No menu, confere a **frente**, em vermelho no desenho do lote. Pra trocar, clica em outro lado. Em lote de esquina, escolhe também a outra rua.
6. Escolhe o **coeficiente** (básico ou máximo) e confere ou muda as **alturas** e o **coroamento**. O menu já abre com os valores do arquivo do lote, e o que mudar ali vale só pra essa rodada.

Rodando de novo, ele pergunta se apaga o estudo anterior.

## Como funciona

- **Embasamento:** térreo e 2º pavimento. Ocupa o lote inteiro se a guia deixar. Com recuo frontal, taxa de ocupação menor que 100% ou permeabilidade, encolhe até caber. Sem a permeabilidade no arquivo do lote, ele avisa que ela ficou fora da conta.
- **Torre:** afasta o contorno 2 m das divisas e deixa a frente no alinhamento. Se a projeção passar da taxa de ocupação da torre (66%), recua mais um pouco por igual em todos os lados até caber. Os dentinhos pequenos do contorno somem nesse afastamento.
- **Pavimentos:** cabe tipo até o coeficiente fechar: `(CA × área do lote − embasamento) ÷ área da torre`, arredondado pra baixo.
- **Coroamento:** ático em cima do último pavimento e, em cima dele, um volume pra caixa d'água e casa de máquinas. São retângulos alinhados com a frente, no ponto mais longe das fachadas. Se a caixa d'água não couber em cima do ático, vai do lado dele. A posição, as alturas e os 30 m² da caixa d'água são **adotados**.
- **Frente:** o menu sugere o lado com o comprimento da testada da guia (30,00 m no lote de exemplo), mas quem decide é a pessoa. Se nenhum lado bater, tem que escolher. Se mais de um bater, ele avisa.
- **Dados guardados:** o que foi usado (dados do lote, coeficiente, contorno e frente) fica dentro do bloco do térreo e vai junto com o arquivo do Revit. Dá pra arrastar a massa sem perder isso.

## Regras do coroamento (Decreto 2397/2023)

- O ático tem até 1/3 da área do pavimento tipo, ou até 2/3 comprando potencial construtivo (art. 48).
- O pé-direito do ático é de no máximo 3,60 m (art. 48).
- O ático não conta como pavimento nem entra no coeficiente (arts. 23 e 47). Caixa d'água e casa de máquinas também não entram no coeficiente (art. 14).
- Em cima do ático só pode ter barrilete, caixa d'água e casa de máquinas (art. 45).
- A altura em metros vai até o ponto mais alto, com tudo isso incluído (art. 20).
- Os dois primeiros pavimentos somam no máximo 10 m (art. 22). O menu avisa se passar.

Alterações do decreto posteriores a 2023: não achei nenhuma na busca, mas falta confirmar no Diário Oficial.

## Arquivo do lote (.json)

É onde fica tudo que vem da guia amarela. Pra outro lote, copia o arquivo e troca os valores. Os campos que mais importam:

- `area_lote_guia_m2`, `testada_m`: da guia.
- `coef_aproveitamento.basico` e `.maximo`: confere o máximo na lei em vigor. O 7,0 do exemplo é uma hipótese.
- `taxa_ocupacao.embasamento` e `.torre`: 1,0 e 0,66 no exemplo.
- `pav_embasamento`: quantos pavimentos ocupam o lote todo (térreo + 2º = 2).
- `recuo_frontal_m`, `afastamento_divisas_m`.
- `afastamento_embasamento_m`: opcional, afastamento das divisas no embasamento. Sem ele, encosta.
- `taxa_permeabilidade`: opcional, 0,25 = 25% do lote livre no térreo.
- `altura_maxima_m`: deixa `null` se for livre.
- `altura_pavimento_m`: piso a piso do térreo, do embasamento e do tipo. **Adotado por mim, não vem da guia.**
- `coroamento`: se tem ático e caixa d'água, área e altura de cada um. Se faltar no arquivo, usa os valores padrão do script.
- `fator_area_computavel`: 1,0 conta tudo no coeficiente. Baixando (0,85, por exemplo) o prédio cresce, simulando garagem e circulação fora da conta.
- `fator_computavel_embasamento`: opcional, o mesmo só pro embasamento. Sem ele, usa o de cima.
- `cad.camada_lote`: camada do contorno no DXF.
- `vertices_utm_m`: contorno em UTM, usado quando não tem CAD.

O botão confere o arquivo antes de começar e diz o que falta ou está errado.

## Ajustes (topo do `lib/viab_massa_revit.py`)

- `CATEGORIA`: Modelo genérico (aparece em qualquer vista). Pra virar massa, troca pra `OST_Mass` e liga **Mostrar massa** na vista.
- `TOL_JUNTAR_M`: folga pra juntar linhas soltas do CAD num contorno fechado.

## Limitações conhecidas

- A torre é o contorno afastado, não uma planta de verdade. Núcleo, circulação e apartamentos saem no botão Planta Esquemática.
- Não desconta área não computável, a não ser pelo `fator_area_computavel`.
- Terreno plano: não lê as curvas de nível.
- Vagas, regras da Caixa e VGV ainda não entram. A permeabilidade só entra se estiver no arquivo do lote.

## Resultado esperado no lote de exemplo

O `dados/lote_exemplo.json` é um lote **inventado**, de 1.116 m² com 30 m de frente. Conta feita fora do Revit:

| | CA 5 | CA 7 |
|---|---|---|
| Torre por andar | 736,6 m² | 736,6 m² |
| Pavimentos tipo | 4 | 7 |
| Área total | 5.178,2 m² | 7.387,9 m² |
| Altura até a última laje | 20,0 m | 29,0 m |
| Ático (fora do coeficiente) | 245,5 m² | 245,5 m² |
| Altura até o topo, com o coroamento | 26,0 m | 35,0 m |

Com piso a piso de 4,5 m no térreo, 3,5 m no 2º pavimento e 3,0 m no tipo, ático de 3,0 m e caixa d'água de 3,0 m.

## Planta Esquemática (v0.3)

- **O que faz:** lê a massa que já está no modelo e abre um menu com a planta do pavimento tipo. Cada mudança (apartamentos, áreas, elevadores, escada, corredor) refaz o desenho na tela, com até 8 opções pra comparar.
- **O que desenha:** uma vista de planta nova, com a frente do lote embaixo, núcleo, corredor, apartamentos coloridos por tipo, nomes, áreas e quadro. Cada rodada cria outra vista, nada é apagado.
- **Lê a frente e os dados do lote da própria massa.** Se a massa foi feita numa versão antiga, procura o arquivo em `dados` ou pergunta qual é.

### Como usar

1. Gera a massa com o botão **Massa de Estudo**.
2. Clica em **Planta Esquemática**.
3. Ajusta as quantidades e as áreas. **Sugerir quantidades** calcula quantos apartamentos cabem com essas áreas.
   Se o prédio tiver detecção de fumaça ou chuveiros automáticos, marca no menu: o caminho máximo até a escada aumenta.
4. Passa pelas opções com as setas e confere a lista da norma embaixo do desenho.
5. Se quiser comparar, marca **Desenhar 3 opções de uma vez**: sai a que está na tela e as 2 melhores das outras que atendem a norma, uma vista pra cada, mais um quadro comparando as três.
6. Clica em **Desenhar no Revit**. O botão fica desligado se algum item não atender a norma.

### O que vem da norma

| Item | Regra | De onde vem |
|---|---|---|
| Corredor | 1,20 m, ou 1,50 m se passar de 10 m de extensão | NPT 011 (5.4.2.1) e NBR 9050 (6.11.1) |
| Largura da escada | pela população do andar, mínimo 1,20 m | NPT 011 (5.4 e Tabela 1) |
| Tipo de escada | protegida (EP) de 12 a 30 m, à prova de fumaça (PF) acima de 30 m | NPT 011, Tabela 3 |
| Torre recuada com mais de 23 m | PF, se a escada dos bombeiros não alcançar os andares | NPT 011, Tabela 3, nota 1 |
| Degraus | espelho de 16 a 18 cm, 2h + b de 63 a 64 cm | NPT 011 (5.7.3) |
| Porta corta-fogo | vão pela população, mínimo 0,80 m | NPT 011 (5.5.4.2) |
| Caminho até a escada | com uma saída só: até 40 m, 45 m com detecção, 55 m com chuveiros e 65 m com os dois | NPT 011, Tabela 2 |
| Antecâmara e dutos (PF) | 1,80 m e 0,84 m² no mínimo | NPT 011 (5.7.9) |
| Janela da escada (EP) | no patamar do andar, 0,80 m² no mínimo, a 3 m da divisa e das outras aberturas (1,40 m se for na mesma parede, 2 m de banheiro) | NPT 011 (5.7.8) |
| Área de resgate | 0,80 x 1,50 m, fora da circulação | NBR 9050 (6.4.2) |

A altura vai da saída no térreo até o piso do último pavimento (Orientação Técnica 002/2025 do CBMPR). Se o ático tiver uso, como salão de festas, ele também conta (NPT 003): a lista avisa se isso muda o tipo de escada.

### O que é adotado

Áreas desejadas (studio 30, 1 quarto 40, 2 quartos 55 e 3 quartos 75 m²), fachada desejável de cada tipo, paredes de 20 cm, poço de elevador de 1,80 x 1,85 m, shafts e portas dos apartamentos.

### Limitações

- Desenha uma escada só. Acima de 60 m de altura avisa que não atende.
- Prédio com até 12 m de altura podia ter escada comum, mas aqui sai com a protegida.
- Não divide o apartamento por dentro: isso sai no botão Pavimento Tipo.
- Escada pressurizada (PFP): só o desenho, as regras da NPT 013 ainda não foram lidas.
- As vagas são só a conta de 1 por apartamento, com studio de até 35 m² tratado como quitinete, a confirmar na prefeitura.

## Pavimento Tipo (v0.5)

- **O que faz:** pega uma planta esquemática já desenhada e modela **um** pavimento de verdade: paredes, laje, varandas com guarda-corpo, portas, janelas, escada, ambientes com área, móveis e louças. Cria uma planta 1:50 e uma vista 3D.
- **Acabamentos (desde a v0.4):** parede cebola, contrapiso, piso, forro, rodapé e tabelas de quantitativo.
- **Onde:** no primeiro pavimento tipo da massa (o 3º, no lote de exemplo).

### Como usar

1. Deixa pronta pelo menos uma vista da **Planta Esquemática** e clica em **Pavimento Tipo**.
2. Escolhe a planta. O menu monta o layout de cada apartamento e mostra a prévia (uns 15 a 20 segundos).
3. Clica num apartamento pra ver as áreas e trocar entre os layouts que couberam.
4. Confere as espessuras das paredes e da laje, e o pé-direito em **Parede cebola e quantitativo**. Os avisos em amarelo não travam o botão, só pedem atenção. O quantitativo de 1 pavimento aparece à direita e muda na hora. Desmarcando a caixinha, sai como na v0.3, só com as paredes prontas.
5. Clica em **Modelar no Revit**. O pavimento inteiro com acabamento leva por volta de 1 minuto.

Rodando de novo, ele pergunta se apaga o pavimento que ele mesmo criou e atualiza as mesmas vistas. Reconhece o que é dele por uma etiqueta interna; o resto do modelo ele não toca. O que for mudado à mão nesses elementos se perde.

### Parede cebola e quantitativo

Cada camada é uma parede separada, unida com o osso (**Unir geometria**), então a porta e a janela cortam todas. A espessura que se digita no menu é a da parede pronta, com reboco: numa parede interna de 10 cm, o osso sai com 7 cm.

| Onde | Parede | Piso | Teto |
|---|---|---|---|
| Quartos, sala | reboco e pintura | contrapiso, piso de área seca, rodapé | forro de gesso e pintura |
| Cozinha | emboço e cerâmica do piso ao teto na parede da bancada | piso cerâmico numa faixa de 1,20 m | forro de gesso e pintura |
| Banheiro | emboço e cerâmica do piso ao teto | impermeabilização, contrapiso, piso cerâmico, 1 cm mais baixo | forro de gesso mais baixo e pintura |
| Varanda | reboco e pintura externos | impermeabilização, contrapiso, piso cerâmico, 1 cm mais baixo | pintura na laje |
| Corredor, hall e escada | reboco e pintura de área comum | piso de área comum, rodapé | forro de gesso e pintura (a escada não tem forro) |
| Fachada | reboco externo e pintura externa, de laje a laje | | |

- **Tabelas criadas no modelo:** `Viab - Quantitativo de paredes`, `de pisos`, `de forros`, `Viab - Paredes por ambiente` e `Viab - Pisos por ambiente`. Tabela que já existe não é mexida, então dá pra formatar à vontade.
- **Comentários de cada peça:** o apartamento e o ambiente, por exemplo `304 - Banho`.
- **As tabelas são de 1 pavimento.** O quadro que o script imprime multiplica pelos pavimentos tipo.
- **Áreas líquidas:** com portas e janelas descontadas, sem perda de material e sem requadro de vão. A área da parede vai até o forro.
- **Conferência:** o script compara a conta dele com o que o Revit mediu e avisa se alguma coisa não bater.
- **Só na conta, sem modelar:** soleiras, peitoris e a subida da impermeabilização na parede do banheiro (30 cm).

Os valores são todos adotados e mudam no menu: pé-direito de 2,60 m (2,40 m no banheiro), reboco de 1,5 cm por dentro e 2,5 cm na fachada, cerâmica de 1 cm, contrapiso de 5 cm, piso de 1 cm e rodapé de 7 cm. Pintura (1 mm), gesso (1,25 cm) e impermeabilização (3 mm) ficam no topo do `lib/viab_acabamento.py`.

### Regras do layout

- **Studio:** banheiro com box, pia e vaso, e acesso à varanda.
- **1 e 2 quartos:** quartos fechados por parede, sala e cozinha juntas, banheiro, e só a parte social com acesso à varanda.
- **Quarto:** sempre com janela na fachada.

### O que vem de lei ou norma

| Item | Regra | De onde vem |
|---|---|---|
| Varanda | até 10 m² por apartamento fica fora do coeficiente e da taxa de ocupação | Decreto 2397/2023, arts. 14 e 19 |
| Janela da escada (EP) | peitoril de 1,10 m, altura até perto do teto e as distâncias da tabela da Planta Esquemática | NPT 011 (5.7.8) |
| Pé-direito | aviso abaixo de 2,50 m em sala e quarto | NBR 15575-1 |
| Janela e varanda | a 1,50 m da divisa, no mínimo | Decreto 2397/2023, art. 29 |
| Móveis e circulação | medidas do anexo, que é uma referência, não uma obrigação | NBR 15575-1 |
| Guarda-corpo | 1,10 m | NBR 14718, **a confirmar** no texto da norma |

Não achei tamanho mínimo de cômodo no Decreto 2397/2023.

### O que é adotado

Paredes de 20, 15, 10 e 20 cm (fachada, divisa, interna e núcleo), varanda de 1,20 m, banheiro de 1,30 x 2,30 m, portas de 80 e 90 cm, janelas com peitoril de 1,10 m e laje de 15 cm. Varanda, banheiro, paredes e laje dá pra mudar no menu. O banheiro não pode ter menos de 1,30 m de largura, senão a porta bate na pia.

### Famílias

São famílias simples, criadas pelo próprio botão na pasta `familias`, uma pasta por versão do Revit. Pra usar blocos próprios, carrega as famílias no projeto e cria `dados\familias_layout.json`:

```json
{"cama_casal": {"familia": "Nome da família", "tipo": "Nome do tipo", "origem": "centro", "rotacao": 0}}
```

`origem` e `rotacao` são opcionais: a origem é `centro` (do móvel) ou `parede` (no meio da face que encosta), e a rotação é em graus.

A etiqueta de ambiente (`Viab - Etiqueta de ambiente`) é feita a partir da etiqueta que já está no projeto, só com nome e área.

### Limitações

- Alguns formatos de apartamento ficam sem layout (só o contorno): fachada curta demais pro número de quartos, ou apartamento muito comprido. O menu avisa quais.
- Não tem shaft de banheiro nem estrutura. Dentro dos shafts e dos poços de elevador não tem reboco na conta.
- Na escada protegida, se a janelinha de um banheiro ficar a menos de 2 m da janela da escada, ela sai e o botão avisa (prever exaustão). Se nem assim der a distância, ele modela no melhor lugar e avisa.
- O corrimão da escada sai com um aviso do Revit no patamar (corrimão não contínuo).
