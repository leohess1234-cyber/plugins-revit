# -*- coding: utf-8 -*-
"""Pavimento tipo modelado: parte que conversa com o Revit.

1. lê a planta esquemática escolhida (as áreas pintadas da vista);
2. abre o menu com a prévia do layout de cada apartamento;
3. modela um pavimento: paredes, laje, varandas, portas, janelas, escada,
   ambientes e móveis, com uma planta e uma vista 3D prontas.

Tudo que o botão cria leva uma etiqueta interna e o texto MARCA no parâmetro
Comentários (menos os acabamentos, que levam o nome do ambiente nele). É assim que
ele sabe o que pode trocar quando roda de novo; o resto do modelo ele não toca.

As contas ficam em viab_layout.py, viab_pavimento.py e viab_acabamento.py. A parede
cebola e as tabelas ficam em viab_acab_revit.py.
Motor IronPython do pyRevit (padrão). Escrito pra Revit 2024 e 2025.
"""
from __future__ import division, print_function

import math

import clr  # noqa: F401
import System
from Autodesk.Revit.Creation import FamilyInstanceCreationData
from System.Collections.Generic import List

from pyrevit import revit, DB, forms, script

import viab_acab_revit as ar
import viab_acabamento as acab
import viab_dados
import viab_familias as fam
import viab_geometria as geo
import viab_moveis as mv
import viab_pavimento as pavi
import viab_planta as planta
import viab_planta_revit as pr
from viab_massa_revit import FT, _br
from viab_planta_revit import m2ft

MARCA = u"Viab - Pavimento tipo"
NOME_PLANTA = u"Pavimento tipo - Planta"
NOME_3D = u"Pavimento tipo - 3D"
ESCALA = 50
GUARDA_ALT = 1.10               # NBR 14718 (a confirmar no texto da norma)
CORTE = 1.55                    # altura do corte da planta, pra pegar as janelas altas
CATEGORIAS = (DB.BuiltInCategory.OST_Walls, DB.BuiltInCategory.OST_Floors, DB.BuiltInCategory.OST_Doors,
              DB.BuiltInCategory.OST_Windows, DB.BuiltInCategory.OST_Furniture,
              DB.BuiltInCategory.OST_PlumbingFixtures, DB.BuiltInCategory.OST_Rooms, DB.BuiltInCategory.OST_Stairs,
              DB.BuiltInCategory.OST_StairsRailing, DB.BuiltInCategory.OST_RoomSeparationLines,
              DB.BuiltInCategory.OST_Ceilings)
BIP = DB.BuiltInParameter
ES = DB.ExtensibleStorage
ETIQUETA = System.Guid("7d1c5b0e-3f0a-4c57-9a52-6b1f0e7a4c21")       # etiqueta interna deste botão


# -------------------------------------------------------------------
# Leitura da planta esquemática
# -------------------------------------------------------------------

def listar_plantas(doc):
    """Vistas desenhadas pelo botão Planta Esquemática."""
    vs = [v for v in DB.FilteredElementCollector(doc).OfClass(DB.ViewPlan)
          if not v.IsTemplate and viab_dados.e_vista(v, viab_dados.PLANTA_ESQUEMATICA, pr.NOME_VISTA)]
    return sorted(vs, key=lambda v: (len(v.Name), v.Name))


def ler_planta(doc, vista, predio):
    """Áreas e folhas de porta da vista, na posição girada do estudo (m)."""
    regioes, folhas = [], []

    def girar(pts):
        return planta.preparar([(p.X * FT, p.Y * FT) for p in pts], predio['u'], predio['origem'])
    for r in DB.FilteredElementCollector(doc, vista.Id).OfClass(DB.FilledRegion):
        nome = DB.Element.Name.GetValue(doc.GetElement(r.GetTypeId()))
        if not nome.startswith(u"Viab - "):
            continue
        laco = max(r.GetBoundaries(), key=lambda c: c.GetExactLength())
        regioes.append((nome[7:], girar([c.GetEndPoint(0) for c in laco])))
    for c in DB.FilteredElementCollector(doc, vista.Id).OfClass(DB.CurveElement):
        g = c.GeometryCurve
        if isinstance(g, DB.Line) and g.IsBound:
            folhas.append(tuple(girar([g.GetEndPoint(0), g.GetEndPoint(1)])))
    return regioes, folhas


def conferir_planta(areas, P):
    """A planta tem que ser dessa massa: as áreas somam o pavimento."""
    soma = sum(a['area'] for a in areas['aptos']) + geo.area(areas['nucleo'])
    soma += sum(geo.area(p) for p in areas['corredor'] + areas['sobras'])
    total = geo.area(P)
    if abs(soma - total) > 0.005 * total:
        raise ValueError(u"As áreas da planta somam %s m² e o pavimento da massa tem %s m². Essa planta foi feita "
                         u"com outra massa: desenha de novo com o botão Planta Esquemática."
                         % (_br(soma, 1), _br(total, 1)))


def limite_varandas(predio, params):
    """Até onde a varanda pode avançar: lote menos o recuo e os afastamentos."""
    lote, ruas = predio.get('lote'), predio.get('frentes')
    if not lote or not ruas or params is None:
        return None
    af, rec = params.get('afastamento_divisas_m'), params.get('recuo_frontal_m')
    if af is None or rec is None:
        return None
    return geo.afastar(lote, [float(rec) if k in ruas else float(af) for k in range(len(lote))])


