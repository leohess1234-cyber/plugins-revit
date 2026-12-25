# -*- coding: utf-8 -*-
"""Acabamentos do pavimento tipo: parede cebola, pisos, forros e quantitativo.

Parede cebola: osso, reboco e acabamento como paredes separadas, uma encostada
na outra. A espessura escolhida no menu é a da parede rebocada: o osso é o que
sobra tirando o reboco dos dois lados. A pintura e a cerâmica ficam por cima do
reboco, do lado de dentro do ambiente.

Cada ambiente vira uma região (contorno livre, entre as faces rebocadas). As
camadas, os pisos, os forros e os rodapés saem dela, já com a área descontando
os vãos. O Revit modela a mesma lista, então dá pra comparar os dois.

Tudo em metros, nas coordenadas da planta esquemática. A cota zero é o piso
acabado, que é o nível do pavimento: a laje fica embaixo do contrapiso.

Python puro, roda no IronPython 2.7 e no Python 3.
"""
from __future__ import division, print_function

import math

import viab_layout as lay
from viab_geometria import area, afastar, anti_horario
from viab_poligono import _dentro, cortar_reta, centro, intersecao, recortar, subtrair, unir

# ===================================================================
# VALORES ADOTADOS (não vêm da guia nem da lei, pode mexer aqui)
# ===================================================================
ACAB_PADRAO = {
    'pe_direito': 2.60,         # do piso acabado até o forro
    'pe_direito_banho': 2.40,   # forro mais baixo no banheiro
    'reboco_int': 0.015,        # reboco (ou emboço, atrás da cerâmica)
    'reboco_ext': 0.025,        # reboco da fachada
    'pintura': 0.001,           # só pra existir como camada
    'ceramica': 0.010,          # peça com a argamassa colante
    'contrapiso': 0.050,
    'piso': 0.010,              # peça com a argamassa ou a manta
    'forro': 0.0125,            # placa de gesso
    'rodape_alt': 0.07,
    'rodape_esp': 0.010,
    'desnivel': 0.010,          # banheiro e varanda ficam mais baixos
    'imper': 0.003,             # impermeabilização embaixo do contrapiso molhado
    'imper_sobe': 0.30,         # quanto ela sobe na parede (só na conta)
    'cozinha': True,            # cerâmica na parede da bancada e piso frio na frente dela
    'faixa_cozinha': 1.20,      # piso frio na frente da bancada, a partir da parede
}
OSSO_MIN = 0.05
PE_DIREITO_NORMA = 2.50         # sala e quarto (NBR 15575-1)
FORRO_FOLGA = 0.10              # menos que isso entre o forro e a laje fica apertado (adotado)
COZINHA = ('geladeira', 'pia', 'fogao', 'maquina', 'tanque')
NADA = 0.02                     # trecho menor que isso não vira parede

# chave: (nome do tipo, grupo do quadro, unidade)
TIPOS = {
    'reboco': (u"Reboco interno", u"Paredes", u"m²"),
    'emboco': (u"Emboço pra cerâmica", u"Paredes", u"m²"),
    'pintura': (u"Pintura de parede", u"Paredes", u"m²"),
    'pintura_comum': (u"Pintura de parede área comum", u"Paredes", u"m²"),
    'ceramica_banho': (u"Cerâmica de parede banheiro", u"Paredes", u"m²"),
    'ceramica_cozinha': (u"Cerâmica de parede cozinha", u"Paredes", u"m²"),
    'reboco_ext': (u"Reboco externo", u"Fachada", u"m²"),
    'pintura_ext': (u"Pintura externa", u"Fachada", u"m²"),
    'rodape': (u"Rodapé", u"Pisos", u"m"),
    'contrapiso': (u"Contrapiso", u"Pisos", u"m²"),
    'contrapiso_molhado': (u"Contrapiso área molhada", u"Pisos", u"m²"),
    'imper': (u"Impermeabilização", u"Pisos", u"m²"),
    'piso_seco': (u"Piso área seca", u"Pisos", u"m²"),
    'piso_cozinha': (u"Piso cerâmico cozinha", u"Pisos", u"m²"),
    'piso_banho': (u"Piso cerâmico banheiro", u"Pisos", u"m²"),
    'piso_varanda': (u"Piso cerâmico varanda", u"Pisos", u"m²"),
    'piso_comum': (u"Piso área comum", u"Pisos", u"m²"),
    'piso_escada': (u"Piso da escada", u"Pisos", u"m²"),
    'forro': (u"Forro de gesso", u"Forros", u"m²"),
    'pintura_forro': (u"Pintura de forro", u"Forros", u"m²"),
    'pintura_teto': (u"Pintura de teto da varanda", u"Forros", u"m²"),
}
ORDEM = ('reboco', 'emboco', 'pintura', 'pintura_comum', 'ceramica_banho', 'ceramica_cozinha', 'reboco_ext',
         'pintura_ext', 'contrapiso', 'contrapiso_molhado', 'imper', 'piso_seco', 'piso_cozinha', 'piso_banho',
         'piso_varanda', 'piso_comum', 'piso_escada', 'rodape', 'forro', 'pintura_forro', 'pintura_teto')

