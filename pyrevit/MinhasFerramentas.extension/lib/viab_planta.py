# -*- coding: utf-8 -*-
"""Planta esquemática do pavimento tipo (Python puro, sem Revit).

Recebe o contorno do pavimento e as escolhas do menu e devolve variações de
planta: núcleo (escada e elevadores), corredor e apartamentos.

Como funciona:
1. gira o pavimento pra ficar alinhado com a frente do lote;
2. testa posições de corredor (paralelo ou perpendicular à frente, com ramal
   quando um trecho é fundo demais) e de núcleo;
3. reparte o que sobra entre os apartamentos, com cortes perpendiculares ao
   corredor, na proporção das áreas pedidas;
4. confere a norma (viab_norma.py) e ordena da melhor pra pior.

As áreas saem pelo eixo das divisões, sem descontar parede.
"""
from __future__ import division, print_function

import math

import viab_norma as norma
from viab_geometria import area, anti_horario, limpar
from viab_poligono import cortar, faixa, unir, em_comum, soma, centro

# ===================================================================
# VALORES ADOTADOS (não vêm de norma, pode mexer aqui)
# ===================================================================

PAREDE = 0.20             # paredes do núcleo
POCO = (1.80, 1.85)       # caixa de corrida (largura, profundidade): cabina de
                          # 1,10 x 1,40 m (8 pessoas), catálogo TKE de 2021
HALL = 1.50               # espaço na frente dos elevadores (giro da cadeira de rodas)
PORTA_APTO = 0.90
FOLHA_EXTRA = 0.10        # folha da porta corta-fogo: vão luz da norma mais 10 cm
SHAFT_MIN = 0.60          # faixa de shafts quando não sobra canto no núcleo
CONTATO_MIN = 1.10        # trecho de corredor que cada apartamento precisa ter
PROF_MAX = 12.0           # trecho mais fundo que isso ganha um ramal de corredor
ANTE_LIVRE = 1.50         # antecâmara: medida menor, ou a largura da escada se for maior
FACHADA_MIN = 2.8         # fachada mínima de qualquer apartamento
SOBRA_MIN = 14.0          # pedaço menor que isso não vira apartamento (m²)

# nome, área desejada (m²), dormitórios, fachada desejável (m)
TIPOS_PADRAO = [
    {'nome': 'Studio', 'alvo': 30.0, 'dorm': 0, 'fachada': 2.8},
    {'nome': '1 quarto', 'alvo': 40.0, 'dorm': 1, 'fachada': 4.0},
    {'nome': '2 quartos', 'alvo': 55.0, 'dorm': 2, 'fachada': 5.5},
    {'nome': '3 quartos', 'alvo': 75.0, 'dorm': 3, 'fachada': 8.0},
]
PROPORCAO_PADRAO = [0.25, 0.45, 0.30, 0.0]


# -------------------------------------------------------------------
# Núcleo: escada + elevadores
# -------------------------------------------------------------------
# Coordenadas do núcleo: s corre ao longo do corredor, t vai do corredor pra
# dentro do prédio. Cada peça é (tipo, s0, t0, s1, t1).
# Porta de abrir é (tipo, dobradiça, outra ponta, sentido): 'abrir' abre pra
# t (sempre pra dentro do prédio) e 'abrir_s' abre ao longo de s, pro lado do
# sentido (+1 ou -1). Os pontos ficam no eixo da parede.

def _escada_deitada(cfg, s0, t0, resgate, pecas, linhas):
    """Escada com os lanços paralelos ao corredor, chegada em s0.

    s0, t0 = canto interno da caixa. Devolve o comprimento interno."""
    L, esc = cfg['larg_escada'], cfg['escada']
    r = norma.RESGATE[1] if resgate else 0.0
    larg = 2 * L + norma.VAO_ENTRE_LANCOS
    ini = s0 + r + L
    fim = ini + esc['comprimento']
    comp = fim + L - s0
    pecas.append(('escada', s0, t0, s0 + comp, t0 + larg))
    # número ímpar: o lanço que chega tem um degrau a menos, e o patamar do meio cresce
    curto = esc['espelhos'] % 2
    for i in range(esc['pisos_lanco'] + 1):
        s = ini + i * esc['piso']
        linhas.append(((s, t0), (s, t0 + L)))
        if i <= esc['pisos_lanco'] - curto:
            linhas.append(((s, t0 + L + norma.VAO_ENTRE_LANCOS), (s, t0 + larg)))
    for t in (t0 + L, t0 + L + norma.VAO_ENTRE_LANCOS):
        linhas.append(((ini, t), (fim, t)))
    if resgate:
        a, b = norma.RESGATE
        m = t0 + larg - a
        pecas.append(('resgate', s0, m, s0 + b, m + a))
    return comp


def _escada_em_pe(cfg, s0, t0, resgate, pecas, linhas):
    """Escada com os lanços perpendiculares ao corredor, chegada em t0."""
    p2, l2 = [], []
    comp = _escada_deitada(cfg, t0, s0, resgate, p2, l2)
    pecas += [(n, b, a, d, c) for n, a, b, c, d in p2]
    linhas += [((b, a), (d, c)) for (a, b), (c, d) in l2]
    return comp


def _elevador(s0, t0, s1, t1, pecas, linhas):
    pecas.append(('elevador', s0, t0, s1, t1))
    linhas.append(((s0, t0), (s1, t1)))
    linhas.append(((s0, t1), (s1, t0)))


def _comp_escada(cfg, resgate):
    r = norma.RESGATE[1] if resgate else 0.0
    return r + 2 * cfg['larg_escada'] + cfg['escada']['comprimento']


def _larg_escada(cfg):
    return 2 * cfg['larg_escada'] + norma.VAO_ENTRE_LANCOS


def _duto(cfg, lado):
    """Outro lado do duto pra dar a área mínima, com um lado conhecido."""
    return max(norma.DUTO_LADO_MIN, norma.area_duto(cfg['n_antecamaras']) / lado)


def nucleo_linear(cfg, d):
    """Elevadores e escada em fila, com as portas direto no corredor."""
    e, (pl, pp), n = PAREDE, POCO, cfg['n_elev']
    tipo = cfg['tipo_escada']
    le = _larg_escada(cfg)
    prof = max(le + 2 * e, pp + 2 * e)
    if tipo == 'PF':
        c = max(norma.ANTECAMARA_MIN, 2.0)
        # antecâmara com a porta do corredor; dutos no fundo dela
        ld = (c - e) / 2.0
        if ld < norma.DUTO_LADO_MIN:
            return None
        pd = _duto(cfg, ld)
        prof = max(prof, e + _ante_livre(cfg) + e + pd + e)
    if d < prof - 1e-6:
        return None
    if tipo == 'EP' and d <= prof + 1.3:
        prof = d                    # escada encosta na fachada pra ter janela
    pecas, linhas, portas = [], [], []
    s = e
    for _ in range(n):
        _elevador(s, e, s + pl, e + pp, pecas, linhas)
        portas.append(('elevador', (s + pl / 2.0 - 0.4, 0.0), (s + pl / 2.0 + 0.4, 0.0)))
        s += pl + e
    if e + pp + e < prof - 0.3:
        pecas.append(('shaft', e, e + pp + e, s - e, prof - e))
    t0 = prof - e - le
    if t0 < e + 0.5:
        # sem canto sobrando: abre uma faixa de shafts
        pecas.append(('shaft', s, e, s + SHAFT_MIN, prof - e))
        s += SHAFT_MIN + e
    resgate = cfg['resgate']
    r = norma.RESGATE[1] if resgate else 0.0
    if tipo == 'PF':
        ta = prof - e - pd - e
        tp = max(t0, e) + 0.05
        if tp + cfg['folha'] > ta - 0.05:
            return None             # a porta da escada não cabe na antecâmara
        pecas.append(('antecamara', s, e, s + c, ta))
        pecas.append(('duto_e', s, ta + e, s + ld, prof - e))
        pecas.append(('duto_s', s + c - ld, ta + e, s + c, prof - e))
        portas.append(('abrir', (s + 0.15, e / 2.0), (s + 0.15 + cfg['folha'], e / 2.0), 1))
        s_porta = s + 0.6
        s += c + e
        comp = _escada_deitada(cfg, s, t0, resgate, pecas, linhas)
        portas.append(('abrir_s', (s - e / 2.0, tp), (s - e / 2.0, tp + cfg['folha']), 1))
        extra = c
    else:
        comp = _escada_deitada(cfg, s, t0, resgate, pecas, linhas)
        a = s + r + max(0.05, min(0.15, cfg['larg_escada'] - cfg['folha'] - 0.05))
        portas.append(('abrir', (a, t0 - e / 2.0), (a + cfg['folha'], t0 - e / 2.0), 1))
        if t0 - e > 0.05:           # recuo entre o corredor e a porta
            pecas.append(('hall', s, 0.0, s + r + cfg['larg_escada'], t0 - e))
            if t0 - e > 0.7:
                pecas.append(('shaft', s + r + cfg['larg_escada'] + e, e, s + comp, t0 - e))
        s_porta, extra = a + cfg['folha'] / 2.0, max(0.0, t0 - e)
    fim = s + comp
    return {'nome': 'em linha', 'W': fim + e, 'prof': prof, 'pecas': pecas, 'linhas': linhas,
            'portas': portas, 's_porta': s_porta, 'extra': extra,
            'patamar': (s, s + r + cfg['larg_escada']), 'caixa': (s - e, t0 - e, fim + e, prof)}


