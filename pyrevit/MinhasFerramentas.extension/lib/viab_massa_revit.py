# -*- coding: utf-8 -*-
"""Estudo de massa no Revit (v0) - parte que conversa com o Revit.

As contas ficam em viab_geometria.py (Python puro). Aqui só:
1. lê o contorno do lote (do CAD vinculado/importado, ou do arquivo .json);
2. abre o menu com a frente do lote, o coeficiente, as alturas e o coroamento;
3. cria um bloco por pavimento (DirectShape), mais o ático e a caixa d'água, guarda
   os dados do lote no bloco do térreo e mostra o quadro de áreas.

Motor IronPython do pyRevit (padrão). Escrito pra Revit 2024 e 2025.
"""
from __future__ import division, print_function

import io
import json
import math
import os

import clr  # noqa: F401
from System.Collections.Generic import List

from Autodesk.Revit.Exceptions import OperationCanceledException
from Autodesk.Revit.UI.Selection import ISelectionFilter, ObjectType

from pyrevit import revit, DB, forms, script

import viab_dados
import viab_geometria as geo
import viab_menu

# ===================================================================
# CONFIGURAÇÕES (pode mexer aqui)
# ===================================================================

# Categoria dos blocos. "Modelo genérico" aparece em qualquer vista.
# Troque pra DB.BuiltInCategory.OST_Mass se quiser como massa (aí precisa
# ligar "Mostrar massa" na vista).
CATEGORIA = DB.BuiltInCategory.OST_GenericModel

# Marca usada pra achar e apagar o estudo anterior ao rodar de novo.
APP_ID = "Leo.ViabilidadeMassa"

# Tolerância pra juntar as pontas das linhas do CAD (m).
TOL_JUNTAR_M = 0.01

# ===================================================================

FT = 0.3048  # metros por pé
PASTA_DADOS = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "dados"))

doc = revit.doc
uidoc = revit.uidoc


def m2ft(v):
    return v / FT


# -------------------------------------------------------------------
# Entrada
# -------------------------------------------------------------------

def carregar_parametros():
    caminho = forms.pick_file(file_ext="json", init_dir=PASTA_DADOS,
                              title="Escolha o arquivo do lote (.json)")
    if not caminho:
        script.exit()
    with io.open(caminho, "r", encoding="utf-8") as f:
        texto = f.read()
    try:
        params = json.loads(texto)
    except ValueError as e:
        forms.alert(u"O arquivo do lote tem um erro de escrita (vírgula, aspas ou chave).\n\n%s" % e)
        script.exit()
    erros = geo.conferir_parametros(params)
    if erros:
        forms.alert(u"O arquivo do lote precisa de ajuste:\n\n- %s" % u"\n- ".join(erros))
        script.exit()
    return params, caminho


class _FiltroCAD(ISelectionFilter):
    def AllowElement(self, el):
        return isinstance(el, DB.ImportInstance)

    def AllowReference(self, ref, pt):
        return False


def _camada(obj):
    gs = doc.GetElement(obj.GraphicsStyleId)
    if gs is None or gs.GraphicsStyleCategory is None:
        return ""
    return gs.GraphicsStyleCategory.Name


def _objetos(geometria, camada=""):
    """(objeto, camada) de tudo que está no CAD, entrando nos blocos."""
    for g in geometria:
        c = _camada(g)
        if c in ("", "0") and camada:       # dentro de bloco, a camada 0 segue a do bloco
            c = camada
        if isinstance(g, DB.GeometryInstance):
            for par in _objetos(g.GetInstanceGeometry(), c):
                yield par
        else:
            yield g, c


def _pontos(obj):
    """Pontos do objeto em metros e a cota dele em pés. Curva vira trechos retos."""
    if isinstance(obj, DB.PolyLine):
        pts = list(obj.GetCoordinates())
    elif isinstance(obj, DB.Arc):
        a0, a1 = 0.0, 2.0 * math.pi
        if obj.IsBound:
            a0, a1 = obj.GetEndParameter(0), obj.GetEndParameter(1)
        c, x, y = obj.Center, obj.XDirection, obj.YDirection
        return geo.pontos_do_arco((c.X * FT, c.Y * FT), obj.Radius * FT, (x.X, x.Y), (y.X, y.Y), a0, a1), c.Z
    elif isinstance(obj, DB.Curve):
        pts = list(obj.Tessellate())
    else:
        return [], 0.0
    return [(p.X * FT, p.Y * FT) for p in pts], pts[0].Z if pts else 0.0


