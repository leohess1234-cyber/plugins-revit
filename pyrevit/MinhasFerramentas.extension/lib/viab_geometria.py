# -*- coding: utf-8 -*-
"""Geometria do estudo de massa (Python puro, sem Revit).

Roda igual no IronPython do pyRevit e no Python 3, então dá pra testar as
contas fora do Revit. Tudo aqui é em METROS, no plano XY.

O que faz:
- afasta o contorno do lote pra dentro, com distância diferente em cada lado
  (frente no alinhamento, divisas com 2 m, por exemplo);
- se a projeção da torre passar da taxa de ocupação, recua mais um pouco por
  igual em todos os lados até caber;
- calcula quantos pavimentos cabem no coeficiente de aproveitamento;
- põe o coroamento em cima: ático e volume da caixa d'água e casa de máquinas.
"""
from __future__ import division, print_function

import math

TOL = 1e-9


# -------------------------------------------------------------------
# Polígono básico
# -------------------------------------------------------------------

def area_assinada(pts):
    a = 0.0
    n = len(pts)
    if not n:
        return 0.0
    ox, oy = pts[0]                 # perto do zero, a conta não perde casa em UTM
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        a += (x1 - ox) * (y2 - oy) - (x2 - ox) * (y1 - oy)
    return a / 2.0


def area(pts):
    return abs(area_assinada(pts))


def anti_horario(pts):
    """Devolve os pontos no sentido anti-horário (área positiva)."""
    pts = list(pts)
    if area_assinada(pts) < 0:
        pts.reverse()
    return pts


def limpar(pts, tol=1e-3):
    """Tira ponto repetido (inclusive o último igual ao primeiro) e ponto alinhado."""
    out = []
    for p in pts:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > tol:
            out.append((float(p[0]), float(p[1])))
    if len(out) > 1 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= tol:
        out.pop()
    mudou = True
    while mudou and len(out) > 3:
        mudou = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            cruz = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
            if abs(cruz) < tol * max(1.0, math.hypot(c[0] - a[0], c[1] - a[1])):
                out.pop(i)
                mudou = True
                break
    return out


def lados(pts):
    n = len(pts)
    return [(pts[i], pts[(i + 1) % n]) for i in range(n)]


def comprimento(lado):
    (x1, y1), (x2, y2) = lado
    return math.hypot(x2 - x1, y2 - y1)


def achar_frente(pts, testada_m, tol_m=0.5):
    """Índice do lado cujo comprimento bate com a testada da guia amarela."""
    melhor, dif = None, None
    for i, l in enumerate(lados(pts)):
        d = abs(comprimento(l) - testada_m)
        if dif is None or d < dif:
            melhor, dif = i, d
    if dif is None or dif > tol_m:
        return None
    return melhor


def lados_da_testada(pts, testada_m, tol_m=0.5):
    """Todos os lados com a medida da testada. Mais de um = não dá pra saber
    a frente só pela medida (lote retangular)."""
    i = achar_frente(pts, testada_m, tol_m)
    if i is None:
        return []
    L = lados(pts)
    c = comprimento(L[i])
    return [k for k, l in enumerate(L) if abs(comprimento(l) - c) < 0.05]


def lote_limpo(pts):
    """Contorno do jeito que o estudo usa. Os índices de frente são desse contorno."""
    return anti_horario(limpar(pts))


def centralizar(pts):
    """Move o polígono pra perto da origem (bom pra coordenada UTM no Revit)."""
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [(p[0] - cx, p[1] - cy) for p in pts], (cx, cy)


# -------------------------------------------------------------------
# Afastamento com distância por lado (offset em esquadria)
# -------------------------------------------------------------------

def _intersec(p1, d1, p2, d2):
    den = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(den) < TOL:
        return None
    t = ((p2[0] - p1[0]) * d2[1] - (p2[1] - p1[1]) * d2[0]) / den
    return (p1[0] + t * d1[0], p1[1] + t * d1[1])