def _ante_livre(cfg):
    return max(ANTE_LIVRE, cfg['larg_escada'])


def nucleo_compacto(cfg, d):
    """Elevadores de frente pro corredor e a escada atrás deles."""
    e, (pl, pp), n = PAREDE, POCO, cfg['n_elev']
    tipo, resgate = cfg['tipo_escada'], cfg['resgate']
    r = norma.RESGATE[1] if resgate else 0.0
    pecas, linhas, portas = [], [], []
    comp, le = _comp_escada(cfg, resgate), _larg_escada(cfg)
    s = e
    for _ in range(n):
        _elevador(s, e, s + pl, e + pp, pecas, linhas)
        portas.append(('elevador', (s + pl / 2.0 - 0.4, 0.0), (s + pl / 2.0 + 0.4, 0.0)))
        s += pl + e
    frente = s                      # onde começa a passagem
    if tipo == 'PF':
        pas = _ante_livre(cfg)
        t_f = e + pp + e + SHAFT_MIN
        ld = (t_f - e - e) / 2.0
        pd = _duto(cfg, ld)
        W = frente + pas + e + pd + e
    else:
        pas = HALL
        W = frente + pas + e
        t_f = e + pp + e + SHAFT_MIN
    W = max(W, comp + 2 * e)
    prof = t_f + e + le + e
    if d < prof - 1e-6:
        return None
    if tipo == 'EP':
        if d > prof + 2.0:
            return None             # longe demais da fachada
        prof = d
    t_f = prof - e - le - e
    pecas.append(('shaft', e, e + pp + e, frente - e, t_f))
    # chegada da escada do lado da passagem: monta espelhado
    fs = W - e
    cheg = fs - r - cfg['larg_escada']      # o patamar do andar vai de cheg até fs
    if tipo == 'PF':
        ante, sd = frente, frente + pas + e
        if max(ante, cheg) + 0.05 + cfg['folha'] > ante + pas - 0.05:
            # a porta da escada cairia fora da antecâmara: troca de lugar com
            # os dutos, e a antecâmara fica encostada no patamar
            ante = fs - pas
            sd = ante - e - pd
            if sd - e - frente > 0.3:
                pecas.append(('shaft', frente, e, sd - e, t_f))
        pecas.append(('antecamara', ante, e, ante + pas, t_f))
        pecas.append(('duto_e', sd, e, sd + pd, e + ld))
        pecas.append(('duto_s', sd, t_f - ld, sd + pd, t_f))
        portas.append(('abrir', (ante + 0.15, e / 2.0), (ante + 0.15 + cfg['folha'], e / 2.0), 1))
    else:
        ante = frente
        pecas.append(('hall', frente, 0.0, W - e, t_f))
    p2, l2 = [], []
    t0 = prof - e - le
    _escada_deitada(cfg, 0.0, t0, resgate, p2, l2)
    if fs - comp - e > e + 0.5:     # canto que sobra do lado da escada
        pecas.append(('shaft', e, t0, fs - comp - e, prof - e))
    pecas += [(k, fs - c, b, fs - a, d2) for k, a, b, c, d2 in p2]
    linhas += [((fs - a, b), (fs - c, d2)) for (a, b), (c, d2) in l2]
    a = max(ante, cheg) + 0.05
    if a + cfg['folha'] > fs + 1e-6:
        return None                 # porta larga demais pro hall
    portas.append(('abrir', (a, t0 - e / 2.0), (a + cfg['folha'], t0 - e / 2.0), 1))
    return {'nome': 'compacto', 'W': W, 'prof': prof, 'pecas': pecas, 'linhas': linhas,
            'portas': portas, 's_porta': a + cfg['folha'] / 2.0, 'extra': t0 - e,
            'patamar': (cheg, fs), 'caixa': (fs - comp - e, t0 - e, fs + e, prof)}


def nucleo_profundo(cfg, d, lados):
    """Hall entrando do corredor, elevadores do lado, escada na fachada.

    Na escada protegida (EP) o hall segue do lado da escada até a fachada: a
    porta fica no patamar do andar, que é onde a norma pede a janela. Nas
    outras a escada fica no fim do hall."""
    e, (pl, pp), n = PAREDE, POCO, cfg['n_elev']
    tipo = cfg['tipo_escada']
    pf, ep = tipo == 'PF', tipo == 'EP'
    resgate = cfg['resgate'] and not pf      # na PF a área de resgate fica na antecâmara
    if n < lados:
        return None
    filas = int(math.ceil(n / float(lados)))
    le, comp = _larg_escada(cfg), _comp_escada(cfg, resgate)
    W = e + (pp + e) * lados + HALL + e
    W = max(W, le + 2 * e)
    ante = max(norma.ANTECAMARA_MIN, 2.0, _ante_livre(cfg)) if pf else 0.0
    s_hall = e + (pp + e if lados == 2 else 0.0)
    s_e = s_hall + (HALL + e if ep else 0.0)     # escada alinhada com o hall, ou do lado dele
    if s_e + le + e > W:
        W = s_e + le + e
    canto = W - e - (s_e + le + e)  # o que sobra do lado da escada
    if pf:
        ld = (ante - e) / 2.0
        pd = _duto(cfg, ld)
        if canto < pd:
            W += pd - canto
            canto = pd
    prof = filas * (pl + e) + e + (ante + e if pf else 0.0) + comp + e
    if d < prof - 1e-6 or d > prof + 2.5:
        return None
    folga = d - prof
    prof = d
    pecas, linhas, portas = [], [], []
    resto = n
    for f in range(filas):
        t = e + f * (pl + e)
        for lado in range(lados):
            if resto <= 0:          # vaga de elevador que não foi usada
                pecas.append(('shaft', e, t, e + pp, t + pl))
                break
            resto -= 1
            if lado == 0:
                a = s_hall + HALL + e
                _elevador(a, t, a + pp, t + pl, pecas, linhas)
                sp = s_hall + HALL
            else:
                _elevador(e, t, e + pp, t + pl, pecas, linhas)
                sp = s_hall
            portas.append(('elevador', (sp, t + pl / 2.0 - 0.4), (sp, t + pl / 2.0 + 0.4)))
    t_h = e + filas * (pl + e) - e + folga
    pecas.append(('hall', s_hall, 0.0, s_hall + HALL, prof - e if ep else t_h))
    if folga - e > 0.3:
        pecas.append(('shaft', s_hall + HALL + e, t_h - folga + e, W - e, t_h))
        if lados == 2:
            pecas.append(('shaft', e, t_h - folga + e, s_hall - e, t_h))
    t = t_h + e
    if not ep and s_e + 0.05 + cfg['folha'] > s_hall + HALL + 1e-6:
        return None                 # porta larga demais pro hall
    if ep:
        # a escada chega do lado da fachada: monta e vira de ponta-cabeça
        p2, l2 = [], []
        _escada_em_pe(cfg, s_e, 0.0, resgate, p2, l2)
        T = prof - e
        pecas += [(k, a, T - d2, c, T - b) for k, a, b, c, d2 in p2]
        linhas += [((a, T - b), (c, T - d2)) for (a, b), (c, d2) in l2]
        tp = T - (norma.RESGATE[1] if resgate else 0.0) - cfg['larg_escada'] + 0.05
        # dobradiça longe dos degraus, pra folha aberta não ficar na frente deles
        portas.append(('abrir_s', (s_e - e / 2.0, tp + cfg['folha']), (s_e - e / 2.0, tp), 1))
        extra = tp + cfg['folha'] / 2.0
    elif pf:
        pecas.append(('antecamara', s_e, t, s_e + le, t + ante))
        if cfg['resgate']:
            pecas.append(('resgate', s_e + le - norma.RESGATE[0], t + ante - norma.RESGATE[1], s_e + le, t + ante))
        sd = s_e + le + e
        pecas.append(('duto_e', sd, t, sd + pd, t + ld))
        pecas.append(('duto_s', sd, t + ante - ld, sd + pd, t + ante))
        a = s_e + 0.05
        portas.append(('abrir', (a, t_h + e / 2.0), (a + cfg['folha'], t_h + e / 2.0), 1))
        if s_e > e + 0.7:
            pecas.append(('shaft', e, t, s_e - e, t + ante))
        t += ante + e
        portas.append(('abrir', (a, t - e / 2.0), (a + cfg['folha'], t - e / 2.0), 1))
        extra = t_h
    else:
        a = s_e + 0.05
        portas.append(('abrir', (a, t_h + e / 2.0), (a + cfg['folha'], t_h + e / 2.0), 1))
        extra = t_h
    if not ep:
        _escada_em_pe(cfg, s_e, t, resgate, pecas, linhas)
    canto_e = s_hall - e if ep else s_e - e
    if canto_e > e + 0.5:
        pecas.append(('shaft', e, t, canto_e, prof - e))
    if W - e - (s_e + le + e) > 0.5:
        pecas.append(('shaft', s_e + le + e, t, W - e, prof - e))
    return {'nome': 'profundo', 'W': W, 'prof': prof, 'pecas': pecas, 'linhas': linhas,
            'portas': portas, 's_porta': s_hall + HALL / 2.0, 'extra': extra,
            'patamar': (s_e, s_e + le), 'caixa': (s_e - e, t - e, s_e + le + e, prof)}


