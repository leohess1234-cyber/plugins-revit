# -*- coding: utf-8 -*-
"""Planta esquemática do pavimento tipo: parte que conversa com o Revit.

1. lê a massa criada pelo botão Massa de Estudo (contorno do tipo, alturas);
2. pega os dados do lote guardados nela, com o lado da frente. Massa antiga, sem
   esses dados: procura o arquivo .json do lote;
3. abre o menu interativo;
4. desenha a planta escolhida numa vista de planta nova, com cores, nomes,
   áreas e quadro.

As contas ficam em viab_planta.py, viab_poligono.py e viab_norma.py.
Motor IronPython do pyRevit (padrão). Escrito pra Revit 2024 e 2025.
"""
from __future__ import division, print_function

import io
import json
import math
import os

import clr  # noqa: F401
from System.Collections.Generic import List

from pyrevit import revit, DB, forms, script

import viab_dados
import viab_geometria as geo
import viab_norma as norma
import viab_planta as planta
import viab_planta_menu
from viab_massa_revit import APP_ID, FT, PASTA_DADOS, _br, carregar_parametros
from viab_poligono import centro

NOME_VISTA = u"Planta esquemática - Tipo"
ESCALA = 100

# Cores das áreas (R, G, B)
CORES_TIPO = [(246, 210, 139), (156, 199, 232), (169, 216, 176), (217, 179, 230)]
CORES = {
    'nucleo': (138, 143, 152), 'corredor': (250, 250, 250), 'escada': (255, 255, 255),
    'elevador': (237, 237, 237), 'hall': (255, 255, 255), 'shaft': (201, 183, 156),
    'antecamara': (255, 233, 224), 'duto_e': (127, 179, 255), 'duto_s': (255, 159, 127),
    'resgate': (91, 155, 213), 'sobra': (221, 221, 221), 'vao': (255, 255, 255), 'janela': (27, 155, 209),
}
NOMES_PECA = {
    'hall': u"Hall", 'shaft': u"Shaft",
    'antecamara': u"Antecâmara", 'duto_e': u"DE", 'duto_s': u"DS", 'resgate': u"PCR",
}


def m2ft(v):
    return v / FT


# -------------------------------------------------------------------
# Leitura da massa
# -------------------------------------------------------------------

def _contorno_base(ds):
    """Contorno (m) e cota (m) da face de baixo do bloco."""
    for g in ds.get_Geometry(DB.Options()):
        if not isinstance(g, DB.Solid) or g.Volume <= 0:
            continue
        for f in g.Faces:
            if isinstance(f, DB.PlanarFace) and f.FaceNormal.Z < -0.99:
                laco = max(f.GetEdgesAsCurveLoops(), key=lambda c: c.GetExactLength())
                pts = [c.GetEndPoint(0) for c in laco]
                return [(p.X * FT, p.Y * FT) for p in pts], pts[0].Z * FT
    return None, None


def ler_massa(doc):
    """Blocos do estudo de massa, de baixo pra cima. Lista vazia se não tiver."""
    blocos = []
    for ds in DB.FilteredElementCollector(doc).OfClass(DB.DirectShape):
        if ds.ApplicationId != APP_ID:
            continue
        pol, z = _contorno_base(ds)
        if not pol:
            continue
        bb = ds.get_BoundingBox(None)
        blocos.append({'nome': ds.ApplicationDataId, 'dados': viab_dados.ler(ds), 'pol': geo.anti_horario(geo.limpar(pol)), 'z': z,
                       'h': (bb.Max.Z - bb.Min.Z) * FT})
    blocos.sort(key=lambda b: b['z'])
    return blocos


def _achar_json(area_lote, contorno):
    """Arquivo do lote que bate com a área e a testada do térreo."""
    achados = []
    if os.path.isdir(PASTA_DADOS):
        for nome in sorted(os.listdir(PASTA_DADOS)):
            if not nome.lower().endswith('.json'):
                continue
            try:
                with io.open(os.path.join(PASTA_DADOS, nome), 'r', encoding='utf-8') as f:
                    p = json.load(f)
                a, t = float(p['area_lote_guia_m2']), float(p['testada_m'])
            except Exception:
                continue
            if abs(a - area_lote) < 0.01 * a and geo.achar_frente(contorno, t, 0.1) is not None:
                achados.append(p)
    return achados[0] if len(achados) == 1 else None


