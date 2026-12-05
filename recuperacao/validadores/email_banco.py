# -*- coding: utf-8 -*-
"""Validadores de e-mail e banco de dados: SQLite."""
from ._base import (res, u16, u32)
from ._registro import validador


# --- SQLite ------------------------------------------------------------------------------------------------------------
@validador('sqlite')
def sqlite(j, off, limite, a):
    h = j.ler(off, 100)
    if len(h) < 100 or h[:16] != b'SQLite format 3\x00':
        return None
    pagina = u16(h, 16, False)
    pagina = 65536 if pagina == 1 else pagina
    if pagina < 512 or pagina & (pagina - 1) or h[21:24] != b'\x40\x20\x20':
        return None
    paginas = u32(h, 28, False)
    if paginas == 0 or u32(h, 24, False) != u32(h, 92, False):
        return None                                     # tamanho em páginas não confiável: sem como saber o fim
    if u32(h, 56, False) not in (1, 2, 3) or not 1 <= u32(h, 44, False) <= 4:
        return None                                     # codificação do texto e formato do esquema fora do padrão
    total = paginas * pagina
    if total > a['tamanho_max']:
        return None
    primeira = j.ler(off + 100, 1)                      # a página do esquema é uma página de árvore (folha ou interna)
    if not primeira or primeira[0] not in (5, 13):
        return None
    if total > limite:
        return res(limite // pagina * pagina or pagina, 'parcial', 50)
    # confere o corpo por amostra: página inteira de zeros no meio do banco = trecho sobrescrito ou perdido
    passo = max(1, paginas // 64)
    for n in range(1, paginas, passo):
        if not any(j.ler(off + n * pagina, min(pagina, 4096))):
            return res(n * pagina, 'parcial', 40)
    return res(total, 'bom', 100)
