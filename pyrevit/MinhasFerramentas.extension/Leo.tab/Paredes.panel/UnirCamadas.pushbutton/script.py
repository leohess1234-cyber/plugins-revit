# -*- coding: utf-8 -*-
__title__ = "Unir\nCamadas"
__doc__ = ("Join Geometry entre paredes paralelas encostadas (tecnica cebola).\n"
           "Selecione grupos/paredes, ou rode sem selecao para pegar a vista ativa.")

from pyrevit import revit, DB, forms
from System.Collections.Generic import List

doc = revit.doc
TOL = 0.05  # folga em pes (~1,5 cm)


def membros(grupo):
    """Membros do grupo, incluindo grupos aninhados."""
    for i in grupo.GetMemberIds():
        e = doc.GetElement(i)
        if isinstance(e, DB.Group):
            for x in membros(e):
                yield x
        else:
            yield e


def paredes_alvo():
    sel = revit.get_selection().elements
    if not sel:
        return list(DB.FilteredElementCollector(doc, doc.ActiveView.Id).OfClass(DB.Wall))
    res = []
    for el in sel:
        if isinstance(el, DB.Group):
            res.extend(membros(el))
        else:
            res.append(el)
    return [w for w in res if isinstance(w, DB.Wall)]


def encostadas(a, b):
    """Paralelas e com eixos a uma distancia compativel com as espessuras."""
    ca, cb = a.Location.Curve, b.Location.Curve
    if not (isinstance(ca, DB.Line) and isinstance(cb, DB.Line)):
        return True  # parede curva: confia so na caixa envolvente
    da = DB.XYZ(ca.Direction.X, ca.Direction.Y, 0).Normalize()
    d2 = DB.XYZ(cb.Direction.X, cb.Direction.Y, 0).Normalize()
    if abs(da.X * d2.Y - da.Y * d2.X) > 1e-3:
        return False  # nao sao paralelas
    v = cb.GetEndPoint(0) - ca.GetEndPoint(0)
    dist = abs(da.X * v.Y - da.Y * v.X)  # distancia perpendicular no plano
    return 1e-3 < dist <= (a.Width + b.Width) / 2.0 + TOL


def sobrepoe_z(ba, bb):
    """Evita unir paredes de pavimentos diferentes."""
    return min(ba.Max.Z, bb.Max.Z) - max(ba.Min.Z, bb.Min.Z) > TOL


paredes = [w for w in paredes_alvo()
           if w.WallType.Kind != DB.WallKind.Curtain
           and isinstance(w.Location, DB.LocationCurve)]

if not paredes:
    forms.alert("Nenhuma parede encontrada.", exitscript=True)

ids = List[DB.ElementId]([w.Id for w in paredes])
off = DB.XYZ(TOL, TOL, TOL)
vistos = set()
feitos = 0
falhas = 0

with revit.Transaction("Unir paredes (cebola)"):
    for w in paredes:
        bw = w.get_BoundingBox(None)
        if not bw:
            continue
        filtro = DB.BoundingBoxIntersectsFilter(DB.Outline(bw.Min - off, bw.Max + off))
        for v in DB.FilteredElementCollector(doc, ids).WherePasses(filtro):
            if v.Id == w.Id:
                continue
            par = tuple(sorted((w.Id.Value, v.Id.Value)))
            if par in vistos:
                continue
            vistos.add(par)
            bv = v.get_BoundingBox(None)
            if not bv or not sobrepoe_z(bw, bv) or not encostadas(w, v):
                continue
            if DB.JoinGeometryUtils.AreElementsJoined(doc, w, v):
                continue
            try:
                DB.JoinGeometryUtils.JoinGeometry(doc, w, v)
                feitos += 1
            except Exception:
                falhas += 1

forms.alert("{} unioes criadas | {} falharam".format(feitos, falhas))