def _cruza(a, b, c, d):
    """True se os segmentos ab e cd se cortam (encostar não conta)."""
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def _cruzamento(pts):
    """Primeiro par de lados que se cortam: (i, j), ou None."""
    n = len(pts)
    L = lados(pts)
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _cruza(L[i][0], L[i][1], L[j][0], L[j][1]):
                return i, j
    return None


def _maior_laco(pts, fundo=0):
    """Quando o afastamento fecha uma garganta (lote em L ou U), o contorno
    vira duas ou mais partes. Devolve a maior, ou None."""
    if len(pts) < 3 or fundo > 12:
        return None
    c = _cruzamento(pts)
    if c is None:
        return pts if area_assinada(pts) > TOL else None
    i, j = c
    (a, b), (p, q) = lados(pts)[i], lados(pts)[j]
    x = _intersec(a, (b[0] - a[0], b[1] - a[1]), p, (q[0] - p[0], q[1] - p[1]))
    if x is None:
        return None
    partes = [_maior_laco(l, fundo + 1) for l in ([x] + pts[i + 1:j + 1], [x] + pts[j + 1:] + pts[:i + 1])]
    partes = [l for l in partes if l]
    return max(partes, key=area) if partes else None


def afastar(pts, dist_por_lado):
    """Afasta cada lado pra dentro pela sua distância (m).

    pts precisa estar em sentido anti-horário. Lado que some no afastamento
    (os dentinhos pequenos do contorno) sai da conta. Se o contorno se divide,
    fica a parte maior. Devolve a lista de pontos do novo polígono, ou None se
    não sobrar nada.
    """
    linhas = []
    for (a, b), d in zip(lados(pts), dist_por_lado):
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 1e-6:                # ponto repetido
            continue
        t = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        n = (-t[1], t[0])  # pra dentro, no anti-horário
        linhas.append({'p': (a[0] + d * n[0], a[1] + d * n[1]), 't': t})

    for _ in range(len(linhas)):
        if len(linhas) < 3:
            return None
        m = len(linhas)
        novo = []
        for i in range(m):
            ant, atu = linhas[i - 1], linhas[i]
            p = _intersec(ant['p'], ant['t'], atu['p'], atu['t'])
            if p is None:  # lados paralelos seguidos
                p = atu['p']
            novo.append(p)
        # lado que inverteu de sentido = sumiu no afastamento
        invertidos = []
        for i in range(m):
            a, b = novo[i], novo[(i + 1) % m]
            v = (b[0] - a[0], b[1] - a[1])
            if v[0] * linhas[i]['t'][0] + v[1] * linhas[i]['t'][1] <= TOL:
                invertidos.append((math.hypot(v[0], v[1]), i))
        if not invertidos:
            if area_assinada(novo) <= TOL and _cruzamento(novo) is None:
                return None
            return _maior_laco(novo)
        # tira o lado invertido mais curto e refaz
        invertidos.sort()
        linhas.pop(invertidos[0][1])
    return None


# -------------------------------------------------------------------
# Coroamento
# -------------------------------------------------------------------

# Decreto 2397/2023, art. 48: ático até 1/3 do pavimento tipo, ou até 2/3
# comprando potencial construtivo. Pé-direito de no máximo 3,60 m.
ATICO_FRACAO_LIVRE = 1.0 / 3.0
ATICO_FRACAO_MAX = 2.0 / 3.0
ATICO_PE_DIREITO_MAX_M = 3.6
# Decreto 2397/2023, art. 22, § 1º: altura dos dois primeiros pavimentos.
ALTURA_MAX_2_PAV_M = 10.0

# Valores adotados quando o arquivo do lote não traz a seção "coroamento".
COROAMENTO_PADRAO = {
    'atico': True, 'atico_fracao': ATICO_FRACAO_LIVRE, 'atico_altura_m': 3.0,
    'tecnico': True, 'tecnico_area_m2': 30.0, 'tecnico_altura_m': 3.0,
}


def ler_coroamento(params):
    c = dict(COROAMENTO_PADRAO)
    c.update(params.get('coroamento') or {})
    return c


def altura_coroamento(c):
    h = 0.0
    if c['atico']:
        h += float(c['atico_altura_m'])
    if c['tecnico']:
        h += float(c['tecnico_altura_m'])
    return h


