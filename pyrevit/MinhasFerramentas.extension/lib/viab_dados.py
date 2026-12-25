# -*- coding: utf-8 -*-
"""Dados do estudo guardados dentro do modelo do Revit.

O botão Massa de Estudo guarda no bloco do térreo o que ele usou: dados do lote,
coeficiente, contorno e qual lado é a frente. Os outros dois botões leem dali, então
não precisam procurar o arquivo .json nem adivinhar a frente. As vistas criadas pelos
botões também levam uma etiqueta, e continuam sendo achadas se alguém mudar o nome.

Fica num armazenamento interno do Revit (ExtensibleStorage): não aparece nas
propriedades e vai junto com o arquivo.
"""
from __future__ import division, print_function

import json

import clr  # noqa: F401
import System

from pyrevit import DB

ES = DB.ExtensibleStorage
GUID = System.Guid("b4d2a0c6-5e1f-4b39-8f0a-3c7e9d162f58")

PLANTA_ESQUEMATICA = 'planta esquematica'
PLANTA_TIPO = 'pavimento tipo planta'
VISTA_3D = 'pavimento tipo 3d'


def _esquema():
    s = ES.Schema.Lookup(GUID)
    if s is None:
        b = ES.SchemaBuilder(GUID)
        b.SetSchemaName("ViabDados")
        b.SetReadAccessLevel(ES.AccessLevel.Public)
        b.SetWriteAccessLevel(ES.AccessLevel.Public)
        b.AddSimpleField("json", clr.GetClrType(System.String))
        s = b.Finish()
    return s


def guardar(e, dados):
    """Guarda um dict no elemento. Chamar dentro de uma transação."""
    s = _esquema()
    ent = ES.Entity(s)
    # ensure_ascii=False: sem isso o json do IronPython quebra com letra acentuada
    ent.Set[System.String](s.GetField("json"), json.dumps(dados, ensure_ascii=False))
    e.SetEntity(ent)


def ler(e):
    """Dict guardado no elemento, ou None."""
    s = ES.Schema.Lookup(GUID)
    if s is None:
        return None
    try:
        ent = e.GetEntity(s)
        if not ent.IsValid():
            return None
        d = json.loads(ent.Get[System.String](s.GetField("json")))
    except Exception:
        return None
    return d if isinstance(d, dict) else None


def marcar_vista(v, qual):
    guardar(v, {'vista': qual})


def e_vista(v, qual, nome):
    """True se a vista foi criada pelo botão: pela etiqueta ou, nas antigas, pelo nome."""
    d = ler(v)
    if d is not None and d.get('vista'):
        return d['vista'] == qual
    return v.Name.startswith(nome)
