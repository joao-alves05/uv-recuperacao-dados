# -*- coding: utf-8 -*-
"""Amostras sintéticas da família audio (nenhum arquivo real). Cada função devolve (bytes, fins): `fins` são os offsets,
dentro dos bytes, onde termina cada quadro/trilha/pedaço inteiro, para os testes calcularem o corte esperado."""
import struct

import auxiliar  # noqa: F401  (põe a raiz do repo no sys.path)
from amostras import aleatorio
from recuperacao.validadores.audio import _quadro_mpeg


def mp3_sem_id3(quadros=20, tag=False, semente=1, cab=b'\xff\xfb\x90\x00'):
    """Quadros MPEG-1 camada III, 128 kbps, 44,1 kHz; o bit de padding alterna (417 e 418 bytes em MPEG-1), como num MP3 real."""
    out, fins = b'', []
    for i in range(quadros):
        pad = 1 if i % 3 == 2 else 0
        h = bytes([cab[0], cab[1], cab[2] | pad << 1, cab[3]])
        out += h + aleatorio(_quadro_mpeg(h) - 4, semente + i)
        fins.append(len(out))
    if tag:
        out += b'TAG' + aleatorio(125, semente + 999)
    return out, fins
