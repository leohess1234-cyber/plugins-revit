# -*- coding: utf-8 -*-
"""Layout dos apartamentos do pavimento tipo (Python puro, sem Revit).

Recebe os apartamentos da planta esquemática e devolve, pra cada um:
paredes internas, portas, janelas, varanda e móveis.

Regras adotadas:
- studio: um banheiro com box, pia e vaso, e acesso à varanda;
- 1 e 2 quartos: quarto fechado e sempre com janela pra fachada, sala e
  cozinha juntas, um banheiro, e só a sala abre pra varanda.

Como funciona: pra cada apartamento testa posições dos quartos encostados na
fachada e do banheiro nos cantos. O que sobra é a sala com cozinha, que precisa
ligar a porta de entrada, as portas dos cômodos e a varanda. As melhores
tentativas são mobiliadas de verdade e fica a que coube melhor.

Tudo em metros, nas coordenadas da planta esquemática (x na frente do lote).
"""
from __future__ import division, print_function

import math

import viab_moveis as mv
from viab_geometria import area, anti_horario
from viab_poligono import faixa, em_comum, _dentro, recortar

# ===================================================================
# VALORES ADOTADOS (não vêm de norma, pode mexer aqui)
# ===================================================================
CFG_PADRAO = {
    'esp_externa': 0.20,        # parede da fachada
    'esp_divisa': 0.15,         # entre apartamentos e com o corredor
    'esp_interna': 0.10,        # dentro do apartamento
    'esp_nucleo': 0.20,         # igual à planta esquemática
    'varanda': 1.20,            # profundidade da varanda
    'banheiro': (1.30, 2.30),   # medida interna
    'porta_quarto': 0.80,
    'porta_banho': 0.80,
    'esp_laje': 0.15,           # laje do pavimento
    'acab': None,               # acabamentos da parede cebola (viab_acabamento.py)
}
VARANDA_MIN = 1.00              # mais raso que isso não vira varanda
VARANDA_AREA_MAX = 10.0         # Decreto 2397/2023, arts. 14 e 19: até 10 m² por
                                # unidade não conta no coeficiente nem na taxa
VISTA_MIN = 1.50                # distância da varanda até outra fachada do prédio
JANELA_MIN = 1.20
JANELA_ALT = 1.20
JANELA_PEIT = 1.10
PORTA_VARANDA_ALT = 2.20
PASSAGEM = 0.80                 # circulação que precisa ficar livre
SALA_FRENTE_MIN = 1.50          # frente da sala pra varanda
BOX_PROF = 0.85
C = 0.10                        # malha do cálculo


# -------------------------------------------------------------------
# Malha: cada linha é um número inteiro, um bit por quadradinho
# -------------------------------------------------------------------

class Grade(object):
    def __init__(self, pol):
        self.x0, self.y0 = min(p[0] for p in pol), min(p[1] for p in pol)
        self.nx = int(math.ceil((max(p[0] for p in pol) - self.x0) / C - 0.3))
        self.ny = int(math.ceil((max(p[1] for p in pol) - self.y0) / C - 0.3))
        self.dentro = []
        n = len(pol)
        for j in range(self.ny):
            y = self.y0 + (j + 0.5) * C
            xs = []
            for k in range(n):
                (ax, ay), (bx, by) = pol[k], pol[(k + 1) % n]
                if (ay > y) != (by > y):
                    xs.append(ax + (bx - ax) * (y - ay) / (by - ay))
            xs.sort()
            bits = 0
            for a, b in zip(xs[::2], xs[1::2]):
                bits |= self.linha(a, b)
            self.dentro.append(bits)

    def linha(self, a, b):
        i0 = max(0, int(math.ceil((a - self.x0) / C - 0.5 - 1e-6)))
        i1 = min(self.nx - 1, int(math.floor((b - self.x0) / C - 0.5 + 1e-6)))
        return ((1 << (i1 - i0 + 1)) - 1) << i0 if i1 >= i0 else 0

    def faixa_y(self, a, b):
        j0 = max(0, int(math.ceil((a - self.y0) / C - 0.5 - 1e-6)))
        j1 = min(self.ny - 1, int(math.floor((b - self.y0) / C - 0.5 + 1e-6)))
        return j0, j1

    def cabe(self, m, r):
        """O retângulo está todo dentro da máscara?"""
        if r[0] < self.x0 - 0.05 or r[1] < self.y0 - 0.05 or \
                r[2] > self.x0 + self.nx * C + 0.05 or r[3] > self.y0 + self.ny * C + 0.05:
            return False
        b = self.linha(r[0], r[2])
        j0, j1 = self.faixa_y(r[1], r[3])
        if not b or j1 < j0:
            return False
        for j in range(j0, j1 + 1):
            if m[j] & b != b:
                return False
        return True

    def toca(self, m, r):
        b = self.linha(r[0], r[2])
        j0, j1 = self.faixa_y(r[1], r[3])
        for j in range(j0, j1 + 1):
            if m[j] & b:
                return True
        return False

    def tirar(self, m, r):
        b = ~self.linha(r[0], r[2])
        j0, j1 = self.faixa_y(r[1], r[3])
        m = list(m)
        for j in range(j0, j1 + 1):
            m[j] &= b
        return m

    def conta(self, m, r=None):
        if r is None:
            return sum(bin(b).count('1') for b in m) * C * C
        b = self.linha(r[0], r[2])
        j0, j1 = self.faixa_y(r[1], r[3])
        return sum(bin(m[j] & b).count('1') for j in range(j0, j1 + 1)) * C * C


def _erodir(m, k):
    n = 1
    while n < k:
        s = min(n, k - n)
        m = [b & (b >> s) for b in m]
        n += s
    n, t = 1, len(m)
    while n < k:
        s = min(n, k - n)
        m = [(m[j] & m[j + s]) if j + s < t else 0 for j in range(t)]
        n += s
    return m


def _dilatar(m, k):
    n = 1
    while n < k:
        s = min(n, k - n)
        m = [b | (b << s) for b in m]
        n += s
    n, t = 1, len(m)
    while n < k:
        s = min(n, k - n)
        m = [(m[j] | m[j - s]) if j >= s else m[j] for j in range(t)]
        n += s
    return m


def _trechos(b):
    out = []
    while b:
        t = b & ~(b + (b & -b))
        out.append(t)
        b ^= t
    return out


def _alcance(m, sementes):
    """Parte da máscara ligada às sementes [(linha, bits)]."""
    tr = [_trechos(b) for b in m]
    vis = [0] * len(m)
    fila = []
    for j, b in sementes:
        for t in tr[j]:
            if t & b and not t & vis[j]:
                vis[j] |= t
                fila.append((j, t))
    while fila:
        j, t = fila.pop()
        for k in (j - 1, j + 1):
            if 0 <= k < len(m) and m[k] & t & ~vis[k]:
                for s in tr[k]:
                    if s & t and not s & vis[k]:
                        vis[k] |= s
                        fila.append((k, s))
    return vis


def _exp(r, e):
    return (r[0] - e, r[1] - e, r[2] + e, r[3] + e)


def _separados(a, b, e=0.0):
    return a[2] + e <= b[0] + 1e-6 or b[2] + e <= a[0] + 1e-6 or \
        a[3] + e <= b[1] + 1e-6 or b[3] + e <= a[1] + 1e-6


def _dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


# -------------------------------------------------------------------
# Contorno interno do apartamento
# -------------------------------------------------------------------

def _sobre(a, b, segs):
    """Trechos (t0, t1), em metros a partir de a, onde o lado corre em cima dos segmentos."""
    L = _dist(a, b)
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    out = []
    for p, q in em_comum([a, b], segs):
        t0, t1 = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy, (q[0] - a[0]) * ux + (q[1] - a[1]) * uy
        if t1 > t0:
            out.append((t0, t1))
    return out


def contorno_livre(pol, segs_P, segs_N, cfg):
    """Contorno por dentro das paredes e os lados originais, cada um com o tipo da parede."""
    pol = anti_horario(pol)
    partes = []
    n = len(pol)
    for i in range(n):
        a, b = pol[i], pol[(i + 1) % n]
        L = _dist(a, b)
        if L < 0.01:
            continue
        f, nuc = _sobre(a, b, segs_P), _sobre(a, b, segs_N)
        cortes = sorted(set([0.0, L] + [t for iv in f + nuc for t in iv]))
        cortes = [c for k, c in enumerate(cortes) if k == 0 or c - cortes[k - 1] > 0.03]
        cortes[-1] = L
        for t0, t1 in zip(cortes, cortes[1:]):
            m = (t0 + t1) / 2.0
            tipo = 'divisa'
            if [1 for x, y in f if x < m < y]:
                tipo = 'fachada'
            elif [1 for x, y in nuc if x < m < y]:
                tipo = 'nucleo'
            ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            p, q = (a[0] + ux * t0, a[1] + uy * t0), (a[0] + ux * t1, a[1] + uy * t1)
            if partes and partes[-1]['tipo'] == tipo and abs(partes[-1]['u'][0] * uy - partes[-1]['u'][1] * ux) < 1e-3:
                partes[-1]['q'] = q
            else:
                partes.append({'p': p, 'q': q, 'u': (ux, uy), 'tipo': tipo})
    dist = {'fachada': cfg['esp_externa'], 'divisa': cfg['esp_divisa'] / 2.0, 'nucleo': 0.0}
    pts = []
    for i, s in enumerate(partes):
        r = partes[i - 1]
        dr, ds = dist[r['tipo']], dist[s['tipo']]
        nr, ns = (-r['u'][1], r['u'][0]), (-s['u'][1], s['u'][0])
        cr = r['u'][0] * s['u'][1] - r['u'][1] * s['u'][0]
        v = s['p']
        if abs(cr) < 1e-3:
            pts.append((v[0] + nr[0] * dr, v[1] + nr[1] * dr))
            if abs(dr - ds) > 1e-3:
                pts.append((v[0] + ns[0] * ds, v[1] + ns[1] * ds))
        else:
            a, b = (v[0] + nr[0] * dr, v[1] + nr[1] * dr), (v[0] + ns[0] * ds, v[1] + ns[1] * ds)
            t = ((b[0] - a[0]) * s['u'][1] - (b[1] - a[1]) * s['u'][0]) / cr
            pts.append((a[0] + r['u'][0] * t, a[1] + r['u'][1] * t))
    return pts, partes