def contorno_do_cad(camada):
    """Pede pra clicar no CAD e devolve o contorno da camada (em metros), a cota e os avisos."""
    try:
        ref = uidoc.Selection.PickObject(
            ObjectType.Element, _FiltroCAD(), "Clique no CAD do lote (camada %s)" % camada)
    except OperationCanceledException:
        return None
    inst = doc.GetElement(ref.ElementId)
    opt = DB.Options()
    opt.ComputeReferences = False
    segs, cotas = {}, {}
    for obj, c in _objetos(inst.get_Geometry(opt)):
        pts, z = _pontos(obj)
        if len(pts) > 1:
            segs.setdefault(c.upper(), []).extend(zip(pts, pts[1:]))
            cotas.setdefault(c.upper(), z)
    qual = camada.upper()
    achados = geo.contornos_fechados(segs.get(qual, []), TOL_JUNTAR_M)
    avisos = []
    if not achados:
        outras = {}
        for c in sorted(segs):
            # camada com milhares de linhas é desenho, não é o lote
            r = geo.contornos_fechados(segs[c], TOL_JUNTAR_M) if len(segs[c]) < 500 else []
            if r:
                outras[u"%s: contorno de %s m²" % (c, _br(geo.area(r[0])))] = (c, r)
        if not outras:
            forms.alert(u"Não achei um contorno fechado na camada %s desse CAD, nem nas outras." % camada)
            return None
        escolha = forms.CommandSwitchWindow.show(
            sorted(outras), message=u"Não tem contorno fechado na camada %s. Qual destas é a do lote?" % camada)
        if not escolha:
            return None
        qual, achados = outras[escolha]
    if len(achados) > 1:
        avisos.append(u"A camada do lote tem %d contornos fechados. Usei o maior, com %s m²."
                      % (len(achados), _br(geo.area(achados[0]))))
    return achados[0], cotas[qual], avisos


def contorno_do_json(params):
    v = params.get("vertices_utm_m")
    if not v:
        forms.alert("O arquivo do lote não tem a lista vertices_utm_m.")
        return None
    pts, _ = geo.centralizar([tuple(p) for p in v])
    return pts, None, []


# -------------------------------------------------------------------
# Saída
# -------------------------------------------------------------------

def _nivel_base():
    """Cota do térreo quando o lote vem do arquivo: a do estudo que já está no modelo ou,
    na primeira vez, a do nível mais perto do zero. Não depende da vista aberta."""
    base = [e.get_BoundingBox(None).Min.Z for e in _blocos_do_estudo()]
    if base:
        return min(base)
    cotas = [l.Elevation for l in DB.FilteredElementCollector(doc).OfClass(DB.Level)]
    return min(cotas, key=abs) if cotas else 0.0


def _blocos_do_estudo():
    return [e for e in DB.FilteredElementCollector(doc).OfClass(DB.DirectShape) if e.ApplicationId == APP_ID]


def _apagar_estudo_anterior():
    antigos = [e.Id for e in _blocos_do_estudo()]
    if not antigos:
        return 0
    if not forms.alert("Já tem um estudo de massa nesse modelo (%d blocos). Apagar e gerar de novo?"
                       % len(antigos), yes=True, no=True):
        script.exit()
    doc.Delete(List[DB.ElementId](antigos))
    return len(antigos)


def _bloco(pts_m, z0_ft, h_m, nome, comentario):
    pts_m = geo.anti_horario(pts_m)
    xyz = [DB.XYZ(m2ft(x), m2ft(y), z0_ft) for x, y in pts_m]
    loop = DB.CurveLoop()
    for i in range(len(xyz)):
        loop.Append(DB.Line.CreateBound(xyz[i], xyz[(i + 1) % len(xyz)]))
    solido = DB.GeometryCreationUtilities.CreateExtrusionGeometry(
        List[DB.CurveLoop]([loop]), DB.XYZ.BasisZ, m2ft(h_m))
    ds = DB.DirectShape.CreateElement(doc, DB.ElementId(CATEGORIA))
    ds.ApplicationId = APP_ID
    ds.ApplicationDataId = nome
    ds.SetShape(List[DB.GeometryObject]([solido]))
    try:
        ds.SetName(nome)
    except Exception:
        pass
    p = ds.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    if p is not None and not p.IsReadOnly:
        p.Set(comentario)
    return ds


