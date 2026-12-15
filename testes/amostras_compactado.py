# -*- coding: utf-8 -*-
"""Amostras sintéticas da família compactado (TAR, BZ2, XZ, CAB e subtipos de ZIP), montadas em Python."""
import bz2
import io
import lzma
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
