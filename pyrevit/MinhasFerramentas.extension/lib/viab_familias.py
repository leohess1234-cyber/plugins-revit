# -*- coding: utf-8 -*-
"""Famílias do pavimento tipo: móveis, louças, portas e janelas.

São famílias simples, criadas aqui mesmo a partir dos modelos (.rft) do Revit e
guardadas na pasta familias/ da extensão, uma pasta pra cada versão do Revit. Se
o arquivo já existe, só carrega: pra refazer uma família, apaga o .rfa dela.

Pra usar outros blocos no lugar destas, crie o arquivo
dados/familias_layout.json, por exemplo:

    {"cama_casal": {"familia": "Cama Queen", "tipo": "158 x 198", "origem": "parede", "rotacao": 180}}

As chaves são as de viab_moveis.MOVEIS. A família precisa estar carregada no
projeto. "tipo", "origem" e "rotacao" são opcionais:
- origem: onde fica o ponto de inserção do bloco. "centro" (padrão) é o meio dele,
  "parede" é o meio do lado que encosta na parede;
- rotacao: quantos graus girar o bloco, no sentido anti-horário, pra ele ficar de
  costas pra parede. Com 0, o bloco foi desenhado com a frente pra cima (+Y).
"""
from __future__ import division, print_function

import io
import json
import math
import os

import clr
from pyrevit import DB

import viab_moveis as mv

FT = 0.3048
PASTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'familias')
ARQ_TROCAS = os.path.join(os.path.dirname(PASTA), 'dados', 'familias_layout.json')

MODELOS = {
    'mobiliario': (u'Metric Furniture.rft', u'Mobiliário métrico.rft'),
    'loucas': (u'Metric Plumbing Fixture.rft', u'Peça hidrossanitária métrica.rft'),
    'porta': (u'Metric Door.rft', u'Porta métrica.rft'),
    'janela': (u'Metric Window.rft', u'Janela métrica.rft'),
}
# Nome de cada parâmetro nos modelos do Revit em inglês e em português
PEITORIL = (u'Default Sill Height', u'Altura-padrão do peitoril', u'Altura padrão do peitoril')
BATENTE = (u'Frame Width', u'Largura da estrutura')
BATENTE_FORA = (u'Frame Projection Ext.', u'Projeção da estrutura externa')
BATENTE_DENTRO = (u'Frame Projection Int.', u'Projeção da estrutura interna')
GIRO = (u'Plan Swing', u'Giro da planta')
NOMES_COR = {mv.MADEIRA: u"Madeira", mv.TECIDO: u"Tecido", mv.LOUCA: u"Louça", mv.METAL: u"Metal", mv.VIDRO: u"Vidro",
             mv.PEDRA: u"Pedra", mv.BRANCO: u"Branco"}


def _ft(v):
    return v / FT


# -------------------------------------------------------------------
# Criação dos arquivos .rfa
# -------------------------------------------------------------------

def _achar_modelo(app, tipo):
    """Caminho do modelo de família (.rft), do Revit que está aberto."""
    raizes = [r'C:\ProgramData\Autodesk\RVT %s\Family Templates' % app.VersionNumber]
    if app.FamilyTemplatePath:
        raizes.insert(0, app.FamilyTemplatePath)
    for raiz in raizes:
        achados = {}
        for pasta, _, arqs in os.walk(raiz):
            for a in arqs:
                if a in MODELOS[tipo]:
                    achados.setdefault(a, os.path.join(pasta, a))
        for nome in MODELOS[tipo]:
            if nome in achados:
                return achados[nome]
    raise IOError(u"Não achei o modelo de família %s nesse Revit." % MODELOS[tipo][0])


