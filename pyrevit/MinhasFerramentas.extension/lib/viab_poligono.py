# -*- coding: utf-8 -*-
"""Cortar e juntar polígonos (Python puro, em metros).

Usado pela planta esquemática. Os cortes são sempre retos, em x = c ou y = c:
a planta é girada antes pra ficar alinhada com o corredor.
Polígonos em sentido anti-horário, listas de (x, y).
"""
from __future__ import division, print_function

import math

from viab_geometria import area, area_assinada, anti_horario

SNAP = 2e-3  # pontos mais perto que isso são o mesmo ponto


def _dentro(p, pts):
    x, y = p
    r = False
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            r = not r
    return r


def _enxugar(pts, tol=4e-3):
    """Tira ponto repetido, ponto alinhado e "espinho" (vai e volta)."""
    pts = list(pts)
    mudou = True
    while mudou and len(pts) > 3:
        mudou = False
        for i in range(len(pts)):
            a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
            L = math.hypot(c[0] - a[0], c[1] - a[1])
            if L < tol:
                d = 0.0
            else:
                d = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) / L
            if d < tol or math.hypot(b[0] - a[0], b[1] - a[1]) < tol:
                pts.pop(i)
                mudou = True
                break
    return pts


def _encadear(arestas):
    """Fecha contornos a partir de arestas orientadas (interior à esquerda)."""
    canon = []

    def snap(p):
        for q in canon:
            if abs(q[0] - p[0]) < SNAP and abs(q[1] - p[1]) < SNAP:
                return q
        canon.append(p)
        return p

    conta = {}
    for a, b in arestas:
        a, b = snap(a), snap(b)
        if a == b:
            continue
        if conta.get((b, a), 0) > 0:  # aresta de ida e volta se anula
            conta[(b, a)] -= 1
        else:
            conta[(a, b)] = conta.get((a, b), 0) + 1
    sai = {}
    total = 0
    for a, b in sorted(conta):
        for _ in range(conta[(a, b)]):
            sai.setdefault(a, []).append(b)
            total += 1
    pols = []
    while total > 0:
        ini = [k for k in sorted(sai) if sai[k]][0]
        prox = sai[ini].pop(0)
        total -= 1
        cam = [ini, prox]
        while cam[-1] != ini:
            ops = sai.get(cam[-1])
            if not ops:
                cam = None
                break
            k = 0
            if len(ops) > 1:  # ponto de encontro: vira o máximo pra esquerda
                a, b = cam[-2], cam[-1]
                ang = math.atan2(b[1] - a[1], b[0] - a[0])
                giros = []
                for i, q in enumerate(ops):
                    g = math.atan2(q[1] - b[1], q[0] - b[0]) - ang
                    while g > math.pi:
                        g -= 2 * math.pi
                    while g <= -math.pi:
                        g += 2 * math.pi
                    giros.append((-g, i))
                k = min(giros)[1]
            cam.append(ops.pop(k))
            total -= 1
        if cam is None:
            continue
        p = _enxugar(cam[:-1])
        if len(p) >= 3 and area_assinada(p) > 1e-3:
            pols.append(p)
    pols.sort(key=lambda q: -area(q))
    return pols


def cortar(pol, eixo, c):
    """Corta em x = c (eixo 0) ou y = c (eixo 1).

    Devolve (pedaços do lado menor, pedaços do lado maior)."""
    o = 1 - eixo
    d = [0.0 if abs(p[eixo] - c) < 1e-5 else p[eixo] - c for p in pol]
    if min(d) >= 0:
        return [], [pol]
    if max(d) <= 0:
        return [pol], []
    pts, n = [], len(pol)
    for i in range(n):
        p, q, dp, dq = pol[i], pol[(i + 1) % n], d[i], d[(i + 1) % n]
        pts.append((p, dp))
        if dp * dq < 0:
            t = dp / (dp - dq)
            v = p[o] + t * (q[o] - p[o])
            pts.append(((c, v) if eixo == 0 else (v, c), 0.0))
    menor, maior, na_linha = [], [], []
    n = len(pts)
    for i in range(n):
        (p, dp), (q, dq) = pts[i], pts[(i + 1) % n]
        if dp == 0 and dq == 0:  # aresta em cima da linha de corte
            sobe = q[o] > p[o]
            na_linha.append((min(p[o], q[o]), max(p[o], q[o])))
            (menor if sobe == (eixo == 0) else maior).append((p, q))
        elif dp <= 0 and dq <= 0:
            menor.append((p, q))
        else:
            maior.append((p, q))
    vs = sorted(set([p[o] for p, dp in pts if dp == 0]))
    for u, v in zip(vs, vs[1:]):
        m = (u + v) / 2.0
        if v - u < 1e-6 or [1 for a, b in na_linha if a - 1e-6 < m < b + 1e-6]:
            continue
        if not _dentro((c, m) if eixo == 0 else (m, c), pol):
            continue
        a, b = ((c, u), (c, v)) if eixo == 0 else ((v, c), (u, c))
        menor.append((a, b))
        maior.append((b, a))
    return _encadear(menor), _encadear(maior)


