# Plugins de Revit

Sou o Leonardo Hess, arquiteto BIM em Curitiba. Aqui ficam as ferramentas que eu crio para tirar o trabalho repetitivo do Revit: uma aba com 8 botões em Python e um conector que liga o Claude (IA) ao Revit.

Eu defino a regra, a IA escreve o código e eu testo no Revit até funcionar.

| Ferramenta | O que resolve | Situação |
|---|---|---|
| [Unir Camadas](#unir-camadas) | Une as camadas da parede para porta e janela cortarem todas | Testado no Revit 2025 |
| [Pisos por Ambiente](#pisos-por-ambiente) | Cria o piso de vários ambientes de uma vez | Testado no Revit 2025 |
| [Viabilidade](#viabilidade-do-terreno-ao-andar-mobiliado) | Vai do terreno ao andar mobiliado em três botões | Em teste, no Revit 2024 |
| [Cotas](#cotas-automáticas) | Cota ambientes, paredes e aberturas | Em teste |
| [Claude no Revit](#claude-no-revit) | Eu peço em português e a IA executa no modelo | Testado no Revit 2025 |

## Unir Camadas

Na técnica da parede cebola, cada camada (osso, reboco, revestimento, pintura) é uma parede separada. Sem unir, o reboco e a pintura tapam a porta e a janela. O botão encontra as camadas encostadas e une todas. Na primeira vez que rodei, foram 1.283 uniões.

| Antes | Depois |
|---|---|
| ![Parede com a porta e a janela tapadas pela pintura](imagens/unir-camadas-antes.jpg) | ![Parede com a porta e a janela aparecendo](imagens/unir-camadas-depois.jpg) |

[Como funciona](pyrevit/MinhasFerramentas.extension/Leo.tab/Paredes.panel/UnirCamadas.pushbutton/README.md)

## Pisos por Ambiente

Escolho os ambientes e o tipo de piso. O botão cria todos no contorno do acabamento e abre furo onde tem pilar ou shaft.

| Antes | Depois |
|---|---|
| ![Apartamento sem piso](imagens/pisos-antes.jpg) | ![Apartamento com piso em cada ambiente](imagens/pisos-depois.jpg) |

[Como funciona](pyrevit/MinhasFerramentas.extension/Leo.tab/Pisos.panel/PisosAmbiente.pushbutton/README.md)

## Viabilidade: do terreno ao andar mobiliado

| 1. Massa de Estudo | 2. Planta Esquemática | 3. Pavimento Tipo |
|---|---|---|
| ![Volume do prédio](imagens/massa-de-estudo.jpg) | ![Andar dividido em apartamentos](imagens/planta-esquematica.jpg) | ![Andar com paredes, portas e móveis](imagens/pavimento-tipo.jpg) |
| Lê o lote e os parâmetros da prefeitura e monta o volume do prédio. | Divide o andar em apartamentos e confere escada e corredor com a norma dos bombeiros. | Modela o andar com paredes, portas, janelas, escada, acabamentos e móveis. |

[Como funciona](pyrevit/MinhasFerramentas.extension/Leo.tab/Viabilidade.panel/README.md)

## Cotas automáticas

Três botões: um cota os ambientes de acabamento a acabamento, outro faz a cota corrida atravessando as paredes e o terceiro cota portas e janelas alinhadas.

[Como funciona](pyrevit/MinhasFerramentas.extension/Leo.tab/Cotas.panel/README.md)

## Claude no Revit

É um conector (servidor MCP e add-in em C#) com 61 ferramentas que o Claude usa para ler e editar o modelo: criar escada, montar folha, exportar, levantar quantitativo. Na escada, por exemplo, ele simula antes e pede confirmação para criar.

![Escada sendo montada degrau por degrau](imagens/escada-mcp.gif)

[Como funciona e como instalar](revit-mcp/README.md)

## Tecnologias

Python (pyRevit), C# (.NET), API do Revit e MCP.

## Como instalar

- **Aba com os 8 botões:** [passo a passo](pyrevit/MinhasFerramentas.extension/README.md#instalação)
- **Conector do Claude:** [passo a passo](revit-mcp/README.md#como-compilar-e-instalar)

## Contato

[LinkedIn](https://www.linkedin.com/in/leonardo-henrique-hess)

---

As imagens são ilustrações dos resultados, não capturas de tela do Revit.