class _Criador(object):
    """Documento de família aberto, com ajudas pra desenhar."""

    def __init__(self, app, modelo):
        self.d = app.NewFamilyDocument(_achar_modelo(app, modelo))
        self.mats = {}

    def material(self, cor):
        if cor not in self.mats:
            m = self.d.GetElement(DB.Material.Create(self.d, u"Viab - %s" % NOMES_COR[cor]))
            m.Color = DB.Color(*cor)
            if cor == mv.VIDRO:
                m.Transparency = 60
            self.mats[cor] = m.Id
        return self.mats[cor]

    def _extrudar(self, curvas, z0, z1, cor, em_planta):
        laco = DB.CurveArray()
        for c in curvas:
            laco.Append(c)
        perfil = DB.CurveArrArray()
        perfil.Append(laco)
        plano = DB.SketchPlane.Create(self.d, DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ(0, 0, _ft(z0))))
        e = self.d.FamilyCreate.NewExtrusion(True, perfil, plano, _ft(z1 - z0))
        e.get_Parameter(DB.BuiltInParameter.MATERIAL_ID_PARAM).Set(self.material(cor))
        if not em_planta:
            v = DB.FamilyElementVisibility(DB.FamilyElementVisibilityType.Model)
            v.IsShownInTopBottom = False
            v.IsShownInPlanRCPCut = False
            e.SetVisibility(v)
        return e

    def caixa(self, x0, y0, x1, y1, z0, z1, cor, em_planta=True):
        ps = [DB.XYZ(_ft(x), _ft(y), _ft(z0)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        return self._extrudar([DB.Line.CreateBound(ps[i], ps[(i + 1) % 4]) for i in range(4)], z0, z1, cor, em_planta)

    def cilindro(self, x, y, r, z0, z1, cor):
        c = DB.XYZ(_ft(x), _ft(y), _ft(z0))
        arcos = [DB.Arc.Create(c, _ft(r), a, a + math.pi, DB.XYZ.BasisX, DB.XYZ.BasisY) for a in (0.0, math.pi)]
        return self._extrudar(arcos, z0, z1, cor, True)

    def simbolicas(self, curvas, subcategoria=GIRO):
        plano = DB.SketchPlane.Create(self.d, DB.Plane.CreateByNormalAndOrigin(DB.XYZ.BasisZ, DB.XYZ.Zero))
        cat = self.d.OwnerFamily.FamilyCategory
        for s in cat.SubCategories:
            if s.Name in subcategoria:
                cat = s
        estilo = cat.GetGraphicsStyle(DB.GraphicsStyleType.Projection)
        for c in curvas:
            self.d.FamilyCreate.NewSymbolicCurve(c, plano).Subcategory = estilo

    def tipo(self, nome, valores):
        """Tipo único com as medidas. valores: {parâmetro interno, ou nomes possíveis dele: metros}.

        Devolve as chaves que o modelo de família não tem."""
        fm = self.d.FamilyManager
        if fm.CurrentType is None or fm.CurrentType.Name != nome:
            fm.NewType(nome)
        achadas = set()
        for p in fm.Parameters:
            for k, v in valores.items():
                if p.Definition.Name in k if isinstance(k, tuple) else p.Definition.BuiltInParameter == k:
                    fm.Set(p, _ft(v))
                    achadas.add(k)
        return [k for k in valores if k not in achadas]

    def salvar(self, caminho):
        op = DB.SaveAsOptions()
        op.OverwriteExistingFile = True
        self.d.SaveAs(caminho, op)


def _linha(a, b):
    return DB.Line.CreateBound(DB.XYZ(_ft(a[0]), _ft(a[1]), 0), DB.XYZ(_ft(b[0]), _ft(b[1]), 0))


def _desenhar_movel(c, chave, l, p):
    for s in mv.solidos(chave, l, p):
        if s[0] == 'caixa':
            c.caixa(*s[1:])
        else:
            c.cilindro(*s[1:])


def _desenhar_porta(c, l, h):
    """Porta de abrir: gira pro lado da frente da família, dobradiça em -x."""
    c.tipo(u"%dx%d" % (round(l * 100), round(h * 100)),
           {DB.BuiltInParameter.DOOR_WIDTH: l, DB.BuiltInParameter.GENERIC_HEIGHT: h, BATENTE: 0.04,
            BATENTE_FORA: 0.01, BATENTE_DENTRO: 0.01})
    c.d.Regenerate()
    c.caixa(-l / 2, 0.0, l / 2, 0.035, 0.0, h, mv.BRANCO, False)
    a, e = -l / 2, 0.035
    c.simbolicas([_linha((a, 0), (a, l)), _linha((a, l), (a + e, l)), _linha((a + e, l), (a + e, 0)),
                  _linha((a + e, 0), (a, 0)),
                  DB.Arc.Create(DB.XYZ(_ft(a), 0, 0), _ft(l), 0.0, math.pi / 2, DB.XYZ.BasisX, DB.XYZ.BasisY)])


def _desenhar_correr(c, l, h):
    """Porta de correr de vidro, duas folhas."""
    c.tipo(u"%dx%d" % (round(l * 100), round(h * 100)),
           {DB.BuiltInParameter.DOOR_WIDTH: l, DB.BuiltInParameter.GENERIC_HEIGHT: h, BATENTE: 0.03,
            BATENTE_FORA: 0.01, BATENTE_DENTRO: 0.01})
    c.d.Regenerate()
    m = 0.05
    for x0, x1, y in ((-l / 2, m / 2, 0.015), (-m / 2, l / 2, -0.035)):
        c.caixa(x0, y, x0 + m, y + 0.02, 0.0, h, mv.METAL)
        c.caixa(x1 - m, y, x1, y + 0.02, 0.0, h, mv.METAL)
        c.caixa(x0 + m, y, x1 - m, y + 0.02, 0.0, m, mv.METAL)
        c.caixa(x0 + m, y, x1 - m, y + 0.02, h - m, h, mv.METAL)
        c.caixa(x0 + m, y + 0.006, x1 - m, y + 0.014, m, h - m, mv.VIDRO)


def _desenhar_elevador(c, l, h):
    c.tipo(u"%dx%d" % (round(l * 100), round(h * 100)),
           {DB.BuiltInParameter.DOOR_WIDTH: l, DB.BuiltInParameter.GENERIC_HEIGHT: h, BATENTE: 0.05,
            BATENTE_FORA: 0.01, BATENTE_DENTRO: 0.01})
    c.d.Regenerate()
    c.caixa(-l / 2, -0.02, -0.002, 0.02, 0.0, h, mv.METAL)
    c.caixa(0.002, -0.02, l / 2, 0.02, 0.0, h, mv.METAL)


def _desenhar_janela(c, l, h, peit):
    faltam = c.tipo(u"%dx%d" % (round(l * 100), round(h * 100)),
                    {DB.BuiltInParameter.DOOR_WIDTH: l, DB.BuiltInParameter.GENERIC_HEIGHT: h, PEITORIL: peit})
    if faltam:
        # sem isso o vidro sairia numa altura e o buraco da parede em outra
        raise ValueError(u"O modelo de janela desse Revit usa outro nome pra altura do peitoril ou pra medida do vão. Confere os "
                         u"nomes no começo do viab_familias.py.")
    c.d.Regenerate()
    m, e = 0.05, 0.04
    c.caixa(-l / 2, -e, l / 2, e, peit, peit + m, mv.METAL)
    c.caixa(-l / 2, -e, l / 2, e, peit + h - m, peit + h, mv.METAL)
    xs = [-l / 2, -m / 2, l / 2 - m] if l > 0.9 else [-l / 2, l / 2 - m]
    for x in xs:
        c.caixa(x, -e, x + m, e, peit + m, peit + h - m, mv.METAL)
    c.caixa(-l / 2 + m, -0.004, l / 2 - m, 0.004, peit + m, peit + h - m, mv.VIDRO)


def _nome_vao(tipo, l, h, peit=None):
    nomes = {'porta': u"Porta", 'correr': u"Porta de correr", 'elevador': u"Porta de elevador", 'janela': u"Janela"}
    nome = u"Viab - %s %dx%d" % (nomes[tipo], round(l * 100), round(h * 100))
    # o desenho da janela já sai na altura do peitoril, então ele faz parte do nome
    return nome if peit is None else u"%s peitoril %d" % (nome, round(peit * 100))


def garantir_arquivo(app, pedido):
    """Cria o .rfa se ainda não existe. pedido: ('movel', chave, l, p) ou (tipo de vão, l, h, peitoril).

    Não pode ter transação aberta nesse documento de família; o projeto não é tocado."""
    if pedido[0] == 'movel':
        nome = mv.nome_familia(*pedido[1:])
    else:
        nome = _nome_vao(*pedido)
    pasta = os.path.join(PASTA, app.VersionNumber)      # .rfa de versão nova não abre na antiga
    caminho = os.path.join(pasta, nome + u'.rfa')
    if os.path.isfile(caminho):
        return nome, caminho
    if not os.path.isdir(pasta):
        os.makedirs(pasta)
    if pedido[0] == 'movel':
        modelo = mv.MOVEIS[pedido[1]][1]
    else:
        modelo = 'janela' if pedido[0] == 'janela' else 'porta'
    c = _Criador(app, modelo)
    t = DB.Transaction(c.d, u"Desenhar")
    try:
        t.Start()
        if pedido[0] == 'movel':
            l, p = mv.tamanho(*pedido[1:])
            c.tipo(u"%dx%d" % (round(l * 100), round(p * 100)), {})
            _desenhar_movel(c, pedido[1], l, p)
        elif pedido[0] == 'porta':
            _desenhar_porta(c, pedido[1], pedido[2])
        elif pedido[0] == 'correr':
            _desenhar_correr(c, pedido[1], pedido[2])
        elif pedido[0] == 'elevador':
            _desenhar_elevador(c, pedido[1], pedido[2])
        else:
            _desenhar_janela(c, *pedido[1:])
        t.Commit()
        c.salvar(caminho)
    finally:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        c.d.Close(False)
    return nome, caminho


# -------------------------------------------------------------------
# Etiqueta de ambiente
# -------------------------------------------------------------------

ETIQUETA = u"Viab - Etiqueta de ambiente"


def tipo_etiqueta(doc):
    """Etiqueta de ambiente do projeto que mostra a área, ou None se não tem."""
    com = []
    for t in DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol).OfCategory(DB.BuiltInCategory.OST_RoomTags):
        n = DB.Element.Name.GetValue(t).lower()
        if (u"área" in n or u"area" in n) and u"volume" not in n:
            com.append((len(n), t))
    # quanto mais curto o nome, mais simples a etiqueta (sem acabamento)
    return min(com, key=lambda x: x[0])[1] if com else None


def garantir_etiqueta(doc):
    """Etiqueta só com nome e área, feita a partir da etiqueta do projeto. Devolve o caminho do .rfa ou None.

    Chamar sem transação aberta. A etiqueta do projeto não muda."""
    pasta = os.path.join(PASTA, doc.Application.VersionNumber)
    caminho = os.path.join(pasta, ETIQUETA + u'.rfa')
    if os.path.isfile(caminho):
        return caminho
    s = tipo_etiqueta(doc)
    if s is None or not s.Family.IsEditable:
        return None
    d = doc.EditFamily(s.Family)
    t = DB.Transaction(d, u"Simplificar")
    try:
        t.Start()
        ok = _so_nome_e_area(d, DB.Element.Name.GetValue(s))
        if ok:
            t.Commit()
            if not os.path.isdir(pasta):
                os.makedirs(pasta)
            d.SaveAs(caminho)
        return caminho if ok else None
    finally:
        if t.HasStarted() and not t.HasEnded():
            t.RollBack()
        d.Close(False)


def _so_nome_e_area(d, tipo, texto=0.0018, passo=0.0032):
    """Tira o número, a moldura e o volume, e junta o nome com a área. False se a etiqueta não é como a do Revit.

    texto: altura da letra; passo: distância entre as duas linhas (m no papel)."""
    fm = d.FamilyManager
    for x in list(fm.Types):
        if x.Name == tipo:
            fm.CurrentType = x
    if fm.CurrentType is None or fm.CurrentType.Name != tipo:
        return False

    def liga(e):
        """Parâmetro que mostra ou esconde o elemento."""
        for p in fm.Parameters:
            for q in p.AssociatedParameters:
                if q.Element.Id == e.Id and q.Definition.BuiltInParameter == DB.BuiltInParameter.IS_VISIBLE_PARAM:
                    return p
        return None
    textos = [e for e in DB.FilteredElementCollector(d).WhereElementIsNotElementType() if isinstance(e, DB.TextElement)]
    linhas = list(DB.FilteredElementCollector(d).OfClass(DB.CurveElement))
    moldura = set(p.Id.IntegerValue if hasattr(p.Id, 'IntegerValue') else p.Id.Value for p in map(liga, linhas) if p is not None)
    ficam, saem = [], linhas
    for e in textos:
        p = liga(e)
        num = None if p is None else p.Id.IntegerValue if hasattr(p.Id, 'IntegerValue') else p.Id.Value
        if p is not None and (num in moldura or not fm.CurrentType.AsInteger(p)):
            saem.append(e)
        else:
            ficam.append(e)
    if len(ficam) != 2:
        return False
    for e in saem:
        d.Delete(e.Id)
    ficam.sort(key=lambda e: -e.Coord.Y)                # o nome é o de cima
    for i in set(e.GetTypeId() for e in ficam):
        d.GetElement(i).get_Parameter(DB.BuiltInParameter.TEXT_SIZE).Set(_ft(texto))
    d.Regenerate()
    for e, y in zip(ficam, (passo / 2.0, -passo / 2.0)):
        bb = e.get_BoundingBox(d.GetElement(e.OwnerViewId))
        c = (bb.Min + bb.Max) / 2.0
        DB.ElementTransformUtils.MoveElement(d, e.Id, DB.XYZ(-c.X, _ft(y) - c.Y, 0.0))
    for x in [x for x in fm.Types if x.Name != tipo]:
        fm.CurrentType = x
        fm.DeleteCurrentType()
    return True


# -------------------------------------------------------------------
# Carregar no projeto
# -------------------------------------------------------------------

def carregar_etiqueta(doc, caminho):
    """FamilySymbol da etiqueta do botão, ou a do projeto se ela não pôde ser feita. Dentro de transação."""
    if caminho:
        if ETIQUETA not in _simbolos(doc):
            doc.LoadFamily(caminho)
        ss = _simbolos(doc).get(ETIQUETA)
        if ss:
            return ss[0]
    return tipo_etiqueta(doc)


def _simbolos(doc):
    out = {}
    for s in DB.FilteredElementCollector(doc).OfClass(DB.FamilySymbol):
        out.setdefault(s.FamilyName, []).append(s)
    return out


def carregar(doc, arquivos):
    """Carrega as famílias que faltam. arquivos: {pedido: (nome, caminho)}. Dentro de transação.

    Devolve {pedido: FamilySymbol ativo}."""
    prontos = _simbolos(doc)
    novos = [cam for nome, cam in arquivos.values() if nome not in prontos]
    for cam in sorted(set(novos)):
        doc.LoadFamily(cam)
    if novos:
        prontos = _simbolos(doc)
    out = {}
    for ped, (nome, cam) in arquivos.items():
        s = prontos[nome][0]
        if not s.IsActive:
            s.Activate()
        out[ped] = s
    return out


def trocas(doc):
    """Blocos do usuário que substituem os daqui: {chave: (FamilySymbol, origem, rotação em graus)}.

    Devolve também a lista do que não deu pra usar."""
    if not os.path.isfile(ARQ_TROCAS):
        return {}, []
    try:
        with io.open(ARQ_TROCAS, 'r', encoding='utf-8') as f:
            pedidos = json.load(f)
        pedidos = dict((k, v) for k, v in pedidos.items() if v.get('familia'))
    except (ValueError, AttributeError) as ex:
        return {}, [u"o arquivo tem um erro de escrita (%s)" % ex]
    prontos = _simbolos(doc)
    out, faltas = {}, []
    for chave, v in pedidos.items():
        achado = None
        for s in prontos.get(v.get('familia'), []):
            nome = DB.Element.Name.GetValue(s)
            if not v.get('tipo') or nome == v['tipo']:
                achado = s
                break
        if achado is None:
            faltas.append(u"%s não está no projeto" % v['familia'])
            continue
        origem, giro = v.get('origem', 'centro'), v.get('rotacao', 0)
        if origem not in ('centro', 'parede') or not isinstance(giro, (int, float)):
            faltas.append(u"%s está com a origem ou a rotação errada" % v['familia'])
            continue
        if not achado.IsActive:
            achado.Activate()
        out[chave] = (achado, origem, float(giro))
    return out, faltas