class Apto(object):
    """Contorno livre (dentro das paredes), fachadas e porta de um apartamento."""

    def __init__(self, dados, segs_P, segs_N, cfg):
        self.dados, self.cfg = dados, cfg
        pts, partes = contorno_livre(dados['pol'], segs_P, segs_N, cfg)
        self.I = pts
        self.partes = partes
        self.g = Grade(pts)
        self.area_livre = area(pts)
        self.fachadas = []
        for s in partes:
            if s['tipo'] != 'fachada':
                continue
            nx, ny = -s['u'][1], s['u'][0]                       # pra dentro
            e = cfg['esp_externa']
            seg = ((s['p'][0] + nx * e, s['p'][1] + ny * e), (s['q'][0] + nx * e, s['q'][1] + ny * e))
            dentro = em_comum(pts, [seg])
            if not dentro:
                continue
            a, b = max(dentro, key=lambda z: _dist(*z))
            k = 0 if abs(ny) > abs(nx) else 1                    # eixo ao longo da fachada
            sinal = -1 if (ny if k == 0 else nx) > 0 else 1      # lado de fora
            if _dist(a, b) < 1.3:
                continue
            self.fachadas.append({'a': a, 'b': b, 'k': k, 'sinal': sinal, 'n': (-nx, -ny), 'u': s['u'],
                                  's0': min(a[k], b[k]), 's1': max(a[k], b[k])})
        self.entrada = self._entrada(dados['porta'])

    def _entrada(self, porta):
        """Ponto do meio da porta, direção pra dentro e quadrado livre em frente."""
        p, q = porta[0], porta[1]
        m = ((p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0)
        L = _dist(p, q)
        n = (-(q[1] - p[1]) / L, (q[0] - p[0]) / L)
        if not _dentro((m[0] + n[0] * 0.4, m[1] + n[1] * 0.4), self.dados['pol']):
            n = (-n[0], -n[1])
        e = self.cfg['esp_divisa'] / 2.0
        a, b = (p[0] + n[0] * e, p[1] + n[1] * e), (q[0] + n[0] * (e + L), q[1] + n[1] * (e + L))
        return {'p': p, 'q': q, 'm': m, 'n': n, 'larg': L,
                'frente': (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))}


def _linha_fachada(f, s):
    """Posição da face interna da fachada na coordenada s."""
    k = f['k']
    a, b = f['a'], f['b']
    s = min(max(s, f['s0']), f['s1'])
    return a[1 - k] + (b[1 - k] - a[1 - k]) * (s - a[k]) / (b[k] - a[k])


def _ret_fachada(f, s0, s1, d):
    """Retângulo encostado na fachada, de s0 a s1, com profundidade d."""
    base = min(f['sinal'] * _linha_fachada(f, s0), f['sinal'] * _linha_fachada(f, s1))
    c0, c1 = sorted((f['sinal'] * base, f['sinal'] * (base - d)))
    return (s0, c0, s1, c1) if f['k'] == 0 else (c0, s0, c1, s1)


# -------------------------------------------------------------------
# Quarto: testa cama e guarda-roupa num retângulo
# -------------------------------------------------------------------

LADOS = {'S': (0, 1), 'N': (0, -1), 'O': (1, 0), 'L': (-1, 0)}     # parede -> direção da frente


def _encostado(r, lado, t, l, p, folga=0.0):
    """Peça de l x p com as costas na parede, centro em t ao longo dela."""
    if lado == 'S':
        return (t - l / 2, r[1] + folga, t + l / 2, r[1] + folga + p)
    if lado == 'N':
        return (t - l / 2, r[3] - folga - p, t + l / 2, r[3] - folga)
    if lado == 'O':
        return (r[0] + folga, t - l / 2, r[0] + folga + p, t + l / 2)
    return (r[2] - folga - p, t - l / 2, r[2] - folga, t + l / 2)


def _movel(chave, r, lado, larg=None, prof=None):
    """Peça que ocupa o retângulo r, com as costas na parede do lado dado."""
    x, y = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
    if lado == 'S':
        y = r[1]
    elif lado == 'N':
        y = r[3]
    elif lado == 'O':
        x = r[0]
    else:
        x = r[2]
    d = LADOS[lado]
    return {'chave': chave, 'larg': larg, 'prof': prof, 'x': x, 'y': y,
            'ang': (math.degrees(math.atan2(d[1], d[0])) - 90.0) % 360.0, 'ret': r}


def _dentro_ret(a, r, tol=0.011):
    return a[0] >= r[0] - tol and a[1] >= r[1] - tol and a[2] <= r[2] + tol and a[3] <= r[3] + tol


def _frente(r, lado, d):
    """Faixa livre na frente da peça."""
    if lado == 'S':
        return (r[0], r[3], r[2], r[3] + d)
    if lado == 'N':
        return (r[0], r[1] - d, r[2], r[1])
    if lado == 'O':
        return (r[2], r[1], r[2] + d, r[3])
    return (r[0] - d, r[1], r[0], r[3])


_cache_quarto = {}


def mobiliar_quarto(w, d, janela, porta, quem):
    """Quarto com a janela em y = 0, largura w e profundidade d.

    porta: (lado, t) com o meio da porta. quem: 'casal', 'duas' ou 'uma'.
    Devolve (nota, móveis) ou None. A folha abre pra dentro do quarto."""
    chave = (round(w, 2), round(d, 2), janela and (round(janela[0], 1), round(janela[1], 1)),
             porta[0], round(porta[1], 2), quem)
    if chave not in _cache_quarto:
        _cache_quarto[chave] = _mobiliar_quarto(w, d, janela, porta, quem)
    return _cache_quarto[chave]


def _mobiliar_quarto(w, d, janela, porta, quem):
    r = (0.0, 0.0, w, d)
    giro = _encostado(r, porta[0], porta[1], 0.85, 0.85)
    janela_livre = (janela[0], 0.0, janela[1], 0.30) if janela else None
    melhor = None
    c, circ = mv.CRIADO[0], mv.CIRC_QUARTO

    def guarda_roupas(ocup, livres, tamanhos):
        achado = None
        for gl in tamanhos:
            for lado in 'NOL':
                lim = w if lado in 'NS' else d
                for t in (gl / 2, lim - gl / 2):
                    if lim < gl - 0.005:
                        continue
                    g = _encostado(r, lado, t, gl, 0.55)
                    f = _frente(g, lado, circ)
                    if not _dentro_ret(g, r) or not _dentro_ret(f, r, 0.03):
                        continue
                    if [1 for o in ocup if not _separados(g, o) or not _separados(f, o, -0.03)]:
                        continue
                    if [1 for o in livres if not _separados(g, o, -0.02)]:
                        continue
                    if janela_livre and not _separados(g, janela_livre, -0.02):
                        continue
                    n = gl - (0.3 if lado != 'N' and t < lim / 2 else 0.0)
                    if achado is None or n > achado[0]:
                        achado = (n, g, lado, gl)
            if achado:
                break
        return achado

    camas = []
    if quem == 'casal':
        l, p = mv.CAMA_CASAL
        for lado in 'OLN':
            lim, fundo = (w, d) if lado == 'N' else (d, w)
            if fundo < p + circ - 0.011:
                continue
            for cr in (0.50, 0.40):
                pos = [cr + l / 2, lim - cr - l / 2, lim / 2.0]
                if lado == 'N' and janela:
                    pos.append(min(max((janela[0] + janela[1]) / 2.0, pos[0]), pos[1]))
                for t in pos:
                    if t - l / 2 - 0.5 < -0.011 or t + l / 2 + 0.5 > lim + 0.011:
                        continue
                    b = _encostado(r, lado, t, l, p)
                    lat = [_encostado(r, lado, t - l / 2 - 0.25, 0.5, p), _encostado(r, lado, t + l / 2 + 0.25, 0.5, p)]
                    cs = [_encostado(r, lado, t - l / 2 - cr / 2, cr, cr), _encostado(r, lado, t + l / 2 + cr / 2, cr, cr)]
                    camas.append(([(b, 'cama_casal', lado)], lat + [_frente(b, lado, circ)], cs, cr))
    elif quem == 'duas':
        l, p = mv.CAMA_SOLTEIRO
        for lado in 'OLN':
            lim, fundo = (w, d) if lado == 'N' else (d, w)
            if fundo < p + circ - 0.011 or lim < 2 * l + mv.CIRC_CAMAS - 0.011:
                continue
            for t in (l / 2, lim - l / 2 - mv.CIRC_CAMAS - l):
                a = _encostado(r, lado, t, l, p)
                b = _encostado(r, lado, t + l + mv.CIRC_CAMAS, l, p)
                m = _encostado(r, lado, t + l / 2 + mv.CIRC_CAMAS / 2, mv.CIRC_CAMAS, p)
                cc = _encostado(r, lado, t + l / 2 + mv.CIRC_CAMAS / 2, c, c)
                camas.append(([(a, 'cama_solteiro', lado), (b, 'cama_solteiro', lado)], [m], [cc], c))
    else:
        l, p = mv.CAMA_CASAL if quem == 'encostada' else mv.CAMA_SOLTEIRO
        nome = 'cama_casal' if quem == 'encostada' else 'cama_solteiro'
        for lado in 'OLN':
            lim, fundo = (w, d) if lado == 'N' else (d, w)
            if fundo < p - 0.011:
                continue
            for t, s in ((l / 2, 1), (lim - l / 2, -1)):
                b = _encostado(r, lado, t, l, p)
                m = _encostado(r, lado, t + s * (l / 2 + 0.25), 0.5, p)
                cc = _encostado(r, lado, t + s * (l / 2 + c / 2), c, c)
                if fundo >= p + circ - 0.011:
                    camas.append(([(b, nome, lado)], [m, _frente(b, lado, circ)], [cc], c))
                camas.append(([(b, nome, lado)], [m], [cc], c))     # sem passagem no pé da cama: perde pontos
    tamanhos = {'casal': (2.4, 2.0, 1.6), 'duas': (2.0, 1.5), 'uma': (1.8, 1.5, 1.2),
                'encostada': (2.0, 1.6)}[quem]
    for bs, livres, cs, cr in camas:
        rets = [b[0] for b in bs]
        if [1 for b in rets if not _dentro_ret(b, r) or not _separados(b, giro, -0.02)]:
            continue
        if [1 for f in livres if not _dentro_ret(f, r, 0.03)]:
            continue
        g = guarda_roupas(rets, livres, tamanhos)
        if not g:
            continue
        nota = 3.0 + 0.5 * g[3]
        moveis = [_movel(k, b, lado) for b, k, lado in bs]
        moveis.append(_movel('guarda_roupa', g[1], g[2], g[3], 0.55))
        if not _separados(g[1], giro, -0.02):
            continue
        n = 0
        for x in cs:
            if _dentro_ret(x, r) and _separados(x, g[1], -0.02) and _separados(x, giro, -0.02):
                moveis.append(_movel('criado' if cr > 0.45 else 'criado_pequeno', x, bs[0][2]))
                n += 1
        if n == 0:
            continue
        nota += 0.4 * n / len(cs)
        if quem in ('uma', 'encostada') and len(livres) == 1:
            nota -= 0.3
        if janela and bs[0][2] in 'OL' and rets[0][1] < 0.3:
            nota -= 0.2                                          # cama colada na janela
        if melhor is None or nota > melhor[0]:
            melhor = (nota, moveis)
    return melhor