def _dados_da_massa(blocos):
    """(params, lote, frentes) guardados pelo botão Massa de Estudo, ou None.

    A massa pode ter sido arrastada depois: o lote vai junto. Se ela mudou de
    forma, os dados não valem mais."""
    achados = [b for b in blocos if b['dados'] and b['dados'].get('base')]
    if not achados:
        return None
    d, atual = achados[0]['dados'], achados[0]['pol']
    base = [tuple(p) for p in d['base']]
    if len(base) != len(atual):
        return None
    dx = sum(p[0] for p in atual) / len(atual) - sum(p[0] for p in base) / len(base)
    dy = sum(p[1] for p in atual) / len(atual) - sum(p[1] for p in base) / len(base)
    for p in base:
        if min(math.hypot(p[0] + dx - q[0], p[1] + dy - q[1]) for q in atual) > 0.02:
            return None
    return d['params'], [(p[0] + dx, p[1] + dy) for p in d['lote']], [int(i) for i in d['frentes']]


def _dados_do_arquivo(base):
    """O mesmo, pra massa feita antes de os dados ficarem guardados no modelo.

    O lote vem None quando o térreo não ocupa o terreno todo: aí o arquivo só
    serve pra direção da frente."""
    params = _achar_json(geo.area(base), base)
    if params is None:
        forms.alert(u"Não reconheci o lote dessa massa. Escolhe o arquivo .json dele na próxima janela.\n\n"
                    u"Se gerar a massa de novo, ela já guarda os dados do lote e essa pergunta some.")
        params, _ = carregar_parametros()
    testada = float(params['testada_m'])
    i = geo.achar_frente(base, testada, 0.1)
    if i is not None:
        return params, base, [i], (base, i)
    lote = params.get('vertices_utm_m')
    lote = geo.lote_limpo(geo.centralizar([tuple(p) for p in lote])[0]) if lote else None
    i = geo.achar_frente(lote, testada) if lote else None
    if i is None:
        forms.alert(u"Não consegui achar a frente do lote: nenhum lado tem %s m." % _br(testada))
        script.exit()
    return params, None, [], (lote, i)


def montar_predio(doc):
    """Junta tudo que o menu precisa. Sai com aviso se faltar alguma coisa."""
    blocos = ler_massa(doc)
    tipos = [b for b in blocos if (b['nome'] or '').startswith('Tipo')]
    if not tipos:
        forms.alert(u"Não achei a massa de estudo nesse modelo. Roda antes o botão Massa de Estudo.")
        script.exit()
    base = blocos[0]
    dados = _dados_da_massa(blocos)
    if dados:
        params, lote, frentes = dados
        frente = (lote, frentes[0])
    else:
        params, lote, frentes, frente = _dados_do_arquivo(base['pol'])
    a, b = geo.lados(frente[0])[frente[1]]
    c = geo.comprimento((a, b))
    u = ((b[0] - a[0]) / c, (b[1] - a[1]) / c)
    atico = [x for x in blocos if (x['nome'] or u'').startswith(u'Ático')]
    return {
        'P': planta.preparar(tipos[0]['pol'], u, a), 'u': u, 'origem': a,
        'altura_saida': tipos[-1]['z'] - base['z'], 'h_tipo': tipos[0]['h'], 'n_tipos': len(tipos),
        'altura_atico': atico[0]['z'] - base['z'] if atico else None,
        'n_pavs': len([p for p in blocos if p['z'] <= tipos[-1]['z'] + 0.01]),
        'recuado': geo.area(tipos[0]['pol']) < 0.98 * geo.area(base['pol']),
        'lote': planta.girar(lote, u, a) if lote else None, 'frentes': frentes,
        'nome': params.get('nome', u''), 'z_tipo': tipos[0]['z'], 'num_tipo': blocos.index(tipos[0]) + 1,
        'params': params,
    }


