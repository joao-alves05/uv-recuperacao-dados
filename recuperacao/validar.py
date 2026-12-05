# -*- coding: utf-8 -*-
"""Fachada dos validadores do carving. O código mora em `recuperacao/validadores/` (um módulo por família); aqui só se
reexportam os nomes que o resto do programa e os testes usam. `VALIDADORES` é o próprio registro."""
from .validadores import FAMILIAS, REGISTRO                                                   # noqa: F401
from .validadores._base import (Janela, ZEROS, generico, res, riff, u16, u32, u64)             # noqa: F401
from .validadores.audio import _crc16_flac, _crc8_flac, _crc_ogg, flac, mp3, ogg                 # noqa: F401
from .validadores.compactado import gz, rar, sete_z, zip_                                       # noqa: F401
from .validadores.documento import ole2, pdf, rtf                                               # noqa: F401
from .validadores.email_banco import sqlite                                                     # noqa: F401
from .validadores.imagem import bmp, gif, jpg, png                                              # noqa: F401
from .validadores.raw import raf, tiff                                                          # noqa: F401
from .validadores.video import iso, mkv, ts                                                     # noqa: F401

VALIDADORES = REGISTRO