def ler_numero(texto):
    """'3,50' ou '3.50' -> 3.5. Devolve None se não for número."""
    try:
        v = float(str(texto).strip().replace(',', '.'))
    except ValueError:
        return None
    if v != v or v in (float('inf'), float('-inf')):
        return None
    return v


def conferir_alturas(alt, c, n_emb):
    """Devolve (erros, avisos). Erro impede de gerar; aviso só alerta."""
    erros, avisos = [], []
    nomes = [('tipo', 'tipo')]
    if n_emb > 1:
        nomes.insert(0, ('embasamento', '2º pavimento'))
    if n_emb > 0:                   # sem embasamento, o primeiro tipo já é o térreo
        nomes.insert(0, ('terreo', 'térreo'))
    for chave, nome in nomes:
        if alt[chave] is None or not 2.0 <= alt[chave] <= 15.0:
            erros.append('Altura do %s: usa um valor entre 2 e 15 m.' % nome)
    if c['atico']:
        f, h = c['atico_fracao'], c['atico_altura_m']
        if f is None or not 0 < f <= ATICO_FRACAO_MAX + 5e-4:
            erros.append('Ático: a área vai até 66,67% do pavimento tipo.')
        elif f > ATICO_FRACAO_LIVRE + 5e-4:
            avisos.append('Ático acima de 1/3 do tipo só comprando potencial.')
        if h is None or not 2.0 <= h <= 6.0:
            erros.append('Altura do ático: usa um valor entre 2 e 6 m.')
        elif h > ATICO_PE_DIREITO_MAX_M:
            avisos.append('Ático: o pé-direito não pode passar de 3,60 m.')
    if c['tecnico']:
        a, h = c['tecnico_area_m2'], c['tecnico_altura_m']
        if a is None or a <= 0:
            erros.append("Caixa d'água: a área tem que ser maior que zero.")
        if h is None or not 1.0 <= h <= 15.0:
            erros.append("Caixa d'água: usa uma altura entre 1 e 15 m.")
    if not erros:
        dois = sum(alturas_dos_pavimentos(alt, n_emb, 2)[:2])
        if dois > ALTURA_MAX_2_PAV_M + 1e-6:
            avisos.append('Térreo + 2º pavimento passam de 10 m, o limite do decreto.')
    return erros, avisos


def alturas_dos_pavimentos(alt, n_emb, n_tipos):
    """Piso a piso de cada pavimento, de baixo pra cima."""
    emb = [alt['terreo']] + [alt['embasamento']] * (n_emb - 1) if n_emb > 0 else []
    return emb + [alt['tipo']] * n_tipos


# -------------------------------------------------------------------
# Contorno do CAD
# -------------------------------------------------------------------

def contornos_fechados(segs, tol):
    """Encadeia segmentos soltos e devolve os contornos fechados, do maior pro menor.

    segs: [((x, y), (x, y))]. Linha repetida ou solta não atrapalha."""
    def perto(p, q):
        return math.hypot(p[0] - q[0], p[1] - q[1]) <= tol

    restam = []
    for a, b in segs:
        if perto(a, b):
            continue
        if [1 for c, d in restam if (perto(a, c) and perto(b, d)) or (perto(a, d) and perto(b, c))]:
            continue
        restam.append((a, b))
    achados = []
    while restam:
        a, b = restam.pop(0)
        cadeia = [a, b]
        while not (len(cadeia) > 3 and perto(cadeia[0], cadeia[-1])):
            for i, (p, q) in enumerate(restam):
                if perto(p, cadeia[-1]):
                    cadeia.append(q)
                elif perto(q, cadeia[-1]):
                    cadeia.append(p)
                elif perto(p, cadeia[0]):
                    cadeia.insert(0, q)
                elif perto(q, cadeia[0]):
                    cadeia.insert(0, p)
                else:
                    continue
                restam.pop(i)
                break
            else:
                break
        if len(cadeia) > 3 and perto(cadeia[0], cadeia[-1]):
            achados.append(cadeia[:-1])
    return sorted([c for c in achados if area(c) > 1.0], key=lambda c: -area(c))


