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


def aac_adts(quadros=15, semente=1, id_mpeg2=False, crc=False, canais=2):
    """ADTS LC, 44,1 kHz; os comprimentos variam de quadro em quadro, como num AAC real."""
    out, fins = b'', []
    for i in range(quadros):
        n = 180 + (i * 37) % 120
        cab = 7 + (2 if crc else 0)
        b1 = 0xF0 | (0x08 if id_mpeg2 else 0) | (0 if crc else 1)
        h = bytes([0xFF, b1, (1 << 6) | (4 << 2) | (canais >> 2), ((canais & 3) << 6) | (n >> 11),
                   (n >> 3) & 0xFF, ((n & 7) << 5) | 0x1F, 0xFC])
        out += h + aleatorio(n - 7, semente + i)
        fins.append(len(out))
    return out, fins


_NB = {0: 13, 1: 14, 2: 16, 3: 18, 4: 20, 5: 21, 6: 27, 7: 32, 8: 6, 15: 1}
_WB = {0: 18, 1: 24, 2: 33, 3: 37, 4: 41, 5: 47, 6: 51, 7: 59, 8: 61, 9: 6, 15: 1}      # tabelas escritas de novo, do padrão 3GPP


def amr(quadros=40, wb=False, semente=1):
    """Cabeçalho de arquivo e quadros de armazenamento (voz em vários modos, um SID e um "sem dados" de vez em quando)."""
    tabela, ciclo = (_WB, (2, 2, 4, 2, 9, 2, 15, 6)) if wb else (_NB, (7, 7, 6, 7, 8, 7, 15, 5))
    out, fins = (b'#!AMR-WB\n' if wb else b'#!AMR\n'), []
    for i in range(quadros):
        ft = ciclo[i % len(ciclo)]
        out += bytes([ft << 3 | 4]) + aleatorio(tabela[ft] - 1, semente + i)
        fins.append(len(out))
    return out, fins


def _pedaco(ident, corpo):
    return ident + struct.pack('>I', len(corpo)) + corpo + (bytes(1) if len(corpo) & 1 else b'')


def aiff(aifc=False, quadros=2000, semente=1):
    """FORM/AIFF (ou AIFC) com NAME de tamanho ímpar (enchimento), COMM e SSND. `fins` = fim de cada pedaço."""
    taxa = bytes.fromhex('400eac44000000000000')                               # 44100 Hz em 80 bits
    comm = struct.pack('>hIh', 2, quadros, 16) + taxa
    pedacos = []
    if aifc:
        pedacos.append(_pedaco(b'FVER', bytes.fromhex('a2805140')))
        comm += b'NONE' + bytes([14]) + b'not compressed' + bytes(1)
    pedacos += [_pedaco(b'NAME', b'abc'), _pedaco(b'COMM', comm),
                _pedaco(b'SSND', bytes(8) + aleatorio(quadros * 4, semente))]
    corpo = (b'AIFC' if aifc else b'AIFF') + b''.join(pedacos)
    fins, pos = [], 12
    for p in pedacos:
        pos += len(p)
        fins.append(pos)
    return b'FORM' + struct.pack('>I', len(corpo)) + corpo, fins


def midi(trilhas=3, formato=1, semente=1):
    """SMF com `trilhas` trilhas de notas, cada uma terminando no meta-evento de fim de trilha. `fins` = fim de cada trilha."""
    out, fins = b'MThd' + struct.pack('>IHHH', 6, formato, trilhas, 480), []
    for i in range(trilhas):
        ev = b''.join(bytes([0, 0x90, 40 + (semente + i + k) % 40, 100, 0x60, 0x80, 40 + (semente + i + k) % 40, 0])
                      for k in range(30 + 20 * i))
        corpo = ev + bytes.fromhex('00ff2f00')
        out += b'MTrk' + struct.pack('>I', len(corpo)) + corpo
        fins.append(len(out))
    return out, fins