# -------------------------------------------------------------------
# Avisos do Revit
# -------------------------------------------------------------------

class Avisos(DB.IFailuresPreprocessor):
    """Guarda os avisos pra mostrar no fim, em vez de abrir uma janela pra cada."""

    def __init__(self):
        self.lista = []
        self.quem = []              # elementos de cada aviso, pra achar a causa

    def PreprocessFailures(self, acesso):
        for f in acesso.GetFailureMessages():
            if f.GetSeverity() == DB.FailureSeverity.Warning:
                self.lista.append(f.GetDescriptionText())
                self.quem.append(list(f.GetFailingElementIds()))
                acesso.DeleteWarning(f)
        return DB.FailureProcessingResult.Continue


class _Transacao(object):
    def __init__(self, doc, nome, avisos):
        self.t = DB.Transaction(doc, nome)
        op = self.t.GetFailureHandlingOptions()
        op.SetFailuresPreprocessor(avisos)
        self.t.SetFailureHandlingOptions(op)

    def __enter__(self):
        self.t.Start()
        return self

    def __exit__(self, tipo, valor, tb):
        if tipo is not None:
            if self.t.HasStarted() and not self.t.HasEnded():
                self.t.RollBack()
        elif self.t.Commit() != DB.TransactionStatus.Committed:
            raise RuntimeError(u"O Revit não aceitou o modelo do pavimento.")


# -------------------------------------------------------------------
# Modelagem
# -------------------------------------------------------------------

def _etiqueta():
    s = ES.Schema.Lookup(ETIQUETA)
    if s is None:
        b = ES.SchemaBuilder(ETIQUETA)
        b.SetSchemaName("ViabPavimentoTipo")
        b.SetReadAccessLevel(ES.AccessLevel.Public)
        b.SetWriteAccessLevel(ES.AccessLevel.Public)
        b.AddSimpleField("marca", clr.GetClrType(System.String))
        s = b.Finish()
    return s


def _nome(e):
    return DB.Element.Name.GetValue(e)


def _solido(doc):
    """Padrão de preenchimento sólido do modelo."""
    return [p for p in DB.FilteredElementCollector(doc).OfClass(DB.FillPatternElement)
            if p.GetFillPattern().IsSolidFill][0].Id


def _curvas(pts, fechado=True):
    laco = DB.CurveLoop()
    n = len(pts)
    for i in range(n if fechado else n - 1):
        laco.Append(DB.Line.CreateBound(pts[i], pts[(i + 1) % n]))
    return laco


def _limpo(pol):
    out = []
    for p in pol:
        if not out or math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) > 0.003:
            out.append(p)
    if math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) <= 0.003:
        out.pop()
    return out


