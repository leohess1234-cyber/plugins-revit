# -*- coding: utf-8 -*-
"""Móveis e louças do pavimento tipo (Python puro, em metros).

A mesma descrição serve pra três coisas: o cálculo do layout (tamanho e
circulação), a prévia do menu e a família criada no Revit. Pra trocar por
blocos próprios, é só usar o arquivo dados/familias_layout.json.

Medidas mínimas e circulação: ABNT NBR 15575-1, anexo informativo de
dimensões mínimas e organização funcional dos espaços. A norma não fixa
tamanho de cômodo, só os móveis que precisam caber.

Eixos de cada peça: x ao longo da parede (0 no meio da peça), y da parede
(0 = encostado) pra frente, z a partir do piso.
"""
from __future__ import division, print_function

# Circulação mínima (m) da NBR 15575-1
CIRC_COZINHA = 0.85       # na frente da pia, do fogão e da geladeira
CIRC_QUARTO = 0.50        # entre os móveis e as paredes
CIRC_CAMAS = 0.60         # entre duas camas de solteiro
CIRC_BANHO = 0.40         # na frente do lavatório e do vaso
CIRC_SALA = 0.50          # na frente do sofá e da estante
CIRC_MESA = 0.75          # da borda da mesa, pra afastar a cadeira
SALA_MIN = 2.40           # largura mínima da sala
COZINHA_MIN = 1.50        # largura mínima da cozinha
BANHO_MIN = 1.10          # largura mínima do banheiro
BOX_MIN = (0.80, 0.80)
CAMA_CASAL = (1.40, 1.90)
CAMA_SOLTEIRO = (0.80, 1.90)
CRIADO = (0.50, 0.50)
GUARDA_ROUPA_MIN = {'casal': 1.60, 'duas': 1.50, 'uma': 1.20}

MADEIRA, TECIDO, LOUCA, METAL, VIDRO, PEDRA, BRANCO = (
    (176, 141, 98), (150, 158, 170), (245, 245, 245), (190, 194, 200), (170, 210, 230), (120, 120, 125),
    (235, 235, 232))


def _caixa(x0, y0, x1, y1, z0, z1, cor):
    return ('caixa', x0, y0, x1, y1, z0, z1, cor)


def _cil(x, y, r, z0, z1, cor):
    return ('cilindro', x, y, r, z0, z1, cor)


def _cama(l, p, travesseiros):
    s = [_caixa(-l / 2, 0, l / 2, 0.05, 0.0, 0.95, MADEIRA),
         _caixa(-l / 2, 0.05, l / 2, p, 0.10, 0.50, BRANCO)]
    w = l / travesseiros
    for i in range(travesseiros):
        a = -l / 2 + i * w
        s.append(_caixa(a + 0.07, 0.10, a + w - 0.07, 0.48, 0.50, 0.60, TECIDO))
    s.append(_caixa(-l / 2, 0.70, l / 2, p, 0.50, 0.53, TECIDO))
    return s


def _criado(l, p):
    return [_caixa(-l / 2, 0, l / 2, p, 0.0, 0.50, MADEIRA), _cil(0, p / 2, 0.12, 0.50, 0.80, BRANCO)]


def _guarda_roupa(l, p):
    s = [_caixa(-l / 2, 0, l / 2, p - 0.03, 0.0, 2.30, MADEIRA)]
    n = max(2, int(round(l / 0.80)))
    for i in range(n):
        a = -l / 2 + i * l / n
        s.append(_caixa(a + 0.005, p - 0.03, a + l / n - 0.005, p, 0.05, 2.28, BRANCO))
    return s


def _sofa(l, p):
    n = 3 if l > 1.6 else 2
    b = 0.15
    s = [_caixa(-l / 2, 0, l / 2, 0.20, 0.0, 0.80, TECIDO),
         _caixa(-l / 2, 0.20, -l / 2 + b, p, 0.0, 0.60, TECIDO),
         _caixa(l / 2 - b, 0.20, l / 2, p, 0.0, 0.60, TECIDO)]
    w = (l - 2 * b) / n
    for i in range(n):
        s.append(_caixa(-l / 2 + b + i * w, 0.20, -l / 2 + b + (i + 1) * w, p, 0.10, 0.45, TECIDO))
    return s


