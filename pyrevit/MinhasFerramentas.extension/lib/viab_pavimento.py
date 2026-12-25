# -*- coding: utf-8 -*-
"""Pavimento tipo inteiro, a partir da planta esquemática (Python puro).

Junta as áreas da planta (apartamentos, corredor, núcleo) com o layout de cada
apartamento e devolve as paredes, vãos, lajes, guarda-corpos e ambientes que o
Revit vai modelar. Os vãos já saem com a parede certa.

Tudo em metros, nas coordenadas da planta esquemática (x na frente do lote).
"""
from __future__ import division, print_function

import math

import viab_acabamento as acab
import viab_layout as lay
import viab_norma as norma
from viab_geometria import area, anti_horario, afastar
from viab_poligono import _dentro, centro

DORMS = {u"Studio": 0, u"1 quarto": 1, u"2 quartos": 2, u"3 quartos": 3}
# peças do núcleo que têm parede em volta (a área de resgate fica dentro de outra)
FECHADAS = (u"Elevador", u"Shaft", u"Antecâmara", u"Duto de entrada de ar", u"Duto de saída de ar", u"Escada", u"Hall")
PORTA_ALT = 2.10
JANELA_ESC_PEIT = 1.10          # NPT 011, 5.7.8.2: do piso do patamar
JANELA_ESC_TETO = 0.05          # distância adotada até o teto (a norma deixa até 0,15 m)
# NPT 011, 5.7.8.2: distância das outras aberturas, da janela de banheiro e das que estão na mesma parede
JANELA_ESC_LONGE, JANELA_ESC_BANHO, JANELA_ESC_MESMA = 3.00, 2.00, 1.40
FURADAS = (u"Elevador", u"Shaft", u"Duto de entrada de ar", u"Duto de saída de ar")     # a laje abre nessas

_d = lay._dist


def _unit(a, b):
    L = _d(a, b)
    return (b[0] - a[0]) / L, (b[1] - a[1]) / L


def _lados(pol):
    return [(pol[i], pol[(i + 1) % len(pol)]) for i in range(len(pol))]


def _caixa(pol):
    xs, ys = [p[0] for p in pol], [p[1] for p in pol]
    return min(xs), min(ys), max(xs), max(ys)