def _girar_quarto(moveis, f, r):
    """Leva os móveis do quarto (janela em y = 0) pro lugar no apartamento."""
    out = []
    for m in moveis:
        a, b, c, d = m['ret']
        if f['k'] == 0 and f['sinal'] < 0:
            g = lambda x, y: (r[0] + x, r[1] + y)
            rot = 0.0
        elif f['k'] == 0:
            g = lambda x, y: (r[2] - x, r[3] - y)
            rot = 180.0
        elif f['sinal'] < 0:
            g = lambda x, y: (r[0] + y, r[3] - x)
            rot = -90.0
        else:
            g = lambda x, y: (r[2] - y, r[1] + x)
            rot = 90.0
        x, y = g(m['x'], m['y'])
        p, q = g(a, b), g(c, d)
        out.append(dict(m, x=x, y=y, ang=(m['ang'] + rot) % 360.0,
                        ret=(min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))))
    return out


def _porta_no_quarto(f, r, lado, t):
    """Porta do lado do mundo (S, N, O, L) nas coordenadas do quarto."""
    if f['k'] == 0 and f['sinal'] < 0:
        return lado, t - (r[0] if lado in 'SN' else r[1])
    if f['k'] == 0:
        return {'S': 'N', 'N': 'S', 'O': 'L', 'L': 'O'}[lado], (r[2] if lado in 'SN' else r[3]) - t
    if f['sinal'] < 0:       # x do quarto = r3 - y; y do quarto = x - r0
        return {'O': 'S', 'L': 'N', 'N': 'O', 'S': 'L'}[lado], (r[3] - t) if lado in 'OL' else t - r[0]
    return {'L': 'S', 'O': 'N', 'S': 'O', 'N': 'L'}[lado], (t - r[1]) if lado in 'OL' else r[2] - t


# -------------------------------------------------------------------
# Banheiro: box no fundo, vaso no meio e pia perto da porta
# -------------------------------------------------------------------

def _banheiros(r):
    """Jeitos de montar o banheiro no retângulo: (móveis, porta(lado, t), folha pra que lado)."""
    out = []
    w, h = r[2] - r[0], r[3] - r[1]
    if w >= h:
        ls, fins, paredes = 'x', ('L', 'O'), ('S', 'N')
        comp, larg = w, h
    else:
        ls, fins, paredes = 'y', ('N', 'S'), ('O', 'L')
        comp, larg = h, w
    folga = max(0.0, comp - BOX_PROF - 0.65 - 0.60)
    for fim in fins:
        alto = fim in 'LN'                         # box no lado maior da coordenada
        ini, topo = (r[0], r[2]) if ls == 'x' else (r[1], r[3])
        pos = (lambda t: ini + t) if alto else (lambda t: topo - t)
        meio = (r[1] + r[3]) / 2.0 if ls == 'x' else (r[0] + r[2]) / 2.0
        for lado in paredes:                       # parede da pia e do vaso
            tp = pos(folga / 2 + 0.30)
            tv = pos(folga + 0.60 + 0.325)
            pecas = [_movel('lavatorio', _encostado(r, lado, tp, 0.60, 0.45), lado),
                     _movel('vaso', _encostado(r, lado, tv, 0.38, 0.68), lado),
                     _movel('box', _encostado(r, fim, meio, larg, BOX_PROF), fim, larg, BOX_PROF)]
            oposto = {'S': 'N', 'N': 'S', 'O': 'L', 'L': 'O'}
            lo = oposto[lado]
            # porta na ponta, longe da pia
            borda = {'S': r[1], 'N': r[3], 'O': r[0], 'L': r[2]}[lo]
            sent = 1 if lo in 'SO' else -1
            out.append((pecas, (oposto[fim], borda + sent * 0.45), 'curta'))
            # porta na lateral, de frente pra pia
            out.append((pecas, (lo, pos(0.45)), 'longa'))
    return out


# -------------------------------------------------------------------
# Tentativas de quartos e banheiro
# -------------------------------------------------------------------

def _ajustar(ap, r):
    """Desloca o retângulo uns centímetros pra não entrar em parede torta."""
    n = len(ap.I)
    ent = [0.0] * 4
    for i in range(n):
        a, b = ap.I[i], ap.I[(i + 1) % n]
        k = 0 if abs(a[0] - b[0]) < abs(a[1] - b[1]) else 1      # parede em x = c ou y = c
        t0, t1 = sorted((a[1 - k], b[1 - k]))
        u, v = max(t0, r[1 - k]), min(t1, r[3 - k])
        if v - u < 0.02:
            continue
        for t in (u, v):
            c = a[k] + (b[k] - a[k]) * (t - a[1 - k]) / (b[1 - k] - a[1 - k])
            if r[k] < c < r[k] + 0.17:
                ent[k] = max(ent[k], c - r[k])
            if r[k + 2] - 0.17 < c < r[k + 2]:
                ent[k + 2] = max(ent[k + 2], r[k + 2] - c)
    out = list(r)
    for k in (0, 1):
        if ent[k] and ent[k + 2]:
            out[k] += ent[k]
            out[k + 2] -= ent[k + 2]
        elif ent[k] or ent[k + 2]:
            out[k] += ent[k] - ent[k + 2]
            out[k + 2] += ent[k] - ent[k + 2]
    return tuple(out)


def _cand_quarto(ap, tams, fixos=()):
    """Retângulos de quarto encostados na fachada: [(ret, fachada)]."""
    e = ap.cfg['esp_interna']
    out, vistos = [], set()
    for f in ap.fachadas:
        for w, d in tams:
            pos = [f['s0'], f['s1'] - w, f['s1'] - 1.45, f['s0'] + 1.45 - w]
            for r in fixos:
                a, b = (r[0], r[2]) if f['k'] == 0 else (r[1], r[3])
                pos += [b + e, a - e - w]
            for s in pos:
                if min(s + w, f['s1']) - max(s, f['s0']) < 1.40:
                    continue
                q = _ajustar(ap, _ret_fachada(f, s, s + w, d))
                c = tuple([int(round(v * 20)) for v in q])
                if c in vistos:
                    continue
                vistos.add(c)
                if [1 for r in fixos if not _separados(q, r, e - 0.01)]:
                    continue
                if not ap.g.cabe(ap.g.dentro, _exp(q, -0.04)):
                    continue
                if not _separados(_exp(q, e), ap.entrada['frente'], -0.05):     # na frente da porta de entrada
                    continue
                out.append((q, f))
    return out


def _linhas(ap, rets):
    """Coordenadas onde dá pra encostar uma parede: (começos x, fins x, começos y, fins y)."""
    e = ap.cfg['esp_interna']
    xa, xb, ya, yb = [], [], [], []
    n = len(ap.I)
    for i in range(n):
        a, b = ap.I[i], ap.I[(i + 1) % n]
        if _dist(a, b) < 0.25:
            continue
        if abs(a[0] - b[0]) < abs(a[1] - b[1]):
            if a[1] > b[1]:
                xa.append(max(a[0], b[0]))              # parede do lado oeste
            else:
                xb.append(min(a[0], b[0]))
        else:
            if a[0] < b[0]:
                ya.append(max(a[1], b[1]))
            else:
                yb.append(min(a[1], b[1]))
    for r in rets:
        xa.append(r[2] + e)
        xb.append(r[0] - e)
        ya.append(r[3] + e)
        yb.append(r[1] - e)
        xa.append(r[0])
        xb.append(r[2])
        ya.append(r[1])
        yb.append(r[3])
    return [sorted(set(round(v, 3) for v in l)) for l in (xa, xb, ya, yb)]


def _cand_banho(ap, rets, medidas):
    e = ap.cfg['esp_interna']
    xa, xb, ya, yb = _linhas(ap, rets)
    vistos, out = set(), []
    for bw, bl in medidas:
        for w, h in ((bw, bl), (bl, bw)):
            for x in xa + [v - w for v in xb]:
                for y in ya + [v - h for v in yb]:
                    k = (round(x, 2), round(y, 2), w, h)
                    if k in vistos:
                        continue
                    vistos.add(k)
                    r = _ajustar(ap, (x, y, x + w, y + h))
                    if [1 for q in rets if not _separados(r, q, e - 0.01)]:
                        continue
                    if not _separados(_exp(r, e), ap.entrada['frente'], -0.05):
                        continue
                    if ap.g.cabe(ap.g.dentro, _exp(r, -0.04)):
                        out.append(r)
    return out


def _sementes(g, m, r, k):
    """Posições do quadrado de k casas que ficam dentro do retângulo r."""
    j0, j1 = g.faixa_y(r[1] - 0.05, r[3] + 0.05)
    b = g.linha(r[0] - 0.05, r[2] - (k - 1) * C + 0.05)
    return [(j, b) for j in range(j0, max(j0, j1 - k + 1) + 1) if j < len(m) and m[j] & b]


def _frente_social(ap, m, f, prof=0.6):
    """Maior trecho da fachada f que a sala alcança: (s0, s1)."""
    g, k = ap.g, f['k']
    if prof not in f.setdefault('casas', {}):
        n = int(round((f['s1'] - f['s0']) / C))
        f['casas'][prof] = []
        for i in range(n):
            s = f['s0'] + (i + 0.5) * C
            q = _ret_fachada(f, s - 0.04, s + 0.04, prof)
            q = (s - 0.05, q[1] + 0.04, s + 0.05, q[3] - 0.04) if k == 0 else (q[0] + 0.04, s - 0.05, q[2] - 0.04, s + 0.05)
            j0, j1 = g.faixa_y(q[1], q[3])
            f['casas'][prof].append((g.linha(q[0], q[2]), j0, j1))
    casas = f['casas'][prof]
    n = len(casas)
    melhor, ini = None, None
    for i in range(n + 1):
        ok = False
        if i < n:
            b, j0, j1 = casas[i]
            ok = b != 0
            for j in range(j0, j1 + 1):
                if m[j] & b != b:
                    ok = False
                    break
        if ok and ini is None:
            ini = i
        if not ok and ini is not None:
            if melhor is None or i - ini > melhor[1] - melhor[0]:
                melhor = (ini, i)
            ini = None
    if melhor is None:
        return None
    return f['s0'] + melhor[0] * C, min(f['s1'], f['s0'] + melhor[1] * C)


def _portas_possiveis(ap, r, alc, larg, fach=None):
    """Portas que ligam o cômodo à sala: [(lado, t)]."""
    e = ap.cfg['esp_interna']
    g, out = ap.g, []
    for lado in 'SNOL':
        if fach and lado == ({(0, -1): 'S', (0, 1): 'N', (1, -1): 'O', (1, 1): 'L'}[(fach['k'], fach['sinal'])]):
            continue
        a, b = (r[0], r[2]) if lado in 'SN' else (r[1], r[3])
        v = larg + 0.10
        n = int((b - a - v) / C + 1e-6)
        ts = [a + v / 2 + i * C for i in range(n + 1)] + [b - v / 2]
        for t in ts:
            m = larg / 2 + 0.05                          # com a guarnição
            if lado == 'S':
                z = (t - m, r[1] - e - 0.80, t + m, r[1] - e)
            elif lado == 'N':
                z = (t - m, r[3] + e, t + m, r[3] + e + 0.80)
            elif lado == 'O':
                z = (r[0] - e - 0.80, t - m, r[0] - e, t + m)
            else:
                z = (r[2] + e, t - m, r[2] + e + 0.80, t + m)
            if g.cabe(alc, _exp(z, -0.03)):
                out.append((lado, t, z))
    return out