class Modelo(object):
    def __init__(self, doc, predio, cfg, pav):
        self.doc, self.predio, self.cfg, self.pav = doc, predio, cfg, pav
        self.z = predio['z_tipo']
        self.h = predio['h_tipo']
        self.ang = math.atan2(predio['u'][1], predio['u'][0])
        self.avisos = Avisos()
        self.notas = []
        self.conta = {}
        self.acab = cfg.get('acab')
        self.piso = acab.espessura_piso(self.acab)      # a laje fica embaixo do piso acabado
        self.laje = cfg['esp_laje']
        # buscas que se repetem muito: faz uma vez só
        self._materiais = dict((m.Name, m.Id) for m in DB.FilteredElementCollector(doc).OfClass(DB.Material))
        self._solido, self._tipos = None, {}
        self.arq_etiqueta = None
        self.refazer = False        # True: atualiza as vistas que o botão já tinha criado

    # --- ajudas -----------------------------------------------------

    def xyz(self, p, dz=0.0):
        x, y = planta.volta(p, self.predio['u'], self.predio['origem'])
        return DB.XYZ(m2ft(x), m2ft(y), m2ft(self.z + dz))

    def vetor(self, n):
        """Direção da planta girada pro modelo."""
        c, s = math.cos(self.ang), math.sin(self.ang)
        return DB.XYZ(n[0] * c - n[1] * s, n[0] * s + n[1] * c, 0)

    def marcar(self, e, grupo, texto=None):
        """texto: o que escrever nos Comentários no lugar da MARCA."""
        p = e.get_Parameter(BIP.ALL_MODEL_INSTANCE_COMMENTS)
        if p is not None and not p.IsReadOnly:
            p.Set(texto or MARCA)
        e.SetEntity(ES.Entity(_etiqueta()))
        self.conta[grupo] = self.conta.get(grupo, 0) + 1
        return e

    def nivel(self, z, nome):
        """Nível na cota z. Se já tem um ali, usa ele."""
        for l in DB.FilteredElementCollector(self.doc).OfClass(DB.Level):
            if abs(l.Elevation * FT - z) < 0.01:
                return l
        usados = set(l.Name for l in DB.FilteredElementCollector(self.doc).OfClass(DB.Level))
        l = DB.Level.Create(self.doc, m2ft(z))
        n, k = nome, 2
        while n in usados:
            n, k = u"%s (%d)" % (nome, k), k + 1
        l.Name = n
        return l

    def material(self, nome, cor, corte=None, piso=None):
        if nome in self._materiais:
            return self._materiais[nome]
        m = self.doc.GetElement(DB.Material.Create(self.doc, nome))
        m.Color = DB.Color(*cor)
        if self._solido is None:
            self._solido = _solido(self.doc)
        if corte:
            m.CutForegroundPatternId = self._solido
            m.CutForegroundPatternColor = DB.Color(*corte)
        if piso:
            m.SurfaceForegroundPatternId = self._solido
            m.SurfaceForegroundPatternColor = DB.Color(*piso)
        self._materiais[nome] = m.Id
        return m.Id

    def _tipo_camada(self, classe, nome, esp, material, funcao, serve):
        """Tipo de parede, piso ou forro com uma camada só. None se não tem de onde copiar."""
        if classe not in self._tipos:
            self._tipos[classe] = [(_nome(t), t) for t in DB.FilteredElementCollector(self.doc).OfClass(classe) if serve(t)]
        todos = self._tipos[classe]
        for n, t in todos:
            if n == nome:
                return t.Id
        if not todos:
            return None
        t = todos[0][1].Duplicate(nome)
        cs = DB.CompoundStructure.CreateSingleLayerCompoundStructure(funcao, m2ft(esp), material)
        if classe is not DB.WallType:
            cs.EndCap = DB.EndCapCondition.NoEndCap
        t.SetCompoundStructure(cs)
        todos.append((nome, t))
        return t.Id

    # --- peças ------------------------------------------------------

    def niveis(self):
        n = self.predio['num_tipo']
        self.n0 = self.nivel(self.z, u"%dº pavimento - Tipo" % n)
        self.n1 = self.nivel(self.z + self.h, u"%dº pavimento" % (n + 1))
        self.doc.Regenerate()

    def paredes(self):
        mat = self.material(u"Viab - Parede", (236, 234, 228), (72, 76, 82))
        ids = {}
        for tipo, nome in (('externa', u"Externa"), ('divisa', u"Divisa"), ('interna', u"Interna"), ('nucleo', u"Núcleo")):
            e = acab.osso(self.cfg, tipo)[0]
            nome = u"Viab - Osso %s %s" % (nome.lower(), ar.cm(e)) if self.acab else u"Viab - %s %s" % (nome, ar.cm(e))
            ids[tipo] = self._tipo_camada(DB.WallType, nome, e, mat,
                                          DB.MaterialFunctionAssignment.Structure, lambda t: t.Kind == DB.WallKind.Basic)
            p = self.doc.GetElement(ids[tipo]).get_Parameter(BIP.ALL_MODEL_TYPE_COMMENTS)
            if p is not None and not p.IsReadOnly:
                p.Set(ar.FAMILIA)
        self.w = []
        for w in self.pav.paredes:
            linha = DB.Line.CreateBound(self.xyz(w['p']), self.xyz(w['q']))
            e = DB.Wall.Create(self.doc, linha, ids[w['tipo']], self.n0.Id, m2ft(self.h - self.laje),
                               m2ft(-self.piso), False, False)
            self.w.append(self.marcar(e, u"paredes"))
        self.doc.Regenerate()

    def _piso(self, contornos, tipo, grupo):
        lacos = List[DB.CurveLoop]()
        for c in contornos:
            lacos.Add(_curvas([self.xyz(p) for p in _limpo(c)]))
        e = DB.Floor.Create(self.doc, lacos, tipo, self.n0.Id)
        if self.piso:
            e.get_Parameter(BIP.FLOOR_HEIGHTABOVELEVEL_PARAM).Set(m2ft(-self.piso))
        self.marcar(e, grupo)

    def lajes(self):
        mat = self.material(u"Viab - Laje", (225, 222, 214), (120, 124, 130))
        t = self._tipo_camada(DB.FloorType, u"Viab - Laje %s" % ar.cm(self.laje), self.laje, mat,
                              DB.MaterialFunctionAssignment.Structure, lambda x: not x.IsFoundationSlab)
        p = self.doc.GetElement(t).get_Parameter(BIP.ALL_MODEL_TYPE_COMMENTS)
        if p is not None and not p.IsReadOnly:
            p.Set(ar.FAMILIA)
        # a laje vai até o osso: o reboco da fachada passa por fora dela
        te = self.acab['reboco_ext'] + self.acab['pintura'] if self.acab else 0.0
        borda = geo.afastar(geo.anti_horario(self.pav.laje), [te] * len(self.pav.laje)) if te else self.pav.laje
        self._piso([borda] + self.pav.furos, t, u"lajes")
        for v in self.pav.varandas:
            if v['fora']:
                (a, d), _, (c, b) = v['guarda']
                s = (0.005 - te) / math.hypot(d[0] - a[0], d[1] - a[1])       # 5 mm de folga pra não sobrepor a laje do pavimento
                a = (a[0] + (d[0] - a[0]) * s, a[1] + (d[1] - a[1]) * s)
                b = (b[0] + (c[0] - b[0]) * s, b[1] + (c[1] - b[1]) * s)
                self._piso([[a, d, c, b]], t, u"lajes")

    def _tipo_guarda(self, nome, prefere, altura):
        todos = list(DB.FilteredElementCollector(self.doc).OfClass(DB.Architecture.RailingType))
        for t in todos:
            if _nome(t) == nome:
                return t.Id
        if not todos:
            return None
        base = [t for t in todos if prefere(_nome(t).lower())] or todos
        t = base[0].Duplicate(nome)
        try:
            t.TopRailHeight = m2ft(altura)
        except Exception:
            self.notas.append(u"Confere a altura do tipo de guarda-corpo %s: era pra ser %s m." % (nome, _br(altura)))
        return t.Id

    def guardas(self):
        tipo = self._tipo_guarda(u"Viab - Guarda-corpo %d cm" % round(GUARDA_ALT * 100),
                                 lambda n: u"vidro" in n or u"glass" in n, GUARDA_ALT)
        if tipo is None:
            self.notas.append(u"O modelo não tem nenhum tipo de guarda-corpo, então as varandas ficaram sem.")
            return
        for v in self.pav.varandas:
            pts = [self.xyz(p) for p in _linha_guarda(v, 0.05)]
            r = DB.Architecture.Railing.Create(self.doc, _curvas(pts, False), tipo, self.n0.Id)
            p = r.get_Parameter(BIP.STAIRS_RAILING_HEIGHT_OFFSET)
            if self.acab and p is not None and not p.IsReadOnly:
                p.Set(m2ft(-self.acab['desnivel']))
            self.marcar(r, u"guarda-corpos")

    def vaos(self, simbolos):
        for v in self.pav.vaos:
            ped = _pedido_vao(v)
            e = self.doc.Create.NewFamilyInstance(self.xyz(v['c'], v['peit']), simbolos[ped], self.w[v['parede']], self.n0,
                                                  DB.Structure.StructuralType.NonStructural)
            if v['classe'] == 'janela':
                p = e.get_Parameter(BIP.INSTANCE_SILL_HEIGHT_PARAM)
                if p is not None and not p.IsReadOnly:
                    p.Set(m2ft(v['peit']))
            v['e'] = self.marcar(e, u"janelas" if v['classe'] == 'janela' else u"portas")
        self.doc.Regenerate()
        for v in self.pav.vaos:
            e = v['e']
            if e.FacingOrientation.DotProduct(self.vetor(v['n'])) < 0:
                e.flipFacing()
        self.doc.Regenerate()
        for v in self.pav.vaos:
            if v['dobra'] and v['e'].HandOrientation.DotProduct(self.vetor(v['dobra'])) > 0:
                v['e'].flipHand()

    def moveis(self, simbolos, trocas):
        """Tudo numa criação só: uma peça de cada vez, o Revit recalcula o modelo a cada uma."""
        if not self.pav.moveis:
            return
        eixo_z = DB.XYZ.BasisZ
        pedido, baixos = List[FamilyInstanceCreationData](), set()
        for m in self.pav.moveis:
            s, origem, giro = trocas.get(m['chave'], (None, None, 0.0))
            c = (m['x'], m['y'])
            if origem == 'centro':                  # bloco do usuário inserido pelo meio
                p = mv.tamanho(m['chave'], m['larg'], m['prof'])[1]
                t = math.radians(m['ang'])
                c = (c[0] - math.sin(t) * p / 2.0, c[1] + math.cos(t) * p / 2.0)
            if s is None:
                s = simbolos[('movel', m['chave'], m['larg'], m['prof'])]
            if m['chave'] in ('box', 'vaso', 'lavatorio'):
                baixos.add(s.Id)                    # acompanha o piso do banheiro, que é mais baixo
            if not s.IsActive:
                s.Activate()
            pt = self.xyz(c)
            d = FamilyInstanceCreationData(pt, s, self.n0, DB.Structure.StructuralType.NonStructural)
            d.Axis = DB.Line.CreateBound(pt, pt + eixo_z)
            d.RotateAngle = math.radians(m['ang'] + giro) + self.ang
            pedido.Add(d)
        for i in self.doc.Create.NewFamilyInstances2(pedido):
            e = self.doc.GetElement(i)
            dz = -self.acab['desnivel'] if self.acab and e.Symbol.Id in baixos else 0.0
            for bip in (BIP.INSTANCE_FREE_HOST_OFFSET_PARAM, BIP.INSTANCE_ELEVATION_PARAM):
                p = e.get_Parameter(bip)
                if p is not None and not p.IsReadOnly:
                    p.Set(m2ft(dz))
                    break
            self.marcar(e, u"móveis e louças")

    def escada(self):
        """Escada de verdade, em U. Precisa rodar fora de transação."""
        esc = self.pav.escada
        if not esc:
            return
        escopo = DB.StairsEditScope(self.doc, u"Escada do pavimento tipo")
        sid = escopo.Start(self.n0.Id, self.n1.Id)
        try:
            with _Transacao(self.doc, u"Escada", self.avisos):
                e = self.doc.GetElement(sid)
                e.ChangeTypeId(self._tipo_escada(esc))
                e.DesiredRisersNumber = esc['espelhos']
                e.ActualTreadDepth = m2ft(esc['piso'])
                n1 = (esc['espelhos'] + 1) // 2
                lances = []
                for (p, q), z in ((esc['lanco1'], 0.0), (esc['lanco2'], n1 * esc['espelho'])):
                    linha = DB.Line.CreateBound(self.xyz(p, z), self.xyz(q, z))
                    r = DB.Architecture.StairsRun.CreateStraightRun(self.doc, sid, linha,
                                                                    DB.Architecture.StairsRunJustification.Center)
                    r.ActualRunWidth = m2ft(esc['larg'])
                    lances.append(r)
                self.doc.Regenerate()
                DB.Architecture.StairsLanding.CreateAutomaticLanding(self.doc, lances[0].Id, lances[1].Id)
            escopo.Commit(self.avisos)
        except Exception:
            if escopo.IsActive:
                escopo.Cancel()
            raise
        with _Transacao(self.doc, u"Corrimão", self.avisos):
            e = self.doc.GetElement(sid)
            self.marcar(e, u"escada")
            tipo = self._tipo_guarda(u"Viab - Corrimão 90 cm", lambda n: n.startswith(u"900"), 0.90)
            for i in e.GetAssociatedRailings():
                self.marcar(self.doc.GetElement(i), u"corrimãos")
            if tipo is not None and not list(e.GetAssociatedRailings()):
                for i in DB.Architecture.Railing.Create(self.doc, sid, tipo, DB.Architecture.RailingPlacementPosition.Treads):
                    self.marcar(self.doc.GetElement(i), u"corrimãos")
        self.stair = sid

    def _tipo_escada(self, esc):
        nome = u"Viab - Escada"
        todos = list(DB.FilteredElementCollector(self.doc).OfClass(DB.Architecture.StairsType))
        for t in todos:
            if _nome(t) == nome:
                return t.Id
        base = [t for t in todos if t.ConstructionMethod == DB.Architecture.StairsConstructionMethod.CastInPlace] or todos
        t = base[0].Duplicate(nome)
        t.MaxRiserHeight = m2ft(max(0.18, esc['espelho'] + 0.001))
        t.MinTreadDepth = m2ft(min(0.27, esc['piso'] - 0.001))
        t.MinRunWidth = m2ft(1.0)
        return t.Id

    def ambientes(self, vista):
        """Um ambiente por cômodo, com o nome e o número do apartamento."""
        plano = DB.SketchPlane.Create(self.doc, self.n0.Id)
        for v in self.pav.varandas:
            pts = [self.xyz(p) for p in _linha_guarda(v, 0.0)]
            cs = DB.CurveArray()
            for a, b in zip(pts, pts[1:]):
                cs.Append(DB.Line.CreateBound(a, b))
            for l in self.doc.Create.NewRoomBoundaryLines(plano, cs, vista):
                self.marcar(l, u"separações de ambiente")
        self.doc.Regenerate()
        for a in self.pav.ambientes:
            p = self.xyz(a['ponto'])
            r = self.doc.Create.NewRoom(self.n0, DB.UV(p.X, p.Y))
            r.get_Parameter(BIP.ROOM_NAME).Set(a['nome'])
            n = self.predio['num_tipo']
            r.Number = u"%d%02d-%d" % (n, a['num'], a['k'])
            dep = r.get_Parameter(BIP.ROOM_DEPARTMENT)
            if dep is not None:
                dep.Set(u"Apto %d%02d" % (n, a['num']) if a['num'] else u"Área comum")
            a['e'] = self.marcar(r, u"ambientes")
        self.doc.Regenerate()
        for a in self.pav.ambientes:
            a['revit'] = a['e'].Area * FT * FT

    # --- vistas -----------------------------------------------------

    def _vista_velha(self, classe, qual, nome, serve=lambda v: True):
        """Vista mais nova do botão, quando está modelando de novo."""
        vs = [v for v in DB.FilteredElementCollector(self.doc).OfClass(classe)
              if not v.IsTemplate and viab_dados.e_vista(v, qual, nome) and serve(v)] if self.refazer else []
        return max(vs, key=lambda v: (len(v.Name), v.Name)) if vs else None

    def vista_planta(self):
        v = self._vista_velha(DB.ViewPlan, viab_dados.PLANTA_TIPO, NOME_PLANTA,
                              lambda x: x.GenLevel is not None and x.GenLevel.Id == self.n0.Id)
        velha = v is not None
        if velha:                                   # tira só os textos que o botão escreveu
            ids = List[DB.ElementId]()
            for t in DB.FilteredElementCollector(self.doc, v.Id).OfClass(DB.TextNote):
                if _nome(self.doc.GetElement(t.GetTypeId())).startswith(u"Viab - "):
                    ids.Add(t.Id)
            self.doc.Delete(ids)
        else:
            v = pr.nova_vista(self.doc, self.n0, NOME_PLANTA, ESCALA)
        viab_dados.marcar_vista(v, viab_dados.PLANTA_TIPO)
        livre = v.ViewTemplateId == DB.ElementId.InvalidElementId       # com modelo de vista, quem manda é ele
        if livre:
            v.DetailLevel = DB.ViewDetailLevel.Fine
            v.DisplayStyle = DB.DisplayStyle.HLR
            faixa = v.GetViewRange()
            faixa.SetOffset(DB.PlanViewPlane.CutPlane, m2ft(CORTE))
            v.SetViewRange(faixa)
        P = self.pav.laje
        xs, ys = [p[0] for p in P], [p[1] for p in P]
        for w in self.pav.varandas:
            xs += [p[0] for p in w['pol']]
            ys += [p[1] for p in w['pol']]
        self.caixa = (min(xs), min(ys), max(xs), max(ys))
        pr._girar_vista(self.doc, v, self.predio, min(xs) - 1.0, min(ys) - 1.8, max(xs) + 1.0, max(ys) + 1.0,
                        not velha)
        for bic in (DB.BuiltInCategory.OST_RoomSeparationLines, DB.BuiltInCategory.OST_Levels):
            cid = DB.ElementId(bic)
            if livre and v.CanCategoryBeHidden(cid):
                v.SetCategoryHidden(cid, True)
        return v

    def etiquetas(self, v, titulo):
        """Nome e área de cada ambiente. Com etiqueta de verdade, a área acompanha a parede se ela mudar."""
        d = pr.Desenho(self.doc, v, self.predio)
        tipo = fam.carregar_etiqueta(self.doc, self.arq_etiqueta)
        if tipo is not None and not tipo.IsActive:
            tipo.Activate()
        if tipo is None:
            self.notas.append(u"O projeto não tem etiqueta de ambiente com área, então os nomes e as áreas da planta são texto e não "
                              u"mudam sozinhos.")
        for a in self.pav.ambientes:
            if tipo is not None:
                p = self.xyz(a['texto'])
                e = self.doc.Create.NewRoomTag(DB.LinkElementId(a['e'].Id), DB.UV(p.X, p.Y), v.Id)
                e.ChangeTypeId(tipo.Id)
                e.HasLeader = False
                continue
            s = a['nome'].replace(u"Sala e cozinha", u"Sala e\ncozinha")
            d.texto(a['texto'], u"%s\n%s m²" % (s, _br(a['revit'], 1)), 1.8)
        n = self.predio['num_tipo']
        for i, a in enumerate(self.pav.numeros):
            d.texto(a, u"%d%02d" % (n, i + 1), 2.2, True)
        x0, y0, x1, y1 = self.caixa
        d.texto(((x0 + x1) / 2.0, y0 - 0.9), u"%s   |   FRENTE DO LOTE" % titulo, 3.0, True)

    def vista_3d(self):
        velha = self._vista_velha(DB.View3D, viab_dados.VISTA_3D, NOME_3D)
        v = velha
        if v is None:
            vft = [t for t in DB.FilteredElementCollector(self.doc).OfClass(DB.ViewFamilyType)
                   if t.ViewFamily == DB.ViewFamily.ThreeDimensional][0]
            v = DB.View3D.CreateIsometric(self.doc, vft.Id)
            pr.soltar_modelo(v)
            v.Name = pr.nome_livre(self.doc, NOME_3D)
        viab_dados.marcar_vista(v, viab_dados.VISTA_3D)
        livre = v.ViewTemplateId == DB.ElementId.InvalidElementId
        for bic in (DB.BuiltInCategory.OST_GenericModel, DB.BuiltInCategory.OST_Mass, DB.BuiltInCategory.OST_Levels):
            cid = DB.ElementId(bic)
            if livre and v.CanCategoryBeHidden(cid):
                v.SetCategoryHidden(cid, True)
        x0, y0, x1, y1 = self.caixa
        t = DB.Transform.Identity
        t.BasisX, t.BasisY = self.vetor((1, 0)), self.vetor((0, 1))
        t.Origin = self.xyz((x0, y0))
        bb = DB.BoundingBoxXYZ()
        bb.Transform = t
        bb.Min = DB.XYZ(m2ft(-0.5), m2ft(-0.5), m2ft(-0.3))
        bb.Max = DB.XYZ(m2ft(x1 - x0 + 0.5), m2ft(y1 - y0 + 0.5), m2ft(2.0))
        v.SetSectionBox(bb)
        if velha is not None:                       # deixa a vista do jeito que estava
            return v
        # de cima, olhando da frente do lote pro fundo
        olhar = (self.vetor((-0.35, 0.75)) + DB.XYZ(0, 0, -1.0)).Normalize()
        lado = olhar.CrossProduct(DB.XYZ.BasisZ).Normalize()
        v.SetOrientation(DB.ViewOrientation3D(self.xyz((x0, y0), 30.0), lado.CrossProduct(olhar).Normalize(), olhar))
        v.DetailLevel = DB.ViewDetailLevel.Fine
        v.DisplayStyle = DB.DisplayStyle.ShadingWithEdges
        sb = v.get_Parameter(BIP.VIEWER_MODEL_CLIP_BOX_ACTIVE)
        oculta = DB.ElementId(DB.BuiltInCategory.OST_SectionBox)
        if sb is not None and v.CanCategoryBeHidden(oculta):
            v.SetCategoryHidden(oculta, True)
        return v