_d = lay._dist


# -------------------------------------------------------------------
# Alturas e espessuras
# -------------------------------------------------------------------

def osso(cfg, tipo):
    """(espessura do osso, quanto o eixo dele sai do meio da parede pra dentro do prédio)."""
    a, e = cfg.get('acab'), cfg['esp_' + tipo]
    if not a:
        return e, 0.0
    if tipo == 'externa':
        te = a['reboco_ext'] + a['pintura']
        return e - te - a['reboco_int'], (te - a['reboco_int']) / 2.0
    return e - 2.0 * a['reboco_int'], 0.0


def espessura_piso(a):
    return a['contrapiso'] + a['piso'] if a else 0.0


def conferir(cfg, h_piso, laje):
    """Devolve o texto do que não fecha, ou None."""
    a = cfg.get('acab')
    if not a:
        return None
    for tipo, nome in (('externa', u"da fachada"), ('divisa', u"entre apartamentos"), ('interna', u"de dentro"),
                       ('nucleo', u"do núcleo")):
        if osso(cfg, tipo)[0] < OSSO_MIN - 1e-9:
            return u"A parede %s ficou fina demais pro reboco: o osso precisa de pelo menos %d cm." % (nome, OSSO_MIN * 100)
    livre = h_piso - laje - espessura_piso(a)
    for k, nome in (('pe_direito', u"Pé-direito"), ('pe_direito_banho', u"Pé-direito do banheiro")):
        if a[k] > livre - a['forro'] + 1e-9:
            return u"%s: com %s m de piso a piso, cabe até %s m." % (
                nome, (u"%.2f" % h_piso).replace(".", ","), (u"%.2f" % (math.floor((livre - a['forro']) * 100) / 100)).replace(".", ","))
    if a['contrapiso'] - a['desnivel'] - a['imper'] < 0.01:
        return u"O contrapiso ficou fino demais pro desnível do banheiro."
    return None


def alertas(cfg, h_piso, laje):
    """O que dá pra modelar, mas vale conferir. Lista de textos."""
    a = cfg.get('acab')
    livre = h_piso - laje - espessura_piso(a)
    pe = a['pe_direito'] if a else livre
    l = []
    if pe < PE_DIREITO_NORMA - 1e-6:
        l.append(u"Pé-direito de %s m: sala e quarto pedem pelo menos 2,50 m (NBR 15575-1)." % (u"%.2f" % pe).replace(".", ","))
    if a:
        folga = livre - max(a['pe_direito'], a['pe_direito_banho']) - a['forro']
        if -1e-9 <= folga < FORRO_FOLGA - 1e-6:
            l.append(u"Sobram só %s cm entre o forro e a laje: fica apertado pra luminária e fiação."
                     % (u"%.1f" % abs(folga * 100)).replace(".", ","))
    return l


# -------------------------------------------------------------------
# Linhas e contornos
# -------------------------------------------------------------------

def _lados(pol):
    return [(pol[i], pol[(i + 1) % len(pol)]) for i in range(len(pol))]


def _unit(a, b):
    L = _d(a, b)
    return (b[0] - a[0]) / L, (b[1] - a[1]) / L


def _em(p, u, t, n=0.0):
    """Ponto t metros à frente e n metros pra esquerda."""
    return p[0] + u[0] * t - u[1] * n, p[1] + u[1] * t + u[0] * n


def _posicao(p, a, u):
    """(ao longo, pra esquerda) de p em relação à reta que sai de a na direção u."""
    dx, dy = p[0] - a[0], p[1] - a[1]
    return dx * u[0] + dy * u[1], dy * u[0] - dx * u[1]


def _limpo(pol):
    """Sem pontos repetidos."""
    out = []
    for p in pol:
        if not out or _d(p, out[-1]) > 0.004:
            out.append(p)
    while len(out) > 1 and _d(out[0], out[-1]) <= 0.004:
        out.pop()
    return out


