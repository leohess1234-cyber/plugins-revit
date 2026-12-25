# -*- coding: utf-8 -*-
__title__ = "Pisos\npor Ambiente"
__doc__ = ("Cria pisos dentro dos ambientes (Rooms) do nível da vista ativa, "
           "usando o contorno de acabamento. Se houver ambientes selecionados, "
           "usa a seleção; senão, abre a lista para escolher.")

from pyrevit import revit, DB, forms, script
from System.Collections.Generic import List

doc = revit.doc
uidoc = revit.uidoc
output = script.get_output()

# ---------------------------------------------------------------- nível
level = doc.ActiveView.GenLevel
if level is None:
    forms.alert("Abra uma planta de piso (vista associada a um nível) e rode de novo.",
                exitscript=True)


def eid(elem_id):
    # IntegerValue foi removido no Revit 2026 -> usa .Value quando existir
    return elem_id.Value if hasattr(elem_id, "Value") else elem_id.IntegerValue


def nome_ambiente(room):
    nome = room.get_Parameter(DB.BuiltInParameter.ROOM_NAME).AsString() or ""
    return u"{} - {}".format(room.Number or "", nome)


def rotulo(room):
    return u"{}  [id {}]".format(nome_ambiente(room), eid(room.Id))


def nome_tipo(t):
    return t.get_Parameter(DB.BuiltInParameter.SYMBOL_NAME_PARAM).AsString()


# ---------------------------------------------------------------- ambientes
def valido(r):
    return isinstance(r, DB.Architecture.Room) and r.Area > 0 and r.LevelId == level.Id

selecao = [doc.GetElement(i) for i in uidoc.Selection.GetElementIds()]
rooms = [e for e in selecao if valido(e)]

if not rooms:
    todos = [r for r in DB.FilteredElementCollector(doc)
             .OfCategory(DB.BuiltInCategory.OST_Rooms)
             .WhereElementIsNotElementType() if valido(r)]
    if not todos:
        forms.alert(u"Nenhum ambiente colocado no nível '{}'.".format(level.Name),
                    exitscript=True)
    opcoes = dict((rotulo(r), r) for r in todos)
    escolha = forms.SelectFromList.show(sorted(opcoes.keys()),
                                        title=u"Ambientes - {}".format(level.Name),
                                        multiselect=True,
                                        button_name="Continuar")
    if not escolha:
        script.exit()
    rooms = [opcoes[k] for k in escolha]

# ---------------------------------------------------------------- tipo de piso
tipos = [t for t in DB.FilteredElementCollector(doc).OfClass(DB.FloorType)
         if not t.IsFoundationSlab]
tipos_dict = dict((nome_tipo(t), t) for t in tipos)
nome_escolhido = forms.SelectFromList.show(sorted(tipos_dict.keys()),
                                           title="Tipo de piso",
                                           multiselect=False,
                                           button_name="Usar este tipo")
if not nome_escolhido:
    script.exit()
tipo_piso = tipos_dict[nome_escolhido]

# ---------------------------------------------------------------- offset
off_txt = forms.ask_for_string(default="0",
                               prompt=u"Deslocamento do piso em relação ao nível (cm):",
                               title="Offset")
if off_txt is None:
    script.exit()
try:
    offset_ft = float(off_txt.replace(",", ".")) / 30.48
except ValueError:
    forms.alert(u"Valor de offset inválido: {}".format(off_txt), exitscript=True)

# ---------------------------------------------------------------- geometria
opts = DB.SpatialElementBoundaryOptions()
opts.SpatialElementBoundaryLocation = DB.SpatialElementBoundaryLocation.Finish


def loops_do_ambiente(room):
    loops = []
    for seg_list in room.GetBoundarySegments(opts):
        cl = DB.CurveLoop()
        for seg in seg_list:
            cl.Append(seg.GetCurve())
        loops.append(cl)
    return loops


def to_curve_array(curve_loop):
    ca = DB.CurveArray()
    for c in curve_loop:
        ca.Append(c)
    return ca


API_NOVA = hasattr(DB.Floor, "Create")  # Revit 2022+


def criar_piso(room):
    loops = loops_do_ambiente(room)
    if not loops:
        raise Exception("ambiente sem contorno")

    if API_NOVA:
        piso = DB.Floor.Create(doc, List[DB.CurveLoop](loops), tipo_piso.Id, level.Id)
    else:
        piso = doc.Create.NewFloor(to_curve_array(loops[0]), tipo_piso, level, False)
        doc.Regenerate()
        for cl in loops[1:]:  # pilares/shafts internos viram furos
            doc.Create.NewOpening(piso, to_curve_array(cl), True)

    p = piso.get_Parameter(DB.BuiltInParameter.FLOOR_HEIGHTABOVELEVEL_PARAM)
    if p and not p.IsReadOnly:
        p.Set(offset_ft)
    c = piso.get_Parameter(DB.BuiltInParameter.ALL_MODEL_INSTANCE_COMMENTS)
    if c and not c.IsReadOnly:
        c.Set(nome_ambiente(room))
    return piso


# ---------------------------------------------------------------- execução
criados, falhas = [], []
with revit.Transaction("Pisos por ambiente", swallow_errors=True):
    for room in rooms:
        st = DB.SubTransaction(doc)
        st.Start()
        try:
            criados.append(criar_piso(room).Id)
            st.Commit()
        except Exception as ex:
            st.RollBack()
            falhas.append((room, str(ex)))

if criados:
    uidoc.Selection.SetElementIds(List[DB.ElementId](criados))

if falhas:
    output.print_md(u"### {} pisos criados, {} falharam".format(len(criados), len(falhas)))
    for room, msg in falhas:
        output.print_md(u"- {} {} → {}".format(output.linkify(room.Id),
                                               nome_ambiente(room), msg))
else:
    forms.alert(u"{} pisos criados no nível '{}'.".format(len(criados), level.Name))
