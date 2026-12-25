# -*- coding: utf-8 -*-
"""Parede cebola, pisos, forros e tabelas de quantitativo: parte que conversa com o Revit.

Modela a lista que o viab_acabamento.py calculou. Cada camada é uma parede separada,
e a que tem porta ou janela é unida (Unir geometria) com o osso, pra ser cortada junto.

Os elementos levam o ambiente nos Comentários ("304 - Banho") e os tipos levam
"Viabilidade" nos Comentários de tipo: é por aí que as tabelas filtram.
"""
from __future__ import division, print_function

import math

from System.Collections.Generic import List

from pyrevit import DB, script

import viab_acabamento as acab
from viab_massa_revit import FT, _br
from viab_planta_revit import m2ft

BIP = DB.BuiltInParameter
FAMILIA = u"Viabilidade"        # comentário dos tipos criados aqui
PINTURAS = ('pintura', 'pintura_comum', 'pintura_ext', 'pintura_forro', 'pintura_teto')

# chave: (cor na vista sombreada, cor no corte, cor do piso na planta)
CORES = {
    'reboco': ((214, 210, 200), (196, 192, 182), None),
    'emboco': ((196, 190, 178), (176, 168, 152), None),
    'reboco_ext': ((206, 202, 194), (186, 182, 172), None),
    'pintura': ((250, 249, 244), (250, 249, 244), None),
    'pintura_comum': ((238, 240, 242), (238, 240, 242), None),
    'pintura_ext': ((232, 226, 214), (232, 226, 214), None),
    'ceramica_banho': ((205, 226, 238), (96, 158, 196), None),
    'ceramica_cozinha': ((222, 232, 236), (96, 158, 196), None),
    'rodape': ((255, 255, 255), (180, 180, 180), None),
    'contrapiso': ((170, 168, 162), (170, 168, 162), None),
    'contrapiso_molhado': ((160, 160, 158), (160, 160, 158), None),
    'imper': ((60, 64, 70), (60, 64, 70), None),
    'piso_seco': ((222, 200, 164), (190, 164, 124), None),
    'piso_cozinha': ((206, 220, 228), (120, 160, 184), (228, 240, 247)),
    'piso_banho': ((190, 216, 230), (120, 160, 184), (214, 233, 244)),
    'piso_varanda': ((204, 212, 204), (130, 150, 130), (227, 240, 224)),
    'piso_comum': ((216, 216, 218), (150, 150, 154), None),
    'piso_escada': ((200, 200, 200), (150, 150, 150), None),
    'forro': ((246, 246, 246), (200, 200, 200), None),
    'pintura_forro': ((255, 255, 255), (255, 255, 255), None),
    'pintura_teto': ((255, 255, 255), (255, 255, 255), None),
}


def cm(v):
    """1,5 cm; 7 cm; 3,7 cm."""
    t = (u"%.2f" % (v * 100)).rstrip("0").rstrip(".").replace(".", ",")
    return t + u" cm"


def nome_tipo(chave, esp):
    n = u"Viab - " + acab.TIPOS[chave][0]
    return n if chave in PINTURAS else u"%s %s" % (n, cm(esp))


def _tipo(m, chave, esp, classe):
    """Tipo do Revit pra essa camada, com cache. None se o modelo não tem nenhum tipo que sirva de base."""
    if (chave, esp) not in m.tipos_acab:
        mat = m.material(u"Viab - " + acab.TIPOS[chave][0], *CORES[chave])
        fun = DB.MaterialFunctionAssignment
        funcao, serve = fun.Finish2 if hasattr(fun, 'Finish2') else fun.Finish1, lambda t: t.Kind == DB.WallKind.Basic
        if classe is DB.FloorType:
            serve = lambda t: not t.IsFoundationSlab
        elif classe is DB.CeilingType:
            cat = DB.ElementId(DB.BuiltInCategory.OST_Ceilings)
            serve = lambda t: t.Category is not None and t.Category.Id == cat and t.GetCompoundStructure() is not None
        nome = nome_tipo(chave, esp)
        if chave == 'rodape':
            nome = u"Viab - Rodapé %s" % cm(m.cfg['acab']['rodape_alt'])
        t = m._tipo_camada(classe, nome, esp, mat, funcao, serve)
        p = m.doc.GetElement(t).get_Parameter(BIP.ALL_MODEL_TYPE_COMMENTS) if t is not None else None
        if p is not None and not p.IsReadOnly:
            p.Set(FAMILIA)
        m.tipos_acab[(chave, esp)] = t
    return m.tipos_acab[(chave, esp)]


def rotulo(m, reg):
    """Texto dos Comentários: "304 - Banho"."""
    if reg['amb'] is None:
        return u"Fachada"
    a = reg['amb']
    if not a['num']:
        return u"Área comum - %s" % a['nome']
    return u"%d%02d - %s" % (m.predio['num_tipo'], a['num'], a['nome'])