def _linha_guarda(v, dentro):
    """Linha do guarda-corpo, um pouco pra dentro da borda da laje."""
    segs = v['guarda']
    pol = geo.anti_horario(v['pol'])
    c = (sum(p[0] for p in pol) / len(pol), sum(p[1] for p in pol) / len(pol))
    off = []
    for p, q in segs:
        L = math.hypot(q[0] - p[0], q[1] - p[1])
        n = (-(q[1] - p[1]) / L, (q[0] - p[0]) / L)
        if (c[0] - p[0]) * n[0] + (c[1] - p[1]) * n[1] < 0:
            n = (-n[0], -n[1])
        off.append(((p[0] + n[0] * dentro, p[1] + n[1] * dentro), (q[0] + n[0] * dentro, q[1] + n[1] * dentro)))
    pts = [off[0][0]]
    for (a, b), (p, q) in zip(off, off[1:]):
        u = ((b[0] - a[0]), (b[1] - a[1]))
        w = ((q[0] - p[0]), (q[1] - p[1]))
        det = u[0] * w[1] - u[1] * w[0]
        t = ((p[0] - a[0]) * w[1] - (p[1] - a[1]) * w[0]) / det
        pts.append((a[0] + u[0] * t, a[1] + u[1] * t))
    pts.append(off[-1][1])
    return pts


