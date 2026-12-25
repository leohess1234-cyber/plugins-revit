# -*- coding: utf-8 -*-
"""Selecione portas/janelas do mesmo alinhamento, clique em Concluir e depois onde a linha de cota deve passar. Repete até apertar ESC."""
import cotas_auto

cotas_auto.cmd_aberturas(globals().get("__shiftclick__", False))
