# -*- coding: utf-8 -*-
"""Amostras sintéticas da família compactado (TAR, BZ2, XZ, CAB e subtipos de ZIP), montadas em Python."""
import bz2
import io
import lzma
import struct
import tarfile

import amostras as A


# --- TAR ---------------------------------------------------------------------------------------------------------
def tar(formato=tarfile.USTAR_FORMAT, tamanhos=(10, 700, 5000, 0, 1300), semente=3):
    """(arquivo sem o enchimento de zeros do tarfile, onde acaba a última entrada). O arquivo termina nos 2 blocos zerados."""
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w', format=formato) as t:
        for i, n in enumerate(tamanhos):
            info = tarfile.TarInfo('pasta/arquivo%d.bin' % i)
            info.size, info.mtime = n, 1700000000
            t.addfile(info, io.BytesIO(A.aleatorio(n, semente + i)))
        fim = t.offset
    return b.getvalue()[:fim + 1024], fim


# --- BZ2 -------------------------------------------------------------------------------------------------------
def conteudo(n=350000, semente=9):
    """Texto repetido com trechos aleatórios (comprime pela metade e dá vários blocos no nível 1)."""
    return b''.join(b'linha %d de texto com algum conteudo repetido. ' % i + A.aleatorio(40, semente + i) for i in range(n // 90))


def bz2_(dados=None, nivel=1):
    return bz2.compress(conteudo() if dados is None else dados, nivel)


# --- XZ --------------------------------------------------------------------------------------------------------
def xz(dados=None, check=lzma.CHECK_CRC64):
    """Fluxo xz com um bloco (o lzma do Python não divide em vários; fluxos colados cobrem esse caso)."""
    dados = conteudo() if dados is None else dados
    return lzma.compress(dados, format=lzma.FORMAT_XZ, check=check, preset=1)


# --- CAB -------------------------------------------------------------------------------------------------------
def cab(arquivos=(('a.txt', 3000), ('dir/b.bin', 70000)), reserva=False, semente=17):
    """Cabinet com uma pasta sem compressão (blocos de até 32768 bytes) e os arquivos listados."""
    dados = b''.join(A.aleatorio(n, semente + i) for i, (_, n) in enumerate(arquivos))
    blocos = [dados[i:i + 32768] for i in range(0, len(dados), 32768)]
    lista, inicio = b'', 0
    for nome, n in arquivos:
        lista += struct.pack('<IIHHHH', n, inicio, 0, (41 << 9) | (5 << 5) | 17, 0x5000, 0x20) + nome.encode() + b'\x00'
        inicio += n
    extra = struct.pack('<HBB', 4, 2, 0) + bytes(4) if reserva else b''
    cb_pasta = 2 if reserva else 0
    coff = 36 + len(extra) + 8 + cb_pasta
    coff_dados = coff + len(lista)
    pasta = struct.pack('<IHH', coff_dados, len(blocos), 0) + bytes(cb_pasta)
    corpo = b''.join(struct.pack('<IHH', 0, len(b), len(b)) + b for b in blocos)
    tam = coff_dados + len(corpo)
    cabecalho = struct.pack('<4sIIIIIBBHHHHH', b'MSCF', 0, tam, 0, coff, 0, 3, 1, 1, len(arquivos), 4 if reserva else 0, 1234, 0)
    return cabecalho + extra + pasta + lista + corpo


# --- subtipos de ZIP ---------------------------------------------------------------------------------------------
def zip_com(nomes, mimetype=None, semente=23):
    """ZIP com as entradas `nomes` (conteúdo aleatório de ~1500 bytes cada; o `[Content_Types].xml` é texto pequeno).
    Com `mimetype`, a primeira entrada é o `mimetype` armazenado sem compressão, como nos formatos OpenDocument."""
    import zipfile
    entradas = [(n, b'<Types/>' if n == '[Content_Types].xml' else A.aleatorio(1500, semente + i)) for i, n in enumerate(nomes)]
    if mimetype is not None:
        return A._zip([('mimetype', mimetype)] + entradas, comp=zipfile.ZIP_STORED)
    return A._zip(entradas)


OOXML = {'XLSB': ['[Content_Types].xml', 'xl/workbook.bin', 'xl/worksheets/sheet1.bin', 'docProps/app.xml'],
         'VSDX': ['[Content_Types].xml', 'visio/document.xml', 'visio/pages/page1.xml', 'docProps/app.xml'],
         'XPS': ['[Content_Types].xml', 'FixedDocumentSequence.fdseq', 'Documents/1/Pages/1.fpage', 'Documents/1/1.fdoc']}