def _pedido_vao(v):
    if v['classe'] == 'janela':
        return ('janela', round(v['larg'], 2), v['alt'], v['peit'])
    return (v['classe'], round(v['larg'], 2), v['alt'])


def pedidos(pav):
    """Famílias que esse pavimento usa."""
    r = set(_pedido_vao(v) for v in pav.vaos)
    r |= set(('movel', m['chave'], m['larg'], m['prof']) for m in pav.moveis)
    return sorted(r, key=str)


def existentes(doc):
    """Elementos que o botão criou antes: os que têm a etiqueta interna ou a MARCA nos Comentários."""
    cats = List[DB.BuiltInCategory]()
    for c in CATEGORIAS:
        cats.Add(c)
    com = DB.ElementId(BIP.ALL_MODEL_INSTANCE_COMMENTS)
    try:
        regra = DB.ParameterFilterRuleFactory.CreateEqualsRule(com, MARCA)
    except TypeError:                               # até o Revit 2022 pedia maiúsculas e minúsculas
        regra = DB.ParameterFilterRuleFactory.CreateEqualsRule(com, MARCA, True)
    filtro = DB.ElementParameterFilter(regra)
    if ES.Schema.Lookup(ETIQUETA) is not None:
        filtro = DB.LogicalOrFilter(filtro, ES.ExtensibleStorageFilter(ETIQUETA))
    return list(DB.FilteredElementCollector(doc).WherePasses(DB.ElementMulticategoryFilter(cats))
                .WhereElementIsNotElementType().WherePasses(filtro).ToElementIds())