# -------------------------------------------------------------------
# Desenho
# -------------------------------------------------------------------

class Desenho(object):
    """Desenha numa vista, recebendo pontos na posição girada do estudo (m)."""

    def __init__(self, doc, vista, predio):
        self.doc, self.vista = doc, vista
        self.u, self.origem = predio['u'], predio['origem']
        self.z = vista.GenLevel.Elevation
        # a vista já vem girada, então o texto fica alinhado com ela
        r = vista.RightDirection
        self.ang = math.atan2(self.u[1], self.u[0]) - math.atan2(r.Y, r.X)
        # buscas que se repetem muito: faz uma vez só
        nome = DB.Element.Name.GetValue
        regioes = list(DB.FilteredElementCollector(doc).OfClass(DB.FilledRegionType))
        textos = list(DB.FilteredElementCollector(doc).OfClass(DB.TextNoteType))
        self._base = regioes[0], textos[0]
        self._tipos_regiao = dict((nome(t), t) for t in regioes)
        self._tipos_texto = dict((nome(t), t) for t in textos)
        self.linhas = {}
        for k, bic in (('fina', DB.BuiltInCategory.OST_CurvesThinLines),
                       ('media', DB.BuiltInCategory.OST_CurvesMediumLines),
                       ('grossa', DB.BuiltInCategory.OST_CurvesWideLines)):
            cat = DB.Category.GetCategory(doc, bic)
            self.linhas[k] = cat.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
        self.invisivel = None
        alvo = int(DB.BuiltInCategory.OST_InvisibleLines)
        for i in DB.FilledRegion.GetValidLineStyleIdsForFilledRegion(doc):
            g = doc.GetElement(i)
            if g is not None and g.GraphicsStyleCategory is not None and _num(g.GraphicsStyleCategory.Id) == alvo:
                self.invisivel = i

    def xyz(self, p):
        x, y = planta.volta(p, self.u, self.origem)
        return DB.XYZ(m2ft(x), m2ft(y), self.z)

    # --- tipos ------------------------------------------------------

    def tipo_regiao(self, nome, cor):
        """Tipo de região preenchida "Viab - nome", criado na primeira vez."""
        completo = u"Viab - " + nome
        t = self._tipos_regiao.get(completo)
        if t is None:
            t = self._base[0].Duplicate(completo)
            solido = [p for p in DB.FilteredElementCollector(self.doc).OfClass(DB.FillPatternElement)
                      if p.GetFillPattern().IsSolidFill][0]
            t.ForegroundPatternId = solido.Id
            t.ForegroundPatternColor = DB.Color(*cor)
            t.BackgroundPatternId = DB.ElementId.InvalidElementId
            t.IsMasking = True
            self._tipos_regiao[completo] = t
        return t.Id

    def tipo_texto(self, mm, negrito=False):
        nome = u"Viab - %s mm%s" % (_br(mm, 1), u" negrito" if negrito else u"")
        t = self._tipos_texto.get(nome)
        if t is None:
            t = self._base[1].Duplicate(nome)
            t.get_Parameter(DB.BuiltInParameter.TEXT_FONT).Set("Arial")
            t.get_Parameter(DB.BuiltInParameter.TEXT_SIZE).Set(m2ft(mm / 1000.0))
            t.get_Parameter(DB.BuiltInParameter.TEXT_BACKGROUND).Set(1)     # transparente
            t.get_Parameter(DB.BuiltInParameter.TEXT_STYLE_BOLD).Set(1 if negrito else 0)
            self._tipos_texto[nome] = t
        return t.Id

    # --- desenho ----------------------------------------------------

    def regiao(self, pol, nome, cor, linha='fina'):
        """Área pintada. linha: 'fina', 'media', 'grossa' ou None (sem contorno)."""
        pts = []
        for p in pol:
            if not pts or math.hypot(p[0] - pts[-1][0], p[1] - pts[-1][1]) > 0.003:
                pts.append(p)
        if math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 0.003:
            pts.pop()
        if len(pts) < 3 or geo.area(pts) < 0.005:
            return None
        v = [self.xyz(p) for p in geo.anti_horario(pts)]
        laco = DB.CurveLoop()
        for i in range(len(v)):
            laco.Append(DB.Line.CreateBound(v[i], v[(i + 1) % len(v)]))
        r = DB.FilledRegion.Create(self.doc, self.tipo_regiao(nome, cor), self.vista.Id,
                                   List[DB.CurveLoop]([laco]))
        estilo = self.linhas[linha].Id if linha else self.invisivel
        if estilo is not None:
            r.SetLineStyleId(estilo)
        return r

    def linha(self, p, q, estilo='fina'):
        a, b = self.xyz(p), self.xyz(q)
        if a.DistanceTo(b) < 0.01:
            return
        c = self.doc.Create.NewDetailCurve(self.vista, DB.Line.CreateBound(a, b))
        c.LineStyle = self.linhas[estilo]

    def porta(self, p, q, folha, esp=0.12):
        """Vão em branco, folha e arco. p é a dobradiça, esp a espessura do vão."""
        d = math.hypot(q[0] - p[0], q[1] - p[1])
        ux, uy = (q[0] - p[0]) / d, (q[1] - p[1]) / d
        e = esp / 2.0
        self.regiao([(p[0] - uy * e, p[1] + ux * e), (q[0] - uy * e, q[1] + ux * e),
                     (q[0] + uy * e, q[1] - ux * e), (p[0] + uy * e, p[1] - ux * e)], u"Vão", CORES['vao'], None)
        self.linha(p, folha, 'media')
        f = math.hypot(folha[0] - p[0], folha[1] - p[1])
        vx, vy = ux + (folha[0] - p[0]) / f, uy + (folha[1] - p[1]) / f
        k = math.hypot(vx, vy)
        if abs(f - d) < 0.02 and k > 0.1:
            meio = (p[0] + d * vx / k, p[1] + d * vy / k)
            arco = DB.Arc.Create(self.xyz(q), self.xyz(folha), self.xyz(meio))
            self.doc.Create.NewDetailCurve(self.vista, arco).LineStyle = self.linhas['fina']

    def texto(self, p, s, mm=2.0, negrito=False, esquerda=False):
        op = DB.TextNoteOptions(self.tipo_texto(mm, negrito))
        op.HorizontalAlignment = DB.HorizontalTextAlignment.Left if esquerda else DB.HorizontalTextAlignment.Center
        op.VerticalAlignment = DB.VerticalTextAlignment.Top if esquerda else DB.VerticalTextAlignment.Middle
        op.Rotation = self.ang
        return DB.TextNote.Create(self.doc, self.vista.Id, self.xyz(p), s, op)


