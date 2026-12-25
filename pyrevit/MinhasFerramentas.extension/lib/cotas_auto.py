# -*- coding: utf-8 -*-
"""CotasAuto v2 - biblioteca comum dos 3 botões de cota.

Como funciona (resumo):
O script lê a geometria das paredes da planta e, ao longo da linha de cota,
descobre onde cada elemento começa e termina. Camadas encostadas (osso +
reboco + revestimento + pintura, no método cebola) viram um bloco só, e só as
faces de fora de cada bloco entram na cota, ou seja, o acabamento aparente.

Diferenças pra v1:
- Não usa mais raio numa vista 3D (a vista _COTA_AUTO_3D pode ser apagada).
- Procura as paredes em 3 alturas (plano de corte, perto do piso e acima das
  portas), então janela ou porta no caminho não faz mais a cota pular parede.
- Se o Revit recusar alguma face (comum em IFC), só aquela face sai da cota,
  em vez de a cota inteira não ser criada.
- Cotar Ambientes tenta várias posições até achar uma que feche de acabamento
  a acabamento dentro do ambiente, e desvia da tag do ambiente.
- Cota Corrida cria também a cota total, um pouco mais pra fora.

Compatível com Revit 2024 e 2025, motor IronPython do pyRevit (padrão).
"""
from __future__ import print_function

import math

import clr  # noqa: F401  (carrega o CLR no IronPython)
from System.Collections.Generic import List

from Autodesk.Revit.Exceptions import OperationCanceledException
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType
from Autodesk.Revit.DB.Architecture import Room, RoomTag

from pyrevit import revit, DB, forms, script

# ===================================================================
# CONFIGURAÇÕES (pode mexer aqui)
# ===================================================================

# Trechos do nome do TIPO que nunca devem ser cotados (ex.: moldura modelada
# como parede comum). Não diferencia maiúsculas de minúsculas.
EXCLUIR_TIPOS = ["MOLDURA", "RODAPE", "RODAPÉ"]

# Categorias que entram na cota (vale também pros vínculos e pro IFC).
CATEGORIAS = [
    DB.BuiltInCategory.OST_Walls,
    DB.BuiltInCategory.OST_CurtainWallPanels,
    DB.BuiltInCategory.OST_CurtainWallMullions,
]

# Ler também os vínculos Revit da vista (o IFC vinculado entra como vínculo).
INCLUIR_VINCULOS = True

# Folga pra considerar duas camadas encostadas (cm). Se aparecer cota de
# 0,5 cm ou 1 cm entre o osso e o acabamento, aumente esse valor.
FOLGA_JUNTA_CM = 0.5

# Alturas extras, medidas a partir do nível da planta, onde o script procura
# as paredes (cm). O plano de corte da vista sempre entra.
ALTURAS_EXTRAS_CM = [15.0, 225.0]

# Cota total junto com a cota corrida, e a distância entre as duas no papel.
CRIAR_TOTAL = True
DIST_TOTAL_MM = 8.0

# Cotar Ambientes: posições da linha de cota em relação ao centro do ambiente
# (cm), em ordem de preferência. O 1º valor tira a cota de cima da tag.
DESLOC_AMBIENTE_CM = [60.0, -60.0, 120.0, -120.0, 30.0, -30.0, 0.0]

# Quanto a cota do ambiente pode passar do contorno do ambiente (cm). Se
# passar mais que isso, o script entende que vazou pra outro ambiente.
FOLGA_AMBIENTE_CM = 25.0

# Ângulo máximo (graus) pra travar a cota corrida na horizontal/vertical.
TRAVAR_ANGULO_GRAUS = 3.0

# ===================================================================

CONFIG_SECAO = "CotasAuto"
TOL = 1e-4          # pés (~0,03 mm)
Z = DB.XYZ.BasisZ


def cm(valor):
    return valor / 30.48


def mm(valor):
    return valor / 304.8


def nome(el):
    """Nome de um elemento ou tipo, funcionando no IronPython."""
    if el is None:
        return ""
    try:
        p = el.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM)
        if p is not None and p.AsString():
            return p.AsString()
    except Exception:
        pass
    try:
        return DB.Element.Name.GetValue(el) or ""
    except Exception:
        pass
    try:
        return el.Name or ""
    except Exception:
        return ""