ETAPAS = 9                      # quantas vezes o modelar() chama o andamento, fora as famílias


def modelar(doc, pav, predio, cfg, apagar=(), titulo=u"", andamento=lambda feito, total: None):
    """Cria tudo num passo só do Desfazer. Devolve o Modelo pronto."""
    arquivos, peds = {}, pedidos(pav)
    total, feito = len(peds) + ETAPAS, [0]

    def passo():
        feito[0] += 1
        andamento(min(feito[0], total), total)
    for ped in peds:
        arquivos[ped] = fam.garantir_arquivo(doc.Application, ped)
        passo()
    m = Modelo(doc, predio, cfg, pav)
    m.notas += pav.problemas
    try:
        m.arq_etiqueta = fam.garantir_etiqueta(doc)
    except Exception:                               # etiqueta diferente da do Revit: usa a do projeto como está
        m.arq_etiqueta = None
    m.refazer = bool(apagar)
    grupo = DB.TransactionGroup(doc, u"Pavimento tipo")
    grupo.Start()
    try:
        with _Transacao(doc, u"Paredes, lajes e móveis", m.avisos):
            if apagar:
                ids = List[DB.ElementId]()
                for i in apagar:
                    if doc.GetElement(i) is not None:
                        ids.Add(i)
                doc.Delete(ids)
            simbolos = fam.carregar(doc, arquivos)
            trocas, faltas = fam.trocas(doc)
            if faltas:
                m.notas.append(u"No familias_layout.json, %s." % u"; ".join(faltas))
            m.niveis()
            passo()
            m.paredes()
            m.lajes()
            passo()
            m.vaos(simbolos)
            passo()
            m.moveis(simbolos, trocas)              # antes das camadas: com menos parede no modelo é bem mais rápido
            passo()
            if m.acab:
                ar.camadas(m)
                passo()
                ar.pisos(m)
                ar.forros(m)
            m.guardas()
            passo()
        try:
            m.escada()
        except Exception as ex:
            m.notas.append(u"A escada não foi modelada (%s)." % ex)
        passo()
        with _Transacao(doc, u"Ambientes e vistas", m.avisos):
            m.vista = m.vista_planta()
            m.ambientes(m.vista)
            m.etiquetas(m.vista, titulo)
            m.v3d = m.vista_3d()
            passo()
            if m.acab:
                ar.acertar_vaos(m)
                ar.medir(m)
                try:
                    ar.tabelas(m)
                except Exception as ex:
                    m.tabelas = []
                    m.notas.append(u"As tabelas de quantitativo não foram criadas (%s)." % ex)
        grupo.Assimilate()
        passo()
    except Exception:
        if grupo.HasStarted() and not grupo.HasEnded():
            grupo.RollBack()
        raise
    return m