def pontos_do_arco(centro, raio, x, y, a0, a1, flecha=0.02):
    """Arco virando pontos, com o desvio máximo da flecha (m). x, y: eixos do arco."""
    passo = 2.0 * math.acos(max(0.0, 1.0 - flecha / raio)) if raio > flecha else math.pi / 4.0
    n = max(2, int(math.ceil(abs(a1 - a0) / passo)))
    out = []
    for i in range(n + 1):
        t = a0 + (a1 - a0) * i / float(n)
        c, s = raio * math.cos(t), raio * math.sin(t)
        out.append((centro[0] + x[0] * c + y[0] * s, centro[1] + x[1] * c + y[1] * s))
    return out


# -------------------------------------------------------------------
# Arquivo do lote
# -------------------------------------------------------------------

def _pegar(params, chave):
    v = params
    for k in chave.split('.'):
        if not isinstance(v, dict) or k not in v:
            return None
        v = v[k]
    return v


def conferir_parametros(params):
    """O que falta ou está errado no arquivo do lote. Lista vazia se está tudo certo."""
    if not isinstance(params, dict):
        return ['O arquivo não tem o formato de um lote.']
    obrig = [('testada_m', 'medida da testada', 0.5, 1000.0),
             ('coef_aproveitamento.basico', 'coeficiente de aproveitamento básico', 0.01, 30.0),
             ('taxa_ocupacao.embasamento', 'taxa de ocupação do embasamento (1,0 = 100%)', 0.01, 1.0),
             ('taxa_ocupacao.torre', 'taxa de ocupação da torre (1,0 = 100%)', 0.01, 1.0),
             ('recuo_frontal_m', 'recuo frontal', 0.0, 100.0),
             ('afastamento_divisas_m', 'afastamento das divisas', 0.0, 100.0),
             ('altura_pavimento_m.terreo', 'altura do térreo', 2.0, 15.0),
             ('altura_pavimento_m.embasamento', 'altura do 2º pavimento', 2.0, 15.0),
             ('altura_pavimento_m.tipo', 'altura do pavimento tipo', 2.0, 15.0)]
    opc = [('area_lote_guia_m2', 'área do lote na guia', 1.0, 1e7),
           ('coef_aproveitamento.maximo', 'coeficiente máximo', 0.01, 30.0),
           ('pav_embasamento', 'número de pavimentos do embasamento', 0, 20),
           ('altura_maxima_m', 'altura máxima', 2.0, 1000.0),
           ('taxa_permeabilidade', 'taxa de permeabilidade (0,25 = 25%)', 0.0, 0.95),
           ('afastamento_embasamento_m', 'afastamento do embasamento', 0.0, 100.0),
           ('fator_area_computavel', 'fator de área computável', 0.0, 2.0),
           ('fator_computavel_embasamento', 'fator de área computável do embasamento', 0.0, 2.0)]
    erros = []
    for lista, precisa in ((obrig, True), (opc, False)):
        for chave, nome, lo, hi in lista:
            v = _pegar(params, chave)
            if v is None:
                if precisa:
                    erros.append('Falta %s (%s).' % (nome, chave))
                continue
            try:
                n = float(v)
            except (TypeError, ValueError):
                erros.append('%s (%s) tem que ser um número.' % (nome[0].upper() + nome[1:], chave))
                continue
            if not lo <= n <= hi:
                erros.append('%s (%s) está fora do normal: %s.' % (nome[0].upper() + nome[1:], chave, v))
    v = params.get('vertices_utm_m')
    if v is not None:
        try:
            if len([(float(p[0]), float(p[1])) for p in v]) < 3:
                erros.append('A lista vertices_utm_m precisa de pelo menos 3 pontos.')
        except (TypeError, ValueError, IndexError, KeyError):
            erros.append('A lista vertices_utm_m tem algum ponto errado.')
    return erros


def _dentro(p, pts):
    x, y = p
    r = False
    for (x1, y1), (x2, y2) in lados(pts):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            r = not r
    return r