# -------------------------------------------------------------------
# Varanda
# -------------------------------------------------------------------

def _varanda_max(f, prof):
    """Comprimento que dá os 10 m², medido no eixo da planta (a fachada pode ser torta)."""
    return VARANDA_AREA_MAX / prof * abs(f['b'][f['k']] - f['a'][f['k']]) / _dist(f['a'], f['b'])


def _varanda_fora(ap, f, s0, s1, prof, ctx):
    """Varanda em balanço no trecho da fachada, ou None se não couber.

    Encurta o trecho até ficar dentro do limite do lote e longe das outras
    fachadas do prédio (canto reentrante)."""
    k = f['k']
    e = ap.cfg['esp_externa']

    def ponto(s, fora):
        t = (s - f['a'][k]) / (f['b'][k] - f['a'][k])
        x = f['a'][0] + (f['b'][0] - f['a'][0]) * t + f['n'][0] * (e + fora)
        y = f['a'][1] + (f['b'][1] - f['a'][1]) * t + f['n'][1] * (e + fora)
        return (x, y)

    guarda = f.setdefault('livres', {})

    def livre(s):
        c = (int(round(s * 100)), prof)
        if c not in guarda:
            guarda[c] = _livre(s)
        return guarda[c]

    def _livre(s):
        p = ponto(s, prof - 0.01)
        if ctx['limite'] and not _dentro(p, ctx['limite']):
            return False
        for a, b in ctx['lados_P']:
            L = _dist(a, b)
            ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            if abs(ux * f['u'][0] + uy * f['u'][1]) > 0.7:
                continue
            t = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
            dd = (p[0] - a[0]) * uy - (p[1] - a[1]) * ux        # positivo do lado de fora
            if 0 < t < L and 0 < dd < VISTA_MIN:
                return False
        return True
    n = max(1, int(round((s1 - s0) / C)))
    ss = [s0 + (s1 - s0) * i / n for i in range(n + 1)]
    melhor, ini = None, None
    for i, s in enumerate(ss + [None]):
        ok = s is not None and livre(s)
        if ok and ini is None:
            ini = i
        if not ok and ini is not None:
            if melhor is None or i - 1 - ini > melhor[1] - melhor[0]:
                melhor = (ini, i - 1)
            ini = None
    if melhor is None:
        return None
    s0, s1 = ss[melhor[0]], ss[melhor[1]]
    s1 = min(s1, s0 + _varanda_max(f, prof))
    if s1 - s0 < SALA_FRENTE_MIN - 0.05:
        return None
    a, b, c, d = ponto(s0, 0.0), ponto(s1, 0.0), ponto(s1, prof), ponto(s0, prof)
    return {'fora': True, 's0': s0, 's1': s1, 'pol': anti_horario([a, b, c, d]), 'guarda': [(a, d), (d, c), (c, b)],
            'prof': prof}


def profundidade_fora(ap, f, ctx, desejada):
    """Quanto a varanda pode avançar pra fora nesse lado (0 = nada)."""
    if ctx['limite'] is None:
        return 0.0
    m = (f['s0'] + f['s1']) / 2.0
    for p in (desejada, 1.10, VARANDA_MIN):
        if p <= desejada + 1e-6:
            v = _varanda_fora(ap, f, f['s0'], f['s1'], p, ctx)
            if v:
                return p
    return 0.0


# -------------------------------------------------------------------
# Sala e cozinha
# -------------------------------------------------------------------

COZINHAS = [('geladeira', 'pia', 'fogao', 'maquina', 'tanque'), ('geladeira', 'pia', 'fogao', 'maquina'),
            ('geladeira', 'pia', 'fogao'), ('pia', 'fogao', 'maquina'), ('pia', 'fogao')]


def _transposta(m, nx):
    out = []
    for i in range(nx):
        b, v = 1 << i, 0
        for j, r in enumerate(m):
            if r & b:
                v |= 1 << j
        out.append(v)
    return out


def _paredes_livres(g, R):
    """Trechos de parede em volta da sala: (lado, coordenada, t0, t1)."""
    out = []
    n = len(R)
    for j in range(n):
        for lado, viz in (('S', R[j - 1] if j else 0), ('N', R[j + 1] if j + 1 < n else 0)):
            for t in _trechos(R[j] & ~viz):
                i0, k = (t & -t).bit_length() - 1, bin(t).count('1')
                if k >= 5:
                    out.append((lado, g.y0 + (j + (0 if lado == 'S' else 1)) * C, g.x0 + i0 * C, g.x0 + (i0 + k) * C))
    T = _transposta(R, g.nx)
    for i in range(g.nx):
        for lado, viz in (('O', T[i - 1] if i else 0), ('L', T[i + 1] if i + 1 < g.nx else 0)):
            for t in _trechos(T[i] & ~viz):
                j0, k = (t & -t).bit_length() - 1, bin(t).count('1')
                if k >= 5:
                    out.append((lado, g.x0 + (i + (0 if lado == 'O' else 1)) * C, g.y0 + j0 * C, g.y0 + (j0 + k) * C))
    return out


def _pos_parede(p, t, l, prof):
    lado, c = p[0], p[1]
    return _encostado((c, c, c, c), lado, t, l, prof)


def _ate_parede(p, d, lados, limite=0.30):
    """Distância de p até a primeira parede na direção d (eixo x ou y)."""
    melhor = limite
    k = 0 if d[0] else 1
    s = d[k]
    for a, b in lados:
        u, v = a[1 - k] - p[1 - k], b[1 - k] - p[1 - k]
        if (u > 0) == (v > 0):
            continue
        c = a[k] + (b[k] - a[k]) * (-u) / (v - u)
        t = (c - p[k]) * s
        if -0.06 < t < melhor:
            melhor = t
    return melhor


def _refinar(paredes, lados):
    """Leva os trechos da malha pra posição exata das paredes (mesmo as tortas)."""
    out = []
    for lado, c, t0, t1 in paredes:
        k = 1 if lado in 'SN' else 0
        s = -1 if lado in 'SO' else 1

        def pt(t, dentro):
            return (t, c - s * dentro) if k == 1 else (c - s * dentro, t)
        d = (0, s) if k == 1 else (s, 0)
        ds = [_ate_parede(pt(t, 0.05), d, lados) for t in (t0 + 0.05, (t0 + t1) / 2.0, t1 - 0.05)]
        ds = [x for x in ds if x < 0.29]
        c2 = c + s * (min(ds) - 0.05) if ds else c
        pontas = []
        for t, q in ((t0, -1), (t1, 1)):
            e = (q, 0) if k == 1 else (0, q)
            ps = [_ate_parede(pt(t - q * 0.05, f), e, lados) for f in (0.10, 0.45)]
            ps = [x for x in ps if x < 0.29]
            pontas.append(t + q * (min(ps) - 0.05) if ps else t)
        out.append((lado, c2, pontas[0], pontas[1]))
    return out