def _afastados(pts, ds):
    """Lados do contorno andando ds[i] pra dentro, com os cantos no cruzamento das linhas."""
    n = len(pts)
    us = [_unit(pts[i], pts[(i + 1) % n]) for i in range(n)]
    ini, fim = [None] * n, [None] * n
    for i in range(n):
        j = (i - 1) % n
        v, u, w = pts[i], us[j], us[i]
        a, b = _em(v, u, 0.0, ds[j]), _em(v, w, 0.0, ds[i])
        det = u[0] * w[1] - u[1] * w[0]
        if abs(det) < 0.05:
            fim[j], ini[i] = a, b
        else:
            t = ((b[0] - a[0]) * w[1] - (b[1] - a[1]) * w[0]) / det
            fim[j] = ini[i] = _em(a, u, t)
    return list(zip(ini, fim)), us


def _raio(p, d, pol):
    """Distância de p até o contorno na direção d."""
    r = None
    for a, b in _lados(pol):
        vx, vy = b[0] - a[0], b[1] - a[1]
        det = d[0] * vy - d[1] * vx
        if abs(det) < 1e-9:
            continue
        t = ((a[0] - p[0]) * vy - (a[1] - p[1]) * vx) / det
        s = ((a[0] - p[0]) * d[1] - (a[1] - p[1]) * d[0]) / det
        if t > 1e-6 and -1e-6 <= s <= 1.0 + 1e-6:
            r = t if r is None else min(r, t)
    return r


# -------------------------------------------------------------------
# Cozinha: onde vai cerâmica na parede e piso frio
# -------------------------------------------------------------------

def _paredes_cozinha(pol, moveis):
    """[(lado do contorno, t0, t1)] que a bancada e os aparelhos ocupam."""
    iv = {}
    for m in moveis:
        if m['chave'] not in COZINHA:
            continue
        r = m['ret']
        t = math.radians(m['ang'])
        frente = (-math.sin(t), math.cos(t))
        melhor = None
        for i, (a, b) in enumerate(_lados(pol)):
            L = _d(a, b)
            if L < 0.10:
                continue
            u = _unit(a, b)
            if -u[1] * frente[0] + u[0] * frente[1] < 0.95:         # a parede olha pro mesmo lado que a peça
                continue
            s, n = _posicao((m['x'], m['y']), a, u)
            if -0.05 < n < 0.20 and -0.05 < s < L + 0.05 and (melhor is None or n < melhor[0]):
                ts = [_posicao(p, a, u)[0] for p in ((r[0], r[1]), (r[2], r[3]))]
                melhor = (n, i, max(0.0, min(ts)), min(L, max(ts)), L)
        if melhor:
            iv.setdefault(melhor[1], []).append(melhor[2:])
    out = []
    for i in sorted(iv):
        L = iv[i][0][2]
        juntos = []
        for t0, t1, _ in sorted(iv[i]):
            if juntos and t0 < juntos[-1][1] + 0.35:
                juntos[-1][1] = max(juntos[-1][1], t1)
            else:
                juntos.append([t0, t1])
        for t0, t1 in juntos:
            out.append((i, 0.0 if t0 < 0.35 else t0, L if t1 > L - 0.35 else t1))
    return out


def _faixa_cozinha(pol, i, t0, t1, prof):
    """Piso frio na frente da bancada. Se sobrar uma tirinha até a parede, vai até ela."""
    a, b = _lados(pol)[i]
    u = _unit(a, b)
    n = (-u[1], u[0])
    ds = [_raio(_em(a, u, t0 + (t1 - t0) * (k + 0.5) / 7.0, 0.02), n, pol) or 9.0 for k in range(7)]
    perto = [d + 0.02 for d in ds if d < prof + 0.45]
    if perto:
        prof = max(prof, max(perto)) if len(perto) >= 4 else prof
    lim = []
    for t, s in ((t0, -1), (t1, 1)):
        fs = [_raio(_em(a, u, t - s * 0.01, h), (u[0] * s, u[1] * s), pol) for h in (0.15, prof * 0.5, prof - 0.15)]
        fs = [f for f in fs if f is not None and f < 0.45]
        lim.append(t + s * (max(fs) if fs else 0.0))
    t0, t1 = lim
    ret = [_em(a, u, t0, -0.02), _em(a, u, t1, -0.02), _em(a, u, t1, prof), _em(a, u, t0, prof)]
    return [p for p in intersecao(pol, ret) if area(p) > 0.05]


# -------------------------------------------------------------------
# Regiões
# -------------------------------------------------------------------