def _tv(l, p):
    return [_caixa(-l / 2, 0, l / 2, p, 0.0, 0.45, MADEIRA), _caixa(-0.55, 0.08, 0.55, 0.13, 0.55, 1.20, PEDRA)]


def _cadeira(x, y, dx, dy):
    """Cadeira com o encosto do lado (dx, dy)."""
    m = 0.21
    s = [_caixa(x - m, y - m, x + m, y + m, 0.0, 0.45, TECIDO)]
    e = 0.05
    if dx:
        a = x + dx * m
        s.append(_caixa(min(a, a - dx * e), y - m, max(a, a - dx * e), y + m, 0.45, 0.85, MADEIRA))
    else:
        a = y + dy * m
        s.append(_caixa(x - m, min(a, a - dy * e), x + m, max(a, a - dy * e), 0.45, 0.85, MADEIRA))
    return s


def _mesa4(l, p):
    """Mesa de 0,80 x 1,20 com o lado menor na parede e 2 cadeiras de cada lado."""
    s = [_caixa(-0.40, 0.0, 0.40, 1.20, 0.72, 0.75, MADEIRA), _caixa(-0.05, 0.55, 0.05, 0.65, 0.0, 0.72, METAL)]
    for y in (0.32, 0.88):
        s += _cadeira(-0.48, y, -1, 0) + _cadeira(0.48, y, 1, 0)
    return s


def _mesa2(l, p):
    s = [_caixa(-0.35, 0.0, 0.35, 0.70, 0.72, 0.75, MADEIRA), _caixa(-0.05, 0.30, 0.05, 0.40, 0.0, 0.72, METAL)]
    return s + _cadeira(-0.44, 0.35, -1, 0) + _cadeira(0.44, 0.35, 1, 0)


def _bancada(l, p):
    return [_caixa(-l / 2, 0, l / 2, 0.40, 0.86, 0.90, MADEIRA), _cil(-0.22, 0.44, 0.15, 0.0, 0.65, TECIDO),
            _cil(0.22, 0.44, 0.15, 0.0, 0.65, TECIDO)]


def _geladeira(l, p):
    return [_caixa(-l / 2 + 0.02, 0.02, l / 2 - 0.02, p - 0.04, 0.0, 1.75, METAL),
            _caixa(-l / 2 + 0.02, p - 0.04, l / 2 - 0.02, p, 0.02, 1.73, METAL)]


def _pia(l, p):
    return [_caixa(-l / 2, 0, l / 2, p, 0.0, 0.86, BRANCO), _caixa(-l / 2, 0, l / 2, p, 0.86, 0.90, PEDRA),
            _caixa(-0.25, 0.12, 0.25, 0.48, 0.90, 0.905, METAL), _cil(0, 0.07, 0.02, 0.90, 1.10, METAL)]


def _fogao(l, p):
    s = [_caixa(-l / 2, 0, l / 2, p, 0.0, 0.90, METAL)]
    for x in (-0.14, 0.14):
        for y in (0.17, 0.43):
            s.append(_cil(x, y, 0.08, 0.90, 0.92, PEDRA))
    return s


def _maquina(l, p):
    return [_caixa(-l / 2, 0, l / 2, p, 0.0, 0.85, BRANCO), _cil(0, p / 2, 0.20, 0.85, 0.87, METAL)]


def _tanque(l, p):
    return [_caixa(-l / 2, 0, l / 2, p, 0.0, 0.85, LOUCA), _caixa(-l / 2 + 0.05, 0.10, l / 2 - 0.05, p - 0.05,
                                                                 0.85, 0.855, METAL)]


def _lavatorio(l, p):
    return [_caixa(-l / 2, 0, l / 2, p, 0.45, 0.85, BRANCO), _cil(0, p / 2 + 0.02, 0.16, 0.85, 0.90, LOUCA),
            _cil(0, 0.05, 0.015, 0.85, 1.05, METAL)]


