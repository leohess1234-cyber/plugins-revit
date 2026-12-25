# -*- coding: utf-8 -*-
"""Regras de saída de emergência e acessibilidade do pavimento tipo.

Python puro (roda no IronPython do pyRevit e no Python 3), tudo em METROS.

De onde vem cada regra:
- NPT 011 do Corpo de Bombeiros do Paraná (Saídas de Emergência, versão de
  janeiro de 2024), divisão A-2 (habitação multifamiliar);
- Tabela 6A do CSCIP do CBMPR (Portaria 345/2026);
- Orientação Técnica 002/2025 do CBMPR (como medir a altura);
- NBR 9050:2020 (corredor de uso comum e área de resgate).
O que não está em norma leva a palavra "adotado".
"""
from __future__ import division, print_function

import math

# --- NPT 011 --------------------------------------------------------
UP = 0.55                      # unidade de passagem (5.4.1.2)
CAP_ACESSO = 60                # pessoas por UP em corredor (Tabela 1, A-2)
CAP_ESCADA = 45                # pessoas por UP em escada (Tabela 1, A-2)
CAP_PORTA = 100                # pessoas por UP em porta (Tabela 1, A-2)
LARGURA_MIN = 1.20             # corredor e escada (5.4.2.1)
ESPELHO_MIN, ESPELHO_MAX = 0.16, 0.18       # 5.7.3.1 a
BLONDEL_MIN, BLONDEL_MAX = 0.63, 0.64       # 5.7.3.1 b
ALTURA_MAX_LANCO = 3.70        # 5.7.3.2
VAO_ENTRE_LANCOS = 0.10        # 5.7.2.1 c
ANTECAMARA_MIN = 1.80          # 5.7.9.2 a
DUTO_AREA_MIN = 0.84           # 5.7.9.4.2 c
DUTO_LADO_MIN = 0.80           # 5.7.9.4.2 c
DUTO_POR_ANTECAMARA = 0.105    # 5.7.9.4.2 b
JANELA_EP_LARGURA = 0.80       # 5.7.8.2 a
CAMINHO_INTERNO_MAX = 10.0     # 5.5.2.2
DIST_ENTRE_ESCADAS = 10.0      # 5.5.3.3
ALTURA_2_ESCADAS = 60.0        # 5.5.3.5
ALTURA_ELEV_EMERGENCIA = 80.0  # 5.9.1.1 a
ALTURA_RECUADO = 23.0          # Tabela 3, nota 1
# Tabela 2, grupo A, andares que não são o da descarga:
# (uma escada, mais de uma escada)
DIST_MAX = {
    (False, False): (40.0, 50.0), (False, True): (45.0, 60.0),
    (True, False): (55.0, 75.0), (True, True): (65.0, 90.0),
}  # chave: (chuveiros automáticos, detecção de fumaça)

# --- NBR 9050 -------------------------------------------------------
CORREDOR_LONGO = 10.0          # 6.11.1 b
LARGURA_CORREDOR_LONGO = 1.50  # 6.11.1 b
RESGATE = (1.50, 0.80)         # 6.4.2.3, figura 69

NOMES_ESCADA = {
    'NE': 'comum (NE)', 'EP': 'enclausurada protegida (EP)',
    'PF': 'à prova de fumaça (PF)', 'PFP': 'à prova de fumaça pressurizada (PFP)',
}
_ORDEM = {'NE': 0, 'EP': 1, 'PF': 2, 'PFP': 3}


def _teto(v):
    return int(math.ceil(v - 1e-9))


def populacao_apto(dorm, area_m2):
    """Tabela 1, nota C. Com até 2 dormitórios, a sala conta como dormitório."""
    if dorm <= 0:
        return max(1, _teto(area_m2 / 6.0))
    if dorm <= 2:
        return 2 * (dorm + 1)
    return 2 * dorm


def largura_corredor_min(pop, extensao_m):
    larg = max(LARGURA_MIN, _teto(pop / float(CAP_ACESSO)) * UP)
    if extensao_m > CORREDOR_LONGO + 1e-6:
        larg = max(larg, LARGURA_CORREDOR_LONGO)
    return larg


def largura_escada_min(pop):
    return max(LARGURA_MIN, _teto(pop / float(CAP_ESCADA)) * UP)


def vao_porta_min(pop):
    """Vão luz da porta corta-fogo (5.5.4.2.2.1)."""
    n = _teto(pop / float(CAP_PORTA))
    return {1: 0.80, 2: 1.00, 3: 1.50}.get(max(1, n), 2.00)


def tipo_escada_min(altura_m, recuado=True):
    """Tipo mínimo de escada pra A-2 (Tabela 3).

    altura_m vai do piso da descarga ao piso do último pavimento, sem ático
    nem casa de máquinas. recuado = a torre recua em relação à base, então
    acima de 23 m a nota 1 da tabela pede escada à prova de fumaça.
    """
    if altura_m <= 12.0 + 1e-6:
        return 'NE'
    if altura_m <= 30.0 + 1e-6:
        if recuado and altura_m > ALTURA_RECUADO + 1e-6:
            return 'PF'
        return 'EP'
    return 'PF'


def atende(tipo, minimo):
    return _ORDEM[tipo] >= _ORDEM[minimo]


def n_escadas_min(altura_m):
    return 2 if altura_m > ALTURA_2_ESCADAS + 1e-6 else 1


def area_duto(n_antecamaras):
    return max(DUTO_AREA_MIN, DUTO_POR_ANTECAMARA * n_antecamaras)


def calcular_escada(h_piso_m):
    """Degraus da escada em U (dois lanços) pra vencer h_piso_m.

    Devolve dict com nº de espelhos, espelho, piso, pisos por lanço e
    comprimento do lanço, ou None se não der com dois lanços.
    """
    n0 = _teto(h_piso_m / ESPELHO_MAX)
    n1 = int(math.floor(h_piso_m / ESPELHO_MIN + 1e-9))
    opcoes = []
    for n in range(max(6, n0), n1 + 1):
        e = h_piso_m / n
        lo, hi = BLONDEL_MIN - 2 * e, BLONDEL_MAX - 2 * e
        b = math.ceil(lo * 100 - 1e-6) / 100.0
        if b > hi + 1e-6:
            b = (lo + hi) / 2.0
        maior = (n + 1) // 2
        if maior * e > ALTURA_MAX_LANCO + 1e-6:
            continue
        pisos = maior - 1
        opcoes.append((n % 2, pisos * b, n, e, b, pisos))
    if not opcoes:
        return None
    opcoes.sort()
    _, comp, n, e, b, pisos = opcoes[0]
    return {'espelhos': n, 'espelho': e, 'piso': b, 'pisos_lanco': pisos,
            'comprimento': comp, 'blondel': 2 * e + b}


def dist_max(n_escadas, chuveiros=False, deteccao=False):
    return DIST_MAX[(bool(chuveiros), bool(deteccao))][1 if n_escadas > 1 else 0]