def _parede_da_varanda(v, m, u):
    """A parede que passa pelo ponto m, no rumo u, foi criada pela varanda? (se não, é de quarto, divisa ou fachada)"""
    for s, t in v['paredes']:
        w = _unit(s, t)
        t_, n = _posicao(m, s, w)
        if abs(u[0] * w[1] - u[1] * w[0]) < 0.05 and abs(n) < 0.04 and -0.05 < t_ < _d(s, t) + 0.05:
            return True
    return False


def _encostar(pav, cfg, reg):
    """Leva cada lado até a face rebocada da parede de verdade.

    O layout junta paredes que ficaram a poucos centímetros uma da outra, então a parede
    modelada pode sair um pouco do contorno do cômodo."""
    pol, a = reg['pol'], cfg['acab']
    varanda = reg['tipo'] == 'varanda'
    ds = []
    for p, q in _lados(pol):
        u, L = _unit(p, q), _d(p, q)
        melhor = None
        for w in pav.paredes:
            uw = _unit(w['p'], w['q'])
            if abs(u[0] * uw[1] - u[1] * uw[0]) > (0.04 if varanda else 0.02):
                continue
            (t0, n0), (t1, n1) = _posicao(w['p'], p, u), _posicao(w['q'], p, u)
            junto = min(L, max(t0, t1)) - max(0.0, min(t0, t1))
            if junto < 0.6 * L:
                continue
            # posição do eixo na altura do meio do lado. Na varanda recuada, que acompanha a fachada torta,
            # vale a ponta mais apertada
            n = max(n0 + (n1 - n0) * (min(max(t, min(t0, t1)), max(t0, t1)) - t0) / (t1 - t0)
                    for t in ((0.0, L) if varanda else (L / 2.0,)))
            fora = varanda and _parede_da_varanda(reg['var'], _em(p, u, L / 2.0, -cfg['esp_externa'] / 2.0), u)
            d = n + osso(cfg, w['tipo'])[0] / 2.0 + (a['reboco_ext'] + a['pintura'] if fora else a['reboco_int'])
            if abs(d) < (0.08 if varanda else 0.055) and (melhor is None or abs(d) < abs(melhor)):
                melhor = d
        ds.append(melhor if melhor is not None and abs(melhor) > 0.002 else 0.0)
    if [1 for d in ds if d]:
        segs = _afastados(pol, ds)[0]
        novo = []
        for s, t in segs:
            novo += [s, t]
        reg['pol'] = _limpo(novo)
    return reg


def _regioes(pav, areas, P, cfg):
    """Contorno livre de cada ambiente, com o tipo dele."""
    out = []
    lp, ln = _lados(anti_horario(P)), _lados(areas['nucleo'])
    for i, (ap, o, g) in enumerate(pav.prontos):
        ambs = [a for a in pav.ambientes if a['apto'] == i]
        if g is None:
            out.append({'amb': ambs[0], 'tipo': 'sala', 'pol': _limpo(anti_horario(ap.I)), 'apto': i, 'moveis': []})
            continue
        for c, amb in zip(g['comodos'], ambs):
            pol = g['livre'] if c['tipo'] == 'sala' else c['pol']
            out.append({'amb': amb, 'tipo': c['tipo'], 'pol': _limpo(anti_horario(pol)), 'apto': i,
                        'moveis': g['moveis'] if c['tipo'] == 'sala' else []})
        v = [x for x in pav.varandas if x['apto'] == i][0]
        out.append({'amb': ambs[-1], 'tipo': 'varanda', 'pol': _limpo(anti_horario(v['pol'])), 'apto': i, 'moveis': [], 'var': v})
    # corredor com os halls que abrem pra ele
    pols = [lay.contorno_livre(c, lp, ln, cfg)[0] for c in unir([[tuple(q) for q in p] for p in areas['corredor']])]
    pols += [[tuple(q) for q in p] for n, p in areas['pecas'] if n == u"Hall"]
    comuns = [a for a in pav.ambientes if a['apto'] is None]
    pols = unir([[tuple(q) for q in p] for p in pols])
    for pol in pols:
        amb = [a for a in comuns if a['nome'] == u"Corredor" and _dentro(a['ponto'], pol)]
        if amb:
            out.append({'amb': amb[0], 'tipo': 'comum', 'pol': _limpo(pol), 'apto': None, 'moveis': []})
        elif area(pol) > 0.5:
            pav.problemas.append(u"Um pedaço do corredor (%.1f m²) ficou sem acabamento" % area(pol))
    for nome, pol in areas['pecas']:
        amb = [a for a in comuns if a['nome'] == nome and _dentro(a['ponto'], pol)]
        if nome in (u"Antecâmara", u"Escada") and amb:
            out.append({'amb': amb[0], 'tipo': 'comum' if nome == u"Antecâmara" else 'escada',
                        'pol': _limpo(anti_horario(pol)), 'apto': None, 'moveis': []})
    out = [r if r['tipo'] == 'varanda' and r['var']['fora'] else _encostar(pav, cfg, r) for r in out]
    for r in out:
        if r['tipo'] == 'varanda' and not r['var']['fora']:
            _sem_lingua([s for s in out if s['apto'] == r['apto'] and s['tipo'] == 'sala'][0], r, cfg)
    return out