def _num(eid):
    return eid.Value if hasattr(eid, 'Value') else eid.IntegerValue


def _girar_vista(doc, v, predio, x0, y0, x1, y1, girar=True):
    """Gira a vista pra frente do lote ficar embaixo e recorta no desenho.

    O modelo não sai do lugar, só a vista gira (igual girar a região de recorte)."""
    v.CropBoxActive = True
    v.CropBoxVisible = True
    doc.Regenerate()
    regra = DB.FilterElementIdRule(DB.ParameterValueProvider(DB.ElementId(DB.BuiltInParameter.ID_PARAM)),
                                   DB.FilterNumericEquals(), v.Id)
    ids = [i for i in DB.FilteredElementCollector(doc).WherePasses(DB.ElementParameterFilter(regra)).ToElementIds()
           if _num(i) != _num(v.Id)]
    if ids and girar:
        ang = math.atan2(predio['u'][1], predio['u'][0])
        bb = v.CropBox
        c = bb.Transform.OfPoint((bb.Min + bb.Max) / 2.0)
        eixo = DB.Line.CreateBound(c, c + DB.XYZ.BasisZ)
        DB.ElementTransformUtils.RotateElement(doc, ids[0], eixo, ang)
        doc.Regenerate()
    bb = v.CropBox
    inv = bb.Transform.Inverse
    qs = []
    for p in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)):
        x, y = planta.volta(p, predio['u'], predio['origem'])
        qs.append(inv.OfPoint(DB.XYZ(m2ft(x), m2ft(y), 0.0)))
    bb.Min = DB.XYZ(min(q.X for q in qs), min(q.Y for q in qs), bb.Min.Z)
    bb.Max = DB.XYZ(max(q.X for q in qs), max(q.Y for q in qs), bb.Max.Z)
    v.CropBox = bb
    v.CropBoxVisible = False
    doc.Regenerate()