# -------------------------------------------------------------------
# Comando do botão
# -------------------------------------------------------------------

def _leitor(doc, vista, predio):
    def f():
        areas = pavi.separar(*ler_planta(doc, vista, predio))
        conferir_planta(areas, predio['P'])
        areas['aptos'] = pr.numerar(areas['aptos'], predio['P'])
        return areas
    return f


def quadro(m, titulo):
    """Resumo na janela de saída, com a conferência das áreas do Revit."""
    out = script.get_output()
    pav, n = m.pav, m.predio['num_tipo']
    out.print_md(u"## Pavimento tipo: %s" % m.predio['nome'])
    out.print_md(u"%dº pavimento, a partir da **%s**. Vistas: **%s** e **%s**." % (n, titulo, m.vista.Name, m.v3d.Name))
    linhas = []
    for i, (ap, o, g) in enumerate(pav.prontos):
        amb = [a for a in pav.ambientes if a['apto'] == i]
        var = sum(a['revit'] for a in amb if a.get('varanda'))
        linhas.append([u"%d%02d" % (n, i + 1), ap.dados['nome_tipo'], _br(ap.dados['area'], 1),
                       _br(sum(a['revit'] for a in amb if not a.get('varanda')), 1), _br(var, 1),
                       u"; ".join(g['avisos']) if g else u"sem layout"])
    out.print_table(linhas, columns=[u"Apto", u"Tipo", u"Privativa (m²)", u"Útil (m²)", u"Varanda (m²)", u"Atenção"])
    out.print_md(u"Privativa: pelo eixo das paredes, sem a varanda. Útil: soma dos ambientes no Revit, por dentro das paredes.")
    dif = [a for a in pav.ambientes if a['area'] is not None and abs(a['area'] - a['revit']) > max(0.15, 0.02 * a['area'])]
    vazios = [a for a in pav.ambientes if a['revit'] < 0.1]
    if dif or vazios:
        out.print_md(u"**Conferir:** a área do Revit não bateu com a conta do script em:")
        for a in dif + [x for x in vazios if x not in dif]:
            out.print_md(u"- %d%02d %s: script %s m², Revit %s m²" % (
                n, a['num'], a['nome'], _br(a['area'], 2) if a['area'] is not None else u"-", _br(a['revit'], 2)))
    else:
        out.print_md(u"Conferência: a área de todos os ambientes no Revit bate com a conta do script.")
    out.print_md(u"Criado: " + u", ".join(u"%d %s" % (v, k) for k, v in sorted(m.conta.items())) + u".")
    if m.acab:
        ar.quadro(m)
    c = m.cfg
    out.print_md(u"**Adotado por nós** (não vem da guia nem da lei): paredes de %d, %d, %d e %d cm (fachada, divisa, interna e "
                 u"núcleo), varanda de %s m, banheiro de %s x %s m, portas de 80 e 90 cm, janelas com peitoril de 1,10 m e laje "
                 u"de %d cm. As medidas dos móveis e da circulação seguem o anexo da NBR 15575-1, que é uma referência, não uma "
                 u"obrigação." % (round(c['esp_externa'] * 100), round(c['esp_divisa'] * 100), round(c['esp_interna'] * 100),
                                 round(c['esp_nucleo'] * 100), _br(c['varanda']), _br(c['banheiro'][0]), _br(c['banheiro'][1]),
                                 round(c['esp_laje'] * 100)))
    for t in m.notas:
        out.print_md(u"- Atenção: %s" % t)
    vistos = {}
    for t in m.avisos.lista:
        vistos[t] = vistos.get(t, 0) + 1
    for t, k in vistos.items():
        out.print_md(u"- Aviso do Revit (%dx): %s" % (k, t))