def categoria(el):
    try:
        return el.Category.BuiltInCategory
    except Exception:
        return None


def horizontal(vetor):
    v = DB.XYZ(vetor.X, vetor.Y, 0)
    if v.GetLength() < 1e-9:
        return None
    return v.Normalize()


def ponto(u, v, t, c, z):
    """Ponto no modelo a partir das coordenadas (t ao longo de u, c ao longo
    de v, z na vertical). u, v e Z são ortonormais."""
    return u.Multiply(t).Add(v.Multiply(c)).Add(Z.Multiply(z))


# -------------------------------------------------------------------
# Vista, tipo de cota, plano de trabalho
# -------------------------------------------------------------------

def checar_vista(view):
    ok = isinstance(view, DB.ViewPlan) and view.GenLevel is not None
    if not ok:
        forms.alert("Abre uma planta de piso antes de usar esse botão.",
                    exitscript=True)


def escolher_tipo_cota(doc, perguntar=False):
    """Pergunta o tipo de cota na 1ª vez e guarda. Shift+clique pergunta de
    novo."""
    cfg = script.get_config(CONFIG_SECAO)
    tipos = {}
    for t in DB.FilteredElementCollector(doc).OfClass(DB.DimensionType):
        try:
            if t.StyleType != DB.DimensionStyleType.Linear:
                continue
        except Exception:
            continue
        n = nome(t)
        if n:
            tipos[n] = t
    if not tipos:
        forms.alert("Não achei nenhum tipo de cota linear no projeto.",
                    exitscript=True)
    salvo = cfg.get_option("tipo_cota", "")
    if not perguntar and salvo in tipos:
        return tipos[salvo]
    escolha = forms.SelectFromList.show(sorted(tipos.keys()),
                                        title="Qual tipo de cota usar?",
                                        button_name="Usar este",
                                        multiselect=False)
    if not escolha:
        script.exit()
    cfg.tipo_cota = escolha
    script.save_config()
    return tipos[escolha]


def garantir_plano(doc, view):
    """O PickPoint precisa de plano de trabalho na vista."""
    if view.SketchPlane is not None:
        return
    t = DB.Transaction(doc, "CotasAuto - plano de trabalho")
    t.Start()
    try:
        view.SketchPlane = DB.SketchPlane.Create(doc, view.GenLevel.Id)
        t.Commit()
    except Exception:
        t.RollBack()


def alturas_busca(doc, view):
    """Alturas (Z do modelo) onde as paredes são procuradas. A 1ª é o plano
    de corte da vista. Devolve também o Z do nível."""
    base = view.GenLevel.ProjectElevation
    zs = []
    try:
        vr = view.GetViewRange()
        nivel_corte = doc.GetElement(vr.GetLevelId(DB.PlanViewPlane.CutPlane))
        z0 = nivel_corte.ProjectElevation if nivel_corte else base
        zs.append(z0 + vr.GetOffset(DB.PlanViewPlane.CutPlane))
    except Exception:
        zs.append(base + cm(120))
    for h in ALTURAS_EXTRAS_CM:
        zs.append(base + cm(h))
    return zs, base


def eixos_vista(view):
    r = horizontal(view.RightDirection) or DB.XYZ.BasisX
    u = horizontal(view.UpDirection) or DB.XYZ.BasisY
    return r, u


# -------------------------------------------------------------------
# Geometria
# -------------------------------------------------------------------

def _opcoes():
    o = DB.Options()
    o.ComputeReferences = True
    o.IncludeNonVisibleObjects = False
    o.DetailLevel = DB.ViewDetailLevel.Fine
    return o


def _iter_solidos(geo):
    if geo is None:
        return
    for g in geo:
        if isinstance(g, DB.Solid):
            try:
                if g.Faces.Size > 0 and g.Volume > 1e-9:
                    yield g, False
            except Exception:
                continue
        elif isinstance(g, DB.GeometryInstance):
            for s, _ in _iter_solidos(g.GetInstanceGeometry()):
                yield s, True