class Sala(object):
    def __init__(self, ap, R, portas, var, social, rets):
        self.ap, self.g, self.R = ap, ap.g, R
        lados = [(ap.I[i], ap.I[(i + 1) % len(ap.I)]) for i in range(len(ap.I))]
        for r in rets:
            q = [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]
            lados += [(q[i], q[(i + 1) % 4]) for i in range(4)]
        self.paredes = _refinar(_paredes_livres(ap.g, R), lados)
        self.moveis, self.pecas, self.livres = [], [], []
        # faixas que ninguém ocupa: portas e saída da varanda
        self.reserva = [ap.entrada['frente']] + [p[2] for p in portas] + [var['frente']]
        self.pontos = [p[2] for p in portas] + [var['frente']]
        self.var, self.social = var, social

    def livre(self, r, tol=0.03):
        q = _exp(r, -tol)
        return self.g.cabe(self.R, q) and not [1 for o in self.pecas if not _separados(q, o)]

    def cabe_peca(self, r, frente):
        if not self.livre(r):
            return False
        if [1 for z in self.reserva + self.livres if not _separados(r, z, -0.02)]:
            return False
        return frente is None or self.livre(frente, 0.05)

    def passa(self, novas, pontos=()):
        """Depois de colocar as peças, ainda dá pra chegar em tudo?"""
        m = self.R
        for o in self.pecas + novas:
            m = self.g.tirar(m, _exp(o, -0.03))
        k = 6
        E = _erodir(m, k)
        s = _sementes(self.g, E, self.ap.entrada['frente'], k)
        if not s:
            return False
        A = _alcance(E, s)
        for z in self.pontos + list(pontos):
            j0, j1 = self.g.faixa_y(z[1] - 0.35, z[3])
            b = self.g.linha(z[0] - 0.35, z[2])
            if not [1 for j in range(j0, j1 + 1) if A[j] & b]:
                return False
        return True

    def por(self, moveis, rets, livres):
        self.moveis += moveis
        self.pecas += rets
        self.livres += livres

    def melhor(self, cands, limite=25):
        """Primeira candidata, da melhor pra pior, que não fecha a passagem."""
        cands.sort(key=lambda c: -c[0])
        for c in cands[:limite]:
            if self.passa(c[2], c[3]):
                self.por(c[1], c[2], c[3])
                return c
        return None

    def d_fachada(self, r):
        f = self.social
        k = 1 - f['k']
        return abs((r[k] + r[k + 2]) / 2.0 - _linha_fachada(f, (r[1 - k] + r[3 - k]) / 2.0))

    def cozinha(self, banho):
        bx, by = (banho[0] + banho[2]) / 2.0, (banho[1] + banho[3]) / 2.0
        for i, mods in enumerate(COZINHAS):
            larg = [mv.tamanho(m)[0] for m in mods]
            L = sum(larg)
            cands = []
            for p in self.paredes:
                if p[3] - p[2] < L - 0.03 or self._na_varanda(p):
                    continue
                n = int((p[3] - p[2] - L) / 0.2 + 1e-6)
                for t in [p[2] + L / 2 + a * 0.2 for a in range(n + 1)] + [p[3] - L / 2]:
                    r = _pos_parede(p, t, L, 0.62)
                    f = _frente(r, p[0], mv.CIRC_COZINHA)
                    if not self.cabe_peca(r, f):
                        continue
                    cx, cy = (r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0
                    dist = abs(cx - bx) + abs(cy - by)
                    nota = 0.45 * self.d_fachada(r) - 0.15 * dist
                    # encostada numa ponta da parede
                    if t - L / 2 - p[2] < 0.12 or p[3] - t - L / 2 < 0.12:
                        nota += 0.3
                    for inv in (False, True):
                        ms, a = [], t - L / 2
                        seq = list(zip(mods, larg))
                        if inv:
                            seq.reverse()
                        for m, w in seq:
                            pr = mv.tamanho(m)[1]
                            ms.append(_movel(m, _pos_parede(p, a + w / 2, w, pr), p[0]))
                            a += w
                        g0 = ms[0 if not inv else -1]
                        extra = 0.05 * self.d_fachada(g0['ret'])
                        cands.append((nota + extra, ms, [r], [f]))
            c = self.melhor(cands)
            if c:
                if 'geladeira' not in mods:
                    self._geladeira(c[2][0])
                return i
        return None

    def _geladeira(self, perto):
        cands = []
        for p in self.paredes:
            if self._na_varanda(p):
                continue
            n = int((p[3] - p[2] - 0.7) / 0.1 + 1e-6)
            for a in range(n + 1):
                r = _pos_parede(p, p[2] + 0.35 + a * 0.1, 0.70, 0.70)
                f = _frente(r, p[0], mv.CIRC_COZINHA)
                if self.cabe_peca(r, f):
                    d = abs(r[0] + r[2] - perto[0] - perto[2]) / 2 + abs(r[1] + r[3] - perto[1] - perto[3]) / 2
                    cands.append((-d, [_movel('geladeira', r, p[0])], [r], [f]))
        return self.melhor(cands)

    def _na_varanda(self, p):
        f = self.social
        lado = {(0, -1): 'S', (0, 1): 'N', (1, -1): 'O', (1, 1): 'L'}[(f['k'], f['sinal'])]
        return p[0] == lado and abs(p[1] - _linha_fachada(f, (p[2] + p[3]) / 2.0)) < 0.3

    def cama(self):
        """Studio: cama de casal perto da fachada, com guarda-roupa."""
        l, pr = mv.CAMA_CASAL
        cands = []
        for p in self.paredes:
            if self._na_varanda(p) or p[3] - p[2] < l:
                continue
            n = int((p[3] - p[2] - l) / 0.1 + 1e-6)
            for a in range(n + 1):
                t = p[2] + l / 2 + a * 0.1
                r = _pos_parede(p, t, l, pr)
                f = _frente(r, p[0], 0.60)
                if not self.cabe_peca(r, f):
                    continue
                for lados in ((-1, 1), (1,), (-1,)):
                    lat = [_pos_parede(p, t + s * (l / 2 + 0.25), 0.5, pr) for s in lados]
                    if [1 for z in lat if not self.livre(z, 0.05)]:
                        continue
                    cr = [_pos_parede(p, t + s * (l / 2 + 0.25), 0.5, 0.5) for s in lados]
                    cr = [z for z in cr if self.cabe_peca(z, None)]
                    if not cr:
                        continue
                    nota = -0.6 * self.d_fachada(r) + 0.5 * len(lados)
                    ms = [_movel('cama_casal', r, p[0])] + [_movel('criado', z, p[0]) for z in cr]
                    cands.append((nota, ms, [r] + cr, lat))
                    break
        return self.melhor(cands, 40)

    def guarda_roupa(self):
        for gl in (2.0, 1.6):
            cands = []
            for p in self.paredes:
                if self._na_varanda(p):
                    continue
                n = int((p[3] - p[2] - gl) / 0.1 + 1e-6)
                for a in range(n + 1):
                    t = p[2] + gl / 2 + a * 0.1
                    r = _pos_parede(p, t, gl, 0.55)
                    f = _frente(r, p[0], mv.CIRC_QUARTO)
                    if self.cabe_peca(r, f):
                        ponta = min(t - gl / 2 - p[2], p[3] - t - gl / 2) < 0.12
                        cands.append((0.1 * self.d_fachada(r) + (0.3 if ponta else 0.0),
                                      [_movel('guarda_roupa', r, p[0], gl, 0.55)], [r], [f]))
            c = self.melhor(cands)
            if c:
                return c
        return None

    def estar(self, soltos=('sofa3', 'sofa2')):
        """Sofá de frente pra TV."""
        inverso = {'S': 'N', 'N': 'S', 'O': 'L', 'L': 'O'}
        for ch in soltos:
            l, pr = mv.tamanho(ch)
            tl, tp = mv.tamanho('tv')
            cands = []
            for p in self.paredes:
                if self._na_varanda(p) or p[3] - p[2] < l - 0.03:
                    continue
                n = int((p[3] - p[2] - l) / 0.2 + 1e-6)
                for t in [p[2] + l / 2 + a * 0.2 for a in range(n + 1)] + [p[3] - l / 2]:
                    r = _pos_parede(p, t, l, pr)
                    f = _frente(r, p[0], 0.6)
                    if not self.cabe_peca(r, f):
                        continue
                    for q in self.paredes:
                        if q[0] != inverso[p[0]] or self._na_varanda(q):
                            continue
                        vao = abs(q[1] - p[1]) - pr - tp
                        if not 1.2 <= vao <= 3.4 or (q[1] - p[1]) * (1 if p[0] in 'SO' else -1) < 0:
                            continue
                        tt = min(max(t, q[2] + tl / 2), q[3] - tl / 2)
                        if abs(tt - t) > 0.5 or q[3] - q[2] < tl:
                            continue
                        z = _pos_parede(q, tt, tl, tp)
                        meio = _frente(z, q[0], vao)
                        if not self.cabe_peca(z, None) or not self.livre(meio, 0.05):
                            continue
                        nota = 1.0 - 0.25 * self.d_fachada(r) - 0.2 * abs(tt - t) - 0.15 * abs(vao - 1.8)
                        cands.append((nota, [_movel(ch, r, p[0]), _movel('tv', z, q[0])], [r, z],
                                      [f, _frente(z, q[0], 0.5)]))
            c = self.melhor(cands, 40)
            if c:
                return ch
        return None

    def bancada(self):
        """Apoio de refeição pra duas pessoas, quando a mesa não cabe."""
        l, pr = mv.tamanho('bancada')
        cands = []
        for p in self.paredes:
            if self._na_varanda(p) or p[3] - p[2] < l:
                continue
            n = int((p[3] - p[2] - l) / 0.1 + 1e-6)
            for a in range(n + 1):
                r = _pos_parede(p, p[2] + l / 2 + a * 0.1, l, pr)
                f = _frente(r, p[0], mv.CIRC_SALA)
                if self.cabe_peca(r, None) and self.livre(f, 0.05):
                    cands.append((0.1 * self.d_fachada(r), [_movel('bancada', r, p[0])], [r], []))
        return self.melhor(cands, 40)

    def mesa(self, quais=('mesa4', 'mesa2')):
        for ch in quais:
            l, pr = mv.tamanho(ch)
            folga = 0.35                      # cadeira puxada (0,75 m da borda da mesa)
            cands = []
            for p in self.paredes:
                if self._na_varanda(p) or p[3] - p[2] < l:
                    continue
                n = int((p[3] - p[2] - l) / 0.1 + 1e-6)
                for a in range(n + 1):
                    t = p[2] + l / 2 + a * 0.1
                    r = _pos_parede(p, t, l, pr)
                    if not self.cabe_peca(r, None):
                        continue
                    lados = [z for z in (_pos_parede(p, t - l / 2 - folga / 2, folga, pr),
                                         _pos_parede(p, t + l / 2 + folga / 2, folga, pr)) if self.livre(z, 0.05)]
                    if len(lados) < 2:
                        continue
                    nota = -0.1 * self.d_fachada(r)
                    cands.append((nota, [_movel(ch, r, p[0])], [r], lados))
            c = self.melhor(cands)
            if c:
                return ch
        return None


# -------------------------------------------------------------------
# Montagem de um apartamento
# -------------------------------------------------------------------

TAM_CASAL = [(2.40, 3.00), (2.40, 3.40), (2.60, 3.00), (2.60, 3.30), (2.80, 3.00), (3.00, 3.00), (3.00, 3.40),
             (3.00, 2.60), (3.30, 2.60), (3.30, 3.00)]
TAM_DUAS = [(2.40, 3.25), (2.25, 2.95), (2.40, 3.00), (2.60, 3.25), (2.80, 2.95), (3.25, 2.40), (3.25, 2.80)]
TAM_ENCOSTADA = [(2.10, 3.10), (2.10, 3.40), (2.20, 3.10)]       # só quando a fachada é curta demais
TAM_UMA = [(2.00, 2.60), (2.20, 2.60), (2.40, 2.40), (2.60, 2.20), (2.00, 3.00)]
ALVO_CASAL, ALVO_DUAS = 9.0, 8.0


def _avaliar(ap, quartos, banho, ctx):
    """Confere se a sala liga tudo e dá uma nota, uma tentativa por fachada."""
    g, e = ap.g, ap.cfg['esp_interna']
    R = g.dentro
    for r, f, q in quartos:
        R = g.tirar(R, _exp(r, e))
    if banho:
        R = g.tirar(R, _exp(banho, e))
    k = int(round(PASSAGEM / C))
    E = _erodir(R, k)
    s = _sementes(g, E, ap.entrada['frente'], k)
    if not s:
        return []
    alc = _dilatar(_alcance(E, s), k)
    out = []
    for f in ap.fachadas:                          # fachadas onde a sala pode ter a varanda
        # a varanda recuada precisa de sala livre atrás dela, não só na fachada
        t = _frente_social(ap, alc, f, 0.6 if f['prof_fora'] else ap.cfg['varanda'] + ap.cfg['esp_externa'] + 0.6)
        if not t or t[1] - t[0] < SALA_FRENTE_MIN - 0.05:
            continue
        L = t[1] - t[0]
        if f['prof_fora']:
            v = _varanda_fora(ap, f, t[0], t[1], f['prof_fora'], ctx)
            if not v:
                continue
            L = v['s1'] - v['s0']
        elif L > _varanda_max(f, ap.cfg['varanda']):
            L = _varanda_max(f, ap.cfg['varanda'])
            t = (t[0], t[0] + L)
        x = _nota(ap, quartos, banho, R, alc, f, t, L)
        if x:
            out.append(x)
    return out


def _nota(ap, quartos, banho, R, alc, f, t, L):
    g, e = ap.g, ap.cfg['esp_interna']
    k = int(round(PASSAGEM / C))
    if not f['prof_fora']:                         # varanda recuada: sai da área da sala
        z = _ret_recuada(ap, f, t[0], t[1])
        R = g.tirar(R, z)
        E = _erodir(R, k)
        s = _sementes(g, E, ap.entrada['frente'], k)
        if not s:
            return None
        alc = _dilatar(_alcance(E, s), k)
        z = _ret_fachada(f, t[0], t[1], ap.cfg['varanda'] + ap.cfg['esp_externa'] + 0.7)
        if not g.toca(alc, z):
            return None
    grande = _dilatar(_erodir(alc, 24), 24)
    a_sala, a_R, a_alc = g.conta(grande), g.conta(R), g.conta(alc)
    A = ap.area_livre
    nota = 3.0 * min(1.0, a_sala / (0.40 * A)) + 1.2 * min(1.0, L / 2.6)
    nota -= 3.0 * (a_R - a_alc) / A                 # canto que ninguém alcança
    if a_R - a_alc > 0.4:
        morto = a_R - g.conta(_alcance(R, [(j, alc[j]) for j in range(len(alc)) if alc[j]]))
        if morto > 0.3:                             # vão fechado entre paredes, sem porta
            nota -= 3.0
    nota -= 1.0 * max(0.0, a_alc - a_sala) / A      # corredor
    for r, fq, q in quartos:
        a = (r[2] - r[0]) * (r[3] - r[1])
        alvo = ALVO_CASAL if q == 'casal' else ALVO_DUAS
        nota += 0.9 * min(1.0, a / alvo) - 0.25 * max(0.0, a - alvo - 1.5)
        if q in ('uma', 'encostada'):
            nota -= 0.8
    if a_sala < 1.0:
        nota -= 1.0
    if banho:
        # lados do banheiro virados pra sala
        exp = 0.0
        for z in ((banho[0], banho[1] - e - 0.1, banho[2], banho[1] - e), (banho[0], banho[3] + e, banho[2], banho[3] + e + 0.1),
                  (banho[0] - e - 0.1, banho[1], banho[0] - e, banho[3]), (banho[2] + e, banho[1], banho[2] + e + 0.1, banho[3])):
            exp += g.conta(R, z) / C
        nota -= 0.12 * exp
        fy = 1 - f['k']
        dist = abs((banho[fy] + banho[fy + 2]) / 2.0 - _linha_fachada(f, t[0]))
        nota += 0.12 * min(dist, 8.0)
        if dist < 1.6:                              # tapa a fachada da varanda
            nota -= 1.0
    # sala perto da varanda, e porta de entrada longe dela
    if a_sala > 1.0:
        nota -= 0.12 * _dist_media(g, grande, f)
    m = ap.entrada['m']
    if f['prof_fora'] or not banho:
        nota += 0.08 * min(8.0, abs(m[1 - f['k']] - _linha_fachada(f, t[0])))
    return {'nota': nota, 'R': R, 'alc': alc, 'social': f, 'trecho': t, 'quartos': quartos, 'banho': banho,
            'a_sala': a_sala}


def _ret_recuada(ap, f, s0, s1):
    """Área que a varanda recuada tira do apartamento, com as paredes dela."""
    e = ap.cfg['esp_externa']
    return _ret_fachada(f, s0 - e, s1 + e, ap.cfg['varanda'] + e)


def _dist_media(g, m, f):
    """Distância média da área m até a fachada f."""
    c = f['a'][1 - f['k']]
    n = s = 0
    if f['k'] == 0:
        for j, b in enumerate(m):
            q = bin(b).count('1')
            n += q
            s += q * abs(g.y0 + (j + 0.5) * C - c)
    else:
        for b in m:
            for t in _trechos(b):
                q, i0 = bin(t).count('1'), (t & -t).bit_length() - 1
                n += q
                s += q * abs(g.x0 + (i0 + q / 2.0) * C - c)
    return s / n if n else 0.0


def _porta_banho(ap, t):
    """Melhor jeito de montar o banheiro: porta que dá pra sala."""
    lp = ap.cfg['porta_banho']
    ok = {}
    for lado, pos, z in _portas_possiveis(ap, t['banho'], t['alc'], lp):
        ok.setdefault(lado, []).append((pos, z))
    melhor = None
    for pecas, (lado, pos), jeito in _banheiros(t['banho']):
        for p, z in ok.get(lado, []):
            if abs(p - pos) < 0.07:
                n = 0.0 if jeito == 'curta' else 0.1
                # melhor quando a porta não abre direto pra sala
                n += 0.3 * (1.0 - min(1.0, ap.g.conta(t['grande'], z) / 0.6))
                if melhor is None or n > melhor[0]:
                    melhor = (n, pecas, (lado, p, z))
                break
    return melhor


def _portas_quartos(ap, t):
    """Porta e móveis de cada quarto."""
    out, usadas = [], []
    for r, f, q in t['quartos']:
        w, d = (r[2] - r[0], r[3] - r[1]) if f['k'] == 0 else (r[3] - r[1], r[2] - r[0])
        jan = _janela_quarto(ap, r, f)
        jl = _janela_local(f, r, jan)
        melhor = None
        for lado, pos, z in _portas_possiveis(ap, r, t['alc'], ap.cfg['porta_quarto'], f):
            pq = _porta_no_quarto(f, r, lado, pos)
            m = mobiliar_quarto(w, d, jl, pq, q)
            if not m:
                continue
            lim = w if pq[0] in 'NS' else d
            canto = min(pq[1], lim - pq[1]) - ap.cfg['porta_quarto'] / 2 - 0.05
            n = m[0] - 0.5 * min(1.0, canto)
            n += 0.4 * (1.0 - min(1.0, ap.g.conta(t['grande'], z) / 0.6))
            n -= 0.5 if [1 for u in usadas if not _separados(u, z)] else 0.0
            if melhor is None or n > melhor[0]:
                melhor = (n, m[1], (lado, pos, z), jan)
        if not melhor:
            return None
        usadas.append(melhor[2][2])
        out.append({'ret': r, 'fachada': f, 'quem': q, 'porta': melhor[2], 'moveis': _girar_quarto(melhor[1], f, r),
                    'janela': jan, 'nota': melhor[0]})
    return out


def _janela_local(f, r, jan):
    """Janela nas coordenadas do quarto."""
    a, b = jan
    if f['k'] == 0 and f['sinal'] < 0:
        return (a - r[0], b - r[0])
    if f['k'] == 0:
        return (r[2] - b, r[2] - a)
    if f['sinal'] < 0:
        return (r[3] - b, r[3] - a)
    return (a - r[1], b - r[1])


def _janela_quarto(ap, r, f):
    """Janela no meio do trecho de fachada do quarto: (s0, s1)."""
    a, b = (r[0], r[2]) if f['k'] == 0 else (r[1], r[3])
    a, b = max(a, f['s0']), min(b, f['s1'])
    larg = 1.20
    for l in (1.80, 1.50):
        if b - a >= l + 0.80:
            larg = l
            break
    m = (a + b) / 2.0
    return (m - larg / 2, m + larg / 2)


def _porta_varanda(s0, s1):
    for l in (2.40, 2.00, 1.80, 1.60, 1.40, 1.20):
        if s1 - s0 >= l + 0.15:
            m = (s0 + s1) / 2.0
            return (m - l / 2, m + l / 2)
    return None


def _completar(ap, t, ctx):
    """Portas, varanda e móveis. Devolve o layout pronto ou None."""
    t['grande'] = _dilatar(_erodir(t['alc'], 24), 24)
    b = _porta_banho(ap, t)
    if not b:
        return None
    qs = _portas_quartos(ap, t)
    if qs is None:
        return None
    f, (s0, s1) = t['social'], t['trecho']
    if f['prof_fora']:
        var = _varanda_fora(ap, f, s0, s1, f['prof_fora'], ctx)
        pv = _porta_varanda(max(var['s0'], s0), min(var['s1'], s1))
        rec = 0.0
    else:
        rec = ap.cfg['varanda'] + ap.cfg['esp_externa']
        var = {'fora': False, 's0': s0, 's1': s1, 'prof': ap.cfg['varanda']}
        pv = _porta_varanda(s0, s1)
    if not pv:
        return None
    z = _ret_fachada(f, pv[0], pv[1], rec + 0.60)
    if rec:
        k = 1 - f['k']
        z = list(z)
        if f['sinal'] > 0:
            z[k + 2] -= rec
        else:
            z[k] += rec
        z = tuple(z)
    var.update(porta=pv, frente=z, fachada=f)
    portas = [b[2]] + [q['porta'] for q in qs]
    e = ap.cfg['esp_interna']
    rets = [_exp(q['ret'], e) for q in qs] + [_exp(t['banho'], e)]
    zv = _ret_recuada(ap, f, s0, s1) if rec else None
    sala = Sala(ap, t['R'], portas, var, f, rets + ([zv] if zv else []))
    avisos = []
    studio = not t['quartos']
    nota = t['nota'] + b[0] + sum(0.3 * q['nota'] for q in qs)
    coz = sala.cozinha(t['banho'])
    if coz is None:
        return None
    nota += (1.0, 1.0, 0.6, 0.3, 0.0)[coz]
    itens = []
    if studio:
        if not sala.cama():
            return None
        itens.append(('guarda_roupa', sala.guarda_roupa()))
        itens.append(('mesa', sala.mesa(('mesa2',))))
        itens.append(('estar', sala.estar(('sofa2',))))
        nota += sum(w for (n, v), w in zip(itens, (1.5, 0.8, 0.8)) if v)
    else:
        itens.append(('estar', sala.estar()))
        itens.append(('mesa', sala.mesa()))
        nota += {'sofa3': 2.0, 'sofa2': 1.5, None: 0.0}[itens[0][1]]
        nota += {'mesa4': 1.2, 'mesa2': 0.6, None: 0.0}[itens[1][1]]
    if not [1 for n, v in itens if n == 'mesa' and v]:
        itens = [x for x in itens if x[0] != 'mesa'] + [('mesa', sala.bancada())]
    faltas = [n for n, v in itens if not v]
    _aproveitar(ap, t, qs, zv, sala.pecas)
    return {'nota': nota, 'quartos': qs, 'banho': {'ret': t['banho'], 'moveis': b[1], 'porta': b[2]},
            'varanda': var, 'moveis': sala.moveis, 'R': t['R'], 'a_sala': t['a_sala'], 'faltas': faltas,
            'cozinha': coz, 'trecho': t['trecho']}


def _aproveitar(ap, t, qs, zv, pecas):
    """Estica o quarto até a parede quando atrás dele sobra canto que ninguém alcança."""
    g, e = ap.g, ap.cfg['esp_interna']
    rets = [q['ret'] for q in qs] + [t['banho']] + ([zv] if zv else [])
    for i, q in enumerate(qs):
        for lado in range(4):
            r = q['ret']
            k = lado % 2
            if lado < 2:
                alvos = [v for v in (_linhas(ap, [])[0] if k == 0 else _linhas(ap, [])[2]) if v < r[lado] - 0.15]
                alvo = max(alvos) if alvos else None
            else:
                alvos = [v for v in (_linhas(ap, [])[1] if k == 0 else _linhas(ap, [])[3]) if v > r[lado] + 0.15]
                alvo = min(alvos) if alvos else None
            if alvo is None:
                continue
            n = list(r)
            n[lado] = alvo
            faixa_nova = list(n)
            faixa_nova[(lado + 2) % 4] = r[lado]
            n = tuple(n)
            if not g.cabe(g.dentro, _exp(n, -0.05)) or g.toca(t['alc'], _exp(faixa_nova, 0.02)):
                continue
            if [1 for j, o in enumerate(rets) if j != i and not _separados(n, o, e - 0.01)]:
                continue
            if not _separados(_exp(n, e), ap.entrada['frente'], -0.05) or \
                    [1 for o in pecas if not _separados(n, o, e - 0.03)]:       # porta de entrada ou móvel da sala ali
                continue
            # mobilia de novo, com a porta e a janela no mesmo lugar
            f = q['fachada']
            w, d = (n[2] - n[0], n[3] - n[1]) if f['k'] == 0 else (n[3] - n[1], n[2] - n[0])
            m = mobiliar_quarto(w, d, _janela_local(f, n, q['janela']), _porta_no_quarto(f, n, q['porta'][0], q['porta'][1]),
                                q['quem'])
            if m:
                q['ret'] = rets[i] = n
                t['R'] = g.tirar(t['R'], _exp(n, e))
                q['moveis'] = _girar_quarto(m[1], f, n)


def _escolher(ap, combos, ctx, quantos, por_lugar=99):
    """Fica com os melhores conjuntos de quartos em que dá pra pôr porta e móveis.

    por_lugar: quantos tamanhos guardar do último quarto em cada canto."""
    aval = []
    for c in combos:
        ts = _avaliar(ap, c, None, ctx)
        if ts:
            t = max(ts, key=lambda x: x['nota'])
            aval.append((-t['nota'], len(aval), c, t))
    aval.sort(key=lambda x: x[:2])
    out, lugares = [], {}
    for _, _, c, t in aval:
        r = c[-1][0]
        lugar = tuple([id(x[1]) for x in c] + [int(round((r[0] + r[2]) / 1.6)), int(round((r[1] + r[3]) / 1.6))])
        if lugares.get(lugar, 0) >= por_lugar:
            continue
        t['grande'] = t['alc']
        if _portas_quartos(ap, t) is None:
            continue
        lugares[lugar] = lugares.get(lugar, 0) + 1
        out.append(c)
        if len(out) >= quantos:
            break
    return out


def _parecido(a, b):
    """Dois layouts com os cômodos quase no mesmo lugar."""
    ra, rb = [q['ret'] for q in a['quartos']] + [a['banho']['ret']], [q['ret'] for q in b['quartos']] + [b['banho']['ret']]
    if a['varanda']['fachada'] is not b['varanda']['fachada']:
        return False
    return not [1 for p, q in zip(ra, rb) if max(abs(x - y) for x, y in zip(p, q)) > 0.6]


def resolver(ap, ctx, maximo=3):
    """Melhores layouts de um apartamento, do melhor pro pior."""
    dorm = ap.dados['dorm']
    for f in ap.fachadas:
        f['prof_fora'] = profundidade_fora(ap, f, ctx, ap.cfg['varanda']) if ctx['varanda_fora'] else 0.0
    combos = [[]]
    if dorm:
        for quem, tams in (('casal', TAM_CASAL), ('encostada', TAM_ENCOSTADA)):
            combos = _escolher(ap, [[(r, f, quem)] for r, f in _cand_quarto(ap, tams)], ctx,
                               40 if dorm == 1 else 14, 6 if dorm == 1 else 2)
            if combos:
                break
        for n in range(1, dorm):
            novos = []
            for quem, tams, quantos in (('duas', TAM_DUAS, 20), ('uma', TAM_UMA, 12)):
                if len(novos) >= 6:
                    break
                pares = [c + [(r, f, quem)] for c in combos for r, f in _cand_quarto(ap, tams, [x[0] for x in c])]
                novos += _escolher(ap, pares, ctx, quantos, 3)
            combos = novos
    tent = []
    for i, c in enumerate(combos):
        for b in _cand_banho(ap, [x[0] for x in c], [ap.cfg['banheiro']]):
            for t in _avaliar(ap, c, b, ctx):
                tent.append((-t['nota'], len(tent), i, t))
    tent.sort(key=lambda x: x[:2])
    prontos, por_combo = [], {}
    for _, _, i, t in tent:
        if por_combo.get(i, 0) >= 3:
            continue
        o = _completar(ap, t, ctx)
        if o:
            por_combo[i] = por_combo.get(i, 0) + 1
            prontos.append(o)
        if len(prontos) >= 24:
            break
    prontos.sort(key=lambda o: -o['nota'])
    out = []
    for o in prontos:
        if len(out) >= maximo:
            break
        # um canto da sala preso atrás dos quartos não serve
        if not [1 for x in out if _parecido(x, o)] and montar(ap, o)['isolada'] < 0.5:
            out.append(o)
    return out


# -------------------------------------------------------------------
# Do layout pra geometria: paredes, portas, janelas e áreas
# -------------------------------------------------------------------

def _na_fachada(ap, f, s, recuo):
    """Ponto na fachada f, na coordenada s, a uma distância pra dentro da face de fora."""
    k = f['k']
    t = (s - f['a'][k]) / (f['b'][k] - f['a'][k])
    d = ap.cfg['esp_externa'] - recuo
    return (f['a'][0] + (f['b'][0] - f['a'][0]) * t + f['n'][0] * d,
            f['a'][1] + (f['b'][1] - f['a'][1]) * t + f['n'][1] * d)


def _fatiar(ap, r):
    """Pedaço do contorno livre dentro do retângulo r."""
    out = []
    for p in faixa(ap.I, 0, r[0], r[2]):
        out += faixa(p, 1, r[1], r[3])
    return out


ENCOSTA = 0.15          # mais perto que isso da parede de fora, o cômodo vai até ela


def _folga(ap, p, d):
    """Distância de p até a parede do apartamento na direção d (no máximo 2 m)."""
    lados = [(ap.I[i], ap.I[(i + 1) % len(ap.I)]) for i in range(len(ap.I))]
    return _ate_parede(p, d, lados, 2.0)


def _colados(ap, r):
    """Pra cada lado do cômodo, a maior folga até a parede de fora, ou None se não encosta.

    Numa fachada torta o cômodo encosta só num canto: a parede é ela, e não outra na frente."""
    out = []
    for lado in range(4):
        k = lado % 2
        s = -1 if lado < 2 else 1
        a, b = r[1 - k], r[3 - k]
        fs = []
        for i in range(7):
            v = a + 0.03 + (b - a - 0.06) * i / 6.0
            fs.append(_folga(ap, (r[lado], v) if k == 0 else (v, r[lado]), (s, 0) if k == 0 else (0, s)))
        out.append(max(fs) if min(fs) < ENCOSTA + 0.03 and max(fs) < 0.85 else None)
    return out


def _colar(ap, r):
    """Estica o retângulo por cima das paredes de fora que estão encostadas nele."""
    m = list(r)
    colados = _colados(ap, r)
    for lado in range(4):
        k = lado % 2
        s = -1 if lado < 2 else 1
        if colados[lado] is not None:
            m[lado] += s * (colados[lado] + 0.10)
            continue
        a, b = r[1 - k], r[3 - k]
        fs = []
        for i in range(7):                          # encostado só num pedaço: o resto é da sala
            v = a + (b - a) * (i + 0.5) / 7
            d = _folga(ap, (r[lado], v) if k == 0 else (v, r[lado]), (s, 0) if k == 0 else (0, s))
            if d < ENCOSTA:
                fs.append(d)
        if len(fs) >= 4:
            m[lado] += s * (max(fs) + 0.01)
    return m


def _pol_comodo(ap, r):
    """Contorno do cômodo, indo até a parede de fora mesmo quando ela é torta."""
    ps = _fatiar(ap, _colar(ap, r))
    c = ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)
    ps = [p for p in ps if _dentro(c, p)]
    return anti_horario(ps[0]) if ps else [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]