def _desligar(e, bip):
    p = e.get_Parameter(bip)
    if p is not None and not p.IsReadOnly:
        p.Set(0)


def camadas(m):
    """Reboco, cerâmica, pintura e rodapé, cada um como uma parede."""
    m.tipos_acab = {}
    for x in m.pav.acab.camadas:
        t = _tipo(m, x['tipo'], x['esp'], DB.WallType)
        e = DB.Wall.Create(m.doc, DB.Line.CreateBound(m.xyz(x['p']), m.xyz(x['q'])), t, m.n0.Id, m2ft(x['z1'] - x['z0']),
                           m2ft(x['z0']), False, False)
        DB.WallUtils.DisallowWallJoinAtEnd(e, 0)
        DB.WallUtils.DisallowWallJoinAtEnd(e, 1)
        if x['tipo'] == 'rodape':
            _desligar(e, BIP.WALL_ATTR_ROOM_BOUNDING)
        x['e'] = m.marcar(e, u"rodapés" if x['tipo'] == 'rodape' else u"camadas de parede", rotulo(m, x['reg']))
    m.doc.Regenerate()
    for x in m.pav.acab.camadas:
        for k in sorted(set(m.pav.vaos[v]['parede'] for v in x['vaos'])):
            try:
                if not DB.JoinGeometryUtils.AreElementsJoined(m.doc, m.w[k], x['e']):
                    DB.JoinGeometryUtils.JoinGeometry(m.doc, m.w[k], x['e'])
            except Exception:
                pass                                # o acertar_vaos resolve
    m.doc.Regenerate()


def acertar_vaos(m):
    """Confere se a porta e a janela cortaram a camada. Se a união não pegou, abre o vão direto nela."""
    def erradas():
        return [x for x in m.pav.acab.camadas if x['vaos'] and
                abs(x['e'].get_Parameter(BIP.HOST_AREA_COMPUTED).AsDouble() * FT * FT - x['area']) > 0.02]
    ruins = erradas()
    for x in ruins:
        for k in sorted(set(m.pav.vaos[v]['parede'] for v in x['vaos'])):
            try:
                if not DB.JoinGeometryUtils.AreElementsJoined(m.doc, m.w[k], x['e']):
                    DB.JoinGeometryUtils.JoinGeometry(m.doc, m.w[k], x['e'])
            except Exception:
                pass
    if ruins:
        m.doc.Regenerate()
        ruins = erradas()
    falhou = 0
    for x in ruins:
        dx, dy = x['q'][0] - x['p'][0], x['q'][1] - x['p'][1]
        L = math.hypot(dx, dy)
        falta = x['e'].get_Parameter(BIP.HOST_AREA_COMPUTED).AsDouble() * FT * FT - x['area']
        if falta < 0:
            continue
        for k in x['vaos']:
            v = m.pav.vaos[k]
            t = ((v['c'][0] - x['p'][0]) * dx + (v['c'][1] - x['p'][1]) * dy) / L
            t0, t1 = max(0.0, t - v['larg'] / 2.0), min(L, t + v['larg'] / 2.0)
            z0, z1 = max(x['z0'], v['peit']), min(x['z1'], v['peit'] + v['alt'])
            if t1 - t0 < 0.01 or z1 - z0 < 0.01:
                continue
            a, b = [(x['p'][0] + dx / L * s, x['p'][1] + dy / L * s) for s in (t0, t1)]
            try:
                e = m.doc.Create.NewOpening(x['e'], m.xyz(a, z0), m.xyz(b, z1))
            except Exception:                       # um vão ruim não pode desfazer o pavimento inteiro
                falhou += 1
                continue
            m.marcar(e, u"vãos abertos direto na camada", rotulo(m, x['reg']))
    if falhou:
        m.notas.append(u"%d vão(s) não foram abertos no reboco ou na pintura. Confere a área dessas camadas no quantitativo."
                       % falhou)
    if ruins:
        m.doc.Regenerate()


def _lacos(m, contornos):
    from viab_tipo_revit import _curvas, _limpo
    r = List[DB.CurveLoop]()
    for c in contornos:
        r.Add(_curvas([m.xyz(p) for p in _limpo(c)]))
    return r


def pisos(m):
    for x in m.pav.acab.pisos:
        t = _tipo(m, x['tipo'], x['esp'], DB.FloorType)
        e = DB.Floor.Create(m.doc, _lacos(m, [x['pol']]), t, m.n0.Id)
        e.get_Parameter(BIP.FLOOR_HEIGHTABOVELEVEL_PARAM).Set(m2ft(x['topo']))
        x['e'] = m.marcar(e, u"pisos e contrapisos", rotulo(m, x['reg']))