def _espelhar(m):
    W = m['W']
    r = dict(m)
    r['pecas'] = [(k, W - c, b, W - a, d) for k, a, b, c, d in m['pecas']]
    r['linhas'] = [((W - a, b), (W - c, d)) for (a, b), (c, d) in m['linhas']]
    # a porta que abre ao longo do corredor também troca de sentido
    r['portas'] = [(p[0], (W - p[1][0], p[1][1]), (W - p[2][0], p[2][1])) +
                   ((-p[3],) if p[0] == 'abrir_s' else p[3:]) for p in m['portas']]
    r['s_porta'] = W - m['s_porta']
    r['patamar'] = (W - m['patamar'][1], W - m['patamar'][0])
    a, b, c, d = m['caixa']
    r['caixa'] = (W - c, b, W - a, d)
    return r


def modulos(cfg, d):
    ms = [nucleo_linear(cfg, d), nucleo_compacto(cfg, d),
          nucleo_profundo(cfg, d, 1), nucleo_profundo(cfg, d, 2)]
    return [m for m in ms if m]


# -------------------------------------------------------------------
# Faixas de apartamentos ao longo do corredor
# -------------------------------------------------------------------

class Banco(object):
    """Faixa de um lado do corredor, em coordenadas próprias: s ao longo do
    corredor, t do corredor pra fachada."""

    def __init__(self, pol, eixo, base, sinal, corr):
        self.eixo, self.base, self.sinal, self.corr = eixo, base, sinal, corr
        self.pol = self.loc(pol)
        self.lo = min(p[0] for p in self.pol)
        self.hi = max(p[0] for p in self.pol)
        # descontando a ponta torta (lado do lote fora do esquadro)
        self.lo2 = max([p[0] for p in self.pol if p[0] < self.lo + 1.0])
        self.hi2 = min([p[0] for p in self.pol if p[0] > self.hi - 1.0])
        if self.hi2 - self.lo2 < 1.0:
            self.lo2, self.hi2 = self.lo, self.hi

    def p_loc(self, p):
        if self.eixo == 0:
            return (p[0], (p[1] - self.base) * self.sinal)
        return (p[1], (p[0] - self.base) * self.sinal)

    def p_fora(self, q):
        if self.eixo == 0:
            return (q[0], self.base + self.sinal * q[1])
        return (self.base + self.sinal * q[1], q[0])

    def loc(self, pol):
        return anti_horario([self.p_loc(p) for p in pol])

    def fora(self, pol):
        return anti_horario([self.p_fora(q) for q in pol])

    def preparar_fachada(self, segs_P):
        """Trechos de s que têm fachada de frente pro corredor."""
        self.d_med = area(self.pol) / max(0.5, self.hi - self.lo)
        self.fachs = []
        for p, q in em_comum(self.fora(self.pol), segs_P):
            u, v = self.p_loc(p)[0], self.p_loc(q)[0]
            if abs(u - v) > 0.6:
                self.fachs.append((min(u, v), max(u, v)))

    def escuro(self, a, z):
        """Área entre a e z sem fachada na frente."""
        if z - a < 0.5:
            return 0.0
        livre = sum(max(0.0, min(z, v) - max(a, u)) for u, v in self.fachs)
        falta = z - a - livre
        return falta * self.d_med if falta > 0.8 else 0.0

    def prof(self, a, b):
        """Menor profundidade livre entre s = a e s = b."""
        ss = [a + 0.02, b - 0.02, (a + b) / 2.0]
        for p in self.pol:
            if a + 0.02 < p[0] < b - 0.02:
                ss += [p[0] - 0.01, p[0] + 0.01]
        d = None
        n = len(self.pol)
        for s in ss:
            ts = []
            for i in range(n):
                (x1, y1), (x2, y2) = self.pol[i], self.pol[(i + 1) % n]
                if (x1 > s) != (x2 > s):
                    t = y1 + (y2 - y1) * (s - x1) / (x2 - x1)
                    if t > 0.01:
                        ts.append(t)
            v = min(ts) if ts else 0.0
            d = v if d is None else min(d, v)
        return d


def _area_ate(pol, c):
    """Área do pedaço com s < c (recorte de meio plano)."""
    s = 0.0
    n = len(pol)
    x0 = y0 = None
    px = py = None
    x1, y1 = pol[-1]
    for i in range(n):
        x2, y2 = pol[i]
        if (x1 < c) != (x2 < c):
            y = y1 + (y2 - y1) * (c - x1) / (x2 - x1)
            if x0 is None:
                x0, y0 = c, y
            else:
                s += px * y - c * py
            px, py = c, y
        if x2 < c:
            if x0 is None:
                x0, y0 = x2, y2
            else:
                s += px * y2 - x2 * py
            px, py = x2, y2
        x1, y1 = x2, y2
    if x0 is None:
        return 0.0
    s += px * y0 - x0 * py
    return s / 2.0


def _fach_ate(fach, a, z):
    """Fachada do pedaço entre s = a e s = z. fach = [(s0, s1, comprimento)]."""
    v = 0.0
    for s0, s1, L in fach:
        if s1 - s0 < 0.6:           # parede de ponta
            if s0 >= a - 0.05 and s1 <= z + 0.05:
                v += L
        else:
            v += L * max(0.0, min(z, s1) - max(a, s0)) / (s1 - s0)
    return v


def _cortes_fach(pol, alvos, lo, hi, fach):
    """Cortes por área, mas sem deixar a ponta do trecho sem janela: se a
    ponta não tem fachada, o apartamento dela avança até ter."""
    a, z = lo, hi
    ini, fim = [], []
    alvos = list(alvos)
    if len(alvos) > 1:
        cs = _cortes(pol, alvos, lo, hi)
        if _fach_ate(fach, lo, cs[0]) < FACHADA_MIN and _fach_ate(fach, lo, hi) > FACHADA_MIN:
            x0, x1 = cs[0], hi
            for _ in range(20):
                m = (x0 + x1) / 2.0
                if _fach_ate(fach, lo, m) < FACHADA_MIN:
                    x0 = m
                else:
                    x1 = m
            a = x1
            ini = [a]
            alvos = alvos[1:]
        if len(alvos) > 1 and _fach_ate(fach, cs[-1], hi) < FACHADA_MIN and _fach_ate(fach, a, hi) > FACHADA_MIN:
            x0, x1 = a, cs[-1]
            for _ in range(20):
                m = (x0 + x1) / 2.0
                if _fach_ate(fach, m, hi) < FACHADA_MIN:
                    x1 = m
                else:
                    x0 = m
            z = x0
            fim = [z]
            alvos = alvos[:-1]
        if not ini and not fim:
            return cs
        if z - a < CONTATO_MIN:
            return None
    return ini + _cortes(pol, alvos, a, z) + fim