def dist_ponto_lado(p, lado):
    (x1, y1), (x2, y2) = lado
    dx, dy = x2 - x1, y2 - y1
    t = max(0.0, min(1.0, ((p[0] - x1) * dx + (p[1] - y1) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - x1 - t * dx, p[1] - y1 - t * dy)


def _folga(ret, base):
    """Menor distância do retângulo até a borda da base. None se sair dela."""
    if not _dentro(ret[0], base):
        return None
    L_base = lados(base)
    # borda da base atravessando o retângulo (vazio de uma planta em C ou H)
    for a, b in lados(ret):
        for c, e in L_base:
            if _cruza(a, b, c, e):
                return None
    # canto da base dentro do retângulo = as bordas se cruzam
    for p in base:
        if _dentro(p, ret):
            return None
    d = None
    for p in ret:
        if not _dentro(p, base):
            return None
        for l in L_base:
            v = dist_ponto_lado(p, l)
            d = v if d is None else min(d, v)
    for l in lados(ret):
        for p in base:
            d = min(d, dist_ponto_lado(p, l))
    return d


def retangulo_dentro(base, area_m2, direcao, fora=None):
    """Retângulo com essa área, alinhado com a frente, o mais longe possível
    das bordas da base. None se não couber.

    fora: outro contorno em cima da mesma base, que ele não pode invadir."""
    ux, uy = direcao
    # base girada: a frente vira o eixo X
    loc = [(p[0] * ux + p[1] * uy, -p[0] * uy + p[1] * ux) for p in base]
    xs, ys = [p[0] for p in loc], [p[1] for p in loc]
    vizinho = [(p[0] * ux + p[1] * uy, -p[0] * uy + p[1] * ux) for p in fora] if fora else None
    melhor = None

    def tentar(cx, cy, prop):
        a, b = math.sqrt(area_m2 * prop) / 2.0, math.sqrt(area_m2 / prop) / 2.0
        if cx - a < min(xs) or cx + a > max(xs) or cy - b < min(ys) or cy + b > max(ys):
            return None
        ret = [(cx - a, cy - b), (cx + a, cy - b), (cx + a, cy + b), (cx - a, cy + b)]
        f = _folga(ret, loc)
        if f is not None and vizinho:
            if _dentro((cx, cy), vizinho) or [1 for p in vizinho if _dentro(p, ret)] or \
                    [1 for p in ret if _dentro(p, vizinho)] or \
                    [1 for l in lados(ret) for m in lados(vizinho) if _cruza(l[0], l[1], m[0], m[1])]:
                return None
            f = min([f] + [dist_ponto_lado(p, l) for p in ret for l in lados(vizinho)] +
                    [dist_ponto_lado(p, l) for p in vizinho for l in lados(ret)])
        return None if f is None else (f, cx, cy, prop, ret)

    props = [1.0, 1.25, 0.8, 1.5, 1 / 1.5, 2.0, 0.5]
    nx, ny = int(max(xs) - min(xs)) + 1, int(max(ys) - min(ys)) + 1
    for prop in props:
        for i in range(nx):
            for j in range(ny):
                r = tentar(min(xs) + i, min(ys) + j, prop)
                if r and (melhor is None or r[0] > melhor[0] + 1e-9):
                    melhor = r
    if melhor is None:
        return None
    _, cx, cy, prop, _ = melhor
    for i in range(-4, 5):
        for j in range(-4, 5):
            r = tentar(cx + i * 0.25, cy + j * 0.25, prop)
            if r and r[0] > melhor[0] + 1e-9:
                melhor = r
    return [(x * ux - y * uy, x * uy + y * ux) for x, y in melhor[4]]


def volume_sobre(base, area_m2, direcao):
    """Contorno de um volume em cima da base: retângulo ou, se não couber,
    a própria base recuada por igual."""
    pol = retangulo_dentro(base, area_m2, direcao)
    if pol is None:
        pol, _ = projecao_torre(base, None, 0.0, 0.0, area_m2)
    return pol


# -------------------------------------------------------------------
# Estudo
# -------------------------------------------------------------------

def _lista_frentes(frente):
    if frente is None:
        return []
    return list(frente) if isinstance(frente, (list, tuple)) else [frente]


def projecao_torre(lote, frente, recuo_frontal, afastamento, area_max):
    """Projeção da torre: afastamentos da guia e, se passar da taxa de
    ocupação, mais um recuo igual em todos os lados até caber.

    frente: índice do lado da frente, ou uma lista deles (esquina)."""
    fr = _lista_frentes(frente)
    base = [recuo_frontal if i in fr else afastamento for i in range(len(lote))]
    torre = afastar(lote, base)
    if torre is None:
        return None, 0.0
    if area_max is None or area(torre) <= area_max:
        return torre, 0.0
    xs, ys = [p[0] for p in lote], [p[1] for p in lote]
    lo, hi = 0.0, max(max(xs) - min(xs), max(ys) - min(ys)) / 2.0 + 1.0
    melhor = None
    for _ in range(60):
        meio = (lo + hi) / 2.0
        t = afastar(lote, [d + meio for d in base])
        if t is None:
            hi = meio  # recuou demais, sumiu tudo
        elif area(t) <= area_max:
            hi, melhor = meio, t
        else:
            lo = meio
    if melhor is None:
        return None, 0.0
    return melhor, hi


def fatores(params):
    """(embasamento, torre): quanto da área de cada um conta no coeficiente."""
    f = float(params.get('fator_area_computavel', 1.0))
    e = params.get('fator_computavel_embasamento')
    return (f if e is None else float(e)), f


def calcular_estudo(params, lote_m, ca, frentes=None):
    """Monta o estudo de massa. lote_m em metros, qualquer sentido.

    frentes: índices dos lados da rua em lote_limpo(lote_m), o principal
    primeiro. Sem isso, a frente sai pela medida da testada.
    Devolve um dict com os polígonos e a lista de pavimentos.
    """
    lote = lote_limpo(lote_m)
    area_cad = area(lote)
    area_legal = float(params.get('area_lote_guia_m2') or area_cad)
    fr = _lista_frentes(frentes)
    avisos = []
    if not fr:
        fr = lados_da_testada(lote, float(params['testada_m']))
        if not fr:
            raise ValueError('Nenhum lado do contorno tem o comprimento da testada (%.2f m).' % params['testada_m'])
        if len(fr) > 1:
            avisos.append('Mais de um lado tem a medida da testada. Confere se a frente é a certa.')
        fr = fr[:1]
    frente = fr[0]
    if abs(area_cad - area_legal) > 0.01 * area_legal:
        avisos.append('O contorno tem %.2f m² e a guia diz %.2f m². O coeficiente e as taxas usam a área da guia.'
                      % (area_cad, area_legal))

    to = params['taxa_ocupacao']
    alt = params['altura_pavimento_m']
    f_emb, f_torre = fatores(params)
    if f_torre <= 0:
        raise ValueError('O fator de área computável da torre tem que ser maior que zero.')
    n_emb = int(params.get('pav_embasamento', 2))
    recuo = float(params['recuo_frontal_m'])

    # embasamento: recuo frontal, taxa de ocupação e o que tem que ficar permeável
    emb = lote
    perm = float(params.get('taxa_permeabilidade') or 0.0)
    ocupa = min(float(to['embasamento']), 1.0 - perm)
    if n_emb > 0:
        if ocupa < 0.999 or recuo > 0 or params.get('afastamento_embasamento_m'):
            emb, _ = projecao_torre(lote, fr, recuo, float(params.get('afastamento_embasamento_m') or 0.0),
                                    None if ocupa >= 0.999 else ocupa * area_legal)
            if emb is None:
                raise ValueError('O recuo e as taxas não deixam espaço pro embasamento.')
        if params.get('taxa_permeabilidade') is None and ocupa >= 0.999:
            avisos.append('A taxa de permeabilidade não entrou na conta, porque o arquivo do lote não traz o '
                          'percentual (taxa_permeabilidade).')
    area_emb = area(emb)

    torre, recuo_extra = projecao_torre(
        lote, fr, recuo, float(params['afastamento_divisas_m']), float(to['torre']) * area_legal)
    if torre is None:
        raise ValueError('Os afastamentos não deixam espaço pra torre.')
    area_torre = area(torre)

    computavel_max = ca * area_legal
    comp_emb = f_emb * area_emb * n_emb
    n_torre = 0
    if area_torre > 0:
        n_torre = int(math.floor(max(0.0, computavel_max - comp_emb) / (f_torre * area_torre) + 1e-6))

    # a altura em metros conta até o topo, com ático e caixa d'água (Lei
    # 15.511/2019, art. 194), então o coroamento entra no limite de altura
    cor = ler_coroamento(params)
    h_cor = altura_coroamento(cor)
    alt_max = params.get('altura_maxima_m')
    pavs = []
    z = 0.0
    for i in range(n_emb):
        h = alt['terreo'] if i == 0 else alt['embasamento']
        pavs.append({'nome': 'Térreo' if i == 0 else '%dº pavimento' % (i + 1),
                     'tipo': 'embasamento', 'z': z, 'h': h, 'area': area_emb, 'poligono': emb})
        z += h
    cortados = 0
    for i in range(n_torre):
        h = alt['tipo']
        if alt_max and z + h + h_cor > alt_max + 1e-6:
            cortados = n_torre - i
            break
        pavs.append({'nome': 'Tipo %02d' % (i + 1), 'tipo': 'torre', 'z': z, 'h': h,
                     'area': area_torre, 'poligono': torre})
        z += h

    total = sum(p['area'] for p in pavs)

    # coroamento: não é pavimento e não entra no coeficiente
    (ax, ay), (bx, by) = lados(lote)[frente]
    L = math.hypot(bx - ax, by - ay)
    direcao = ((bx - ax) / L, (by - ay) / L)
    z_laje = z
    topo = pavs[-1] if pavs else None
    coroamento = []
    base = topo['poligono'] if topo else None
    if base and cor['atico']:
        a = float(cor['atico_fracao']) * topo['area']
        pol = volume_sobre(base, a, direcao)
        if pol is None:
            raise ValueError('O ático de %.1f m² não coube em cima do último pavimento.' % a)
        coroamento.append({'nome': 'Ático', 'tipo': 'atico', 'z': z,
                           'h': float(cor['atico_altura_m']), 'area': area(pol), 'poligono': pol})
        z += float(cor['atico_altura_m'])
        base = pol
    if base and cor['tecnico']:
        a = float(cor['tecnico_area_m2'])
        pol = volume_sobre(base, a, direcao) if a < area(base) else None
        if pol is None and coroamento:
            # não cabe em cima do ático: vai pro lado dele, na laje de cobertura
            pol = retangulo_dentro(topo['poligono'], a, direcao, base)
            if pol is not None:
                z = z_laje
        if pol is None:
            raise ValueError("A caixa d'água e casa de máquinas (%.1f m²) não coube em cima da base de %.1f m²."
                             % (a, area(base)))
        coroamento.append({'nome': "Caixa d'água e casa de máquinas", 'tipo': 'tecnico', 'z': z,
                           'h': float(cor['tecnico_altura_m']), 'area': area(pol), 'poligono': pol})
        z += float(cor['tecnico_altura_m'])
    z = max([z_laje] + [c['z'] + c['h'] for c in coroamento])
    return {
        'lote': lote, 'area_lote_cad': area_cad, 'area_lote_legal': area_legal,
        'frente_idx': frente, 'frentes': fr, 'avisos': avisos, 'testada_cad': comprimento(lados(lote)[frente]),
        'torre': torre, 'area_torre': area_torre, 'recuo_extra_m': recuo_extra,
        'ca': ca, 'computavel_max': computavel_max,
        'pavimentos': pavs, 'area_total': total,
        'computavel_usada': sum((f_torre if p['tipo'] == 'torre' else f_emb) * p['area'] for p in pavs),
        'altura_total': z_laje, 'pav_cortados_altura': cortados,
        'coroamento': coroamento, 'altura_topo': z,
        'area_coroamento': sum(p['area'] for p in coroamento),
        'to_torre': area_torre / area_legal,
    }