def _area_uniao(ap, rets):
    """Área do contorno livre coberta pelos retângulos."""
    xs = sorted(set([v for r in rets for v in (r[0], r[2])]))
    ys = sorted(set([v for r in rets for v in (r[1], r[3])]))
    tot = 0.0
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
            if x1 - x0 > 1e-6 and y1 - y0 > 1e-6 and [1 for r in rets if r[0] < mx < r[2] and r[1] < my < r[3]]:
                tot += sum(area(p) for p in _fatiar(ap, (x0, y0, x1, y1)))
    return tot


def _paredes_do_comodo(ap, r, e):
    """Eixos das paredes internas do cômodo, só onde não é parede do apartamento."""
    out = []
    m = e / 2.0
    colados = _colados(ap, r)
    for lado in range(4):
        if colados[lado] is not None:
            continue
        k = lado % 2
        c = r[lado] + (-m if lado < 2 else m)
        teste = r[lado] + (-ENCOSTA if lado < 2 else ENCOSTA)
        a, b = r[1 - k] - m, r[3 - k] + m
        # na ponta que encosta numa parede de fora, vai até ela
        if colados[1 - k] is not None:
            g = _folga(ap, (c, r[1 - k]) if k == 0 else (r[1 - k], c), (0, -1) if k == 0 else (-1, 0))
            a -= max(0.0, min(g, colados[1 - k] + 0.08))
        if colados[3 - k] is not None:
            g = _folga(ap, (c, r[3 - k]) if k == 0 else (r[3 - k], c), (0, 1) if k == 0 else (1, 0))
            b += max(0.0, min(g, colados[3 - k] + 0.08))
        n = max(4, int(round((b - a) / 0.05)))
        ini = None
        for i in range(n + 1):
            v = a + (b - a) * (i + 0.5) / n
            ok = i < n and _dentro((teste, v) if k == 0 else (v, teste), ap.I)
            if ok and ini is None:
                ini = i
            if not ok and ini is not None:
                if i - ini >= 5:
                    v0, v1 = a + (b - a) * ini / n, a + (b - a) * i / n
                    out.append([k, c, v0 if ini else a, v1 if i < n else b, ini > 0, i < n, lado < 2])
                ini = None
    return out