def _cortes(pol, areas, lo, hi):
    """Posições s que repartem o polígono nas áreas pedidas (proporcional)."""
    base, total = _area_ate(pol, lo), _area_ate(pol, hi + 1e-6)
    k = (total - base) / sum(areas)
    out, ac = [], base
    a = lo
    for v in areas[:-1]:
        ac += v * k
        x0, x1 = a, hi
        f0, f1 = _area_ate(pol, x0) - ac, total - ac
        for _ in range(40):
            # falsa posição com um passo de bisseção, chega rápido
            x = x0 - f0 * (x1 - x0) / (f1 - f0) if f1 - f0 > 1e-9 else (x0 + x1) / 2.0
            f = _area_ate(pol, x) - ac
            if abs(f) < 1e-3:
                break
            if f < 0:
                x0, f0 = x, f
            else:
                x1, f1 = x, f
            m = (x0 + x1) / 2.0
            f = _area_ate(pol, m) - ac
            if f < 0:
                x0, f0 = m, f
            else:
                x1, f1 = m, f
        out.append(x)
        a = x
    return out


def _distribuir(areas_seg, tipos):
    """Quantos apartamentos de cada tipo vão em cada trecho.

    Procura a divisão em que todos crescem ou encolhem por igual em relação à
    área desejada. Devolve lista de tuplas de quantidades, ou None."""
    alvo = [t['alvo'] for t in tipos]
    qtd = tuple(int(t['qtd']) for t in tipos)
    soma_alvo = sum(a * q for a, q in zip(alvo, qtd))
    k = sum(areas_seg) / soma_alvo
    combos = []
    for S in areas_seg:
        c = [((), 0.0)]
        for i in range(len(tipos)):
            novo = []
            for q, s in c:
                for j in range(qtd[i] + 1):
                    v = s + j * alvo[i] * k
                    if v > S * 1.7:
                        break
                    novo.append((q + (j,), v))
            c = novo
        ops = []
        for q, v in c:
            if v > S * 0.6:
                r = math.log(v / S)
                ops.append((r * r * max(1, sum(q)), q))
        ops.sort()
        combos.append(ops[:14])
    # resolve do último trecho pro primeiro, guardando o melhor por sobra
    estados = {tuple([0] * len(tipos)): (0.0, [])}
    for ops in combos:
        novo = {}
        for usado in sorted(estados):
            custo, lista = estados[usado]
            for c, q in ops:
                u = tuple(a + b for a, b in zip(usado, q))
                if [1 for a, b in zip(u, qtd) if a > b]:
                    continue
                v = custo + c
                if u not in novo or v < novo[u][0]:
                    novo[u] = (v, lista + [q])
        if len(novo) > 400:
            novo = dict(sorted(novo.items(), key=lambda kv: (kv[1][0], kv[0]))[:400])
        estados = novo
    r = estados.get(qtd)
    return r[1] if r else None


def _ordem(q, tipos, canto_ini, canto_fim):
    """Ordem dos apartamentos no trecho: os maiores nas pontas com esquina."""
    un = []
    for i in range(len(q)):
        un += [i] * q[i]
    un.sort(key=lambda i: tipos[i]['alvo'])
    if canto_ini and canto_fim:
        esq, dir_ = [], []
        while un:
            esq.append(un.pop())
            if un:
                dir_.append(un.pop())
        return esq + dir_[::-1]
    return un[::-1] if canto_ini else un


# -------------------------------------------------------------------
# Montagem de uma planta
# -------------------------------------------------------------------

def _maior(pols):
    return max(pols, key=area) if pols else None


def _reflexos(b):
    """Posições onde a profundidade da faixa muda de verdade (mais de 1,5 m)."""
    ss = sorted(set([round(p[0], 3) for p in b.pol]))
    out = []
    for s in ss:
        if s < b.lo + 2.0 or s > b.hi - 2.0:
            continue
        a = b.prof(s - 1.0, s - 0.1)
        c = b.prof(s + 0.1, s + 1.0)
        if abs(a - c) > 1.5 and (not out or s - out[-1] > 1.5):
            out.append(s)
    return out


def _esqueletos(P, w, profs):
    """Posições de corredor: devolve dicts com M, ramais e bancos."""
    ys = [p[1] for p in P]
    y0, y1 = min(ys), max(ys)
    tudo = Banco(P, 0, y0 - 1.0, 1, 'M')
    cortes_x = [tudo.lo] + sorted(set(
        [round(p[0], 2) for p in P if tudo.lo + 2 < p[0] < tudo.hi - 2])) + [tudo.hi]
    vaos = []
    for a, b in zip(cortes_x, cortes_x[1:]):
        if b - a < 2.0:
            continue
        for q in faixa(P, 0, a, b):
            yy = [p[1] for p in q]
            vaos.append((max(sorted(yy)[:2]), min(sorted(yy)[-2:])))
    ycs = [(y0 + y1) / 2.0]
    for a, b in vaos:
        ycs.append((a + b) / 2.0)
        for d in profs:
            ycs += [a + d + w / 2.0, b - d - w / 2.0]
        ycs += [a + w / 2.0, b - w / 2.0]
    vistos = []
    for yc in ycs:
        if yc - w / 2.0 < y0 - 0.01 or yc + w / 2.0 > y1 + 0.01:
            continue
        if [1 for v in vistos if abs(v - yc) < 0.35]:
            continue
        vistos.append(yc)
    out = []
    for yc in vistos:
        M = faixa(P, 1, yc - w / 2.0, yc + w / 2.0)
        if len(M) != 1:
            continue
        bancos, fundos = [], []
        for pols, base, sinal in ((cortar(P, 1, yc - w / 2.0)[0], yc - w / 2.0, -1),
                                  (cortar(P, 1, yc + w / 2.0)[1], yc + w / 2.0, 1)):
            for pol in pols:
                if area(pol) < 2.0:
                    continue
                b = Banco(pol, 0, base, sinal, 'M')
                cs = [b.lo] + _reflexos(b) + [b.hi]
                for i in range(len(cs) - 1):
                    q = _maior(faixa(b.pol, 0, cs[i], cs[i + 1]))
                    if q is None or area(q) < 2.0:
                        continue
                    sb = Banco(b.fora(q), 0, base, sinal, 'M')
                    d = b.prof(sb.lo2 + 0.1, sb.hi2 - 0.1)
                    viz_e = i > 0 and b.prof(cs[i - 1] + 0.1, cs[i] - 0.1) < d - 1.5
                    viz_d = i < len(cs) - 2 and b.prof(cs[i + 1] + 0.1, cs[i + 2] - 0.1) < d - 1.5
                    if d > PROF_MAX and sb.hi - sb.lo > w + 5.0:
                        fundos.append((sb, viz_e, viz_d))
                    else:
                        bancos.append(sb)
        if not fundos:
            out.append({'yc': yc, 'M': M[0], 'bancos': bancos, 'ramais': []})
            continue
        if len(fundos) > 2:
            continue
        opcoes = []
        for sb, viz_e, viz_d in fundos:
            c = (sb.lo + sb.hi - w) / 2.0
            o = [c]
            for d in profs:
                if viz_e:
                    o.append(sb.lo + d)
                if viz_d:
                    o.append(sb.hi - d - w)
            o = [x for x in o if sb.lo + 2.5 < x and x + w < sb.hi - 2.5]
            r = []
            for x in o:
                if not [1 for v in r if abs(v - x) < 0.35]:
                    r.append(x)
            opcoes.append(r[:5])
        combos = [[x] for x in opcoes[0]]
        for o in opcoes[1:]:
            combos = [c + [x] for c in combos for x in o]
        for combo in combos:
            bs, ramais = list(bancos), []
            ok = True
            for (sb, _, _), bx in zip(fundos, combo):
                pol = sb.fora(sb.pol)
                esq = _maior(cortar(pol, 0, bx)[0])
                dir_ = _maior(cortar(pol, 0, bx + w)[1])
                S = _maior(faixa(pol, 0, bx, bx + w))
                if not (esq and dir_ and S):
                    ok = False
                    break
                k = len(ramais)
                # nos ramais, s cresce a partir do corredor principal
                b1 = Banco(esq, 1, bx, -1, k)
                b2 = Banco(dir_, 1, bx + w, 1, k)
                bs += [b1, b2]
                ramais.append({'x': bx, 'pol': S, 'base': sb.base, 'sinal': sb.sinal,
                               'bancos': (b1, b2)})
            if ok:
                out.append({'yc': yc, 'M': M[0], 'bancos': bs, 'ramais': ramais})
    return out


def _frente_ramal(r):
    """+1 se o ramal vai pra y crescente, -1 se vai pra y decrescente."""
    return r['sinal']