def _sem_lingua(sala, var, cfg):
    """Tira da sala a tira de poucos centímetros que sobra do lado da varanda recuada."""
    (g0, g1), e = var['var']['guarda'][0], cfg['esp_externa']
    u = _unit(g0, g1)
    longe = max(abs(_posicao(p, g0, u)[1]) for p in var['pol'])
    ds = []
    for p, q in _lados(var['pol']):
        w, m = _unit(p, q), abs(_posicao(_em(p, _unit(p, q), _d(p, q) / 2.0), g0, u)[1])
        # a boca e o fundo passam da parede da fachada e da parede da varanda
        ds.append(-e if abs(u[0] * w[1] - u[1] * w[0]) < 0.3 and (m < 0.1 or m > longe - 0.1) else 0.0)
    corte = [s[0] for s in _afastados(var['pol'], ds)[0]]
    resto = recortar([sala['pol']], [corte])
    if resto and area(resto[0]) > 0.9 * area(sala['pol']):
        sala['pol'] = _limpo(resto[0])


# -------------------------------------------------------------------
# Tudo junto
# -------------------------------------------------------------------

class Acabamentos(object):
    def __init__(self):
        self.camadas = []       # {'p', 'q', 'tipo', 'esp', 'z0', 'z1', 'area', 'comp', 'vaos', 'reg'}
        self.pisos = []         # {'pol', 'furos', 'tipo', 'esp', 'topo', 'area', 'reg'}
        self.forros = []        # {'pol', 'tipo', 'esp', 'base', 'area', 'reg'}
        self.regioes = []
        self.extras = {}

    def pecas(self):
        return self.camadas + self.pisos + self.forros

    def somar(self, serve=lambda x: True):
        """Total por tipo: m² ou, no rodapé, metros."""
        r = {}
        for x in self.pecas():
            if serve(x):
                r[x['tipo']] = r.get(x['tipo'], 0.0) + (x['comp'] if x['tipo'] == 'rodape' else x['area'])
        return r


def _vaos_no_lado(pav, cfg, a, u, L):
    """Vãos das paredes que encostam nesse lado: (t0, t1, vão, índice)."""
    out = []
    for k, v in enumerate(pav.vaos):
        if abs(-u[1] * v['n'][0] + u[0] * v['n'][1]) < 0.98:
            continue
        t, n = _posicao(v['c'], a, u)
        e = cfg['esp_' + pav.paredes[v['parede']]['tipo']]
        if abs(n) < e / 2.0 + 0.04 and t + v['larg'] / 2.0 > 0.03 and t - v['larg'] / 2.0 < L - 0.03:
            out.append((t - v['larg'] / 2.0, t + v['larg'] / 2.0, v, k))
    return out


def _ossos_no_caminho(pav, cfg, p, u, L, esp):
    """Trechos da camada que ficariam dentro de um osso paralelo a ela."""
    out = []
    for w in pav.paredes:
        uw = _unit(w['p'], w['q'])
        if abs(u[0] * uw[1] - u[1] * uw[0]) > 0.05:
            continue
        (t0, n0), (t1, n1) = _posicao(w['p'], p, u), _posicao(w['q'], p, u)
        if min(abs(n0), abs(n1)) < (osso(cfg, w['tipo'])[0] + esp) / 2.0 - 0.003:
            t0, t1 = max(0.0, min(t0, t1)), min(L, max(t0, t1))
            if t1 - t0 > 0.003:
                out.append((t0, t1))
    return out


def _menos(iv, cortes):
    out = [iv]
    for c0, c1 in cortes:
        out = [x for a, b in out for x in ((a, min(b, c0)), (max(a, c1), b)) if x[1] - x[0] > NADA]
    return out