def _juntar_eixos(eixos):
    """Une trechos de parede no mesmo alinhamento.

    Dois cômodos vizinhos com uma folga entre as paredes ficam com uma parede só."""
    out = [list(z) for z in eixos]
    mudou = True
    while mudou:
        mudou = False
        for i in range(len(out)):
            for j in range(i + 1, len(out)):
                u, z = out[i], out[j]
                junto = min(u[3], z[3]) - max(u[2], z[2])
                d = abs(u[1] - z[1])
                if u[0] != z[0] or junto < -0.06 or not (d < 0.03 or (d < 0.16 and junto > 0.1 and u[6] != z[6])):
                    continue
                if z[2] < u[2]:
                    u[2], u[4] = z[2], z[4]
                if z[3] > u[3]:
                    u[3], u[5] = z[3], z[5]
                out.pop(j)
                mudou = True
                break
            if mudou:
                break
    return out


def _fechar_cantos(eixos):
    """Estica a ponta solta até a parede que está logo na frente."""
    for z in eixos:
        for i, s in ((2, -1), (3, 1)):
            if z[i + 2]:                    # já vai até a parede de fora
                continue
            ops = [y[1] for y in eixos if y[0] != z[0] and y[2] - 0.08 < z[1] < y[3] + 0.08]
            if [1 for c in ops if abs(c - z[i]) < 0.06]:
                continue
            ops = [c for c in ops if 0.0 < (c - z[i]) * s < 0.30]
            if ops:
                z[i] = min(ops, key=lambda c: abs(c - z[i]))
    return eixos