def _montar(P, segs_P, esq, ib, s0, m, cfg, tipos, w):
    """Monta e avalia uma planta. Devolve dict ou None se não der."""
    e_seg = []
    b0 = esq['bancos'][ib]
    s1 = s0 + m['W']
    nuc = atras = None
    for i, b in enumerate(esq['bancos']):
        if i != ib:
            e_seg.append({'b': b, 'pol': b.pol, 'a': b.lo, 'z': b.hi})
            continue
        ant = _maior(cortar(b.pol, 0, s0)[0]) if s0 - b.lo > 0.05 else None
        dep = _maior(cortar(b.pol, 0, s1)[1]) if b.hi - s1 > 0.05 else None
        miolo = _maior(faixa(b.pol, 0, s0, s1))
        if miolo is None:
            return None
        d = b.prof(s0, s1)
        prof_n = m['prof']
        # lasca torta entre o núcleo e a parede da ponta fica no núcleo
        lascas = [q for q in (ant, dep) if q is not None and area(q) < 4.0]
        if lascas:
            miolo = _maior(unir([miolo] + lascas))
            ant = None if ant is not None and area(ant) < 4.0 else ant
            dep = None if dep is not None and area(dep) < 4.0 else dep
        if d - prof_n < 2.6:
            nuc = miolo
        else:
            nuc = _maior(cortar(miolo, 1, prof_n)[0])
            atras = _maior(cortar(miolo, 1, prof_n)[1])
        ps = [('ant', ant), ('dep', dep)]
        if atras is not None:
            # o que fica atrás do núcleo vai pro vizinho com menos fachada
            viz = [(soma(em_comum(b.fora(q), segs_P)), k) for k, (_, q) in enumerate(ps)
                   if q is not None and area(q) > 6.0]
            if not viz:
                return None
            k = min(viz)[1]
            j = _maior(unir([ps[k][1], atras]))
            ps[k] = (ps[k][0], j)
        for nome, q in ps:
            if q is None:
                continue
            e_seg.append({'b': b, 'pol': q, 'a': b.lo if nome == 'ant' else s1,
                          'z': s0 if nome == 'ant' else b.hi})
    sobras, segs = [], []
    for g in e_seg:
        g['area'] = area(g['pol'])
        g['fach'] = soma(em_comum(g['b'].fora(g['pol']), segs_P))
        if g['area'] < SOBRA_MIN or g['fach'] < 2.0:
            sobras.append(g)
        else:
            segs.append(g)
    if not segs:
        return None
    dist = _distribuir([g['area'] for g in segs], tipos)
    if dist is None:
        return None
    usados = []
    for g, q in zip(segs, dist):
        if sum(q) == 0:
            sobras.append(g)
            continue
        b = g['b']
        # esquina: a ponta do trecho tem fachada
        pt = b.fora(g['pol'])
        lo, hi = min(p[0] for p in g['pol']), max(p[0] for p in g['pol'])
        fs = []
        for f in em_comum(pt, segs_P):
            s_0, s_1 = b.p_loc(f[0])[0], b.p_loc(f[1])[0]
            fs.append((min(s_0, s_1), max(s_0, s_1), soma([f])))
        g['fs'] = fs
        ini = sum(L for s_0, s_1, L in fs if s_1 < lo + 1.0)
        fim = sum(L for s_0, s_1, L in fs if s_0 > hi - 1.0)
        # maiores nas esquinas e também nas pontas sem fachada
        g['un'] = _ordem(q, tipos, ini > 3.0 or _fach_ate(fs, lo, lo + 2.5) < 1.0,
                         fim > 3.0 or _fach_ate(fs, hi - 2.5, hi) < 1.0)
        g['lo'], g['hi'] = lo, hi
        usados.append(g)

    # corredor: só até a porta do último apartamento; a ponta que sobra vai
    # pro apartamento da ponta
    ramais = esq['ramais']
    yc = esq['yc']
    mx = [p[0] for p in esq['M']]
    M0, M1 = min(mx), max(mx)
    for g in usados:
        g['extra'] = []
    corr_M, corr_R = (M0, M1), [None] * len(ramais)
    for passo in range(3):
        for g in usados:
            pol = g['pol']
            if g['extra']:
                u = unir([pol] + g['extra'])
                pol = u[0] if u else pol
            g['pol2'] = pol
            lo, hi = min(p[0] for p in pol), max(p[0] for p in pol)
            cs = _cortes_fach(pol, [tipos[i]['alvo'] for i in g['un']], lo, hi, g['fs'])
            if cs is None:
                return None
            g['cs'] = [lo] + cs + [hi]
            # trecho de cada apartamento que encosta no corredor
            g['tr'] = [(max(a, g['a']), min(z, g['z'])) for a, z in zip(g['cs'], g['cs'][1:])]
            for a, z in g['tr']:
                if z - a < CONTATO_MIN:
                    return None
        if passo == 2:
            break
        # até onde cada corredor precisa ir
        ini_M, fim_M = [], []
        prec_R = [[] for _ in ramais]
        for g in usados:
            b = g['b']
            for a, z in g['tr']:
                if b.corr == 'M':
                    ini_M.append(z - CONTATO_MIN)
                    fim_M.append(a + CONTATO_MIN)
                else:
                    r = ramais[b.corr]
                    prec_R[b.corr].append(a + CONTATO_MIN if r['sinal'] > 0 else z - CONTATO_MIN)
        if b0.corr == 'M':
            ini_M.append(s0)
            fim_M.append(s1)
        else:
            r = ramais[b0.corr]
            prec_R[b0.corr].append(s1 if r['sinal'] > 0 else s0)
        for r in ramais:
            ini_M.append(r['x'])
            fim_M.append(r['x'] + w)
        m0, m1 = max(M0, min(ini_M)), min(M1, max(fim_M))
        if m0 - M0 < 0.8:
            m0 = M0
        if M1 - m1 < 0.8:
            m1 = M1
        corr_M = (m0, m1)
        for g in usados:
            g['extra'] = []
        ponta = []
        if m0 > M0:
            ponta.append(('ini', M0, m0))
        if m1 < M1:
            ponta.append(('fim', m1, M1))
        for lado, a, z in ponta:
            t = _maior(faixa(esq['M'], 0, a, z))
            if t is None:
                continue
            cand = []
            for ig, g in enumerate(usados):
                viz = soma(em_comum(g['b'].fora(g['pol']), [(t[i], t[(i + 1) % len(t)]) for i in range(len(t))]))
                if viz > (z - a) * 0.8:
                    prof = g['area'] / max(1.0, g['hi'] - g['lo'])
                    cand.append((prof, ig, g))
            if not cand:
                corr_M = (min(corr_M[0], a), max(corr_M[1], z))
                continue
            g = min(cand)[2]
            g['extra'].append(g['b'].loc(t))
        for k, r in enumerate(ramais):
            ry = [p[1] for p in r['pol']]
            if r['sinal'] > 0:
                f, lim = max(prec_R[k]) if prec_R[k] else r['base'] + 1.2, max(ry)
                if lim - f < 0.8:
                    f = lim
                corr_R[k] = (r['base'], f)
                a, z = f, lim
            else:
                f, lim = min(prec_R[k]) if prec_R[k] else r['base'] - 1.2, min(ry)
                if f - lim < 0.8:
                    f = lim
                corr_R[k] = (f, r['base'])
                a, z = lim, f
            if z - a > 0.05:
                t = _maior(faixa(r['pol'], 1, a, z))
                cand = [(g['area'] / max(1.0, g['hi'] - g['lo']), ig, g) for ig, g in enumerate(usados) if g['b'].corr == k
                        and (g['hi'] > z - 0.5 if r['sinal'] > 0 else g['lo'] < a + 0.5)]
                if t is None or not cand:
                    corr_R[k] = (min(corr_R[k][0], a), max(corr_R[k][1], z))
                    continue
                g = min(cand)[2]
                g['extra'].append(g['b'].loc(t))

    # corredor final
    pcs = [_maior(faixa(esq['M'], 0, corr_M[0], corr_M[1]))]
    for k, r in enumerate(ramais):
        pcs.append(_maior(faixa(r['pol'], 1, corr_R[k][0], corr_R[k][1])))
    corredor = unir([p for p in pcs if p])
    if len(corredor) != 1:
        return None
    corredor = corredor[0]
    segs_C = [(corredor[i], corredor[(i + 1) % len(corredor)]) for i in range(len(corredor))]
    ext = (corr_M[1] - corr_M[0]) + sum(b - a for a, b in corr_R)

    # apartamentos
    aptos, area_apt = [], 0.0
    s_esc = s0 + m['s_porta']
    porta_esc = b0.p_fora((s_esc, 0.0))

    def caminho(q, b):
        """Distância pelo corredor da porta q até a porta da escada.

        Quem não está do mesmo lado do núcleo ainda atravessa o corredor."""
        corr = b.corr
        travessia = 0.0 if b is b0 else w
        if corr == b0.corr and corr != 'M':
            return abs(q[1] - porta_esc[1]) + travessia
        d = abs((ramais[corr]['x'] + w / 2.0 if corr != 'M' else q[0]) -
                (ramais[b0.corr]['x'] + w / 2.0 if b0.corr != 'M' else porta_esc[0]))
        if corr != 'M':
            d += abs(q[1] - yc)
        if b0.corr != 'M':
            d += abs(porta_esc[1] - yc)
        return d + travessia

    for g in usados:
        b = g['b']
        for i, un in enumerate(g['un']):
            pol = _maior(faixa(g['pol2'], 0, g['cs'][i], g['cs'][i + 1]))
            if pol is None:
                return None
            pf = b.fora(pol)
            fach = soma(em_comum(pf, segs_P))
            # porta: na ponta do trecho mais perto da escada
            a, z = g['tr'][i]
            lim = corr_M if b.corr == 'M' else corr_R[b.corr]
            a, z = max(a, lim[0]), min(z, lim[1])
            if z - a < PORTA_APTO + 0.1:
                return None
            alvo_s = s_esc if b.corr == b0.corr else \
                ((ramais[b0.corr]['x'] if b0.corr != 'M' else porta_esc[0]) if b.corr == 'M' else yc)
            if alvo_s <= (a + z) / 2.0:
                pa = a + 0.15 if z - a > PORTA_APTO + 0.3 else (a + z - PORTA_APTO) / 2.0
                pb = pa + PORTA_APTO
            else:
                pb = z - 0.15 if z - a > PORTA_APTO + 0.3 else (a + z + PORTA_APTO) / 2.0
                pa = pb - PORTA_APTO
            q = b.p_fora(((pa + pb) / 2.0, 0.0))
            # anda em L dentro do apartamento, não em linha reta
            interno = max(abs(v[0] - q[0]) + abs(v[1] - q[1]) for v in pf)
            d = caminho(q, b) + m['extra']
            t = tipos[un]
            A = area(pf)
            area_apt += A
            aptos.append({'tipo': un, 'nome_tipo': t['nome'], 'dorm': t['dorm'], 'pol': pf, 'area': A,
                          'fachada': fach, 'fachada_min': t['fachada'], 'dist': d, 'interno': interno,
                          'pop': norma.populacao_apto(t['dorm'], A),
                          'porta': (b.p_fora((pa, 0.0)), b.p_fora((pb, 0.0)), b.p_fora((pa, PORTA_APTO)))})

    nucleo = {'pol': b0.fora(nuc), 'nome': m['nome'],
              'pecas': [], 'linhas': [], 'portas': [], 'tipo': cfg['tipo_escada']}
    for k, a, c, d2, e2 in m['pecas']:
        q = [(a + s0, c), (d2 + s0, c), (d2 + s0, e2), (a + s0, e2)]
        nucleo['pecas'].append((k, b0.fora(q)))
    for p, q in m['linhas']:
        nucleo['linhas'].append((b0.p_fora((p[0] + s0, p[1])), b0.p_fora((q[0] + s0, q[1]))))
    for pt in m['portas']:
        p, q = pt[1], pt[2]
        L = (q[0] - p[0], q[1] - p[1])
        if pt[0] == 'elevador':
            nucleo['portas'].append(('elevador', b0.p_fora((p[0] + s0, p[1])), b0.p_fora((q[0] + s0, q[1])), None))
        else:                       # abre no sentido da fuga: pra dentro da escada
            f = pt[3] * math.hypot(*L)
            ab = (p[0], p[1] + f) if pt[0] == 'abrir' else (p[0] + f, p[1])
            nucleo['portas'].append(('porta', b0.p_fora((p[0] + s0, p[1])), b0.p_fora((q[0] + s0, q[1])),
                                     b0.p_fora((ab[0] + s0, ab[1]))))

    total = area(P)
    n_fach = [a for a in aptos if a['fachada'] < a['fachada_min'] - 0.05]
    sem_fach = [a for a in aptos if a['fachada'] < 1.5]
    k_med = area_apt / sum(t['alvo'] * t['qtd'] for t in tipos)
    desvio = sum(abs(math.log(a['area'] / (k_med * tipos[a['tipo']]['alvo']))) for a in aptos) / len(aptos)
    pop = sum(a['pop'] for a in aptos)
    pior = max(a['dist'] + (a['interno'] if a['interno'] > norma.CAMINHO_INTERNO_MAX else 0.0) for a in aptos)
    a_sobra = sum(area(g['pol']) for g in sobras)
    nota = area_apt / total - 0.5 * a_sobra / total
    nota -= 0.12 * sum(math.log(a['area'] / (k_med * tipos[a['tipo']]['alvo'])) ** 2 for a in aptos)
    nota -= sum(0.03 * (1 - a['fachada'] / a['fachada_min']) + 0.008 for a in n_fach)
    nota -= 5.0 * len(sem_fach)
    nota -= 1.0 * (pior > cfg['dist_max'])
    # apartamento comprido demais (fundo em relação à fachada)
    nota -= sum(0.01 * max(0.0, a['area'] / max(1.0, a['fachada']) - 9.5) for a in aptos)
    return {'P': P, 'corredor': corredor, 'nucleo': nucleo, 'aptos': aptos,
            'sobras': [g['b'].fora(g['pol']) for g in sobras],
            'area_total': total, 'area_apt': area_apt, 'area_corredor': area(corredor),
            'area_nucleo': area(nuc), 'area_sobra': a_sobra, 'extensao': ext,
            'populacao': pop, 'dist_max': pior, 'desvio': desvio, 'escala': k_med,
            'fachada_curta': len(n_fach), 'sem_fachada': len(sem_fach), 'nota': nota}