def forros(m):
    ac = m.pav.acab
    if [1 for x in ac.forros if _tipo(m, x['tipo'], x['esp'], DB.CeilingType) is None]:
        ac.forros = []
        m.notas.append(u"O modelo não tem nenhum tipo de forro composto pra copiar, então o pavimento ficou sem forro e sem ele no "
                       u"quantitativo. Carrega um tipo de forro e roda de novo.")
    for x in ac.forros:
        t = _tipo(m, x['tipo'], x['esp'], DB.CeilingType)
        e = DB.Ceiling.Create(m.doc, _lacos(m, [x['pol']]), t, m.n0.Id)
        e.get_Parameter(BIP.CEILING_HEIGHTABOVELEVEL_PARAM).Set(m2ft(x['base']))
        x['e'] = m.marcar(e, u"forros", rotulo(m, x['reg']))


def medir(m):
    """Área (ou comprimento) de cada peça no Revit."""
    for x in m.pav.acab.pecas():
        bip = BIP.CURVE_ELEM_LENGTH if x['tipo'] == 'rodape' else BIP.HOST_AREA_COMPUTED
        p = x['e'].get_Parameter(bip)
        x['revit'] = p.AsDouble() * (FT if x['tipo'] == 'rodape' else FT * FT) if p is not None else 0.0


# -------------------------------------------------------------------
# Tabelas do Revit
# -------------------------------------------------------------------

COMENT, TIPO, AREA, COMP = (BIP.ALL_MODEL_INSTANCE_COMMENTS, BIP.ELEM_TYPE_PARAM, BIP.HOST_AREA_COMPUTED, BIP.CURVE_ELEM_LENGTH)
PAREDE, PISO, FORRO = (DB.BuiltInCategory.OST_Walls, DB.BuiltInCategory.OST_Floors, DB.BuiltInCategory.OST_Ceilings)
# (nome, categoria, por ambiente?, campos de soma)
TABELAS = (
    (u"Viab - Quantitativo de paredes", PAREDE, False, ((COMP, u"Comprimento"), (AREA, u"Área"))),
    (u"Viab - Quantitativo de pisos", PISO, False, ((AREA, u"Área"),)),
    (u"Viab - Quantitativo de forros", FORRO, False, ((AREA, u"Área"),)),
    (u"Viab - Paredes por ambiente", PAREDE, True, ((COMP, u"Comprimento"), (AREA, u"Área"))),
    (u"Viab - Pisos por ambiente", PISO, True, ((AREA, u"Área"),)),
)


def _campo(d, bip, titulo=None, oculto=False):
    alvo = DB.ElementId(bip)
    for f in d.GetSchedulableFields():
        if f.ParameterId == alvo:
            c = d.AddField(f)
            if titulo:
                c.ColumnHeading = titulo
            c.IsHidden = oculto
            return c
    raise ValueError(u"o Revit não tem o campo %s nessa tabela" % (titulo or bip))


def _sem_estrutura(d, marca):
    """Tira osso e laje da tabela por ambiente: eles não são de um ambiente só."""
    alvo = DB.ElementId(COMENT)
    campos = [d.GetField(i) for i in d.GetFieldOrder()]
    campo = [c for c in campos if c.ParameterId == alvo]
    if not campo or [1 for f in d.GetFilters() if f.FieldId == campo[0].FieldId]:
        return
    d.AddFilter(DB.ScheduleFilter(campo[0].FieldId, DB.ScheduleFilterType.NotEqual, marca))


def tabelas(m):
    """Cria as tabelas que ainda não existem. As que já existem se atualizam sozinhas."""
    from viab_tipo_revit import MARCA
    prontas = dict((v.Name, v) for v in DB.FilteredElementCollector(m.doc).OfClass(DB.ViewSchedule))
    m.tabelas = []
    for nome, cat, por_amb, somas in TABELAS:
        m.tabelas.append(nome)
        if nome in prontas:
            if por_amb:
                _sem_estrutura(prontas[nome].Definition, MARCA)
            continue
        v = DB.ViewSchedule.CreateSchedule(m.doc, DB.ElementId(cat))
        v.Name = nome
        d = v.Definition
        grupos = ([_campo(d, COMENT, u"Ambiente")] if por_amb else []) + [_campo(d, TIPO, u"Material")]
        for bip, titulo in somas:
            c = _campo(d, bip, titulo)
            if c.CanTotal():
                c.DisplayType = DB.ScheduleFieldDisplayType.Totals
        filtro = _campo(d, BIP.ALL_MODEL_TYPE_COMMENTS, None, True)
        d.AddFilter(DB.ScheduleFilter(filtro.FieldId, DB.ScheduleFilterType.Equal, FAMILIA))
        if por_amb:
            _sem_estrutura(d, MARCA)
        for c in grupos:
            d.AddSortGroupField(DB.ScheduleSortGroupField(c.FieldId))
        d.IsItemized = False