def _br(v, casas=2):
    s = ("{:,.%df}" % casas).format(float(v))
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def quadro(r, params, origem, avisos):
    out = script.get_output()
    out.print_md("## Estudo de massa: %s" % params.get("nome", ""))
    out.print_md("Zona **%s**, CA usado **%s**. Contorno lido do %s."
                 % (params.get("zona", ""), _br(r["ca"], 1), origem))
    linhas = []
    for p in r["pavimentos"]:
        linhas.append([p["nome"], _br(p["z"]), _br(p["h"]), _br(p["area"])])
    for p in r["coroamento"]:
        linhas.append([p["nome"] + " (não computável)", _br(p["z"]), _br(p["h"]), _br(p["area"])])
    out.print_table(linhas, columns=["Pavimento", "Cota base (m)", "Altura (m)", "Área (m²)"])
    out.print_md(
        "- **Lote:** %s m² no CAD, %s m² na guia. Testada %s m.\n"
        "- **Torre:** %s m² por andar (%s%% do lote)%s.\n"
        "- **Área total:** %s m², computável usada %s de %s m².\n"
        "- **Coroamento:** %s m², fora do coeficiente e do número de pavimentos.\n"
        "- **Altura até a última laje:** %s m. **Até o topo, com o coroamento:** %s m.%s"
        % (_br(r["area_lote_cad"]), _br(r["area_lote_legal"]), _br(r["testada_cad"]),
           _br(r["area_torre"]), _br(r["to_torre"] * 100, 1),
           (", com recuo extra de %s m em todos os lados pra caber na taxa de ocupação" % _br(r["recuo_extra_m"]))
           if r["recuo_extra_m"] > 0 else "",
           _br(r["area_total"]), _br(r["computavel_usada"]), _br(r["computavel_max"]),
           _br(r["area_coroamento"]), _br(r["altura_total"]), _br(r["altura_topo"]),
           ("\n- **Atenção:** %d pavimento(s) ficaram de fora pela altura máxima." % r["pav_cortados_altura"])
           if r["pav_cortados_altura"] else ""))
    for a in avisos:
        out.print_md("- **Atenção:** %s" % a)
    out.print_md("_Estudo inicial: piso a piso, tamanho do coroamento e fator de área computável são adotados, "
                 "não vêm da guia._")


# -------------------------------------------------------------------
# Comando
# -------------------------------------------------------------------

def cmd_massa():
    # o pyRevit guarda o módulo entre um clique e outro: pega o modelo aberto agora
    global doc, uidoc
    doc, uidoc = revit.doc, revit.uidoc

    params, _ = carregar_parametros()

    fonte = forms.CommandSwitchWindow.show(
        ["Ler do CAD vinculado", "Usar os vértices do arquivo .json"],
        message="De onde vem o contorno do lote?")
    if not fonte:
        script.exit()
    if fonte.startswith("Ler"):
        lido = contorno_do_cad(params.get("cad", {}).get("camada_lote", "LOTE_PERIMETRO"))
        origem = "CAD"
    else:
        lido = contorno_do_json(params)
        origem = "arquivo .json"
    if not lido:
        script.exit()
    lote_m, z_cad, avisos_cad = lido

    menu = viab_menu.pedir_alturas(params, lote_m)
    if menu is None:
        script.exit()
    params, ca, frentes, avisos = menu

    try:
        r = geo.calcular_estudo(params, lote_m, ca, frentes)
    except ValueError as e:
        forms.alert(str(e))
        script.exit()

    z0 = _nivel_base() if z_cad is None else z_cad
    with revit.Transaction("Estudo de massa - viabilidade"):
        _apagar_estudo_anterior()
        blocos = []
        for p in r["pavimentos"] + r["coroamento"]:
            blocos.append(_bloco(p["poligono"], z0 + m2ft(p["z"]), p["h"], p["nome"],
                                 "%s | %s m²" % (p["nome"], _br(p["area"]))))
        if blocos:
            viab_dados.guardar(blocos[0], {
                "params": params, "ca": ca, "lote": r["lote"], "frentes": r["frentes"],
                "base": geo.anti_horario(geo.limpar(r["pavimentos"][0]["poligono"]))})
    quadro(r, params, origem, avisos_cad + avisos + r["avisos"])