def calcular(pav, areas, P, cfg, h_piso, laje):
    """Lista de camadas, pisos, forros e rodapés do pavimento."""
    a = cfg['acab']
    ac = Acabamentos()
    topo = h_piso - laje - espessura_piso(a)                # face de baixo da laje de cima
    ti, te, tp, tc = a['reboco_int'], a['reboco_ext'], a['pintura'], a['ceramica']
    ac.regioes = _regioes(pav, areas, P, cfg)

    def camada(p, q, u, tipo, esp, z0, z1, reg, vaos):
        """vaos: na posição em metros ao longo do trecho."""
        L = _posicao(q, p, u)[0]
        # um osso no mesmo rumo pode entrar um pouco em cada ponta: a camada fica entre eles
        ini, fim = 0.0, L
        for t0, t1 in _ossos_no_caminho(pav, cfg, p, u, L, esp):
            if t0 <= 0.005 and t1 < min(0.25, L):
                ini = max(ini, t1)
            elif t1 >= L - 0.005 and L - t0 < min(0.25, L):
                fim = min(fim, t0)
        L = fim - ini
        if L < NADA:
            return
        p, q = _em(p, u, ini), _em(p, u, fim)
        vaos = [(v[0] - ini, v[1] - ini) + v[2:] for v in vaos]
        x = {'p': p, 'q': q, 'tipo': tipo, 'esp': esp, 'z0': z0, 'z1': z1, 'reg': reg, 'comp': L, 'vaos': []}
        ar = L * (z1 - z0)
        for t0, t1, v, k in vaos:
            w = min(t1, L) - max(t0, 0.0)
            h = min(z1, v['peit'] + v['alt']) - max(z0, v['peit'])
            if w > 0.01 and h > 0.01:
                ar -= w * h
                x['vaos'].append(k)
        x['area'] = ar
        ac.camadas.append(x)

    def em_volta(pol, trechos, reg):
        """trechos: um por lado do contorno, {'camadas': [(tipo, esp, distância pra dentro)], 'z0', 'z1'} ou None."""
        for k in (0, 1):
            ds = [t['camadas'][k][2] if t else 0.0 for t in trechos]
            segs, us = _afastados(pol, ds)
            for (p, q), u, t in zip(segs, us, trechos):
                if t is None:
                    continue
                tipo, esp, _ = t['camadas'][k]
                L = _posicao(q, p, u)[0]
                p0, q0 = _em(p, u, t.get('corta0', 0.0)), _em(q, u, -t.get('corta1', 0.0))
                camada(p0, q0, u, tipo, esp, t['z0'], t['z1'], reg, _vaos_no_lado(pav, cfg, p0, u, L))

    for reg in ac.regioes:
        pol, tipo = reg['pol'], reg['tipo']
        molhado = tipo in ('banho', 'varanda')
        piso0 = -a['desnivel'] if molhado else 0.0
        teto = topo if tipo in ('varanda', 'escada') else a['pe_direito_banho'] if tipo == 'banho' else a['pe_direito']
        reg['teto'] = teto
        # --- paredes
        cozinha = _paredes_cozinha(pol, reg['moveis']) if tipo == 'sala' and a['cozinha'] else []
        pts, trechos = [], []
        for i, (p, q) in enumerate(_lados(pol)):
            u, L = _unit(p, q), _d(p, q)
            ceram = [(t0, t1) for k, t0, t1 in cozinha if k == i]
            cortes = sorted(set([0.0, L] + [t for iv in ceram for t in iv]))
            for t0, t1 in zip(cortes, cortes[1:]):
                if t1 - t0 < 1e-6:
                    continue
                m = (t0 + t1) / 2.0
                if tipo == 'banho' or [1 for c0, c1 in ceram if c0 < m < c1]:
                    cs = [('emboco', ti, -ti / 2.0), ('ceramica_banho' if tipo == 'banho' else 'ceramica_cozinha', tc, tc / 2.0)]
                else:
                    cs = [('reboco', ti, -ti / 2.0),
                          ('pintura_comum' if tipo in ('comum', 'escada') else 'pintura', tp, tp / 2.0)]
                pts.append(_em(p, u, t0))
                trechos.append({'camadas': cs, 'z0': piso0, 'z1': teto})
        if tipo == 'varanda':
            trechos = _trechos_varanda(pts, reg['var'], cfg, piso0, topo)
        if [1 for t in trechos if t]:
            em_volta(pts, trechos, reg)
        # contorno por dentro do acabamento, pra comparar com o ambiente do Revit
        ds = [0.0 if t is None or tipo == 'varanda' else t['camadas'][1][1] for t in trechos]
        reg['area'] = area([s[0] for s in _afastados(pts, ds)[0]])
        reg['perimetro'] = sum(_d(p, q) for p, q in _lados(pol))
        # --- rodapé, só onde tem pintura
        if tipo not in ('banho', 'varanda'):
            er = a['rodape_esp']
            segs, us = _afastados(pts, [tp + er / 2.0 if t['camadas'][1][0].startswith('pintura') else tc for t in trechos])
            for (p, q), u, t in zip(segs, us, trechos):
                if not t['camadas'][1][0].startswith('pintura'):
                    continue
                L = _posicao(q, p, u)[0]
                portas = [(t0, t1) for t0, t1, v, k in _vaos_no_lado(pav, cfg, p, u, L) if v['peit'] < 0.05]
                for t0, t1 in _menos((0.0, L), portas):
                    camada(_em(p, u, t0), _em(p, u, t1), u, 'rodape', er, 0.0, a['rodape_alt'], reg, [])
        # --- pisos
        faixas = []
        for i, t0, t1 in cozinha:
            faixas += _faixa_cozinha(pol, i, t0, t1, a['faixa_cozinha'])
        frio, seco = _separar_piso(pol, faixas)
        furo = [pav.escada['furo']] if tipo == 'escada' and pav.escada else []
        if furo:
            x0, y0, x1, y1 = furo[0]
            seco = [p for p in unir(subtrair(pol, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])) if area(p) > 0.05]
        nome = {'banho': 'piso_banho', 'varanda': 'piso_varanda', 'comum': 'piso_comum', 'escada': 'piso_escada'}.get(tipo, 'piso_seco')
        for p in seco:
            ac.pisos.append({'pol': p, 'tipo': nome, 'esp': a['piso'], 'topo': piso0, 'area': area(p), 'reg': reg})
        for p in frio:
            ac.pisos.append({'pol': p, 'tipo': 'piso_cozinha', 'esp': a['piso'], 'topo': 0.0, 'area': area(p), 'reg': reg})
        ec = a['contrapiso'] - (a['desnivel'] + a['imper'] if molhado else 0.0)
        for p in (seco if furo else [pol]):
            ac.pisos.append({'pol': p, 'tipo': 'contrapiso_molhado' if molhado else 'contrapiso', 'esp': ec,
                             'topo': piso0 - a['piso'], 'area': area(p), 'reg': reg})
            if molhado:
                ac.pisos.append({'pol': p, 'tipo': 'imper', 'esp': a['imper'], 'topo': piso0 - a['piso'] - ec,
                                 'area': area(p), 'reg': reg})
        # --- forros
        if tipo == 'varanda':
            ac.forros.append({'pol': pol, 'tipo': 'pintura_teto', 'esp': tp, 'base': topo - tp, 'area': area(pol), 'reg': reg})
        elif tipo != 'escada':
            ac.forros.append({'pol': pol, 'tipo': 'forro', 'esp': a['forro'], 'base': teto, 'area': area(pol), 'reg': reg})
            ac.forros.append({'pol': pol, 'tipo': 'pintura_forro', 'esp': tp, 'base': teto - tp, 'area': area(pol), 'reg': reg})
        reg['cozinha'] = cozinha

    _fachada(pav, P, cfg, h_piso, laje, topo, em_volta)
    ac.extras = _extras(pav, ac, a, cfg)
    return ac