# -------------------------------------------------------------------
# Quadro na janela de saída
# -------------------------------------------------------------------

def conferencia(m):
    """[(chave, script, Revit)] do que não bateu (mais de 1% e de 0,3)."""
    ac = m.pav.acab
    s = ac.somar()
    r = {}
    for x in ac.pecas():
        r[x['tipo']] = r.get(x['tipo'], 0.0) + x['revit']
    m.total_revit = r
    return [(k, s[k], r[k]) for k in acab.ORDEM if k in s and abs(s[k] - r[k]) > max(0.3, 0.01 * s[k])]


def quadro(m):
    out = script.get_output()
    ac, a = m.pav.acab, m.cfg['acab']
    n = m.predio.get('n_tipos') or 1
    ruins = conferencia(m)
    out.print_md(u"### Quantitativo aproximado")
    linhas = []
    for k in acab.ORDEM:
        if k not in m.total_revit:
            continue
        nome, grupo, un = acab.TIPOS[k]
        v = m.total_revit[k]
        linhas.append([grupo, nome, _br(v, 1), _br(v * n, 1), un])
    e = ac.extras
    linhas.append([u"Pisos", u"Impermeabilização subindo na parede do banheiro", _br(e['imper_parede'], 1), _br(e['imper_parede'] * n, 1), u"m²"])
    linhas.append([u"Vãos", u"Soleiras (%d)" % e['soleiras'], _br(e['soleiras_m'], 1), _br(e['soleiras_m'] * n, 1), u"m"])
    linhas.append([u"Vãos", u"Peitoris (%d)" % e['peitoris'], _br(e['peitoris_m'], 1), _br(e['peitoris_m'] * n, 1), u"m"])
    out.print_table(linhas, columns=[u"Grupo", u"Item", u"1 pavimento", u"%d pavimentos tipo" % n, u"Un."])
    out.print_md(u"Já descontando portas e janelas. Não entram: perdas, requadro dos vãos, estrutura, térreo, 2º pavimento, ático e "
                 u"garagem. Soleiras, peitoris e a subida da impermeabilização são só conta, não foram modelados.")
    if ruins:
        out.print_md(u"**Conferir:** o Revit não bateu com a conta do script em:")
        for k, s, r in ruins:
            out.print_md(u"- %s: script %s, Revit %s %s" % (acab.TIPOS[k][0], _br(s, 1), _br(r, 1), acab.TIPOS[k][2]))
    else:
        out.print_md(u"Conferência: todos os itens no Revit batem com a conta do script (diferença menor que 1%).")
    # por apartamento
    linhas = []
    juntos = ((u"Pintura", ('pintura',)), (u"Cerâmica de parede", ('ceramica_banho', 'ceramica_cozinha')), (u"Piso seco", ('piso_seco',)),
              (u"Piso molhado", ('piso_cozinha', 'piso_banho', 'piso_varanda')), (u"Forro", ('forro',)))
    for i, (ap, o, g) in enumerate(m.pav.prontos):
        s = {}
        for x in ac.pecas():
            if x['reg']['apto'] == i:
                s[x['tipo']] = s.get(x['tipo'], 0.0) + x['revit']
        linhas.append([u"%d%02d" % (m.predio['num_tipo'], i + 1), ap.dados['nome_tipo']] +
                      [_br(sum(s.get(k, 0.0) for k in ks), 1) for _, ks in juntos])
    out.print_table(linhas, columns=[u"Apto", u"Tipo"] + [t + u" (m²)" for t, _ in juntos])
    out.print_md(u"Tabelas prontas no Navegador de projeto: " + u", ".join(u"**%s**" % t for t in m.tabelas) + u".")
    out.print_md(u"**Adotado nos acabamentos:** pé-direito de %s m (banheiro %s m), reboco de %s por dentro e %s na fachada, "
                 u"cerâmica de %s, contrapiso de %s, piso de %s, rodapé de %s, desnível de %s no banheiro e na varanda%s. "
                 u"Cerâmica do piso ao teto no banheiro%s."
                 % (_br(a['pe_direito']), _br(a['pe_direito_banho']), cm(a['reboco_int']), cm(a['reboco_ext']), cm(a['ceramica']),
                    cm(a['contrapiso']), cm(a['piso']), cm(a['rodape_alt']), cm(a['desnivel']),
                    u" e piso frio até %s m da parede da cozinha" % _br(a['faixa_cozinha']) if a.get('cozinha', True) else u"",
                    u" e na parede da bancada da cozinha" if a.get('cozinha', True) else u""))