def _meio(p, q):
    return (p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0


def _dist_linha(p, a, b):
    """Distância de p até a reta ab e posição ao longo dela."""
    ux, uy = _unit(a, b)
    dx, dy = p[0] - a[0], p[1] - a[1]
    return abs(dx * uy - dy * ux), dx * ux + dy * uy


def _perto(p, segs, tol=0.02):
    """Segmento que passa por p, ou None."""
    for a, b in segs:
        if _d(a, b) < 0.01:
            continue
        d, t = _dist_linha(p, a, b)
        if d < tol and -tol < t < _d(a, b) + tol:
            return a, b
    return None


# -------------------------------------------------------------------
# Leitura das áreas desenhadas
# -------------------------------------------------------------------

def separar(regioes, folhas):
    """Organiza as áreas da planta.

    regioes: [(nome, contorno)], já sem o "Viab - " da frente do nome.
    folhas: linhas soltas (p, q) do desenho, de onde sai o lado que cada porta abre."""
    r = {'aptos': [], 'corredor': [], 'sobras': [], 'nucleo': None, 'pecas': [], 'resgate': None, 'vaos': [],
         'janela': None}
    for nome, pol in regioes:
        pol = anti_horario(pol)
        if nome in DORMS:
            r['aptos'].append({'nome_tipo': nome, 'dorm': DORMS[nome], 'pol': pol, 'area': area(pol)})
        elif nome == u"Corredor":
            r['corredor'].append(pol)
        elif nome == u"Sobra":
            r['sobras'].append(pol)
        elif nome == u"Paredes do núcleo":
            r['nucleo'] = pol
        elif nome in FECHADAS:
            r['pecas'].append((nome, pol))
        elif nome == u"Área de resgate":
            r['resgate'] = pol
        elif nome == u"Janela da escada":
            r['janela'] = pol
        elif nome == u"Vão":
            r['vaos'].append(_vao(pol, folhas))
    faltam = []
    if r['nucleo'] is None:
        faltam.append(u"o núcleo")
    if not r['aptos']:
        faltam.append(u"os apartamentos")
    if not r['corredor']:
        faltam.append(u"o corredor")
    if faltam:
        raise ValueError(u"Não achei %s nessa planta." % u", ".join(faltam))
    pocos = [p for n, p in r['pecas'] if n == u"Elevador"]
    for v in r['vaos']:
        v['elevador'] = _na_frente(v, pocos)
    # cada apartamento fica com a porta que está no contorno dele e abre pra dentro
    livres = [v for v in r['vaos'] if not v['elevador']]
    for a in r['aptos']:
        ops = []
        for v in livres:
            if _perto(v['c'], _lados(a['pol'])) is None:
                continue
            f = v['folha']
            ops.append((0 if f is None or _dentro(f, a['pol']) else 1, len(ops), v))
        if not ops:
            raise ValueError(u"Um apartamento (%s) está sem porta na planta." % a['nome_tipo'])
        v = min(ops, key=lambda x: x[:2])[2]
        v['apto'] = a
        a['porta'] = (v['p'], v['q'])
        a['dobradica'] = v['dobra']
    return r


def _na_frente(v, pocos):
    """True se o vão dá pro poço de um elevador, de um lado ou do outro da parede."""
    u = _unit(v['p'], v['q'])
    d = v['esp'] / 2.0 + 0.10
    return bool([1 for s in (d, -d) for p in pocos if _dentro((v['c'][0] - u[1] * s, v['c'][1] + u[0] * s), p)])


def _vao(pol, folhas):
    """Vão de porta: centro, pontas, largura e a folha desenhada."""
    ls = sorted(_lados(pol), key=lambda s: _d(*s))
    p, q = _meio(*ls[0]), _meio(*ls[1])
    L = _d(p, q)
    v = {'c': _meio(p, q), 'p': p, 'q': q, 'larg': L, 'esp': (_d(*ls[0]) + _d(*ls[1])) / 2.0, 'folha': None,
         'dobra': None}
    for a, b in folhas:
        if abs(_d(a, b) - L) > 0.03:
            continue
        for x, y in ((a, b), (b, a)):
            for canto in (p, q):
                if _d(x, canto) < 0.02 and _dist_linha(y, p, q)[0] > 0.5 * L:
                    v['folha'], v['dobra'] = y, canto
    return v


# -------------------------------------------------------------------
# Paredes
# -------------------------------------------------------------------

def _tirar(iv, cortes, minimo=0.05):
    """Trechos de iv que sobram depois de tirar os cortes."""
    out = [iv]
    for c0, c1 in cortes:
        out = [x for a, b in out for x in ((a, min(b, c0)), (max(a, c1), b)) if x[1] - x[0] > minimo]
    return out


def _juntar(segs, tol=0.03):
    """Une segmentos na mesma reta, na posição média. Eles têm qualquer direção."""
    grupos = []
    for a, b in segs:
        if _d(a, b) < 0.01:
            continue
        for g in grupos:
            if _dist_linha(a, g['a'], g['b'])[0] < tol and _dist_linha(b, g['a'], g['b'])[0] < tol:
                t0, t1 = sorted((_dist_linha(a, g['a'], g['b'])[1], _dist_linha(b, g['a'], g['b'])[1]))
                g['iv'].append((t0, t1))
                u = _unit(g['a'], g['b'])
                g['lado'].append((a[0] - g['a'][0]) * -u[1] + (a[1] - g['a'][1]) * u[0])
                break
        else:
            grupos.append({'a': a, 'b': b, 'iv': [(0.0, _d(a, b))], 'lado': [0.0]})
    out = []
    for g in grupos:
        ux, uy = _unit(g['a'], g['b'])
        m = (min(g['lado']) + max(g['lado'])) / 2.0
        g['a'] = (g['a'][0] - uy * m, g['a'][1] + ux * m)
        iv = []
        for t0, t1 in sorted(g['iv']):
            if iv and t0 <= iv[-1][1] + tol:
                iv[-1][1] = max(iv[-1][1], t1)
            else:
                iv.append([t0, t1])
        out += [((g['a'][0] + ux * t0, g['a'][1] + uy * t0), (g['a'][0] + ux * t1, g['a'][1] + uy * t1)) for t0, t1 in iv]
    return out


def _cruzar(p, u, a, b):
    """Quanto andar de p na direção u até a reta ab (None se paralela)."""
    vx, vy = _unit(a, b)
    det = u[0] * vy - u[1] * vx
    if abs(det) < 0.05:
        return None
    return ((a[0] - p[0]) * vy - (a[1] - p[1]) * vx) / det


def _pontas(segs, fachada, eixos_fach, nucleo, e_nuc):
    """Acerta as pontas: na fachada para no eixo dela, no núcleo entra até o eixo."""
    ln = _lados(nucleo)
    out = []
    for a, b in segs:
        novo = []
        for p, q in ((a, b), (b, a)):
            u = _unit(q, p)                 # pra fora do trecho
            i = [k for k, s in enumerate(fachada) if _perto(p, [s]) is not None]
            t = None
            if i:
                ts = [_cruzar(p, u, *eixos_fach[k]) for k in i]
                ts = [x for x in ts if x is not None and abs(x) < 1.0]
                t = min(ts) if ts else None
            elif _perto(p, ln) is not None:
                # correndo rente à face do núcleo, para no canto dele em vez de entrar
                rente = _perto((p[0] + u[0] * 0.05, p[1] + u[1] * 0.05), ln) is not None
                t = 0.0 if rente else e_nuc / 2.0
            novo.append((p[0] + u[0] * (t or 0.0), p[1] + u[1] * (t or 0.0)))
        out.append((novo[0], novo[1]))
    return out


def _fora_da_fachada(segs, eixos_fach):
    """Tira os pedaços que correm em cima da parede da fachada."""
    out = []
    for a, b in segs:
        L, u = _d(a, b), _unit(a, b)
        cortes = []
        for p, q in eixos_fach:
            d0, t0 = _dist_linha(p, a, b)
            d1, t1 = _dist_linha(q, a, b)
            if d0 < 0.06 and d1 < 0.06:
                cortes.append((min(t0, t1), max(t0, t1)))
        out += [((a[0] + u[0] * t0, a[1] + u[1] * t0), (a[0] + u[0] * t1, a[1] + u[1] * t1))
                for t0, t1 in _tirar((0.0, L), cortes)]
    return out


def _paredes_nucleo(nucleo, pecas, e, lados_P):
    """Eixos das paredes do núcleo, em volta de cada peça."""
    m = e / 2.0
    ln = _lados(nucleo)
    segs = []
    for nome, pol in pecas:
        x0, y0, x1, y1 = _caixa(pol)
        for a, b, c, d in (((x0, y0), (x1, y0), (-m, 0), (0, -m)), ((x0, y1), (x1, y1), (-m, 0), (0, m)),
                           ((x0, y0), (x0, y1), (0, -m), (-m, 0)), ((x1, y0), (x1, y1), (0, -m), (m, 0))):
            if _perto(_meio(a, b), ln) is not None:
                continue                    # peça aberta pro corredor
            segs.append(((a[0] + c[0] + d[0], a[1] + c[1] + d[1]), (b[0] - c[0] + d[0], b[1] - c[1] + d[1])))
    # contorno do núcleo, menos onde ele é fachada ou onde uma peça abre pro corredor
    dentro = afastar(nucleo, [m] * len(nucleo))
    for (a, b), (p, q) in zip(ln, _lados(dentro)):
        L = _d(p, q)
        cortes = []
        for s, t in lay.em_comum([a, b], lados_P):
            t0, t1 = sorted((_dist_linha(s, p, q)[1], _dist_linha(t, p, q)[1]))
            cortes.append((t0 + 0.02, t1 - 0.02))
        for nome, pol in pecas:
            for s, t in lay.em_comum([a, b], _lados(pol)):
                cortes.append(tuple(sorted((_dist_linha(s, p, q)[1], _dist_linha(t, p, q)[1]))))
        u = _unit(p, q)
        for t0, t1 in _tirar((0.0, L), cortes):
            segs.append(((p[0] + u[0] * t0, p[1] + u[1] * t0), (p[0] + u[0] * t1, p[1] + u[1] * t1)))
    return _juntar(segs, 0.12)


class Pavimento(object):
    """Tudo que vai ser modelado, com a parede de cada vão já escolhida."""

    def __init__(self):
        self.paredes = []       # {'p', 'q', 'tipo': externa|divisa|nucleo|interna}
        self.vaos = []          # {'classe', 'larg', 'alt', 'peit', 'c', 'n', 'dobra', 'parede'}
        self.laje = None        # contorno
        self.furos = []
        self.varandas = []      # {'pol', 'guarda', 'area', 'fora', 'apto'}
        self.ambientes = []     # {'nome', 'ponto', 'area', 'num', 'apto'}
        self.moveis = []
        self.escada = None
        self.numeros = []       # onde escrever o número de cada apartamento, do lado da porta
        self.problemas = []
        self.acab = None        # camadas, pisos e forros (viab_acabamento.Acabamentos)

    def parede(self, p, q, tipo):
        if _d(p, q) > 0.05:
            self.paredes.append({'p': p, 'q': q, 'tipo': tipo})

    def parede_do_vao(self, c, n, larg, tipos=None):
        """Parede mais perto que corre na direção certa e onde o vão cabe: (distância, índice, centro) ou None."""
        melhor = None
        for i, w in enumerate(self.paredes):
            if tipos and w['tipo'] not in tipos:
                continue
            u = _unit(w['p'], w['q'])
            if abs(u[0] * n[0] + u[1] * n[1]) > 0.2:
                continue
            d, t = _dist_linha(c, w['p'], w['q'])
            L = _d(w['p'], w['q'])
            if d > 0.16 or t < larg / 2.0 - 0.02 or t > L - larg / 2.0 + 0.02:
                continue
            if melhor is None or d < melhor[0]:
                melhor = (d, i, (w['p'][0] + u[0] * t, w['p'][1] + u[1] * t))
        return melhor

    def vao(self, classe, c, n, larg, alt, peit=0.0, dobra=None, tipos=None, nome=u""):
        """Põe o vão na parede escolhida por parede_do_vao."""
        melhor = self.parede_do_vao(c, n, larg, tipos)
        if melhor is None:
            self.problemas.append(u"%s sem parede pra encaixar" % (nome or classe))
            return
        self.vaos.append({'classe': classe, 'larg': larg, 'alt': alt, 'peit': peit, 'c': melhor[2], 'n': n,
                          'dobra': dobra, 'parede': melhor[1], 'nome': nome})


def _escada(pecas, resgate, vaos, h_piso):
    """Lanços da escada em U dentro da caixa, com a chegada do lado da porta."""
    caixas = [p for n, p in pecas if n == u"Escada"]
    esc = norma.calcular_escada(h_piso)
    if not caixas or not esc:
        return None
    x0, y0, x1, y1 = _caixa(caixas[0])
    k = 0 if x1 - x0 > y1 - y0 else 1                   # eixo dos lanços
    lo, hi = (x0, x1) if k == 0 else (y0, y1)
    a, b = (y0, y1) if k == 0 else (x0, x1)
    L = (b - a - norma.VAO_ENTRE_LANCOS) / 2.0
    # chegada: lado da área de resgate ou da porta da escada
    if resgate:
        r = _caixa(resgate)
        ref = (r[k] + r[k + 2]) / 2.0
    else:
        cs = [v['c'][k] for v in vaos if x0 - 0.4 < v['c'][0] < x1 + 0.4 and y0 - 0.4 < v['c'][1] < y1 + 0.4]
        ref = cs[0] if cs else lo
    sobe = ref < (lo + hi) / 2.0
    comp = esc['comprimento']
    # número ímpar de espelhos: o segundo lanço tem um piso a menos, e o patamar do meio cresce
    curto = (esc['espelhos'] % 2) * esc['piso']
    fim = hi - L if sobe else lo + L                    # começo do patamar do meio
    ini = fim - comp if sobe else fim + comp
    folga = (ini - lo) if sobe else (hi - ini)
    if folga < L - 0.05:
        return None

    def pt(s, t):
        return (s, t) if k == 0 else (t, s)
    # sobe pelo lado oposto ao da área de resgate, pra ela ficar fora do caminho
    ta, tb = a + L / 2.0, b - L / 2.0
    if resgate and abs((r[1 - k] + r[3 - k]) / 2.0 - ta) < abs((r[1 - k] + r[3 - k]) / 2.0 - tb):
        ta, tb = tb, ta
    s0, s1 = sorted((ini, hi if sobe else lo))
    f0, f1 = pt(s0, a), pt(s1, b)
    return dict(esc, larg=L, lanco1=(pt(ini, ta), pt(fim, ta)), lanco2=(pt(fim - curto if sobe else fim + curto, tb), pt(ini, tb)),
                furo=(min(f0[0], f1[0]), min(f0[1], f1[1]), max(f0[0], f1[0]), max(f0[1], f1[1])),
                patamar=(k,) + tuple(sorted((ini, lo if sobe else hi))) + (a, b),
                chegada=pt((ini + (lo if sobe else hi)) / 2.0, (a + b) / 2.0))


def _de_banho(v):
    """Janela de banheiro: a única com o peitoril alto."""
    return v['classe'] == 'janela' and v['peit'] > 1.3


def _dist_segs(a, b, p, q):
    """Distância entre os segmentos ab e pq (que não se cruzam)."""
    def ate(x, m, n):
        d, t = _dist_linha(x, m, n)
        return d if 0.0 <= t <= _d(m, n) else min(_d(x, m), _d(x, n))
    return min(ate(a, p, q), ate(b, p, q), ate(p, a, b), ate(q, a, b))


def _janela_escada(pav, jan, cfg, h_piso):
    """Janela da escada protegida, no patamar do andar.

    Vai do peitoril de 1,10 m até perto do teto. Se ficar perto demais de outra janela,
    corre pelo patamar até o lugar que atende. Se só a janelinha de um banheiro atrapalha,
    ela sai. Se nem assim atende, fica o melhor lugar e avisa."""
    ls = sorted(_lados(jan), key=lambda s: _d(*s))
    p, q = _meio(*ls[0]), _meio(*ls[1])
    c, u, larg = _meio(p, q), _unit(p, q), _d(p, q)
    teto = h_piso - cfg['esp_laje'] - acab.espessura_piso(cfg.get('acab'))
    alt = math.floor((teto - JANELA_ESC_PEIT - JANELA_ESC_TETO) * 20 + 1e-6) / 20.0
    if alt < 0.80:
        pav.problemas.append(u"A janela da escada não coube: o pavimento é baixo demais pra ela")
        return
    outras = []
    for v in pav.vaos:
        if v['classe'] in ('janela', 'correr'):
            w = _unit(pav.paredes[v['parede']]['p'], pav.paredes[v['parede']]['q'])
            m = v['larg'] / 2.0
            outras.append(((v['c'][0] - w[0] * m, v['c'][1] - w[1] * m), (v['c'][0] + w[0] * m, v['c'][1] + w[1] * m),
                           JANELA_ESC_BANHO if _de_banho(v) else JANELA_ESC_LONGE, v))

    def folga(t, sem_banho=False):
        """(distância dividida pelo mínimo, distância, mínimo) do pior caso com a janela t metros pro lado."""
        a = (c[0] + u[0] * (t - larg / 2.0), c[1] + u[1] * (t - larg / 2.0))
        b = (a[0] + u[0] * larg, a[1] + u[1] * larg)
        r = [(9.0, 9.0, 1.0)]
        for x, y, longe, v in outras:
            if sem_banho and _de_banho(v):
                continue
            mesma = max(_dist_linha(x, a, b)[0], _dist_linha(y, a, b)[0]) < 0.25
            d, m = _dist_segs(a, b, x, y), JANELA_ESC_MESMA if mesma else longe
            r.append((d / m, d, m))
        for x, y in cfg.get('divisas') or []:
            d = _dist_segs(a, b, x, y)
            r.append((d / JANELA_ESC_LONGE, d, JANELA_ESC_LONGE))
        return min(r)

    # até onde dá pra correr sem sair do patamar
    t0 = t1 = 0.0
    if pav.escada:
        k, s0, s1, a, b = pav.escada['patamar']
        lim = (s0, s1) if abs(u[k]) > 0.7 else (a, b)
        eixo = k if abs(u[k]) > 0.7 else 1 - k
        ts = sorted(((x - c[eixo]) / u[eixo] for x in lim))
        t0, t1 = min(0.0, ts[0] + larg / 2.0 + 0.05), max(0.0, ts[1] - larg / 2.0 - 0.05)
    n = int((t1 - t0) / 0.05)
    pos = sorted([0.0] + [t0 + i * 0.05 for i in range(n + 1)], key=abs)
    tipos, normal = ('externa', 'nucleo'), (-u[1], u[0])
    pos = [t for t in pos if pav.parede_do_vao((c[0] + u[0] * t, c[1] + u[1] * t), normal, larg, tipos)] or [0.0]
    certas = [t for t in pos if folga(t)[0] >= 1.0 - 1e-6]
    if not certas:
        certas = [t for t in pos if folga(t, True)[0] >= 1.0 - 1e-6]
        if certas:
            a = (c[0] + u[0] * (certas[0] - larg / 2.0), c[1] + u[1] * (certas[0] - larg / 2.0))
            b = (a[0] + u[0] * larg, a[1] + u[1] * larg)
            for x, y, longe, v in outras:
                if _de_banho(v) and _dist_segs(a, b, x, y) < longe:
                    pav.vaos.remove(v)
                    pav.problemas.append(u"%s: o banheiro ficou sem janela, porque ela ficava a menos de 2 m da janela da "
                                         u"escada (NPT 011, 5.7.8.2). Prever exaustão" % v['nome'])
    t = certas[0] if certas else max(pos, key=lambda x: (round(folga(x)[0], 2), -abs(x)))
    if not certas:
        _, d, m = folga(t)
        pav.problemas.append(u"A janela da escada fica a %s m de outra abertura ou da divisa, e o mínimo é %s m (NPT 011, 5.7.8.2)"
                             % ((u"%.2f" % d).replace(".", ","), (u"%.2f" % m).replace(".", ",")))
    pav.vao('janela', (c[0] + u[0] * t, c[1] + u[1] * t), normal, larg, alt, JANELA_ESC_PEIT, None, tipos, u"Janela da escada")


def _ret_pol(r):
    return [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]


def montar(areas, P, cfg, layouts, h_piso, textos=True):
    """areas: saída de separar(). layouts: [(Apto, layout ou None)], na ordem de areas['aptos'].

    textos=False pula a procura do lugar dos textos, que é a parte demorada."""
    pav = Pavimento()
    P = anti_horario(P)
    lp = _lados(P)
    ee, en = cfg['esp_externa'], cfg['esp_nucleo']
    desvio = acab.osso(cfg, 'externa')[1]               # o reboco de fora é mais grosso que o de dentro
    eixo = afastar(P, [ee / 2.0 + desvio] * len(P))
    le = _lados(eixo)
    prontos = [(ap, o, lay.montar(ap, o) if o else None) for ap, o in layouts]

    # fachada, com o vão das varandas recuadas
    for (a, b), (p, q) in zip(lp, le):
        cortes = []
        for ap, o, g in prontos:
            if g and not g['varanda']['fora']:
                s, t = g['varanda']['guarda'][0]
                if _dist_linha(s, a, b)[0] < 0.02 and _dist_linha(t, a, b)[0] < 0.02:
                    cortes.append(tuple(sorted((_dist_linha(s, p, q)[1], _dist_linha(t, p, q)[1]))))
        u = _unit(p, q)
        for t0, t1 in _tirar((0.0, _d(p, q)), cortes, 0.15):
            pav.parede((p[0] + u[0] * t0, p[1] + u[1] * t0), (p[0] + u[0] * t1, p[1] + u[1] * t1), 'externa')

    # divisas entre apartamentos, corredor e sobras
    ln = _lados(areas['nucleo'])
    segs = []
    for pol in [a['pol'] for a in areas['aptos']] + areas['corredor'] + areas['sobras']:
        for a, b in _lados(pol):
            L = _d(a, b)
            if L < 0.01:
                continue
            u = _unit(a, b)
            cortes = lay._sobre(a, b, lp) + lay._sobre(a, b, ln)
            segs += [((a[0] + u[0] * t0, a[1] + u[1] * t0), (a[0] + u[0] * t1, a[1] + u[1] * t1))
                     for t0, t1 in _tirar((0.0, L), cortes)]
    for a, b in _pontas(_juntar(segs), lp, le, areas['nucleo'], en):
        pav.parede(a, b, 'divisa')

    # núcleo
    for a, b in _fora_da_fachada(_paredes_nucleo(areas['nucleo'], areas['pecas'], en, lp), le):
        pav.parede(a, b, 'nucleo')

    # dentro dos apartamentos
    for i, (ap, o, g) in enumerate(prontos):
        num = i + 1
        d = areas['aptos'][i]
        if g is None:
            pav.problemas.append(u"Apartamento %02d (%s) sem layout: ficou só o contorno" % (num, d['nome_tipo']))
            pav.ambientes.append({'nome': d['nome_tipo'], 'ponto': centro(ap.I), 'area': ap.area_livre, 'num': num, 'k': 1,
                                  'apto': i})
        else:
            for a, b in g['paredes']:
                pav.parede(a, b, 'interna')
            v = g['varanda']
            for a, b in v['paredes']:
                u = _unit(a, b)
                s = desvio if _dentro((_meio(a, b)[0] + u[1] * (ee / 2.0 + 0.1), _meio(a, b)[1] - u[0] * (ee / 2.0 + 0.1)),
                                      v['pol']) else -desvio
                pav.parede((a[0] - u[1] * s, a[1] + u[0] * s), (b[0] - u[1] * s, b[1] + u[0] * s), 'externa')
            pav.varandas.append({'pol': v['pol'], 'guarda': v['guarda'], 'area': v['area'], 'fora': v['fora'], 'apto': i,
                                 'paredes': v['paredes']})
            for k, c in enumerate(g['comodos']):
                pav.ambientes.append({'nome': c['nome'], 'ponto': c['ponto'] if c.get('ponto') else centro(c['pol']),
                                      'area': c['area'], 'num': num, 'k': k + 1, 'apto': i})
            pav.ambientes.append({'nome': u"Varanda", 'ponto': centro(v['pol']), 'area': None, 'num': num,
                                  'k': len(g['comodos']) + 1, 'apto': i, 'varanda': True})
            pav.moveis += [dict(m, apto=i) for m in g['moveis']]
    for i, (ap, o, g) in enumerate(prontos):
        nome = u"Apto %02d" % (i + 1)
        if g is None:
            en_ = ap.entrada
            dob = areas['aptos'][i]['dobradica'] or en_['p']
            pav.vao('porta', en_['m'], en_['n'], en_['larg'], PORTA_ALT, 0.0, _para(en_['m'], dob), ('divisa', 'nucleo'), nome)
            continue
        for p in g['portas']:
            if p['tipo'] == 'entrada':
                dob = areas['aptos'][i]['dobradica']
                dob = _para(p['c'], dob) if dob else p['dobradica']
                pav.vao('porta', p['c'], p['abre'], p['larg'], PORTA_ALT, 0.0, dob, ('divisa', 'nucleo'), nome)
            else:
                pav.vao('porta', p['c'], p['abre'], p['larg'], PORTA_ALT, 0.0, p['dobradica'], ('interna',), nome)
        for w in g['janelas']:
            pav.vao('janela', w['c'], w['n'], w['larg'], w['alt'], w['peit'], None, ('externa',), nome)
        w = g['varanda']['porta']
        pav.vao('correr', w['c'], w['n'], w['larg'], w['alt'], 0.0, None, ('externa',), nome)

    # portas do núcleo
    for v in areas['vaos']:
        if 'apto' in v:
            continue
        u = _unit(v['p'], v['q'])
        n = (-u[1], u[0])
        if v['elevador']:
            pav.vao('elevador', v['c'], n, v['larg'], PORTA_ALT, 0.0, None, ('nucleo',), u"Elevador")
        else:
            f = v['folha']
            if f and (f[0] - v['c'][0]) * n[0] + (f[1] - v['c'][1]) * n[1] < 0:
                n = (-n[0], -n[1])
            pav.vao('porta', v['c'], n, v['larg'], PORTA_ALT, 0.0, _para(v['c'], v['dobra'] or v['p']), ('nucleo',),
                    u"Núcleo")

    # laje e escada
    pav.laje = P
    pav.furos = [_ret_pol(_caixa(p)) for n, p in areas['pecas'] if n in FURADAS]
    pav.escada = _escada(areas['pecas'], areas['resgate'], [v for v in areas['vaos'] if 'apto' not in v], h_piso)
    if pav.escada:
        pav.furos.append(_ret_pol(pav.escada['furo']))
    else:
        pav.problemas.append(u"Escada não modelada: a caixa não bate com a altura do pavimento")
    if areas['janela']:
        _janela_escada(pav, areas['janela'], cfg, h_piso)

    # ambientes comuns
    for pol in areas['corredor']:
        for x in areas['vaos']:
            u = _unit(x['p'], x['q'])
            ps = [(x['c'][0] + s * -u[1] * 0.6, x['c'][1] + s * u[0] * 0.6) for s in (1, -1)]
            ps = [p for p in ps if _dentro(p, pol)]
            if ps:
                pav.ambientes.append({'nome': u"Corredor", 'ponto': ps[0], 'area': None, 'num': 0, 'k': 1, 'apto': None})
                break
    for n, pol in areas['pecas']:
        if n == u"Antecâmara":
            pav.ambientes.append({'nome': n, 'ponto': centro(pol), 'area': area(pol), 'num': 0, 'k': 2, 'apto': None})
        elif n == u"Escada":
            c = pav.escada['chegada'] if pav.escada else centro(pol)
            pav.ambientes.append({'nome': n, 'ponto': c, 'area': area(pol), 'num': 0, 'k': 3, 'apto': None})
    pav.prontos = prontos
    if not textos:
        return pav

    # lugar dos textos: longe dos móveis e das folhas das portas
    cheios = [m['ret'] for m in pav.moveis]
    for v in pav.vaos:
        if v['classe'] == 'porta':
            c, n, d, l = v['c'], v['n'], v['dobra'], v['larg']
            q = [(c[0] - d[0] * l / 2, c[1] - d[1] * l / 2),
                 (c[0] + d[0] * l / 2 + n[0] * l, c[1] + d[1] * l / 2 + n[1] * l)]
            cheios.append(_caixa(q))
    for i, (ap, o, g) in enumerate(prontos):
        a = areas['aptos'][i]
        p, q = a['porta']
        en_ = ap.entrada
        dob = a['dobradica'] or p
        d = _para(en_['m'], dob)                    # fora do apartamento, do lado da dobradiça
        pav.numeros.append((en_['m'][0] - en_['n'][0] * 0.35 + d[0] * 0.15, en_['m'][1] - en_['n'][1] * 0.35 + d[1] * 0.15))
        if not g:
            continue
        outros = [_caixa(c['pol']) for c in g['comodos'] if c['pol']]
        for c, amb in zip(g['comodos'], [x for x in pav.ambientes if x['apto'] == i]):
            pol = c['pol'] or ap.I
            amb['texto'] = _lugar_texto(pol, 0.62 if c['pol'] is None else 0.25 if c['tipo'] == 'banho' else 0.45, cheios, outros if c['pol'] is None else [],
                                        amb['ponto'])
    for amb in pav.ambientes:
        amb.setdefault('texto', amb['ponto'])
    return pav


def _lugar_texto(pol, meia, cheios, proibidos, reserva):
    """Centro de um texto de duas linhas dentro do contorno, por cima do mínimo de móveis."""
    x0, y0, x1, y1 = _caixa(pol)
    alto = 0.20
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    melhor = None
    n, m = int((x1 - x0) / 0.15) + 1, int((y1 - y0) / 0.15) + 1
    for i in range(n):
        for j in range(m):
            x, y = x0 + (i + 0.5) * (x1 - x0) / n, y0 + (j + 0.5) * (y1 - y0) / m
            r = (x - meia, y - alto, x + meia, y + alto)
            if [1 for p in _ret_pol(r) if not _dentro(p, pol)] or \
                    [1 for q in proibidos if r[0] < q[2] + 0.1 and q[0] - 0.1 < r[2] and r[1] < q[3] + 0.1 and q[1] - 0.1 < r[3]]:
                continue
            nota = sum(max(0.0, min(r[2], q[2]) - max(r[0], q[0])) * max(0.0, min(r[3], q[3]) - max(r[1], q[1]))
                       for q in cheios)
            nota = nota * 20.0 + 0.05 * math.hypot(x - cx, y - cy)
            if melhor is None or nota < melhor[0]:
                melhor = (nota, (x, y))
    return melhor[1] if melhor else reserva


def _para(c, p):
    """Direção de c pra p, com tamanho 1."""
    return _unit(c, p)


def montar_aptos(areas, P, cfg):
    """Os apartamentos prontos pro cálculo do layout."""
    lp, ln = _lados(anti_horario(P)), _lados(areas['nucleo'])
    return [lay.Apto(a, lp, ln, cfg) for a in areas['aptos']]


def divisas(predio):
    """Lados do lote que não dão pra rua, ou None se o lote não foi reconhecido."""
    if not predio.get('lote') or not predio.get('frentes'):
        return None
    return [l for i, l in enumerate(_lados(predio['lote'])) if i not in predio['frentes']]


def contexto(P, limite, fora=True):
    P = anti_horario(P)
    return {'P': P, 'lados_P': _lados(P), 'limite': limite, 'varanda_fora': fora and limite is not None}