def _colocacoes(esq, cfg, segs_P):
    """Onde o núcleo pode ficar nesse esqueleto, com um custo rápido."""
    out = []
    for b in esq['bancos']:
        b.preparar_fachada(segs_P)
    escuro_total = sum(b.escuro(b.lo, b.hi) for b in esq['bancos'])
    for ib, b in enumerate(esq['bancos']):
        ds = [b.prof(b.lo2, b.hi2)]
        escuro_fora = escuro_total - b.escuro(b.lo, b.hi)
        for d in ds:
            for m0 in modulos(cfg, d):
                W = m0['W']
                if W > b.hi2 - b.lo2 + 1e-6:
                    continue
                pos = [b.lo2, b.hi2 - W, (b.lo2 + b.hi2 - W) / 2.0]
                if b.corr == 'M':
                    for r in esq['ramais']:
                        if r['sinal'] != b.sinal:
                            pos += [r['x'], r['x'] + 0.75 - W / 2.0]
                pos = sorted(set([round(p, 3) for p in pos if b.lo2 - 1e-6 <= p <= b.hi2 - W + 1e-6]))
                # núcleo em ramal com trecho sem fachada: encaixa onde a
                # escada alcança a janela
                for flip in (False, True):
                    m = _espelhar(m0) if flip else m0
                    extra = []
                    if cfg['tipo_escada'] == 'EP':
                        fl = [f for f in [(b.p_loc(p), b.p_loc(q)) for p, q in em_comum(b.fora(b.pol), segs_P)]
                              if abs(f[0][0] - f[1][0]) > 1.0]
                        if fl and m['nome'] == 'em linha':
                            fa = min(min(f[0][0], f[1][0]) for f in fl)
                            fz = max(max(f[0][0], f[1][0]) for f in fl)
                            a, z = m['patamar']
                            extra = [fa + norma.JANELA_EP_LARGURA + 0.2 - z,
                                     fz - norma.JANELA_EP_LARGURA - 0.2 - a]
                            extra = [x for x in extra if b.lo2 - 1e-6 <= x <= b.hi2 - W + 1e-6]
                    for s0 in sorted(set(pos + [round(x, 3) for x in extra])):
                        if cfg['tipo_escada'] == 'EP':
                            jan = _janela_ep(b, s0, m, segs_P)
                            if jan is None:
                                continue
                        else:
                            jan = None
                        perto = min([abs(s0 - b.lo2), abs(b.hi2 - s0 - W)])
                        custo = m['W'] * m['prof'] + (3.0 if perto > 0.05 else 0.0)
                        # trecho sem fachada que o núcleo não cobre
                        custo += escuro_fora + b.escuro(b.lo, s0) + b.escuro(s0 + W, b.hi)
                        for a, z in ((b.lo, s0), (s0 + W, b.hi)):
                            if z - a > 1.0:
                                q = _maior(faixa(b.pol, 0, a, z))
                                if q is None:
                                    continue
                                f = soma(em_comum(b.fora(q), segs_P))
                                S = area(q)
                                if f < 2.5:
                                    custo += S
                                elif S < SOBRA_MIN:
                                    custo += S
                                elif S / f > 9.5:
                                    custo += 0.3 * S
                        out.append((custo, ib, s0, m, jan))
    out.sort(key=lambda c: c[0])
    return out


