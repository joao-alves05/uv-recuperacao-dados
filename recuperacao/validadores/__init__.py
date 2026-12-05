# -*- coding: utf-8 -*-
"""Os validadores do carving, um módulo por família. Para acrescentar um tipo: validador novo no módulo da família
(`@validador('nome')`) e linha nova em `recuperacao/assinaturas/<familia>.json`.

A ordem de FAMILIAS é fixa: é a ordem em que as tabelas de assinaturas são lidas (e, num cabeçalho que dois tipos
dividem, como o RIFF de AVI e WAV, a ordem em que são tentados)."""
import importlib

from ._registro import REGISTRO

FAMILIAS = ('imagem', 'raw', 'video', 'audio', 'documento', 'compactado', 'email_banco', 'sistema', 'disco')

from . import _base, _ganchos  # noqa: E402,F401  (o _base registra riff e generico)

for _familia in FAMILIAS:
    importlib.import_module('.' + _familia, __name__)