def _ate_a_parede(r, eixos, m):
    """Ajusta o cômodo à parede que ficou, quando ela era dividida com o vizinho."""
    r = list(r)
    for lado in range(4):
        k = lado % 2
        c = r[lado] + (-m if lado < 2 else m)
        ds = [z[1] - c for z in eixos if z[0] == k and abs(z[1] - c) < 0.16
              and min(z[3], r[3 - k]) - max(z[2], r[1 - k]) > 0.5 * (r[3 - k] - r[1 - k])]
        if ds:
            r[lado] += min(ds, key=abs)
    return tuple(r)


def _ate_encostar(ap, p, u, rets, limite=0.6):
    """Anda de p na direção u até entrar numa parede."""
    t = 0.0
    while t < limite:
        q = (p[0] + u[0] * t, p[1] + u[1] * t)
        if not _dentro(q, ap.I) or [1 for r in rets if r[0] - 0.05 < q[0] < r[2] + 0.05 and r[1] - 0.05 < q[1] < r[3] + 0.05]:
            return (q[0] + u[0] * 0.03, q[1] + u[1] * 0.03)
        t += 0.02
    return p


def _abertura(ap, r, porta, larg):
    """Porta interna: meio no eixo da parede, sentido da parede, lado que abre e dobradiça."""
    lado, t = porta[0], porta[1]
    m = ap.cfg['esp_interna'] / 2.0
    c = {'S': (t, r[1] - m), 'N': (t, r[3] + m), 'O': (r[0] - m, t), 'L': (r[2] + m, t)}[lado]
    a, b = (r[0], r[2]) if lado in 'SN' else (r[1], r[3])
    s = -1 if t - a < b - t else 1                     # dobradiça do lado do canto mais perto
    return {'c': c, 'larg': larg, 'abre': LADOS[lado], 'dobradica': (s, 0) if lado in 'SN' else (0, s)}


def montar(ap, o):
    """Geometria de um apartamento, pronta pra prévia e pro Revit."""
    cfg = ap.cfg
    e = cfg['esp_interna']
    rets = [q['ret'] for q in o['quartos']] + [o['banho']['ret']]
    eixos = []
    for r in rets:
        eixos += _paredes_do_comodo(ap, r, e)
    paredes = []
    eixos = _fechar_cantos(_juntar_eixos(eixos))
    ajust = [_ate_a_parede(r, eixos, e / 2.0) for r in rets]
    for k, c, a, b, ta, tb, _ in eixos:
        # encosta no eixo da parede de fora
        a, b = a - (0.06 if ta else 0.0), b + (0.06 if tb else 0.0)
        paredes.append(((c, a), (c, b)) if k == 0 else ((a, c), (b, c)))
    portas, janelas, comodos, moveis = [], [], [], list(o['moveis'])
    for i, q in enumerate(o['quartos']):
        portas.append(dict(_abertura(ap, q['ret'], q['porta'], cfg['porta_quarto']), tipo='quarto'))
        s0, s1 = q['janela']
        janelas.append({'c': _na_fachada(ap, q['fachada'], (s0 + s1) / 2.0, cfg['esp_externa'] / 2.0), 'larg': s1 - s0,
                        'alt': JANELA_ALT, 'peit': JANELA_PEIT, 'n': q['fachada']['n']})
        p = _pol_comodo(ap, ajust[i])
        comodos.append({'nome': u"Quarto %d" % (i + 1) if len(o['quartos']) > 1 else u"Quarto", 'pol': p,
                        'area': area(p), 'tipo': 'quarto', 'quem': q['quem']})
        moveis += q['moveis']
    b = o['banho']
    portas.append(dict(_abertura(ap, b['ret'], b['porta'], cfg['porta_banho']), tipo='banho'))
    p = _pol_comodo(ap, ajust[-1])
    comodos.append({'nome': u"Banho", 'pol': p, 'area': area(p), 'tipo': 'banho'})
    moveis += b['moveis']
    v = o['varanda']
    f = v['fachada']
    ocupa = [_exp(_colar(ap, r), e) for r in ajust]
    if v['fora']:
        var = {'fora': True, 'pol': v['pol'], 'guarda': v['guarda'], 'paredes': []}
        recuo = cfg['esp_externa'] / 2.0
    else:
        d = v['prof']
        a, c = _na_fachada(ap, f, v['s0'], 0.0), _na_fachada(ap, f, v['s1'], 0.0)
        a1, c1 = _na_fachada(ap, f, v['s0'], d), _na_fachada(ap, f, v['s1'], d)
        m = cfg['esp_externa'] / 2.0
        # lado da varanda que dá pra sala (e não pra um quarto ou divisa) ganha parede
        z, lat = [v['s0'], v['s1']], []
        for i, sg in enumerate((-1, 1)):
            p = _na_fachada(ap, f, z[i] + sg * ENCOSTA, d * 0.6)
            if _dentro(p, ap.I) and not [1 for q in rets if q[0] - e < p[0] < q[2] + e and q[1] - e < p[1] < q[3] + e]:
                s = z[i] + sg * m
                lat.append((_na_fachada(ap, f, s, m), _na_fachada(ap, f, s, d + m)))
                z[i] = s
        a2, c2 = _na_fachada(ap, f, z[0], d + m), _na_fachada(ap, f, z[1], d + m)
        u = ((c2[0] - a2[0]) / _dist(a2, c2), (c2[1] - a2[1]) / _dist(a2, c2))
        if z[0] == v['s0']:
            a2 = _ate_encostar(ap, a2, (-u[0], -u[1]), rets)
        if z[1] == v['s1']:
            c2 = _ate_encostar(ap, c2, u, rets)
        var = {'fora': False, 'pol': anti_horario([a, c, c1, a1]), 'guarda': [(a, c)], 'paredes': [(a2, c2)] + lat}
        recuo = d + m
        # a área livre começa na face de dentro da fachada: varanda + parede da varanda
        x0, x1 = z[0] - (m if z[0] != v['s0'] else 0.0), z[1] + (m if z[1] != v['s1'] else 0.0)
        ocupa.append(_ret_fachada(f, x0, x1, d))
        fundo = [_na_fachada(ap, f, s, r) for s, r in ((x0, 0.0), (x1, 0.0), (x1, d + 2 * m), (x0, d + 2 * m))]
    s0, s1 = v['porta']
    var.update(area=area(var['pol']), porta={'c': _na_fachada(ap, f, (s0 + s1) / 2.0, recuo), 'larg': s1 - s0,
                                             'alt': PORTA_VARANDA_ALT, 'n': f['n']})
    # janelas da sala nas outras fachadas, longe de móvel alto
    m = o['R']
    for x in o['moveis']:
        if x['chave'] in ('geladeira', 'guarda_roupa'):
            m = ap.g.tirar(m, x['ret'])
    for g in ap.fachadas:
        if g is f:
            continue
        t = _frente_social(ap, m, g)
        if t and t[1] - t[0] >= 1.6:
            l = 1.50 if t[1] - t[0] >= 2.3 else 1.20
            janelas.append({'c': _na_fachada(ap, g, (t[0] + t[1]) / 2.0, cfg['esp_externa'] / 2.0), 'larg': l,
                            'alt': JANELA_ALT, 'peit': JANELA_PEIT, 'n': g['n']})
    # banheiro na fachada ganha uma janelinha
    r = b['ret']
    for g in ap.fachadas:
        k = g['k']
        s = max(r[k], g['s0']), min(r[k + 2], g['s1'])
        borda = r[1 - k + 2] if g['sinal'] > 0 else r[1 - k]
        if s[1] - s[0] >= 0.9 and abs(borda - _linha_fachada(g, (s[0] + s[1]) / 2.0)) < 0.15 and g is not f:
            janelas.append({'c': _na_fachada(ap, g, (s[0] + s[1]) / 2.0, cfg['esp_externa'] / 2.0), 'larg': 0.60,
                            'alt': 0.60, 'peit': 1.50, 'n': g['n']})
            break
    a_sala = ap.area_livre - _area_uniao(ap, ocupa)
    # contorno livre da sala: o apartamento menos os cômodos e a varanda recuada
    tirar = [[(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])] for r in ocupa[:len(ajust)]]
    livre = recortar([ap.I], ([] if v['fora'] else [fundo]) + tirar)
    pt = _ponto_sala(ap, o)
    livre.sort(key=lambda p: not _dentro(pt, p))
    comodos.insert(0, {'nome': u"Sala e cozinha" if o['quartos'] else u"Studio", 'pol': None, 'area': a_sala,
                       'tipo': 'sala', 'ponto': pt})
    n = ap.entrada
    e_ = n['n']
    d = ((n['p'][0] - n['m'][0]) / (n['larg'] / 2), (n['p'][1] - n['m'][1]) / (n['larg'] / 2))
    portas.append({'tipo': 'entrada', 'c': n['m'], 'larg': n['larg'], 'abre': e_, 'dobradica': d})
    return {'paredes': paredes, 'portas': portas, 'janelas': janelas, 'comodos': comodos, 'varanda': var,
            'moveis': moveis, 'avisos': avisos(ap, o), 'livre': livre[0], 'isolada': sum(area(p) for p in livre[1:])}


def _ponto_sala(ap, o):
    """Ponto bem dentro da sala, longe das paredes (pro ambiente do Revit)."""
    k, m = 1, o['R']
    while k < 60:
        if not [1 for b in _erodir(m, k + 1) if b]:
            break
        k += 1
    e = _erodir(m, k) if k > 1 else m
    for j, b in enumerate(e):
        if b:
            i = (b & -b).bit_length() - 1
            return (ap.g.x0 + (i + k / 2.0) * C, ap.g.y0 + (j + k / 2.0) * C)


def avisos(ap, o):
    """O que ficou apertado, em português claro."""
    out = []
    for i, q in enumerate(o['quartos']):
        if q['quem'] == 'uma':
            out.append(u"Quarto %d só cabe uma cama de solteiro" % (i + 1))
        if q['quem'] == 'encostada':
            out.append(u"Quarto estreito, com a cama encostada na parede")
    if o['varanda']['s1'] - o['varanda']['s0'] < mv.SALA_MIN - 0.05 and o['quartos']:
        out.append(u"Sala com menos de 2,40 m de frente pra varanda")
    if o['a_sala'] < 0.5:
        out.append(u"Sala com menos de 2,40 m de largura")
    if o['cozinha'] >= 3:
        out.append(u"Cozinha apertada")
    nomes = {'estar': u"sofá com TV", 'mesa': u"mesa de refeição", 'guarda_roupa': u"guarda-roupa"}
    faltas = [n for n in o['faltas'] if not (n == 'estar' and not o['quartos'])]
    if faltas:
        out.append(u"Não coube: " + u", ".join(nomes[n] for n in faltas))
    return out