def _separar_piso(pol, faixas):
    """(piso frio, piso seco). Sobra pequena de piso seco vai pro frio."""
    if not faixas:
        return [], [pol]
    resto = [pol]
    for f in faixas:
        resto = [p for q in resto for p in _tirar(q, f)]
    resto = unir(resto)
    grandes = [p for p in resto if area(p) >= 1.0]
    frio = unir(faixas + [p for p in resto if area(p) < 1.0])
    return [p for p in frio if area(p) > 0.02], grandes


def _tirar(pol, f):
    """pol menos f, que pode não ser convexo: corta em pedaços pelas linhas do f."""
    pedacos = [pol]
    for a, b in _lados(f):
        novo = []
        for p in pedacos:
            d, e = cortar_reta(p, a, b)
            novo += d + e
        pedacos = novo
    return [p for p in pedacos if not _dentro(centro(p), f)]


def _trechos_varanda(pol, v, cfg, z0, z1):
    """Paredes da varanda recuada. Na que sai da torre, a parede de trás é a própria fachada."""
    a = cfg['acab']
    if v['fora']:
        return [None] * len(pol)
    out = []
    g = v['guarda'][0]
    dg = _unit(*g)
    lados = _lados(pol)
    for i, (p, q) in enumerate(lados):
        u = _unit(p, q)
        if abs(_posicao(p, g[0], dg)[1]) < 0.02 and abs(_posicao(q, g[0], dg)[1]) < 0.02:
            out.append(None)
            continue
        # a parede é da fachada ou é de um quarto ou da divisa. O reboco é o de fora nas duas: na segunda
        # ele sai do osso, que está atrás do reboco fino, e avança um pouco mais na varanda
        fach = _parede_da_varanda(v, _em(p, u, _d(p, q) / 2.0, -cfg['esp_externa'] / 2.0), u)
        tp, te, ti = a['pintura'], a['reboco_ext'], a['reboco_int']
        cs = [('reboco_ext', te, -tp - te / 2.0), ('pintura_ext', tp, -tp / 2.0)] if fach else \
            [('reboco_ext', te, te / 2.0 - ti), ('pintura_ext', tp, te - ti + tp / 2.0)]
        out.append({'camadas': cs, 'z0': z0, 'z1': z1})
    # na boca, o reboco da fachada já dá a volta
    for i, t in enumerate(out):
        if t is None:
            for j, k in (((i - 1) % len(out), 'corta1'), ((i + 1) % len(out), 'corta0')):
                if out[j]:
                    out[j][k] = a['reboco_ext'] + a['pintura']
    return out