def faixa(pol, eixo, a, b):
    """Pedaços do polígono entre as coordenadas a e b do eixo."""
    out = []
    for p in cortar(pol, eixo, a)[1]:
        out += cortar(p, eixo, b)[0]
    return out


def cortar_reta(pol, a, b):
    """Corta pela reta que passa por a e b, em qualquer direção.

    Devolve (pedaços à direita de quem vai de a pra b, pedaços à esquerda)."""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    loc = [((p[0] - a[0]) * ux + (p[1] - a[1]) * uy, (p[1] - a[1]) * ux - (p[0] - a[0]) * uy) for p in pol]
    d, e = cortar(loc, 1, 0.0)

    def volta(ps):
        return [[(a[0] + x * ux - y * uy, a[1] + x * uy + y * ux) for x, y in p] for p in ps]
    return volta(d), volta(e)


def intersecao(pol, convexo):
    """Pedaços de pol dentro de um polígono convexo."""
    c = anti_horario(convexo)
    resto = [pol]
    for i in range(len(c)):
        resto = [q for p in resto for q in cortar_reta(p, c[i], c[(i + 1) % len(c)])[1]]
    return resto


def subtrair(pol, convexo):
    """Pedaços de pol fora de um polígono convexo. Pra juntar de novo, usa unir()."""
    c = anti_horario(convexo)
    out, resto = [], [pol]
    for i in range(len(c)):
        novo = []
        for p in resto:
            fora, dentro = cortar_reta(p, c[i], c[(i + 1) % len(c)])
            out += fora
            novo += dentro
        resto = novo
    return out