class Batida(object):
    """Ponto onde a linha de cota atravessa uma face."""
    __slots__ = ("t", "ref", "rank")

    def __init__(self, t, ref, rank):
        self.t = t
        self.ref = ref
        self.rank = rank  # menor = referência mais confiável


class FaceV(object):
    """Face plana vertical já em coordenadas do modelo."""
    __slots__ = ("face", "o", "n", "xv", "yv", "ref")

    def __init__(self, face, o, n, xv, yv, ref):
        self.face, self.o, self.n, self.xv, self.yv, self.ref = \
            face, o, n, xv, yv, ref

    def cruzamento(self, u, v, c, z):
        """t onde a linha (s=c, altura z, direção u) fura a face, ou None."""
        un = u.DotProduct(self.n)
        if abs(un) < 0.999:  # face não está de frente pra linha
            return None
        t = (self.o.DotProduct(self.n) - c * v.DotProduct(self.n)
             - z * self.n.Z) / un
        d = ponto(u, v, t, c, z).Subtract(self.o)
        uv = DB.UV(d.DotProduct(self.xv), d.DotProduct(self.yv))
        try:
            if self.face.IsInside(uv):
                return t
        except Exception:
            pass
        return None


class Fonte(object):
    """Elemento cotável, do modelo ou de um vínculo."""

    def __init__(self, el, link=None, tf=None):
        self.el = el
        self.link = link
        self.tf = tf
        self.e_parede = isinstance(el, DB.Wall)
        self._solidos = None
        self._cantos = None

    def cantos(self):
        if self._cantos is None:
            self._cantos = []
            bb = self.el.get_BoundingBox(None)
            if bb is not None:
                for x in (bb.Min.X, bb.Max.X):
                    for y in (bb.Min.Y, bb.Max.Y):
                        for zz in (bb.Min.Z, bb.Max.Z):
                            p = DB.XYZ(x, y, zz)
                            if self.tf is not None:
                                p = self.tf.OfPoint(p)
                            self._cantos.append(p)
        return self._cantos

    def cruza(self, u, v, c, tmin, tmax, marg=cm(5)):
        pts = self.cantos()
        if not pts:
            return False
        ss = [p.DotProduct(v) for p in pts]
        ts = [p.DotProduct(u) for p in pts]
        return (min(ss) - marg <= c <= max(ss) + marg
                and max(ts) >= tmin - marg and min(ts) <= tmax + marg)

    def solidos(self):
        if self._solidos is not None:
            return self._solidos
        self._solidos = []
        try:
            geo = self.el.get_Geometry(_opcoes())
        except Exception:
            geo = None
        for s, de_instancia in _iter_solidos(geo):
            faces = []
            for f in s.Faces:
                if not isinstance(f, DB.PlanarFace):
                    continue
                n, o, xv, yv = f.FaceNormal, f.Origin, f.XVector, f.YVector
                if self.tf is not None:
                    n, o = self.tf.OfVector(n), self.tf.OfPoint(o)
                    xv, yv = self.tf.OfVector(xv), self.tf.OfVector(yv)
                if abs(n.Z) > 0.01:
                    continue
                ref = f.Reference
                if ref is None:
                    continue
                if self.link is not None:
                    try:
                        ref = ref.CreateLinkReference(self.link)
                    except Exception:
                        continue
                faces.append(FaceV(f, o, n, xv, yv, ref))
            if faces:
                self._solidos.append(faces)
        return self._solidos

    def rank_base(self):
        r = 0
        if self.link is not None:
            r += 10
        if not self.e_parede:
            r += 3
        return r


def _excluido(d, el):
    if isinstance(el, DB.Wall):
        try:
            if el.WallType.Kind == DB.WallKind.Curtain:
                return True  # painéis e montantes já entram separados
        except Exception:
            pass
    tipo = d.GetElement(el.GetTypeId())
    n = nome(tipo).upper()
    for trecho in EXCLUIR_TIPOS:
        if trecho.upper() in n:
            return True
    return False