def cmd_tipo():
    doc, uidoc = revit.doc, revit.uidoc
    vistas = listar_plantas(doc)
    if not vistas:
        forms.alert(u"Não achei nenhuma planta esquemática nesse modelo. Roda antes o botão Planta Esquemática.")
        script.exit()
    predio = pr.montar_predio(doc)
    # começa na planta que está aberta, ou na mais nova
    ativa = [i for i, v in enumerate(vistas) if v.Id == doc.ActiveView.Id]
    from viab_tipo_menu import pedir
    r = pedir(predio, [(v.Name, _leitor(doc, v, predio)) for v in vistas], ativa[0] if ativa else len(vistas) - 1,
              limite_varandas(predio, predio['params']))
    if r is None:
        script.exit()
    velhos = existentes(doc)
    if velhos:
        ap, ca = u"Apagar e modelar de novo", u"Cancelar"
        resp = forms.alert(u"Já tem um pavimento tipo modelado por este botão (%d elementos).\n\nSe apagar, o que você mudou "
                           u"nesses elementos se perde. O resto do modelo fica, e as vistas do botão são atualizadas." % len(velhos),
                           options=[ap, ca])
        if resp != ap:
            script.exit()
    pav = pavi.montar(r['areas'], predio['P'], r['cfg'], r['layouts'], predio['h_tipo'])
    if r['cfg'].get('acab'):
        pav.acab = acab.calcular(pav, r['areas'], predio['P'], r['cfg'], predio['h_tipo'], r['cfg']['esp_laje'])
        acab.areas_acabadas(pav)
    if not r['moveis']:
        pav.moveis = []
    titulo = vistas[r['planta']].Name
    with forms.ProgressBar(title=u"Modelando o pavimento tipo: {value} de {max_value}") as pb:
        m = modelar(doc, pav, predio, r['cfg'], velhos, u"%dº pavimento - Tipo" % predio['num_tipo'], pb.update_progress)
    uidoc.ActiveView = m.vista
    quadro(m, titulo)