def _fachada(pav, P, cfg, h_piso, laje, topo, em_volta):
    """Reboco e pintura por fora da torre, do nível de baixo até o de cima.

    Na frente de uma varanda que sai da torre, só da varanda até a laje de cima.
    Na boca de uma varanda recuada, só a testa da laje."""
    a = cfg['acab']
    tp, te = a['pintura'], a['reboco_ext']
    cs = [('reboco_ext', te, tp + te / 2.0), ('pintura_ext', tp, tp / 2.0)]
    base = topo - h_piso
    pts, trechos = [], []
    for p, q in _lados(_limpo(anti_horario(P))):
        u, L = _unit(p, q), _d(p, q)
        iv = []
        for v in pav.varandas:
            pol = _limpo(anti_horario(v['pol']))
            for s, t in _lados(pol):
                (t0, n0), (t1, n1) = _posicao(s, p, u), _posicao(t, p, u)
                if abs(n0) < 0.02 and abs(n1) < 0.02 and max(t0, t1) > 0.02 and min(t0, t1) < L - 0.02:
                    iv.append((max(0.0, min(t0, t1)), min(L, max(t0, t1)), v['fora']))
        cortes = sorted(set([0.0, L] + [t for x in iv for t in x[:2]]))
        for t0, t1 in zip(cortes, cortes[1:]):
            if t1 - t0 < 0.005:
                continue
            m = (t0 + t1) / 2.0
            aqui = [x for x in iv if x[0] < m < x[1]]
            z0, z1 = base, topo
            if aqui and aqui[0][2]:
                z0 = -a['desnivel']
            elif aqui:
                z1 = -a['desnivel']
            pts.append(_em(p, u, t0))
            trechos.append({'camadas': cs, 'z0': z0, 'z1': z1})
    em_volta(pts, trechos, {'amb': None, 'tipo': 'fachada', 'apto': None})


def areas_acabadas(pav):
    """Passa pros ambientes a área por dentro do acabamento, que é a que o Revit mede."""
    for reg in pav.acab.regioes:
        reg['amb']['area'] = reg['area']


def _extras(pav, ac, a, cfg):
    """Itens que só entram na conta, sem modelar."""
    r = {'imper_parede': 0.0, 'soleiras': 0, 'soleiras_m': 0.0, 'peitoris': 0, 'peitoris_m': 0.0}
    for reg in ac.regioes:
        if reg['tipo'] != 'banho':
            continue
        portas = [x for x in pav.vaos if x['classe'] == 'porta' and _dentro(
            (x['c'][0] + x['n'][0] * 0.3, x['c'][1] + x['n'][1] * 0.3), reg['pol'])]
        r['imper_parede'] += (reg['perimetro'] - sum(x['larg'] for x in portas)) * a['imper_sobe']
        r['soleiras'] += len(portas)
        r['soleiras_m'] += sum(x['larg'] for x in portas)
    for v in pav.vaos:
        if v['classe'] == 'correr':
            r['soleiras'] += 1
            r['soleiras_m'] += v['larg']
        elif v['classe'] == 'janela':
            r['peitoris'] += 1
            r['peitoris_m'] += v['larg']
    return r