def coletar_fontes(doc, view):
    filtro = DB.ElementMulticategoryFilter(
        List[DB.BuiltInCategory](CATEGORIAS))
    fontes = []
    coll = DB.FilteredElementCollector(doc, view.Id).WherePasses(filtro)\
        .WhereElementIsNotElementType()
    for el in coll:
        if not _excluido(doc, el):
            fontes.append(Fonte(el))
    if INCLUIR_VINCULOS:
        links = DB.FilteredElementCollector(doc, view.Id)\
            .OfClass(DB.RevitLinkInstance)
        for li in links:
            ldoc = li.GetLinkDocument()
            if ldoc is None:
                continue
            tf = li.GetTotalTransform()
            lcoll = DB.FilteredElementCollector(ldoc).WherePasses(filtro)\
                .WhereElementIsNotElementType()
            for el in lcoll:
                if not _excluido(ldoc, el):
                    fontes.append(Fonte(el, li, tf))
    return fontes


def blocos_na_linha(fontes, u, v, c, zs, tmin, tmax):
    """Blocos [entrada, saída] de material ao longo da linha, já unindo as
    camadas encostadas. As pontas de cada bloco são faces aparentes."""
    pares = []
    for f in fontes:
        if not f.cruza(u, v, c, tmin, tmax):
            continue
        rb = f.rank_base()
        for zi, z in enumerate(zs):
            for faces in f.solidos():
                bs = []
                for fv in faces:
                    t = fv.cruzamento(u, v, c, z)
                    if t is None:
                        continue
                    if any(abs(t - b.t) < TOL for b in bs):
                        continue  # faces coplanares divididas
                    bs.append(Batida(t, fv.ref, rb + zi))
                if len(bs) < 2 or len(bs) % 2:
                    continue
                bs.sort(key=lambda b: b.t)
                for i in range(0, len(bs), 2):
                    pares.append((bs[i], bs[i + 1]))
    return unir(pares, cm(FOLGA_JUNTA_CM))


def unir(pares, folga):
    pares.sort(key=lambda p: (p[0].t, p[0].rank))
    blocos = []
    for a, b in pares:
        if b.t - a.t < TOL:
            continue
        if blocos and a.t <= blocos[-1][1].t + folga:
            ult = blocos[-1]
            if abs(a.t - ult[0].t) < TOL and a.rank < ult[0].rank:
                ult[0] = a
            if b.t > ult[1].t + TOL:
                ult[1] = b
            elif abs(b.t - ult[1].t) < TOL and b.rank < ult[1].rank:
                ult[1] = b
        else:
            blocos.append([a, b])
    return blocos


# -------------------------------------------------------------------
# Criação de cota com plano B
# -------------------------------------------------------------------

def _nova_cota(doc, view, linha, batidas, tipo, manter):
    if len(batidas) < 2:
        return None
    ra = DB.ReferenceArray()
    for b in batidas:
        ra.Append(b.ref)
    st = DB.SubTransaction(doc)
    st.Start()
    try:
        cota = doc.Create.NewDimension(view, linha, ra, tipo)
    except Exception:
        st.RollBack()
        return None
    if cota is None:
        st.RollBack()
        return None
    if manter:
        st.Commit()
    else:
        st.RollBack()
    return cota


def criar_cota(doc, view, u, v, c, z, batidas, tipo):
    """Cria a cota. Se o Revit recusar alguma face, tira só ela e tenta de
    novo. Devolve (cota ou None, quantas faces ficaram de fora)."""
    batidas = sorted(batidas, key=lambda b: b.t)
    if len(batidas) < 2:
        return None, 0
    p0 = ponto(u, v, batidas[0].t, c, z)
    p1 = ponto(u, v, batidas[-1].t, c, z)
    if p0.DistanceTo(p1) < cm(1):
        return None, 0
    linha = DB.Line.CreateBound(p0, p1)

    cota = _nova_cota(doc, view, linha, batidas, tipo, True)
    if cota is not None:
        return cota, 0

    ok = []
    for b in batidas:
        teste = ok + [b]
        if len(teste) < 2:
            ok = teste
            continue
        if _nova_cota(doc, view, linha, teste, tipo, False) is not None:
            ok = teste
        elif len(ok) == 1:
            ok = [b]  # o problema podia ser a 1ª face
    cota = _nova_cota(doc, view, linha, ok, tipo, True)
    if cota is None:
        return None, len(batidas)
    return cota, len(batidas) - len(ok)