def nome_livre(doc, base):
    """Primeiro nome de vista livre: "base (1)", "base (2)"..."""
    usados = set(v.Name for v in DB.FilteredElementCollector(doc).OfClass(DB.View))
    n = 1
    while u"%s (%d)" % (base, n) in usados:
        n += 1
    return u"%s (%d)" % (base, n)


def _nova_vista(doc, z_tipo):
    """Vista de planta no nível mais perto do pavimento tipo, com nome livre."""
    niveis = list(DB.FilteredElementCollector(doc).OfClass(DB.Level))
    if not niveis:
        forms.alert(u"O modelo não tem nenhum nível pra criar a planta.")
        script.exit()
    nivel = min(niveis, key=lambda l: abs(l.Elevation * FT - z_tipo))
    v = nova_vista(doc, nivel, NOME_VISTA, ESCALA)
    viab_dados.marcar_vista(v, viab_dados.PLANTA_ESQUEMATICA)
    # aqui é só desenho 2D: some com o modelo e com o CAD, que ficariam por baixo
    v.AreImportCategoriesHidden = True
    ficam = (int(DB.BuiltInCategory.OST_Lines), int(DB.BuiltInCategory.OST_DetailComponents))
    for c in doc.Settings.Categories:
        if c.CategoryType == DB.CategoryType.Model and _num(c.Id) not in ficam and v.CanCategoryBeHidden(c.Id):
            v.SetCategoryHidden(c.Id, True)
    return v


def nova_vista(doc, nivel, nome, escala):
    """Vista de planta sem a massa nem os símbolos de corte."""
    vft = [t for t in DB.FilteredElementCollector(doc).OfClass(DB.ViewFamilyType)
           if t.ViewFamily == DB.ViewFamily.FloorPlan][0]
    v = DB.ViewPlan.Create(doc, vft.Id, nivel.Id)
    soltar_modelo(v)
    v.Name = nome_livre(doc, nome)
    v.Scale = escala
    for bic in (DB.BuiltInCategory.OST_GenericModel, DB.BuiltInCategory.OST_Mass, DB.BuiltInCategory.OST_Elev,
                DB.BuiltInCategory.OST_Sections):
        cid = DB.ElementId(bic)
        if v.CanCategoryBeHidden(cid):
            v.SetCategoryHidden(cid, True)
    return v


def soltar_modelo(v):
    """Tira o modelo de vista padrão, que não deixaria mudar escala, detalhe e categorias."""
    if v.ViewTemplateId != DB.ElementId.InvalidElementId:
        v.ViewTemplateId = DB.ElementId.InvalidElementId


def numerar(aptos, P):
    """Número dos apartamentos, girando em volta do pavimento a partir da frente."""
    cx = (min(p[0] for p in P) + max(p[0] for p in P)) / 2.0
    cy = (min(p[1] for p in P) + max(p[1] for p in P)) / 2.0

    def ang(a):
        x, y = centro(a['pol'])
        # começa no canto da frente, à esquerda, e segue anti-horário
        return (math.atan2(y - cy, x - cx) - math.radians(-160.0)) % (2 * math.pi)
    return sorted(aptos, key=ang)


def vagas_minimas(o, n_andares):
    """1 vaga por apartamento; quitinete de até 35 m² dispensa (Decreto 2397/2023)."""
    return n_andares * len([a for a in o['aptos'] if not (a['dorm'] == 0 and a['area'] <= 35.0)])


