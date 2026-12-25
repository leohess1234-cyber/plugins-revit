# MinhasFerramentas (extensão pyRevit)

Minha extensão do pyRevit. Cria a aba **Leo** no Revit com as ferramentas que eu vou fazendo pro dia a dia.

## O que tem na aba Leo

| Painel | Botão | O que faz | Detalhes |
|---|---|---|---|
| Cotas | Cotar Ambientes | Cota cada ambiente de acabamento a acabamento | [README](Leo.tab/Cotas.panel/README.md) |
| Cotas | Cota Corrida | Cota corrida atravessando as paredes, com cota total | [README](Leo.tab/Cotas.panel/README.md) |
| Cotas | Cotar Aberturas | Cota os vãos de portas e janelas alinhadas | [README](Leo.tab/Cotas.panel/README.md) |
| Paredes | Unir Camadas | Join Geometry entre as camadas da parede cebola | [README](Leo.tab/Paredes.panel/UnirCamadas.pushbutton/README.md) |
| Pisos | Pisos por Ambiente | Cria piso dentro de cada ambiente pelo contorno de acabamento | [README](Leo.tab/Pisos.panel/PisosAmbiente.pushbutton/README.md) |
| Viabilidade | Massa de Estudo | Cria a massa do prédio a partir do contorno do lote e da guia amarela | [README](Leo.tab/Viabilidade.panel/README.md) |
| Viabilidade | Planta Esquemática | Menu interativo que divide o pavimento tipo em núcleo, corredor e apartamentos, conferindo a norma dos Bombeiros | [README](Leo.tab/Viabilidade.panel/README.md) |
| Viabilidade | Pavimento Tipo | Modela um pavimento da planta esquemática: paredes, laje, varandas, portas, janelas, escada, ambientes e móveis | [README](Leo.tab/Viabilidade.panel/README.md) |

## Estrutura

```
MinhasFerramentas.extension\
├── dados\
│   └── lote_exemplo.json      ← lote fictício pra testar
├── lib\
│   ├── cotas_auto.py          ← motor das cotas (usado pelos 3 botões)
│   ├── viab_geometria.py      ← contas da viabilidade (Python puro)
│   ├── viab_dados.py          ← dados do lote guardados dentro do modelo
│   ├── viab_menu.py           ← menu da massa: frente, coeficiente, alturas e coroamento
│   ├── viab_massa_revit.py    ← massa: parte que fala com o Revit
│   ├── viab_norma.py          ← regras de escada, corredor e saída (Python puro)
│   ├── viab_poligono.py       ← cortes e uniões de polígonos (Python puro)
│   ├── viab_planta.py         ← contas da planta esquemática (Python puro)
│   ├── viab_planta_menu.py    ← menu interativo da planta
│   ├── viab_planta_revit.py   ← planta: parte que fala com o Revit
│   ├── viab_moveis.py         ← medidas dos móveis e da circulação (Python puro)
│   ├── viab_layout.py         ← layout de cada apartamento (Python puro)
│   ├── viab_pavimento.py      ← paredes, vãos e áreas do pavimento (Python puro)
│   ├── viab_acabamento.py     ← parede cebola, pisos, forros e quantitativo (Python puro)
│   ├── viab_familias.py       ← famílias simples de móveis, portas e janelas
│   ├── viab_acab_revit.py     ← acabamentos e tabelas: parte que fala com o Revit
│   ├── viab_tipo_menu.py      ← menu com a prévia do layout
│   └── viab_tipo_revit.py     ← pavimento tipo: parte que fala com o Revit
├── familias\                  ← .rfa criados pelo botão, uma pasta por versão do Revit (fora do git)
└── Leo.tab\
    ├── Cotas.panel\
    │   ├── CotarAmbientes.pushbutton\
    │   ├── CotaCorrida.pushbutton\
    │   └── CotarAberturas.pushbutton\
    ├── Paredes.panel\
    │   └── UnirCamadas.pushbutton\
    ├── Pisos.panel\
    │   └── PisosAmbiente.pushbutton\
    └── Viabilidade.panel\
        ├── MassaEstudo.pushbutton\
        ├── PlantaEsquematica.pushbutton\
        └── PavimentoTipo.pushbutton\
```

## Instalação

1. Instala o [pyRevit](https://github.com/pyrevitlabs/pyRevit).
2. Baixa este repositório (**Code → Download ZIP**) e extrai.
3. No Revit, em **pyRevit → Settings → Custom Extension Directories**, adiciona a pasta `pyrevit` do repositório.
4. Clica em **pyRevit → Reload**. A aba **Leo** aparece no Revit.

## Status (dez/2026)

- **Unir Camadas** e **Pisos por Ambiente:** testados no Revit 2025.
- **Cotas:** v2, reescrita lendo a geometria das paredes. Ainda não testada no Revit.
- **Massa de Estudo:** v0.2, com um menu só e escolha da frente no desenho do lote. Testada no Revit 2024 com os vértices do .json e com um CAD de teste; falta testar com o DXF do lote vinculado e no Revit 2025.
- **Planta Esquemática:** v0.3, com o caminho até a escada corrigido e as opções de detecção e chuveiros. Testada no Revit 2024; falta testar no Revit 2025.
- **Pavimento Tipo:** v0.5, com a janela da escada pela norma, laje no menu e barra de progresso. Modelagem testada no Revit 2024 com um lote real do Centro de Curitiba; falta testar no Revit 2025.

## Ambiente

- Revit 2025
- pyRevit (motor IronPython 2.7, o padrão)