# -------------------------------------------------------------------
# Botão 1: Cotar Ambientes
# -------------------------------------------------------------------

def _ambientes_selecionados(doc, uidoc, view):
    rooms = []
    for eid in uidoc.Selection.GetElementIds():
        el = doc.GetElement(eid)
        if isinstance(el, Room):
            rooms.append(el)
        elif isinstance(el, RoomTag) and el.Room is not None:
            rooms.append(el.Room)
    if rooms:
        return rooms
    if not forms.alert("Nenhum ambiente selecionado.\n\n"
                       "Cotar todos os ambientes desta planta?",
                       yes=True, no=True):
        script.exit()
    coll = DB.FilteredElementCollector(doc, view.Id)\
        .OfCategory(DB.BuiltInCategory.OST_Rooms)
    return [r for r in coll if isinstance(r, Room)]


def _cota_ambiente(doc, view, room, fontes, zs, base, tipo, u, v):
    """Uma cota de acabamento a acabamento medindo ao longo de u."""
    lp = room.Location.Point
    bb = room.get_BoundingBox(None)
    cantos = [DB.XYZ(x, y, bb.Min.Z) for x in (bb.Min.X, bb.Max.X)
              for y in (bb.Min.Y, bb.Max.Y)]
    ts = [p.DotProduct(u) for p in cantos]
    tmin, tmax = min(ts), max(ts)
    folga = cm(FOLGA_AMBIENTE_CM)
    try:
        h_teste = min(cm(100), room.UnboundedHeight * 0.5)
    except Exception:
        h_teste = cm(100)
    t0 = lp.DotProduct(u)

    for desloc in DESLOC_AMBIENTE_CM:
        c = lp.DotProduct(v) + cm(desloc)
        teste = ponto(u, v, t0, c, lp.Z + h_teste)
        if not room.IsPointInRoom(teste):
            continue
        blocos = blocos_na_linha(fontes, u, v, c, zs,
                                 tmin - cm(100), tmax + cm(100))
        esq = dir_ = None
        dentro_parede = False
        for a, b in blocos:
            if b.t <= t0:
                esq = b
            elif a.t >= t0:
                if dir_ is None:
                    dir_ = a
            else:
                dentro_parede = True
        if dentro_parede or esq is None or dir_ is None:
            continue
        if esq.t < tmin - folga or dir_.t > tmax + folga:
            continue  # vazou pra outro ambiente (vão sem parede em cima)
        cota, fora = criar_cota(doc, view, u, v, c, base, [esq, dir_], tipo)
        if cota is not None and fora == 0:
            return True
        if cota is not None:
            doc.Delete(cota.Id)
    return False


def cmd_ambientes(shift=False):
    doc, uidoc, view = revit.doc, revit.uidoc, revit.active_view
    checar_vista(view)
    tipo = escolher_tipo_cota(doc, shift)
    rooms = [r for r in _ambientes_selecionados(doc, uidoc, view)
             if r.Area > 0 and r.Location is not None]
    if not rooms:
        forms.alert("Não achei ambiente colocado nesta planta.",
                    exitscript=True)

    fontes = coletar_fontes(doc, view)
    zs, base = alturas_busca(doc, view)
    eixo_x, eixo_y = eixos_vista(view)
    criadas, falhas = 0, []

    t = DB.Transaction(doc, "CotasAuto - Cotar ambientes")
    t.Start()
    try:
        with forms.ProgressBar(
                title="Cotando ambientes... ({value} de {max_value})",
                cancellable=True) as pb:
            for i, room in enumerate(rooms):
                if pb.cancelled:
                    break
                for (u, v, sentido) in ((eixo_x, eixo_y, "horizontal"),
                                        (eixo_y, eixo_x, "vertical")):
                    if _cota_ambiente(doc, view, room, fontes, zs, base,
                                      tipo, u, v):
                        criadas += 1
                    else:
                        falhas.append((room, sentido))
                pb.update_progress(i + 1, len(rooms))
        t.Commit()
    except Exception:
        t.RollBack()
        raise

    out = script.get_output()
    out.print_md("### Cotar Ambientes: {} cotas criadas".format(criadas))
    if falhas:
        out.print_md("Esses ambientes ficaram sem alguma cota, confere na mão "
                     "(clica no número pra selecionar):")
        for room, sentido in falhas:
            n = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME).AsString()
            print("{} - {} (falta a {})".format(out.linkify(room.Id), n,
                                                 sentido))