def desenhar(doc, o, cfg, tipos, predio, opcao):
    """Cria a vista e desenha. Chamar dentro de uma transação."""
    vista = _nova_vista(doc, predio['z_tipo'])
    P = o['P']
    x0, x1 = min(p[0] for p in P), max(p[0] for p in P)
    y0, y1 = min(p[1] for p in P), max(p[1] for p in P)
    _girar_vista(doc, vista, predio, x0 - 1.5, y0 - 2.5, x1 + 11.0, y1 + 1.5)
    d = Desenho(doc, vista, predio)
    aptos = numerar(o['aptos'], o['P'])
    for a in aptos:
        d.regiao(a['pol'], a['nome_tipo'], CORES_TIPO[a['tipo']], 'grossa')
    for s in o['sobras']:
        d.regiao(s, u"Sobra", CORES['sobra'])
    d.regiao(o['corredor'], u"Corredor", CORES['corredor'], 'media')
    n = o['nucleo']
    d.regiao(n['pol'], u"Paredes do núcleo", CORES['nucleo'], 'grossa')
    rotulos = {'hall': u"Hall", 'shaft': u"Shaft", 'antecamara': u"Antecâmara", 'duto_e': u"Duto de entrada de ar",
               'duto_s': u"Duto de saída de ar", 'resgate': u"Área de resgate", 'escada': u"Escada",
               'elevador': u"Elevador"}
    for k, q in n['pecas']:
        d.regiao(q, rotulos[k], CORES[k])
    for p, q in n['linhas']:
        d.linha(p, q)
    pocos = [q for k, q in n['pecas'] if k == 'elevador']
    for k, p, q, c in n['portas']:
        if k != 'elevador' and c:
            d.porta(p, q, c, planta.PAREDE)
        else:
            _porta_elevador(d, p, q, pocos)
    if n.get('janela'):
        (ax, ay), (bx, by) = n['janela']
        c = math.hypot(bx - ax, by - ay)
        ex, ey = -(by - ay) / c * 0.08, (bx - ax) / c * 0.08
        d.regiao([(ax + ex, ay + ey), (bx + ex, by + ey), (bx - ex, by - ey), (ax - ex, ay - ey)],
                 u"Janela da escada", CORES['janela'])
    for a in aptos:
        d.porta(*a['porta'])
    # textos por último, pra ficarem por cima
    for i, a in enumerate(aptos):
        d.texto(centro(a['pol']), u"%02d\n%s\n%s m²" % (i + 1, a['nome_tipo'], _br(a['area'], 1)))
    for k, q in n['pecas']:
        if k == 'elevador':                     # o X já diz que é elevador
            continue
        if k == 'escada':
            c = _lugar_escada(q, n)
            if c:
                d.texto(c, u"Escada\n%s" % cfg['tipo_escada'], 1.5)
            continue
        larg = max(p[0] for p in q) - min(p[0] for p in q)
        prof = max(p[1] for p in q) - min(p[1] for p in q)
        nome = NOMES_PECA[k]
        if prof > 0.35 and larg > 0.13 * len(nome) + 0.1:
            d.texto((sum(p[0] for p in q) / len(q), sum(p[1] for p in q) / len(q)), nome, 1.2)
    d.texto(((x0 + x1) / 2.0, y0 - 1.0), u"FRENTE DO LOTE", 2.5, True)
    d.texto((x1 + 1.5, y1), u"\n".join(_linhas_quadro(o, cfg, tipos, predio, opcao)), 2.0, False, True)
    return vista