def _janela_ep(b, s0, m, segs_P):
    """Trecho de fachada (>= 0,80 m) no patamar do andar da escada protegida."""
    a, t0, z, t1 = m['caixa']
    e = PAREDE
    if m['nome'] == 'profundo':
        q = [(s0 + a + e, t1 - 1.4), (s0 + z - e, t1 - 1.4), (s0 + z - e, t1 + 0.6), (s0 + a + e, t1 + 0.6)]
    else:
        pa, pz = m['patamar']
        q = [(s0 + pa, t1 - 0.6), (s0 + pz, t1 - 0.6), (s0 + pz, t1 + 0.6), (s0 + pa, t1 + 0.6)]
    s_a, s_z = q[0][0], q[1][0]
    melhor = None
    for p, r in em_comum(b.fora(b.pol), segs_P):
        p, r = b.p_loc(p), b.p_loc(r)
        if p[0] > r[0]:
            p, r = r, p
        if abs(r[0] - p[0]) < 0.3:
            continue
        u, v = max(p[0], s_a), min(r[0], s_z)
        if v - u < norma.JANELA_EP_LARGURA + 0.05:
            continue
        f = lambda s: p[1] + (r[1] - p[1]) * (s - p[0]) / (r[0] - p[0])
        if abs(f((u + v) / 2.0) - t1) > 0.7:
            continue
        meio = (u + v) / 2.0
        L = norma.JANELA_EP_LARGURA / 2.0
        c = (meio - L, meio + L)
        if melhor is None or v - u > melhor[0]:
            melhor = (v - u, (b.p_fora((c[0], f(c[0]))), b.p_fora((c[1], f(c[1])))))
    return melhor[1] if melhor else None


# -------------------------------------------------------------------
# Procura das variações
# -------------------------------------------------------------------

def sugerir_quantidades(area_privativa, tipos, proporcao=None):
    """Quantos apartamentos de cada tipo cabem, na proporção pedida."""
    pr = proporcao or PROPORCAO_PADRAO
    medio = sum(p * t['alvo'] for p, t in zip(pr, tipos)) / sum(pr)
    n = max(1, int(round(area_privativa / medio)))
    q = [int(n * p / sum(pr)) for p in pr]
    resto = sorted([(q[i] - n * pr[i] / sum(pr), i) for i in range(len(pr)) if pr[i] > 0])
    i = 0
    while sum(q) < n:
        q[resto[i % len(resto)][1]] += 1
        i += 1
    return q


def preparar(pavimento_m, direcao_frente, frente_pt=None):
    """Gira o pavimento: a frente do lote vira o eixo X, embaixo."""
    P = anti_horario(limpar(pavimento_m))
    return girar(P, direcao_frente, frente_pt or P[0])


def girar(pts, direcao_frente, origem):
    """Do modelo pra posição girada do estudo. O contrário de volta()."""
    ux, uy = direcao_frente
    ox, oy = origem
    return [((p[0] - ox) * ux + (p[1] - oy) * uy, -(p[0] - ox) * uy + (p[1] - oy) * ux) for p in pts]


def volta(p, direcao_frente, origem):
    ux, uy = direcao_frente
    return (origem[0] + p[0] * ux - p[1] * uy, origem[1] + p[0] * uy + p[1] * ux)


def _girar90(p):
    return (p[1], -p[0])


def _desgirar90(p):
    return (-p[1], p[0])


def _mapear(o, f):
    """Aplica f em todos os pontos de um resultado."""
    r = dict(o)
    fp = lambda pol: [f(p) for p in pol]
    r['P'] = fp(o['P'])
    r['corredor'] = fp(o['corredor'])
    r['sobras'] = [fp(q) for q in o['sobras']]
    r['aptos'] = [dict(a, pol=fp(a['pol']), porta=tuple(f(p) for p in a['porta'])) for a in o['aptos']]
    n = dict(o['nucleo'])
    n['pol'] = fp(n['pol'])
    n['pecas'] = [(k, fp(q)) for k, q in n['pecas']]
    n['linhas'] = [(f(p), f(q)) for p, q in n['linhas']]
    n['portas'] = [(k, f(p), f(q), f(c) if c else None) for k, p, q, c in n['portas']]
    n['janela'] = tuple(f(p) for p in n['janela']) if n.get('janela') else None
    r['nucleo'] = n
    return r


def completar_cfg(cfg):
    """Preenche o que sai de conta: escada, e adotados que faltarem."""
    c = dict(cfg)
    c.setdefault('resgate', True)
    c.setdefault('dist_max', norma.dist_max(1))
    c.setdefault('vao_porta', norma.vao_porta_min(1))
    c['folha'] = c['vao_porta'] + FOLHA_EXTRA
    c['escada'] = norma.calcular_escada(c['h_tipo'])
    if c['escada'] is None:
        raise ValueError('Com %.2f m de piso a piso, a escada em U de dois lanços não fecha com a norma.' % c['h_tipo'])
    return c


def procurar(P, cfg, tipos, orientacao='auto', maximo=8, limite=70):
    """Variações de planta pro pavimento P (já girado), da melhor pra pior.

    cfg: larg_corredor, larg_escada, n_elev, tipo_escada, h_tipo, n_antecamaras.
    tipos: lista de dicts com nome, alvo, dorm, fachada e qtd."""
    cfg = completar_cfg(cfg)
    w = cfg['larg_corredor']
    if sum(t['qtd'] for t in tipos) < 1:
        return []
    candidatos = []
    # profundidades úteis pro núcleo, pra posicionar o corredor
    ref = [nucleo_compacto(cfg, 30.0) if cfg['tipo_escada'] != 'EP' else None]
    for d in [2.9 + x * 0.1 for x in range(30)]:
        m = nucleo_linear(cfg, d)
        if m:
            ref.insert(0, m)
            break
    profs = [m['prof'] for m in ref if m]
    for lados in (1, 2):
        for d in [x * 0.25 for x in range(24, 60)]:
            m = nucleo_profundo(cfg, d, lados)
            if m:
                profs.append(d)
                break
    for giro in (0, 1):
        if orientacao == 'paralelo' and giro == 1 or orientacao == 'perpendicular' and giro == 0:
            continue
        Q = P if giro == 0 else [_girar90(p) for p in P]
        segs = [(Q[i], Q[(i + 1) % len(Q)]) for i in range(len(Q))]
        for esq in _esqueletos(Q, w, profs):
            fundo = 0.0
            for b in esq['bancos']:
                d = area(b.pol) / max(1.0, b.hi - b.lo)
                fundo += max(0.0, d - 9.5) * (b.hi - b.lo) * 0.35
                if d < 3.0:
                    fundo += area(b.pol) * 0.2
            ext = max(p[0] for p in esq['M']) - min(p[0] for p in esq['M'])
            for custo, ib, s0, m, jan in _colocacoes(esq, cfg, segs)[:12]:
                candidatos.append((custo + fundo + w * 0.6 * ext, len(candidatos), giro, Q, segs, esq, ib, s0, m, jan))
    candidatos.sort(key=lambda c: c[:2])
    res = []
    for i, c in enumerate(candidatos[:4 * limite]):
        if i >= limite and len(res) >= 6:
            break
        _, _, giro, Q, segs, esq, ib, s0, m, jan = c
        o = _montar(Q, segs, esq, ib, s0, m, cfg, tipos, w)
        if o is None:
            continue
        # o contorno torto às vezes perde uma lasca na conta: descarta
        if abs(o['area_apt'] + o['area_corredor'] + o['area_nucleo'] + o['area_sobra'] - o['area_total']) > 0.2:
            continue
        o['nucleo']['janela'] = jan
        o['orientacao'] = 'perpendicular' if giro else 'paralelo'
        res.append((o['nota'], o, giro))
    if [1 for r in res if not r[1]['sem_fachada']]:
        res = [r for r in res if not r[1]['sem_fachada']]
    res.sort(key=lambda r: -r[0])
    out = []
    for _, o, giro in res:
        r = _mapear(o, _desgirar90) if giro else o
        c = centro(r['nucleo']['pol'])
        cc = (sum(p[0] for p in r['corredor']) / len(r['corredor']), sum(p[1] for p in r['corredor']) / len(r['corredor']))
        igual = False
        for v in out:
            if v['orientacao'] == r['orientacao'] and math.hypot(v['_c'][0] - c[0], v['_c'][1] - c[1]) < 2.5 \
                    and math.hypot(v['_k'][0] - cc[0], v['_k'][1] - cc[1]) < 2.0:
                igual = True
                break
        if igual:
            continue
        r['_c'], r['_k'] = c, cc
        r['vao_porta'] = cfg['vao_porta']
        out.append(r)
        if len(out) >= maximo:
            break
    # a porta da escada depende das pessoas, que só se sabe com a planta pronta
    vao = max([norma.vao_porta_min(r['populacao']) for r in out] or [0.0])
    if vao > cfg['vao_porta'] + 1e-6:
        return procurar(P, dict(cfg, vao_porta=vao), tipos, orientacao, maximo, limite)
    return out