# -------------------------------------------------------------------
# Botão 2: Cota Corrida
# -------------------------------------------------------------------

def _travar(u, eixos):
    lim = math.cos(math.radians(TRAVAR_ANGULO_GRAUS))
    for e in eixos:
        d = u.DotProduct(e)
        if abs(d) >= lim:
            return e if d > 0 else e.Negate()
    return u


def cmd_corrida(shift=False):
    doc, uidoc, view = revit.doc, revit.uidoc, revit.active_view
    checar_vista(view)
    tipo = escolher_tipo_cota(doc, shift)
    garantir_plano(doc, view)
    fontes = coletar_fontes(doc, view)
    zs, base = alturas_busca(doc, view)
    eixos = eixos_vista(view)

    centros = [f.cantos() for f in fontes if f.link is None and f.cantos()]
    if centros:
        n = float(sum(len(c) for c in centros))
        cx = sum(p.X for c in centros for p in c) / n
        cy = sum(p.Y for c in centros for p in c) / n
        centro = DB.XYZ(cx, cy, 0)
    else:
        centro = DB.XYZ.Zero
    dist_total = mm(DIST_TOTAL_MM) * view.Scale

    feitas, avisos = 0, []
    while True:
        try:
            p1 = uidoc.Selection.PickPoint(
                "Cota corrida: clique o 1º ponto, fora das paredes (ESC sai)")
            p2 = uidoc.Selection.PickPoint(
                "Cota corrida: clique o 2º ponto, do outro lado")
        except OperationCanceledException:
            break
        u = horizontal(p2.Subtract(p1))
        if u is None:
            continue
        u = _travar(u, eixos)
        v = Z.CrossProduct(u).Normalize()
        c = p1.DotProduct(v)
        t1, t2 = sorted([p1.DotProduct(u), p2.DotProduct(u)])

        blocos = blocos_na_linha(fontes, u, v, c, zs, t1, t2)
        batidas = []
        for a, b in blocos:
            for x in (a, b):
                if t1 <= x.t <= t2:
                    batidas.append(x)
        if len(batidas) < 2:
            forms.alert("A linha não atravessou nenhuma parede inteira. "
                        "Clica os pontos fora das paredes, atravessando elas.")
            continue

        batidas.sort(key=lambda b: b.t)
        t = DB.Transaction(doc, "CotasAuto - Cota corrida")
        t.Start()
        try:
            cota, fora = criar_cota(doc, view, u, v, c, base, batidas, tipo)
            if cota is not None and CRIAR_TOTAL and len(batidas) > 2:
                # total fica do lado de fora, longe do centro do prédio
                sinal = -1.0 if (centro.DotProduct(v) - c) > 0 else 1.0
                criar_cota(doc, view, u, v, c + sinal * dist_total, base,
                           [batidas[0], batidas[-1]], tipo)
            t.Commit()
        except Exception as erro:
            t.RollBack()
            forms.alert("Erro na cota corrida:\n{}".format(erro))
            continue
        if cota is None:
            avisos.append("Uma cota corrida não pôde ser criada.")
        else:
            feitas += 1
            if fora:
                avisos.append("{} face(s) recusada(s) pelo Revit ficaram "
                              "fora de uma cota (normal em IFC).".format(fora))

    if avisos:
        out = script.get_output()
        out.print_md("### Cota Corrida: {} cotas".format(feitas))
        for a in avisos:
            print(a)


# -------------------------------------------------------------------
# Botão 3: Cotar Aberturas
# -------------------------------------------------------------------