def _vaso(l, p):
    return [_caixa(-0.19, 0.0, 0.19, 0.18, 0.0, 0.80, LOUCA), _caixa(-0.12, 0.18, 0.12, 0.40, 0.0, 0.38, LOUCA),
            _cil(0, p - 0.20, 0.19, 0.0, 0.42, LOUCA)]


def _box(l, p):
    """Box encostado no fundo, com o vidro na frente (y = p)."""
    return [_caixa(-l / 2, 0, l / 2, p, 0.0, 0.02, BRANCO), _caixa(-l / 2, p - 0.02, l / 2, p, 0.02, 1.90, VIDRO),
            _cil(0, p / 2, 0.05, 0.02, 0.025, METAL), _cil(0, 0.22, 0.10, 2.05, 2.08, METAL)]


# chave: nome na família, categoria no Revit, largura, profundidade, desenho
# As medidas sem norma ao lado são adotadas (tamanho comum de mercado).
MOVEIS = {
    'cama_casal': (u"Cama casal", 'mobiliario', 1.40, 1.90, lambda l, p: _cama(l, p, 2)),
    'cama_solteiro': (u"Cama solteiro", 'mobiliario', 0.80, 1.90, lambda l, p: _cama(l, p, 1)),
    'criado': (u"Criado-mudo", 'mobiliario', 0.50, 0.50, _criado),
    'criado_pequeno': (u"Criado-mudo", 'mobiliario', 0.40, 0.40, _criado),
    'guarda_roupa': (u"Guarda-roupa", 'mobiliario', 1.60, 0.55, _guarda_roupa),
    'sofa3': (u"Sofá", 'mobiliario', 1.90, 0.85, _sofa),
    'sofa2': (u"Sofá", 'mobiliario', 1.40, 0.80, _sofa),
    'tv': (u"Rack com TV", 'mobiliario', 1.40, 0.38, _tv),
    'mesa4': (u"Mesa 4 lugares", 'mobiliario', 1.40, 1.20, _mesa4),
    'mesa2': (u"Mesa 2 lugares", 'mobiliario', 1.30, 0.70, _mesa2),
    'bancada': (u"Bancada de refeição", 'mobiliario', 0.90, 0.60, _bancada),
    'geladeira': (u"Geladeira", 'mobiliario', 0.70, 0.70, _geladeira),
    'pia': (u"Pia de cozinha", 'loucas', 1.20, 0.60, _pia),
    'fogao': (u"Fogão", 'mobiliario', 0.60, 0.60, _fogao),
    'maquina': (u"Máquina de lavar", 'loucas', 0.60, 0.65, _maquina),
    'tanque': (u"Tanque", 'loucas', 0.55, 0.53, _tanque),
    'lavatorio': (u"Lavatório", 'loucas', 0.60, 0.45, _lavatorio),
    'vaso': (u"Vaso sanitário", 'loucas', 0.38, 0.68, _vaso),
    'box': (u"Box com chuveiro", 'loucas', 1.30, 0.85, _box),
}


def tamanho(chave, larg=None, prof=None):
    m = MOVEIS[chave]
    return (larg or m[2], prof or m[3])


def solidos(chave, larg=None, prof=None):
    l, p = tamanho(chave, larg, prof)
    return MOVEIS[chave][4](l, p)


def nome_familia(chave, larg=None, prof=None):
    """Nome da família, com o tamanho: "Viab - Sofá 190x85"."""
    l, p = tamanho(chave, larg, prof)
    return u"Viab - %s %dx%d" % (MOVEIS[chave][0], int(round(l * 100)), int(round(p * 100)))


def tracos(chave, larg=None, prof=None):
    """Desenho em planta: retângulos (x0, y0, x1, y1) e círculos (x, y, r)."""
    rets, circ = [], []
    for s in solidos(chave, larg, prof):
        if s[0] == 'caixa':
            rets.append((s[1:5], s[7]))
        else:
            circ.append((s[1:4], s[6]))
    return rets, circ
