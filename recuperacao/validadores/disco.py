# -*- coding: utf-8 -*-
"""Validadores de imagem de disco: ISO9660, VHD, VHDX, VDI, VMDK (sparse), QCOW2 e WIM."""
import array
import sys
import uuid

from ._base import res, u16, u32, u64
from ._registro import validador


def _tabela(codigo, tam, dados, n, big=False):
    t = array.array(codigo)
    t.frombytes(dados[:min(len(dados), n * tam) // tam * tam])
    if (sys.byteorder == 'big') != big:
        t.byteswap()
    return t


def _tabela_u32(dados, n, big=False):
    return _tabela('I', 4, dados, n, big)


def _tabela_u64(dados, n, big=False):
    return _tabela('Q', 8, dados, n, big)


FATIA = 1 << 20                   # tabelas grandes são lidas e percorridas em fatias deste tamanho (pico de memória baixo)


def _fatias(j, pos, nbytes):
    """Os nbytes a partir de pos, em fatias de 1 MiB, sem passar pelo cache da Janela. Para na primeira fatia curta."""
    for ini in range(0, nbytes, FATIA):
        n = min(FATIA, nbytes - ini)
        b = j.ler(pos + ini, n, cache=False)
        if b:
            yield b
        if len(b) < n:
            return


def _parcial(ok, limite, extra):
    """Parcial só até o fim da última estrutura conferida que cabe na mídia, nunca o resto da mídia."""
    return res(max(1, min(ok, limite)), 'parcial', 40, **extra)


# --- ISO9660 ---------------------------------------------------------------------------------------------------------
@validador('iso9660')
def iso9660(j, off, limite, a):
    """ISO9660: o PVD fica em 0x8000 ("\\x01CD001\\x01"), com campos duplos (LE/BE) que se repetem, o registro do diretório
    raiz coerente e, depois dele, os descritores até o terminador (tipo 255). O tamanho é volume space size x block size.
    A assinatura está no offset 32768: `off` é o início do arquivo, a 32768 bytes antes do PVD."""
    pvd = j.ler(off + 32768, 2048)
    if len(pvd) < 2048 or pvd[:7] != b'\x01CD001\x01' or pvd[8] != 0:
        return None
    vss, bs = u32(pvd, 80), u16(pvd, 128)
    if vss != u32(pvd, 84, False) or bs != u16(pvd, 130, False) or bs not in (512, 1024, 2048, 4096):
        return None
    raiz = pvd[156:190]
    if raiz[0] != 34 or raiz[32] != 1 or raiz[33] != 0 or not raiz[25] & 2 or u32(raiz, 2) != u32(raiz, 6, False) \
            or u32(raiz, 2) >= vss:
        return None
    tam = vss * bs
    if tam < 32768 + 2 * 2048 or tam > a['tamanho_max']:
        return None
    terminador, cortado = False, False
    for k in range(1, 40):
        pos = 32768 + 2048 * k
        d = j.ler(off + pos, 7) if pos + 7 <= limite else b''
        if len(d) < 7:
            cortado = True
            break
        if d[1:6] != b'CD001' or d[6] != 1 or d[0] not in (0, 1, 2, 3, 255):
            return None
        if d[0] == 255:
            terminador = True
            break
    if not terminador and not cortado:
        return None
    if tam > limite or cortado:
        return res(min(tam, limite), 'parcial', 40, tipo='ISO', extensao='iso', grupo='outro')
    return res(tam, 'bom', 100, tipo='ISO', extensao='iso', grupo='outro')


# --- VHD (dinâmico) ----------------------------------------------------------------------------------------------------
def _soma_complemento(b, pos_ck):
    s = sum(b[:pos_ck]) + sum(b[pos_ck + 4:])
    return ~s & 0xFFFFFFFF


@validador('vhd')
def vhd(j, off, limite, a):
    """VHD dinâmico/diferencial: cópia do rodapé "conectix" no começo (checksum de complemento de 1), cabeçalho "cxsparse"
    em data offset, e a BAT (tabela de alocação). O fim é o maior bloco alocado (bitmap + dados) e o rodapé final.
    VHD fixo não tem cópia do rodapé no início (só no fim): não dá para achar o começo pela assinatura."""
    f = j.ler(off, 512)
    if len(f) < 512 or f[:8] != b'conectix' or u32(f, 12, False) >> 16 != 1 or u32(f, 60, False) not in (3, 4) \
            or u32(f, 64, False) != _soma_complemento(f, 64):
        return None
    dados_off = u64(f, 16, False)
    if not 512 <= dados_off <= 1 << 20 or dados_off % 512:
        return None
    h = j.ler(off + dados_off, 1024)
    if len(h) < 1024:
        return res(min(limite, dados_off + len(h)), 'parcial', 30, tipo='VHD', extensao='vhd', grupo='outro') \
            if len(h) >= 8 and h[:8] == b'cxsparse' else None
    if h[:8] != b'cxsparse' or u32(h, 36, False) != _soma_complemento(h, 36) or u32(h, 24, False) >> 16 != 1:
        return None
    tab, n, bloco = u64(h, 16, False), u32(h, 28, False), u32(h, 32, False)
    if not 1 <= n <= 1 << 21 or tab % 512 or tab < dados_off + 1024 or bloco < 4096 or bloco & (bloco - 1) \
            or bloco > 1 << 30 or tab > a['tamanho_max']:
        return None
    bitmap = -(-((bloco // 512 + 7) // 8) // 512) * 512
    bat_bytes = -(-n * 4 // 512) * 512
    fim = tab + bat_bytes
    if fim + 512 > limite:
        return res(limite, 'parcial', 40, tipo='VHD', extensao='vhd', grupo='outro')
    for v in _tabela_u32(j.ler(off + tab, n * 4), n, True):         # setor onde o bloco começa (big-endian)
        if v != 0xFFFFFFFF:
            if v * 512 < tab + bat_bytes:
                return None
            fim = max(fim, v * 512 + bitmap + bloco)
    if fim + 512 > limite:
        return res(limite, 'parcial', 40, tipo='VHD', extensao='vhd', grupo='outro')
    r = j.ler(off + fim, 512)
    if r[:8] != b'conectix' or len(r) < 512 or u32(r, 64, False) != _soma_complemento(r, 64):
        return res(fim, 'parcial', 40, tipo='VHD', extensao='vhd', grupo='outro')
    return res(fim + 512, 'bom', 100, tipo='VHD', extensao='vhd', grupo='outro')


# --- VHDX ------------------------------------------------------------------------------------------------------------
def _crc32c_tabela():
    t = []
    for i in range(256):
        c = i
        for _ in range(8):
            c = (c >> 1) ^ 0x82F63B78 if c & 1 else c >> 1
        t.append(c)
    return t


_CRC32C = _crc32c_tabela()


def _crc32c(dados):
    c = 0xFFFFFFFF
    for b in dados:
        c = _CRC32C[(c ^ b) & 0xFF] ^ (c >> 8)
    return c ^ 0xFFFFFFFF


_GUID_BAT = uuid.UUID('2DC27766-F623-4200-9D64-115E9BFD4A08').bytes_le
_GUID_METADADOS = uuid.UUID('8B7CA206-4790-4B9A-B8FE-575F050F886E').bytes_le
_GUID_PARAMETROS = uuid.UUID('CAA16737-FA36-4D43-B3B6-33F0AA44E76B').bytes_le


def _vhdx_cabecalho_ok(j, off, pos):
    c = j.ler(off + pos, 4096)
    if len(c) < 4096 or c[:4] != b'head' or u16(c, 66) != 1:
        return None
    if u32(c, 4) != _crc32c(c[:4] + bytes(4) + c[8:]):
        return None
    return c


@validador('vhdx')
def vhdx(j, off, limite, a):
    """VHDX: "vhdxfile" + os dois cabeçalhos "head" (CRC-32C) em 64 KiB e 128 KiB e a tabela de regiões "regi" (CRC-32C)
    em 192 KiB. O fim é o maior entre o fim das regiões, o do log e o dos blocos de dados que a BAT aponta (estados
    presentes) com o tamanho de bloco da tabela de metadados. Em disco diferencial os blocos de bitmap (1 MiB) entram na
    mesma conta, por isso a pontuação cai a 80."""
    if j.ler(off, 8) != b'vhdxfile':
        return None
    cabs = [c for c in (_vhdx_cabecalho_ok(j, off, 65536), _vhdx_cabecalho_ok(j, off, 131072)) if c]
    if not cabs:
        return None
    cab = max(cabs, key=lambda c: u64(c, 8))
    reg = j.ler(off + 196608, 65536)
    if len(reg) < 65536 or reg[:4] != b'regi' or u32(reg, 4) != _crc32c(reg[:4] + bytes(4) + reg[8:]):
        return None
    n = u32(reg, 8)
    if not 1 <= n <= 2047:
        return None
    fim, bat, meta = 262144, None, None
    for k in range(n):
        e = reg[16 + 32 * k:48 + 32 * k]
        g, o, ln = e[:16], u64(e, 16), u32(e, 24)
        if o % 1048576 or o < 262144 or ln % 1048576 or o + ln > a['tamanho_max']:
            return None
        fim = max(fim, o + ln)
        if g == _GUID_BAT:
            bat = (o, ln)
        elif g == _GUID_METADADOS:
            meta = (o, ln)
    if not bat or not meta:
        return None
    log_ln, log_off = u32(cab, 68), u64(cab, 72)
    if log_ln:
        if log_off % 1048576 or log_off < 262144 or log_off + log_ln > a['tamanho_max']:
            return None
        fim = max(fim, log_off + log_ln)
    extra = {'tipo': 'VHDX', 'extensao': 'vhdx', 'grupo': 'outro'}
    ok = 262144                                   # cabeçalhos e tabela de regiões (CRC conferido) cabem na mídia
    if fim > limite:
        return _parcial(ok, limite, extra)
    m = j.ler(off + meta[0], 65536)
    if len(m) < 64 or m[:8] != b'metadata':
        return None
    ok = max(ok, meta[0] + len(m))
    bloco, pai = None, False
    for k in range(min(u16(m, 10), 2047)):
        e = m[32 + 32 * k:64 + 32 * k]
        if len(e) == 32 and e[:16] == _GUID_PARAMETROS:
            p = j.ler(off + meta[0] + u32(e, 16), 8)
            if len(p) == 8:
                bloco, pai = u32(p, 0), bool(u32(p, 4) & 2)
    if not bloco or bloco % 1048576 or bloco > 256 << 20:
        return None
    lidos, restam = 0, 1 << 21
    for b in _fatias(j, off + bat[0], min(bat[1], 16 << 20)):
        lidos += len(b)
        for v in _tabela_u64(b, restam):
            if v & 7 in (6, 7) and v >> 20:
                bloco_fim = (v >> 20 << 20) + bloco
                fim = max(fim, bloco_fim)
                if bloco_fim <= limite:
                    ok = max(ok, bloco_fim)
        restam -= len(b) // 8
        if restam <= 0:
            break
    ok = max(ok, bat[0] + lidos)
    if fim > limite:
        return _parcial(ok, limite, extra)
    return res(fim, 'bom', 80 if pai else 100, **extra)


# --- VDI -------------------------------------------------------------------------------------------------------------
_VDI_TEXTO = b'<<< Oracle VM VirtualBox Disk Image >>>\n'


@validador('vdi')
def vdi(j, off, limite, a):
    """VDI: texto "<<< Oracle VM VirtualBox Disk Image >>>", assinatura 0xBEDA107F, cabeçalho de 400 bytes e o mapa de
    blocos (uma entrada por bloco; 0xFFFFFFFF livre, 0xFFFFFFFE zerado). O fim é offsetData + blocos alocados x (bloco +
    extra). O mapa confere: o número de entradas usadas é o de alocados e nenhum índice passa deles."""
    h = j.ler(off, 512)
    if len(h) < 512 or h[:len(_VDI_TEXTO)] != _VDI_TEXTO or u32(h, 64) != 0xBEDA107F or u32(h, 68) >> 16 != 1 \
            or u32(h, 72) < 0x190 or u32(h, 76) not in (1, 2):
        return None
    mapa_off, dados_off = u32(h, 340), u32(h, 344)
    setor, disco, bloco, extra_b, n_blocos, alocados = u32(h, 360), u64(h, 368), u32(h, 376), u32(h, 380), \
        u32(h, 384), u32(h, 388)
    if setor != 512 or not bloco or bloco & (bloco - 1) or not 1 <= n_blocos <= 1 << 24 or alocados > n_blocos \
            or mapa_off < 512 or dados_off < mapa_off + n_blocos * 4 or disco > n_blocos * bloco:
        return None
    tam = dados_off + alocados * (bloco + extra_b)
    if tam > a['tamanho_max']:
        return None
    extra = {'tipo': 'VDI', 'extensao': 'vdi', 'grupo': 'outro'}
    if mapa_off + n_blocos * 4 > limite:
        return _parcial(512, limite, extra)
    usados = 0
    for b in _fatias(j, off + mapa_off, n_blocos * 4):
        for v in _tabela_u32(b, len(b) // 4):
            if v < 0xFFFFFFFE:
                if v >= alocados:
                    return None
                usados += 1
    if usados != alocados:
        return None
    if tam > limite:
        return _parcial(mapa_off + n_blocos * 4, limite, extra)
    return res(tam, 'bom', 100, **extra)


# --- VMDK (sparse extent) -------------------------------------------------------------------------------------------
@validador('vmdk')
def vmdk(j, off, limite, a):
    """VMDK sparse (KDMV, sem compressão): cabeçalho com capacidade, tamanho do grão (potência de 2), 512 entradas por
    tabela, diretório de grãos (GD) e as tabelas de grãos (GT). O fim é o maior grão referenciado (setor + grão), as
    tabelas, o diretório e o descritor. streamOptimized (grãos comprimidos) não tem tamanho calculável: não é achado.
    O descritor de texto avulso ("# Disk DescriptorFile") não é carved: sem estrutura que diga onde acaba."""
    h = j.ler(off, 512)
    if len(h) < 512 or h[:4] != b'KDMV' or u32(h, 4) not in (1, 2, 3) or h[73:77] != b'\n \r\n' or u16(h, 77):
        return None
    cap, grao, desc_off, desc_n = u64(h, 12), u64(h, 20), u64(h, 28), u64(h, 36)
    gtes, rgd, gd = u32(h, 44), u64(h, 48), u64(h, 56)
    if not cap or grao < 8 or grao & (grao - 1) or gtes != 512 or cap % grao or gd in (0, 0xFFFFFFFFFFFFFFFF) \
            or gd < 1:
        return None
    n_gt = -(-cap // (grao * gtes))
    if n_gt > 1 << 16 or (gd + -(-n_gt * 4 // 512)) * 512 > a['tamanho_max']:
        return None
    extra = {'tipo': 'VMDK', 'extensao': 'vmdk', 'grupo': 'outro'}
    fim = max(1, desc_off + desc_n, rgd, gd) * 512
    fim = max(fim, (gd + -(-n_gt * 4 // 512)) * 512)
    ok = 512                                      # só o cabeçalho foi conferido até aqui
    if fim > limite:
        return _parcial(ok, limite, extra)
    cru = j.ler(off + gd * 512, n_gt * 4, cache=False)
    dir_ = _tabela_u32(cru, n_gt)
    ok = max(ok, gd * 512 + len(dir_) * 4)
    if len(dir_) < n_gt:
        return _parcial(ok, limite, extra)
    vistas = set()                                # cada GT é lida uma vez, por mais que o diretório a repita
    for g in dir_:
        if g in (0, 1) or g in vistas:
            continue
        if g < 1 or g * 512 + 2048 > a['tamanho_max']:
            return None
        vistas.add(g)
        fim = max(fim, g * 512 + 2048)
        if g * 512 + 2048 > limite:
            return _parcial(ok, limite, extra)
        gt = j.ler(off + g * 512, 2048, cache=False)
        if len(gt) < 2048:
            return _parcial(ok, limite, extra)
        ok = max(ok, g * 512 + 2048)
        for s in _tabela_u32(gt, 512):
            if s > 1:
                f = (s + grao) * 512
                fim = max(fim, f)
                if f <= limite:
                    ok = max(ok, f)
    if fim > a['tamanho_max']:
        return None
    if fim > limite:
        return _parcial(ok, limite, extra)
    return res(fim, 'bom', 100, **extra)


# --- QCOW2 -----------------------------------------------------------------------------------------------------------
@validador('qcow2')
def qcow2(j, off, limite, a):
    """QCOW2: "QFI\\xfb", versão 2 ou 3, cluster_bits de 9 a 21. O fim é o maior cluster referenciado: tabela L1, tabelas
    L2, clusters de dados, tabela de refcount e seus blocos, tabela de snapshots. Cluster comprimido conta como o cluster
    inteiro onde começa."""
    h = j.ler(off, 104)
    if len(h) < 72 or h[:4] != b'QFI\xfb' or u32(h, 4, False) not in (2, 3):
        return None
    bits, tam_virt, cripto = u32(h, 20, False), u64(h, 24, False), u32(h, 32, False)
    l1_n, l1_off = u32(h, 36, False), u64(h, 40, False)
    rc_off, rc_cl, snaps = u64(h, 48, False), u32(h, 56, False), u32(h, 60, False)
    if not 9 <= bits <= 21 or cripto > 2 or l1_off % 512 or rc_off % 512 or l1_off < 512 or rc_off < 512:
        return None
    cl = 1 << bits
    if not l1_n or l1_n > 1 << 22 or tam_virt > l1_n * (cl // 8) * cl or rc_cl > 1 << 12 or snaps > 1 << 16:
        return None
    extra = {'tipo': 'QCOW2', 'extensao': 'qcow2', 'grupo': 'outro'}
    mascara = ((1 << 56) - 1) & ~0x1FF
    fim = max(cl, l1_off + l1_n * 8, rc_off + rc_cl * cl)
    if fim > a['tamanho_max']:
        return None
    ok = min(len(h), limite)                      # só o cabeçalho foi conferido até aqui
    if fim > limite:
        return _parcial(ok, limite, extra)
    if rc_cl * cl > 64 << 20:
        return None
    lidos = 0
    for b in _fatias(j, off + rc_off, rc_cl * cl):
        lidos += len(b)
        for v in _tabela_u64(b, len(b) // 8, True):
            if v:
                f = (v & mascara) + cl
                fim = max(fim, f)
                if f <= limite:
                    ok = max(ok, f)
    ok = max(ok, rc_off + lidos)
    lidas, vistas, n_l1, l1_lido = 0, set(), 0, 0
    for b in _fatias(j, off + l1_off, l1_n * 8):
        l1_lido += len(b)
        t1 = _tabela_u64(b, len(b) // 8, True)
        n_l1 += len(t1)
        for e in t1:
            o = e & mascara
            if not o:
                continue
            lidas += 1
            if o % cl or o + cl > a['tamanho_max'] or lidas > 1 << 17:
                return None
            fim = max(fim, o + cl)
            if o in vistas:                       # L2 repetida no L1: já conferida, não se lê de novo
                continue
            vistas.add(o)
            if o + cl > limite:
                return _parcial(max(ok, l1_off + l1_lido), limite, extra)
            l2 = j.ler(off + o, cl, cache=False)
            if len(l2) < cl:
                return _parcial(max(ok, l1_off + l1_lido), limite, extra)
            ok = max(ok, o + cl)
            for d in _tabela_u64(l2, cl // 8, True):
                if d >> 62 & 1:
                    f = o + cl                    # comprimido: conta o cluster da tabela
                elif d & mascara:
                    f = (d & mascara) + cl
                else:
                    continue
                fim = max(fim, f)
                if f <= limite:
                    ok = max(ok, f)
    ok = max(ok, l1_off + l1_lido)
    if n_l1 < l1_n:
        return _parcial(ok, limite, extra)
    if snaps:
        so = u64(h, 64, False)
        if so % 8 or so < 512:
            return None
        fim = max(fim, so + 40 * snaps)
    if fim > a['tamanho_max']:
        return None
    if fim > limite:
        return _parcial(ok, limite, extra)
    return res(fim, 'bom', 100, **extra)


# --- WIM -------------------------------------------------------------------------------------------------------------
@validador('wim')
def wim(j, off, limite, a):
    """WIM: "MSWIM\\0\\0\\0", cabeçalho de 208 bytes, versão 1.13/1.14, tabela de recursos (offset, tamanho e tamanho
    original em 24 bytes cada). O fim é o maior offset + tamanho entre a tabela de arquivos, o XML, os metadados de boot
    e a verificação de integridade; o XML (UTF-16, "<WIM>") é conferido."""
    h = j.ler(off, 208)
    if len(h) < 208 or h[:8] != b'MSWIM\0\0\0' or u32(h, 8) != 208 or u32(h, 12) not in (0x10D00, 0xE00):
        return None
    partes, total_partes, imagens = u16(h, 40), u16(h, 42), u32(h, 44)
    if not 1 <= partes <= total_partes or total_partes > 1000 or imagens > 1000:
        return None
    recursos = []
    for pos in (48, 72, 96, 124):
        tam = int.from_bytes(h[pos:pos + 7], 'little')
        o = u64(h, pos + 8)
        if tam or o:
            if o < 208 or o + tam > a['tamanho_max']:
                return None
        recursos.append((pos, o, tam))
    tab, xml = recursos[0], recursos[1]
    if not xml[2] or not tab[2] or tab[2] % 50 or xml[2] % 2:
        return None
    fim = max(o + t for _p, o, t in recursos)
    extra = {'tipo': 'WIM', 'extensao': 'wim', 'grupo': 'outro'}
    if xml[1] + 8 <= limite and j.ler(off + xml[1], 8) not in (b'\xff\xfe<\0W\0I\0', b'<\0W\0I\0M\0'):
        return None
    if fim > limite:
        return res(limite, 'parcial', 40, **extra)
    return res(fim, 'bom', 100, **extra)
