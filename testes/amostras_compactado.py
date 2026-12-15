# -*- coding: utf-8 -*-
"""Amostras sintéticas da família compactado (TAR, BZ2, XZ, CAB e subtipos de ZIP), montadas em Python."""
import io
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