def _porta_elevador(d, p, q, pocos):
    """Vão na parede do poço, com as folhas de correr."""
    mx, my = (p[0] + q[0]) / 2.0, (p[1] + q[1]) / 2.0
    poco = min(pocos, key=lambda z: math.hypot(sum(v[0] for v in z) / 4.0 - mx, sum(v[1] for v in z) / 4.0 - my))
    c = math.hypot(q[0] - p[0], q[1] - p[1])
    nx, ny = -(q[1] - p[1]) / c, (q[0] - p[0]) / c
    if nx * (sum(v[0] for v in poco) / 4.0 - mx) + ny * (sum(v[1] for v in poco) / 4.0 - my) < 0:
        nx, ny = -nx, -ny

    def f(b, t):
        return (b[0] + nx * t, b[1] + ny * t)
    e = planta.PAREDE
    d.regiao([f(p, -0.02), f(q, -0.02), f(q, e), f(p, e)], u"Vão", CORES['vao'])
    d.linha(f(p, e * 0.6), f(q, e * 0.6))


def _lugar_escada(q, n):
    """Meio do patamar que não tem a área de resgate, pra escrever o nome."""
    x0, x1, y0, y1 = min(p[0] for p in q), max(p[0] for p in q), min(p[1] for p in q), max(p[1] for p in q)
    # as linhas do núcleo têm também o X dos elevadores: fica só com os degraus
    pts = [p for l in n['linhas'] for p in l
           if x0 - 0.05 < p[0] < x1 + 0.05 and y0 - 0.05 < p[1] < y1 + 0.05]
    if not pts:
        return None
    u0, u1, v0, v1 = min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)
    xm, ym = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    vagos = [(u0 - x0, ((x0 + u0) / 2.0, ym)), (x1 - u1, ((x1 + u1) / 2.0, ym)),
             (v0 - y0, (xm, (y0 + v0) / 2.0)), (y1 - v1, (xm, (y1 + v1) / 2.0))]
    vagos = [v for v in vagos if v[0] > 0.8]
    resg = [r for k, r in n['pecas'] if k == 'resgate']
    if not vagos:
        return None
    if not resg:
        return vagos[0][1]
    rx, ry = sum(p[0] for p in resg[0]) / 4.0, sum(p[1] for p in resg[0]) / 4.0
    return max((math.hypot(c[0] - rx, c[1] - ry), c) for _, c in vagos)[1]


def _linhas_quadro(o, cfg, tipos, predio, opcao):
    n = predio['n_tipos']
    l = [u"PAVIMENTO TIPO, OPÇÃO %d" % opcao, predio['nome'], u""]
    for nome, qtd, menor, maior, total in planta.resumo_tipos(o, tipos):
        faixa = _br(menor, 1) if maior - menor < 0.1 else u"%s a %s" % (_br(menor, 1), _br(maior, 1))
        l.append(u"%s: %d de %s m²" % (nome, qtd, faixa))
    l += [u"", u"Apartamentos por andar: %d" % len(o['aptos']),
          u"Andares tipo: %d" % n,
          u"Apartamentos no prédio: %d" % (n * len(o['aptos'])), u"",
          u"Área do pavimento: %s m²" % _br(o['area_total'], 1),
          u"Área privativa: %s m² (%s%%)" % (_br(o['area_apt'], 1), _br(100.0 * o['area_apt'] / o['area_total'], 1)),
          u"Corredor: %s m²" % _br(o['area_corredor'], 1),
          u"Núcleo: %s m²" % _br(o['area_nucleo'], 1)]
    if o['area_sobra'] > 0.05:
        l.append(u"Sobra: %s m²" % _br(o['area_sobra'], 1))
    l += [u"", u"Elevadores: %d" % cfg['n_elev'],
          u"Escada %s com %s m" % (cfg['tipo_escada'], _br(cfg['larg_escada'])),
          u"Corredor com %s m" % _br(cfg['larg_corredor']),
          u"Vagas mínimas: %d" % vagas_minimas(o, n)]
    return l