# -------------------------------------------------------------------
# Conferência da norma e resumo
# -------------------------------------------------------------------

def _n(v, casas=2):
    return (("%." + str(casas) + "f") % v).replace('.', ',')


def populacao_prevista(tipos):
    """Pessoas por andar com as áreas desejadas (antes de ter a planta)."""
    return sum(t['qtd'] * norma.populacao_apto(t['dorm'], t['alvo']) for t in tipos)


def conferir(o, cfg, predio):
    """Confere uma planta com a norma.

    predio: altura_saida (m), recuado (True se a torre recua da base).
    Devolve lista de (situação, texto), situação 'ok', 'atencao' ou 'erro'."""
    r = []
    pop, H = o['populacao'], predio['altura_saida']

    def item(cond, texto, senao='erro'):
        r.append(('ok' if cond else senao, texto))

    lmin = norma.largura_corredor_min(pop, o['extensao'])
    ref = 'NBR 9050, 6.11.1, corredor com mais de 10 m' if lmin == norma.LARGURA_CORREDOR_LONGO \
        else 'NPT 011, 5.4.2.1'
    item(cfg['larg_corredor'] >= lmin - 1e-6,
         'Corredor com %s m, mínimo %s m (%s).' % (_n(cfg['larg_corredor']), _n(lmin), ref))

    base = norma.tipo_escada_min(H, False)
    pede = norma.tipo_escada_min(H, predio.get('recuado', True))
    nome = norma.NOMES_ESCADA[cfg['tipo_escada']]
    if not norma.atende(cfg['tipo_escada'], base):
        r.append(('erro', 'Escada %s não serve: com %s m de altura o mínimo é %s (NPT 011, Tabela 3).'
                  % (nome, _n(H), norma.NOMES_ESCADA[base])))
    elif not norma.atende(cfg['tipo_escada'], pede):
        r.append(('atencao', 'Escada %s com torre recuada e mais de 23 m: a nota 1 da Tabela 3 pede PF se a '
                  'escada dos bombeiros não alcançar os andares. Confirmar no Corpo de Bombeiros.' % nome))
    else:
        r.append(('ok', 'Escada %s, altura de %s m até o último piso (NPT 011, Tabela 3).' % (nome, _n(H))))

    Ha = predio.get('altura_atico')
    if Ha:
        # NPT 003: ático com uso (salão, piscina, apartamento) entra na altura
        txt = 'Se o ático tiver uso (salão de festas, por exemplo), a altura vai pra %s m' % _n(Ha)
        pa = norma.tipo_escada_min(Ha, predio.get('recuado', True))
        if norma.n_escadas_min(Ha) > norma.n_escadas_min(H):
            r.append(('atencao', txt + ' e precisa de 2 escadas ou elevador de emergência (NPT 011, 5.5.3.5).'))
        elif not norma.atende(cfg['tipo_escada'], pa):
            r.append(('atencao', txt + ' e a escada tem que ser %s (NPT 003 e NPT 011, Tabela 3).' % norma.NOMES_ESCADA[pa]))
        else:
            r.append(('ok', txt + ', e essa escada continua servindo (NPT 003).'))

    emin = norma.largura_escada_min(pop)
    item(cfg['larg_escada'] >= emin - 1e-6,
         'Escada com %s m de largura, mínimo %s m pra %d pessoas por andar (NPT 011, 5.4).'
         % (_n(cfg['larg_escada']), _n(emin), pop))
    vmin = norma.vao_porta_min(pop)
    item(o['vao_porta'] >= vmin - 1e-6,
         'Porta corta-fogo da escada com %s m de vão, mínimo %s m (NPT 011, 5.5.4.2).'
         % (_n(o['vao_porta']), _n(vmin)))
    e = norma.calcular_escada(cfg['h_tipo'])
    r.append(('ok', '%d degraus de %s x %s cm, 2h + b = %s cm (NPT 011, 5.7.3).'
              % (e['espelhos'], _n(e['espelho'] * 100, 1), _n(e['piso'] * 100, 1), _n(e['blondel'] * 100, 1))))
    chuv, det = bool(cfg.get('chuveiros')), bool(cfg.get('deteccao'))
    dmax = cfg.get('dist_max', norma.dist_max(1, chuv, det))
    com = {(True, True): ' com chuveiros automáticos e detecção de fumaça', (True, False): ' com chuveiros automáticos',
           (False, True): ' com detecção de fumaça', (False, False): ''}
    txt = 'Maior caminho até a escada: %s m, máximo %s m%s (NPT 011, Tabela 2).' % (
        _n(o['dist_max'], 1), _n(dmax, 0), com[chuv, det])
    if o['dist_max'] > dmax + 1e-6:
        for c, d in ((False, True), (True, False), (True, True)):
            if norma.dist_max(1, c, d) >= o['dist_max'] - 1e-6:
                txt += ' Passaria%s: o máximo vai pra %s m.' % (com[c, d], _n(norma.dist_max(1, c, d), 0))
                break
    item(o['dist_max'] <= dmax + 1e-6, txt)
    if norma.n_escadas_min(H) > 1:
        r.append(('erro', 'Acima de 60 m precisa de 2 escadas ou elevador de emergência (NPT 011, 5.5.3.5). '
                  'Esta versão só desenha uma escada.'))
    if cfg['tipo_escada'] == 'EP':
        d = _dist_divisa(o, predio)
        if d is not None and d < 3.0 - 1e-6:
            r.append(('erro', 'Janela da escada a %s m da divisa, mínimo 3,00 m (NPT 011, 5.7.8.2).' % _n(d)))
        else:
            r.append(('atencao', 'Janela da escada na fachada, no patamar do andar%s. Ela tem que ficar a 3 m das outras '
                      'aberturas, ou 1,40 m se estiverem na mesma parede (NPT 011, 5.7.8.2). O botão Pavimento Tipo mede isso.'
                      % ('' if d is None else ', a %s m da divisa' % _n(d))))
    elif cfg['tipo_escada'] == 'PF':
        r.append(('ok', 'Antecâmara com 1,80 m ou mais e dutos de entrada e saída de ar de %s m² (NPT 011, 5.7.9).'
                  % _n(norma.area_duto(cfg['n_antecamaras']))))
    else:
        r.append(('atencao', 'Pressurização da escada pela NPT 013, ainda não detalhada aqui.'))
    if o['sem_fachada']:
        r.append(('erro', '%d apartamento(s) sem fachada pra janela.' % o['sem_fachada']))
    elif o['fachada_curta']:
        r.append(('atencao', '%d apartamento(s) com fachada menor que a desejável (valor adotado).' % o['fachada_curta']))
    return r


def _dist_divisa(o, predio):
    """Distância da janela da escada até a divisa mais perto (sem os lados da rua)."""
    jan, lote, ruas = o['nucleo'].get('janela'), predio.get('lote'), predio.get('frentes')
    if not jan or not lote or not ruas:
        return None
    from viab_geometria import dist_ponto_lado, lados
    return min(dist_ponto_lado(p, l) for p in jan for i, l in enumerate(lados(lote)) if i not in ruas)


def resumo_tipos(o, tipos):
    """Por tipo: (nome, quantidade, menor área, maior área, total)."""
    out = []
    for i, t in enumerate(tipos):
        v = [a['area'] for a in o['aptos'] if a['tipo'] == i]
        if v:
            out.append((t['nome'], len(v), min(v), max(v), sum(v)))
    return out
