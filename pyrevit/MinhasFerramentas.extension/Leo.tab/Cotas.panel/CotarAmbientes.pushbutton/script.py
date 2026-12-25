# -*- coding: utf-8 -*-
"""Cota cada ambiente de acabamento a acabamento, na horizontal e na vertical. Sem seleção, oferece cotar todos os ambientes da planta."""
import cotas_auto

cotas_auto.cmd_ambientes(globals().get("__shiftclick__", False))