class FiltroAberturas(ISelectionFilter):
    def AllowElement(self, el):
        return categoria(el) in (DB.BuiltInCategory.OST_Doors,
                                 DB.BuiltInCategory.OST_Windows)

    def AllowReference(self, ref, pt):
        return False


def _largura(fi):
    params = (DB.BuiltInParameter.DOOR_WIDTH,
              DB.BuiltInParameter.WINDOW_WIDTH,
              DB.BuiltInParameter.FAMILY_WIDTH_PARAM,
              DB.BuiltInParameter.FAMILY_ROUGH_WIDTH_PARAM)
    for el in (fi, fi.Symbol):
        for bip in params:
            try:
                p = el.get_Parameter(bip)
                if p is not None and p.HasValue and p.AsDouble() > 0:
                    return p.AsDouble()
            except Exception:
                continue
    return None


def _refs(fi, tipo_ref):
    try:
        lst = fi.GetReferences(tipo_ref)
        if lst is not None and lst.Count > 0:
            return lst[0]
    except Exception:
        pass
    return None


def _batidas_abertura(fi, u):
    centro = fi.Location.Point.DotProduct(u)
    mao = horizontal(fi.HandOrientation) or u
    w = _largura(fi)
    esq = _refs(fi, DB.FamilyInstanceReferenceType.Left)
    dir_ = _refs(fi, DB.FamilyInstanceReferenceType.Right)
    if esq is not None and dir_ is not None:
        meio = (w or cm(1)) * 0.5
        lado = mao.DotProduct(u)
        return [Batida(centro - lado * meio, esq, 0),
                Batida(centro + lado * meio, dir_, 0)]
    meio = _refs(fi, DB.FamilyInstanceReferenceType.CenterLeftRight)
    if meio is not None:
        return [Batida(centro, meio, 0)]
    return []


def cmd_aberturas(shift=False):
    doc, uidoc, view = revit.doc, revit.uidoc, revit.active_view
    checar_vista(view)
    tipo = escolher_tipo_cota(doc, shift)
    garantir_plano(doc, view)
    base = view.GenLevel.ProjectElevation
    sem_ref, desalinhadas, feitas = [], [], 0

    while True:
        try:
            sel = uidoc.Selection.PickObjects(
                ObjectType.Element, FiltroAberturas(),
                "Selecione portas/janelas do mesmo alinhamento e clique em "
                "Concluir (ESC sai)")
        except OperationCanceledException:
            break
        insts = [doc.GetElement(r) for r in sel]
        if not insts:
            continue
        u = horizontal(insts[0].HandOrientation)
        if u is None:
            continue
        try:
            pt = uidoc.Selection.PickPoint(
                "Clique onde a linha de cota deve passar")
        except OperationCanceledException:
            break
        v = Z.CrossProduct(u).Normalize()
        c = pt.DotProduct(v)

        batidas = []
        for fi in insts:
            m = horizontal(fi.HandOrientation)
            if m is None or abs(m.DotProduct(u)) < 0.999:
                desalinhadas.append(fi)
                continue
            bs = _batidas_abertura(fi, u)
            if not bs:
                sem_ref.append(fi)
            batidas.extend(bs)
        if len(batidas) < 2:
            forms.alert("Não achei referências suficientes nessas aberturas.")
            continue

        t = DB.Transaction(doc, "CotasAuto - Cotar aberturas")
        t.Start()
        try:
            cota, _ = criar_cota(doc, view, u, v, c, base, batidas, tipo)
            t.Commit()
        except Exception as erro:
            t.RollBack()
            forms.alert("Erro ao cotar aberturas:\n{}".format(erro))
            continue
        if cota is not None:
            feitas += 1

    if sem_ref or desalinhadas:
        out = script.get_output()
        out.print_md("### Cotar Aberturas: {} cotas".format(feitas))
        for fi in desalinhadas:
            print("{} fora do alinhamento, ficou de fora".format(
                out.linkify(fi.Id)))
        for fi in sem_ref:
            print("{} sem plano de referência Esquerda/Direita na família"
                  .format(out.linkify(fi.Id)))