def quadro(o, cfg, tipos, predio, conferencia, opcao, vista):
    out = script.get_output()
    n = predio['n_tipos']
    out.print_md(u"## Planta esquemática: %s" % predio['nome'])
    out.print_md(u"Opção **%d**, desenhada na vista **%s**." % (opcao, vista.Name))
    linhas = []
    for nome, qtd, menor, maior, total in planta.resumo_tipos(o, tipos):
        linhas.append([nome, qtd, _br(menor, 1), _br(maior, 1), _br(total, 1), qtd * n, _br(total * n, 1)])
    linhas.append([u"Total", len(o['aptos']), u"", u"", _br(o['area_apt'], 1), n * len(o['aptos']),
                   _br(o['area_apt'] * n, 1)])
    out.print_table(linhas, columns=[u"Tipo", u"Por andar", u"Menor (m²)", u"Maior (m²)", u"Área no andar (m²)",
                                     u"No prédio", u"Área no prédio (m²)"])
    soma = o['area_apt'] + o['area_corredor'] + o['area_nucleo'] + o['area_sobra']
    out.print_md(
        u"- **Pavimento:** %s m². Privativa %s%%, corredor %s m², núcleo %s m²%s.\n"
        u"- **Conferência da área:** a soma das partes dá %s m².\n"
        u"- **Vagas mínimas:** %d, contando 1 por apartamento. Studio de até 35 m² entra como quitinete, "
        u"que dispensa vaga (Decreto 2397/2023), a confirmar na prefeitura."
        % (_br(o['area_total'], 1), _br(100.0 * o['area_apt'] / o['area_total'], 1), _br(o['area_corredor'], 1),
           _br(o['area_nucleo'], 1), u", sobra %s m²" % _br(o['area_sobra'], 1) if o['area_sobra'] > 0.05 else u"",
           _br(soma, 1), vagas_minimas(o, n)))
    if abs(soma - o['area_total']) > 0.5:
        out.print_md(u"- **Atenção:** a soma não bate com o pavimento. Confere antes de usar esses números.")
    out.print_md(u"### Conferência da norma")
    marca = {'ok': u"Atende", 'atencao': u"Conferir", 'erro': u"Não atende"}
    out.print_table([[marca[s], t] for s, t in conferencia], columns=[u"Situação", u"Item"])
    out.print_md(u"_Estudo inicial. Áreas desejadas, paredes de 20 cm, tamanho dos poços dos elevadores e shafts são "
                 u"adotados, não vêm da norma. O projeto precisa ser aprovado no Corpo de Bombeiros._")


def comparar(resp, vistas, predio):
    """As opções lado a lado, antes do quadro de cada uma."""
    out = script.get_output()
    out.print_md(u"## %d opções de planta esquemática" % len(resp))
    linhas = []
    for (o, cfg, tipos, conferencia, opcao), v in zip(resp, vistas):
        areas = [a['area'] for a in o['aptos']]
        linhas.append([u"%d" % opcao, v.Name, len(o['aptos']), _br(100.0 * o['area_apt'] / o['area_total'], 1),
                       _br(o['area_corredor'], 1), _br(o['area_nucleo'], 1), u"%s a %s" % (_br(min(areas), 1), _br(max(areas), 1)),
                       len([1 for s, _ in conferencia if s == 'atencao'])])
    out.print_table(linhas, columns=[u"Opção", u"Vista", u"Aptos por andar", u"Privativa (%)", u"Corredor (m²)", u"Núcleo (m²)",
                                     u"Tamanho dos aptos (m²)", u"Itens a conferir"])
    out.print_md(u"O botão Pavimento Tipo deixa escolher entre elas.")


# -------------------------------------------------------------------
# Comando
# -------------------------------------------------------------------

def cmd_planta():
    doc = revit.doc
    predio = montar_predio(doc)
    resp = viab_planta_menu.pedir_planta(predio)
    if resp is None:
        script.exit()
    with revit.Transaction(u"Planta esquemática - viabilidade"):
        vistas = [desenhar(doc, o, cfg, tipos, predio, opcao) for o, cfg, tipos, conferencia, opcao in resp]
    revit.uidoc.ActiveView = vistas[0]
    if len(resp) > 1:
        comparar(resp, vistas, predio)
    for (o, cfg, tipos, conferencia, opcao), vista in zip(resp, vistas):
        quadro(o, cfg, tipos, predio, conferencia, opcao, vista)