def _partir(a, b, outros):
    """Divide a aresta a-b em cada ponto onde ela cruza ou encosta no outro contorno."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    ts = []
    for p, q in outros:
        ex, ey = q[0] - p[0], q[1] - p[1]
        det = dx * ey - dy * ex
        M = math.hypot(ex, ey)
        for v in (p, q):
            t = ((v[0] - a[0]) * dx + (v[1] - a[1]) * dy) / (L * L)
            if SNAP < t * L < L - SNAP and abs((v[0] - a[0]) * dy - (v[1] - a[1]) * dx) / L < SNAP:
                ts.append((t, v))
        if abs(det) > 1e-6 * L * M:
            t = ((p[0] - a[0]) * ey - (p[1] - a[1]) * ex) / det
            k = ((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / det
            if SNAP < t * L < L - SNAP and -SNAP < k * M < M + SNAP:
                ts.append((t, (a[0] + dx * t, a[1] + dy * t)))
    ts.sort(key=lambda x: x[0])
    cam = [a] + [v for _, v in ts] + [b]
    return [(x, y) for x, y in zip(cam, cam[1:]) if math.hypot(y[0] - x[0], y[1] - x[1]) > SNAP]


def _na_borda(m, d, lados):
    """1 se o ponto m está na borda e a borda corre no rumo d, -1 se corre ao contrário, 0 se não está."""
    for p, q in lados:
        ex, ey = q[0] - p[0], q[1] - p[1]
        M = math.hypot(ex, ey)
        if M < 1e-9:
            continue
        t = ((m[0] - p[0]) * ex + (m[1] - p[1]) * ey) / M
        if -SNAP < t < M + SNAP and abs((m[0] - p[0]) * ey - (m[1] - p[1]) * ex) / M < SNAP and \
                abs(d[0] * ey - d[1] * ex) < 0.05 * M * math.hypot(*d):
            return 1 if d[0] * ex + d[1] * ey > 0 else -1
    return 0


def _encosta_vertices(pol, lados, tol=5e-3):
    """Vértice a menos de 5 mm de um lado do outro contorno passa pra cima dele."""
    out = []
    for v in pol:
        for p, q in lados:
            ex, ey = q[0] - p[0], q[1] - p[1]
            M = math.hypot(ex, ey)
            if M < 1e-9:
                continue
            t = ((v[0] - p[0]) * ex + (v[1] - p[1]) * ey) / M
            if -tol < t < M + tol and abs((v[0] - p[0]) * ey - (v[1] - p[1]) * ex) / M < tol:
                t = 0.0 if t < tol else M if t > M - tol else t
                v = (p[0] + ex * t / M, p[1] + ey * t / M)
                if t in (0.0, M):
                    break
        out.append(v)
    return out


def _menos(pol, convexo):
    """pol menos convexo, andando pelas duas bordas (sem fatiar o polígono)."""
    A, B = anti_horario(pol), anti_horario(convexo)
    A = _encosta_vertices(A, [(B[i], B[(i + 1) % len(B)]) for i in range(len(B))])
    la = [(A[i], A[(i + 1) % len(A)]) for i in range(len(A))]
    B = _encosta_vertices(B, la)
    lb = [(B[i], B[(i + 1) % len(B)]) for i in range(len(B))]
    arestas = []
    for a, b in la:
        for x, y in _partir(a, b, lb):
            m, d = ((x[0] + y[0]) / 2.0, (x[1] + y[1]) / 2.0), (y[0] - x[0], y[1] - x[1])
            k = _na_borda(m, d, lb)
            if k < 0 or (k == 0 and not _dentro(m, B)):
                arestas.append((x, y))
    for a, b in lb:
        for x, y in _partir(a, b, la):
            m, d = ((x[0] + y[0]) / 2.0, (x[1] + y[1]) / 2.0), (y[0] - x[0], y[1] - x[1])
            if _na_borda(m, d, la) == 0 and _dentro(m, A):
                arestas.append((y, x))
    return _encadear(arestas)


def sem_fresta(pol, larg=0.02):
    """Tira o bico muito fino (vai e volta quase no mesmo lugar) que sobra entre dois recortes."""
    pts = list(pol)
    i = 0
    while i < len(pts) and len(pts) > 3:
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % len(pts)]
        ux, uy, vx, vy = b[0] - a[0], b[1] - a[1], c[0] - b[0], c[1] - b[1]
        L, M = math.hypot(ux, uy), math.hypot(vx, vy)
        if L < 1e-9 or M < 1e-9:
            pts.pop(i)
            continue
        if ux * vx + uy * vy < -0.95 * L * M:
            fino = abs(ux * vy - uy * vx) / max(L, M)      # do lado curto até a linha do comprido
            if fino < larg:
                if L < M:
                    t = ((a[0] - b[0]) * vx + (a[1] - b[1]) * vy) / (M * M)
                    pts[i] = (b[0] + vx * t, b[1] + vy * t)
                else:
                    t = ((c[0] - a[0]) * ux + (c[1] - a[1]) * uy) / (L * L)
                    pts[i] = (a[0] + ux * t, a[1] + uy * t)
                i = 0
                continue
        i += 1
    return _enxugar(pts)


def recortar(pols, convexos):
    """Tira vários polígonos convexos de uma lista de polígonos. Devolve do maior pro menor."""
    for c in convexos:
        novo = []
        for p in pols:
            falta = area(p) - sum(area(q) for q in intersecao(p, c))
            if area(p) - falta < 1e-4:              # não encosta: fica como está
                novo.append(p)
                continue
            for jeito in (lambda: _menos(p, c), lambda: unir(subtrair(p, c)), lambda: subtrair(p, c)):
                ps = jeito()
                if abs(sum(area(q) for q in ps) - falta) < 0.02:
                    break
            novo += ps
        pols = novo
    pols = [sem_fresta(p) for p in pols if area(p) > 1e-3]
    return sorted([p for p in pols if len(p) > 2 and area(p) > 1e-3], key=lambda q: -area(q))


def unir(pols):
    """Junta polígonos vizinhos (que encostam mas não se sobrepõem)."""
    pols = [anti_horario(p) for p in pols if p]
    if len(pols) < 2:
        return pols
    vert = [v for p in pols for v in p]
    arestas = []
    for p in pols:
        n = len(p)
        for i in range(n):
            a, b = p[i], p[(i + 1) % n]
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy)
            if L < SNAP:
                continue
            meio = []
            for v in vert:
                t = ((v[0] - a[0]) * dx + (v[1] - a[1]) * dy) / (L * L)
                if t * L > SNAP and (1 - t) * L > SNAP and \
                        abs((v[0] - a[0]) * dy - (v[1] - a[1]) * dx) / L < SNAP:
                    meio.append((t, v))
            meio.sort()
            cam = [a] + [v for _, v in meio] + [b]
            arestas += zip(cam, cam[1:])
    return _encadear(arestas)


def em_comum(pol, segs, tol=0.02):
    """Trechos das bordas do polígono que correm em cima dos segmentos."""
    out = []
    n = len(pol)
    for i in range(n):
        a, b = pol[i], pol[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy)
        if L < 0.02:
            continue
        ux, uy = dx / L, dy / L
        for p, q in segs:
            if abs((p[0] - a[0]) * uy - (p[1] - a[1]) * ux) > tol or \
                    abs((q[0] - a[0]) * uy - (q[1] - a[1]) * ux) > tol:
                # o segmento pode ser maior que a borda e levemente torto:
                # confere só na altura da borda
                sx, sy = q[0] - p[0], q[1] - p[1]
                S = math.hypot(sx, sy)
                if S < 0.02 or abs(ux * sy - uy * sx) / S > 0.02:
                    continue
                if abs((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / S > tol or \
                        abs((b[0] - p[0]) * sy - (b[1] - p[1]) * sx) / S > tol:
                    continue
            t1 = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
            t2 = (q[0] - a[0]) * ux + (q[1] - a[1]) * uy
            u, v = max(0.0, min(t1, t2)), min(L, max(t1, t2))
            if v - u > 0.02:
                out.append(((a[0] + ux * u, a[1] + uy * u), (a[0] + ux * v, a[1] + uy * v)))
    return out


def soma(segs):
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in segs)


def centro(pol):
    """Lugar bom pro texto: o centroide, ou o ponto mais folgado (polígono em L).

    A folga na horizontal conta pela metade, porque o texto é largo."""
    A = area_assinada(pol) * 6.0
    cx = cy = 0.0
    n = len(pol)
    for i in range(n):
        (x1, y1), (x2, y2) = pol[i], pol[(i + 1) % n]
        k = x1 * y2 - x2 * y1
        cx += (x1 + x2) * k
        cy += (y1 + y2) * k
    c = (cx / A, cy / A)
    xs, ys = [p[0] for p in pol], [p[1] for p in pol]

    def folga(p):
        if not _dentro(p, pol):
            return -1.0
        d = None
        for i in range(n):
            (x1, y1), (x2, y2) = pol[i], pol[(i + 1) % n]
            dx, dy = x2 - x1, y2 - y1
            t = max(0.0, min(1.0, ((p[0] - x1) * dx + (p[1] - y1) * dy) / (dx * dx + dy * dy)))
            v = math.hypot(p[0] - x1 - t * dx, p[1] - y1 - t * dy)
            d = v if d is None else min(d, v)
        return d

    pol = [(p[0] / 2.0, p[1]) for p in pol]
    c = (c[0] / 2.0, c[1])
    xs = [x / 2.0 for x in xs]
    f_c = folga(c)
    melhor = (f_c, c)
    for i in range(1, 12):
        for j in range(1, 12):
            p = (min(xs) + (max(xs) - min(xs)) * i / 12.0, min(ys) + (max(ys) - min(ys)) * j / 12.0)
            f = folga(p)
            if f > melhor[0] + 1e-6:
                melhor = (f, p)
    c = c if f_c > 0.8 * melhor[0] else melhor[1]
    return (c[0] * 2.0, c[1])
