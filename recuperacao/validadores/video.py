# -*- coding: utf-8 -*-
"""Validadores de vídeo: caixas ISO (MP4, MOV, HEIC, CR3, 3GP), MKV/WebM e MPEG-TS (TS, MTS)."""
from ._base import (res, u16, u32, u64, _data)
from ._ganchos import MARCAS_ISO
from ._registro import validador


# --- caixas ISO (MP4, MOV, HEIC, CR3, 3GP) ------------------------------------------------------------------------------------
_CAIXAS = frozenset(b.encode() for b in (
    'moov', 'mdat', 'free', 'skip', 'wide', 'pnot', 'uuid', 'meta', 'moof', 'mfra', 'sidx', 'styp', 'pdin', 'junk',
    'idat', 'iloc', 'iinf', 'iprp', 'ssix', 'prft', 'emsg', 'PICT', 'prfl', 'cmov'))
_MARCAS_HEIC = (b'heic', b'heix', b'hevc', b'hevx', b'heim', b'heis', b'mif1', b'msf1')
_MARCAS_3GP = (b'3gp4', b'3gp5', b'3gp6', b'3ge6', b'3gg6')
_MARCAS_3G2 = (b'3g2a', b'3g2b', b'3g2c')
_EPOCA_1904 = 2082844800


def _data_mvhd(j, pos, tam_caixa):
    corpo = j.ler(pos + 8, min(tam_caixa - 8, 160))
    i = corpo.find(b'mvhd')
    if i < 0 or len(corpo) < i + 16:
        return None
    versao = corpo[i + 4]
    criacao = u64(corpo, i + 8, False) if versao == 1 and len(corpo) >= i + 16 else u32(corpo, i + 8, False)
    ts = criacao - _EPOCA_1904
    if not 0 <= ts <= 4102444800:                  # de 1970 a 2100; fora disso é lixo (gmtime estoura com 64 bits)
        return None
    import time
    t = time.gmtime(ts)
    return _data(t.tm_year, t.tm_mon, t.tm_mday, t.tm_hour, t.tm_min, t.tm_sec)


@validador('iso')
def iso(j, off, limite, a):
    cab = j.ler(off, 12)
    if len(cab) < 12 or cab[4:8] != b'ftyp':
        return None
    if not 16 <= u32(cab, 0, False) <= 512:
        return None
    cab_ftyp = j.ler(off, u32(cab, 0, False))
    marca = cab[8:12]
    fim = off + limite
    pos = off
    vistos = set()
    data = None
    truncado = False
    primeira = True
    while pos < fim:
        h = j.ler(pos, 16)
        if len(h) < 8:
            break
        tam, tp = u32(h, 0, False), h[4:8]
        if not (tp == b'ftyp' if primeira else tp in _CAIXAS):
            break
        cab_tam = 8
        if tam == 1:
            if len(h) < 16:
                break
            tam, cab_tam = u64(h, 8, False), 16
        elif tam == 0:
            tam = j.tamanho - pos
            truncado = True
        if tam < cab_tam:
            break
        if tp == b'moov' and data is None:
            data = _data_mvhd(j, pos, tam)
        vistos.add(tp)
        primeira = False
        if pos + tam > fim:
            pos, truncado = fim, True
            break
        pos += tam
    if len(vistos) < 2:                            # só o ftyp (ou nada) e depois lixo: não é um arquivo
        return None
    compat = [cab_ftyp[i:i + 4] for i in range(16, len(cab_ftyp) - 3, 4)]
    sub = next((r for r in (f(marca, compat) for f in MARCAS_ISO) if r), None)      # gancho marca_iso (AVIF, ...)
    heic = marca in _MARCAS_HEIC
    if sub:
        tipo, ext, grupo = sub['tipo'], sub['extensao'], sub['grupo']
        heic = sub.get('exige') == b'meta'
    elif heic:
        tipo, ext, grupo = 'HEIC', 'heic', 'foto'
    elif marca == b'crx ':                         # RAW da Canon (CR3): mesmas caixas, com moov + mdat
        tipo, ext, grupo = 'CR3', 'cr3', 'foto'
    elif marca in _MARCAS_3GP:
        tipo, ext, grupo = '3GP', '3gp', 'video'
    elif marca in _MARCAS_3G2:
        tipo, ext, grupo = '3G2', '3g2', 'video'
    elif marca == b'qt  ':
        tipo, ext, grupo = 'MOV', 'mov', 'video'
    elif marca in (b'M4A ', b'M4B ', b'M4P '):
        tipo, ext, grupo = 'M4A', 'm4a', 'audio'
    else:
        tipo, ext, grupo = 'MP4', 'mp4', 'video'
    completo = (b'meta' in vistos) if heic else (b'moov' in vistos and b'mdat' in vistos)
    extra = {'tipo': tipo, 'extensao': ext, 'grupo': grupo, 'data': data}
    if truncado or not completo:
        return res(pos - off, 'parcial', 40 if truncado else 30, **extra)
    return res(pos - off, 'bom', 100, **extra)


# --- MKV / WebM (EBML) -------------------------------------------------------------------------------------------------
_EBML_NIVEL1 = {0x114D9B74, 0x1549A966, 0x1654AE6B, 0x1F43B675, 0x1C53BB6B, 0x1254C367, 0x1043A770, 0x1941A469,
                0xEC, 0xBF}              # SeekHead, Info, Tracks, Cluster, Cues, Tags, Chapters, Attachments, Void, CRC-32
_EBML_CLUSTER = 0x1F43B675


def _ebml_vint(b, o, ident=False):
    """(valor, comprimento, desconhecido) do VINT em b[o:]; ident=True mantém o bit de marca (é um ID). None se inválido."""
    if o >= len(b) or not b[o]:
        return None
    n = 9 - b[o].bit_length()
    if n > (4 if ident else 8) or o + n > len(b):
        return None
    v = b[o] if ident else b[o] & ((1 << (8 - n)) - 1)
    for x in b[o + 1:o + n]:
        v = v << 8 | x
    return v, n, (not ident and v == (1 << (7 * n)) - 1)


@validador('mkv')
def mkv(j, off, limite, a):
    h = j.ler(off, 300)
    if len(h) < 12 or h[:4] != bytes.fromhex('1A45DFA3'):
        return None
    t = _ebml_vint(h, 4)
    if not t or t[2] or not 4 <= t[0] <= 250:
        return None
    ini_cab, fim_cab = 4 + t[1], 4 + t[1] + t[0]
    doctype, p = None, ini_cab
    while p < fim_cab:                                          # filhos do cabeçalho: só o DocType (42 82) interessa
        i = _ebml_vint(h, p, True)
        z = _ebml_vint(h, p + i[1]) if i else None
        if not i or not z or z[2] or p + i[1] + z[1] + z[0] > fim_cab:
            return None
        if i[0] == 0x4282:
            doctype = h[p + i[1] + z[1]:p + i[1] + z[1] + z[0]]
        p += i[1] + z[1] + z[0]
    if doctype not in (b'matroska', b'webm'):
        return None
    pos = off + fim_cab
    s = j.ler(pos, 16)
    i = _ebml_vint(s, 0, True)
    z = _ebml_vint(s, i[1]) if i else None
    if not i or i[0] != 0x18538067 or not z:
        return None
    pos += i[1] + z[1]
    fim = off + limite
    conhecido = not z[2]
    if conhecido:
        if z[0] > a['tamanho_max']:
            return None
        fim_seg = pos + z[0]
        cortado = fim_seg > fim
        fim_seg = min(fim_seg, fim)
    else:
        fim_seg, cortado = fim, False
    primeiro = _ebml_vint(j.ler(pos, 4), 0, True)
    if not primeiro or primeiro[0] not in _EBML_NIVEL1:
        return None
    clusters, dentro, parcial = 0, False, cortado
    for _ in range(5000000):                                    # percorre os elementos de nível 1 (Cluster a Cluster)
        if pos >= fim_seg:
            break
        e = j.ler(pos, 12)
        i = _ebml_vint(e, 0, True)
        z = _ebml_vint(e, i[1]) if i else None
        nivel1 = bool(i) and i[0] in _EBML_NIVEL1
        if not i or not z or not (nivel1 or dentro):
            if (not i or not z) and len(e) < 12 and pos + len(e) >= fim_seg:
                parcial, pos = True, fim_seg          # a mídia acaba no meio do cabeçalho do elemento
            break
        if nivel1:
            dentro = False
            clusters += i[0] == _EBML_CLUSTER
        if z[2]:
            if i[0] != _EBML_CLUSTER or not nivel1:
                break
            dentro = True                                       # Cluster de tamanho desconhecido (ao vivo): entra nele
            pos += i[1] + z[1]
            continue
        prox = pos + i[1] + z[1] + z[0]
        if prox > fim_seg:
            parcial, pos = True, fim_seg                        # o elemento passa do fim: acabou no meio
            break
        pos = prox
    else:
        parcial = True
    if not parcial and conhecido and pos < fim_seg:
        parcial = True                                          # Segment de tamanho conhecido, mas zeros/lixo no meio
    pos = min(pos, fim_seg)
    web = doctype == b'webm'
    extra = {'tipo': 'WEBM' if web else 'MKV', 'extensao': 'webm' if web else 'mkv', 'grupo': 'video'}
    if parcial:
        return res(pos - off, 'parcial', 40, **extra)
    if not clusters:
        return res(pos - off, 'parcial', 30, **extra)
    return res(pos - off, 'bom', 100, **extra)


# --- MPEG-TS (TS) e AVCHD (MTS/M2TS) ----------------------------------------------------------------------------------
_TS_MIN_PACOTES = 5               # 0x47 é um byte comum: só vale com 5 sync seguidos no passo certo


@validador('ts')
def ts(j, off, limite, a):
    """TS: pacotes de 188 bytes com 0x47 no primeiro. MTS/M2TS: 192 (4 de timestamp + 188), 0x47 no offset 4
    (`cabecalho_offset` da assinatura). O arquivo vai até a cadência de sync quebrar; só pacote inteiro conta."""
    desl = a.get('cabecalho_offset', 0)
    passo = 192 if desl == 4 else 188
    teste = j.ler(off, _TS_MIN_PACOTES * passo)       # leitura pequena primeiro: quase todo 0x47 do disco morre aqui
    if len(teste) < _TS_MIN_PACOTES * passo or teste[desl::passo].count(0x47) != _TS_MIN_PACOTES:
        return None
    n, quebrou, bloco = 0, False, passo * 4096
    while not quebrou:
        ini = n * passo
        dados = j.ler(off + ini, min(bloco, limite - ini))
        if len(dados) < passo:
            break
        inteiros = len(dados) // passo
        sync = dados[desl:inteiros * passo:passo]
        bons = inteiros if sync.count(0x47) == inteiros else len(sync) - len(sync.lstrip(b'G'))
        n += bons
        quebrou = bons < inteiros
        if len(dados) < min(bloco, limite - ini):      # a mídia acabou antes do pedido
            break
    if n < _TS_MIN_PACOTES:
        return None
    tam = n * passo
    resto = 0 if quebrou else len(j.ler(off + tam, passo - 1))
    if resto:
        return res(tam, 'parcial', 60, tipo='MTS' if passo == 192 else 'TS', extensao='mts' if passo == 192 else 'ts',
                   grupo='video')
    return res(tam, 'bom', 100, tipo='MTS' if passo == 192 else 'TS', extensao='mts' if passo == 192 else 'ts',
               grupo='video')


# --- ASF (WMV, WMA) -----------------------------------------------------------------------------------------------------
_ASF_CABECALHO = bytes.fromhex('3026B2758E66CF11A6D900AA0062CE6C')
_ASF_DADOS = bytes.fromhex('3626B2758E66CF11A6D900AA0062CE6C')
_ASF_ARQUIVO = bytes.fromhex('A1DCAB8C47A9CF118EE400C00C205365')       # File Properties Object
_ASF_STREAM = bytes.fromhex('9107DCB7B7A9CF118EE600C00C205365')        # Stream Properties Object
_ASF_AUDIO = bytes.fromhex('409E69F84D5BCF11A8FD00805F5C442B')
_ASF_VIDEO = bytes.fromhex('C0EF19BC4D5BCF11A8FD00805F5C442B')
_ASF_CABECALHO_MAX = 16 << 20


@validador('asf')
def asf(j, off, limite, a):
    """ASF: Header Object (GUID + tamanho + objetos), logo depois o Data Object. O fim é o File Size do File Properties,
    conferido contra o Data Object e os objetos de índice que vêm depois. WMV se há stream de vídeo, senão WMA."""
    h = j.ler(off, 30)
    if len(h) < 30 or h[:16] != _ASF_CABECALHO or h[28:30] != b'\x01\x02':
        return None
    hs, n_obj = u64(h, 16), u32(h, 24)
    if not 30 + 24 <= hs <= _ASF_CABECALHO_MAX or not 1 <= n_obj <= 4096:
        return None
    visivel = min(hs, limite)
    pos, tam_arq, video, audio, cortado = 30, None, False, False, False
    for _ in range(n_obj):
        if pos + 24 > visivel:
            cortado = True
            break
        o = j.ler(off + pos, 24)
        if len(o) < 24:
            cortado = True
            break
        t = u64(o, 16)
        if t < 24 or pos + t > hs:
            return None
        if o[:16] == _ASF_ARQUIVO:
            c = j.ler(off + pos, 104)
            if t < 104 or len(c) < 104:
                return None
            tam_arq = u64(c, 40)
        elif o[:16] == _ASF_STREAM:
            c = j.ler(off + pos + 24, 16)
            video, audio = video or c == _ASF_VIDEO, audio or c == _ASF_AUDIO
        pos += t
    if not cortado and pos != hs:
        return None
    if tam_arq is None or not (video or audio):
        return None
    if not hs + 50 <= tam_arq <= a['tamanho_max']:
        return None
    extra = ({'tipo': 'WMV', 'extensao': 'wmv', 'grupo': 'video'} if video
             else {'tipo': 'WMA', 'extensao': 'wma', 'grupo': 'audio'})
    if cortado or hs + 50 > limite:
        return res(min(limite, tam_arq), 'parcial', 30, **extra)
    d = j.ler(off + hs, 50)
    if len(d) < 50 or d[:16] != _ASF_DADOS:
        return None
    ds = u64(d, 16)
    if ds < 50 or hs + ds > tam_arq:
        return None
    pos = hs + ds                                 # depois dos pacotes: só objetos de índice, até o File Size
    while pos < tam_arq:
        if pos + 24 > limite:
            return res(min(limite, tam_arq), 'parcial', 50, **extra)
        o = j.ler(off + pos, 24)
        t = u64(o, 16) if len(o) == 24 else 0
        if t < 24 or pos + t > tam_arq:
            return res(pos, 'parcial', 50, **extra)
        pos += t
    if tam_arq > limite:
        return res(limite, 'parcial', 50, **extra)
    return res(tam_arq, 'bom', 100, **extra)


# --- FLV ------------------------------------------------------------------------------------------------------------------
_FLV_MIN_TAGS = 2


@validador('flv')
def flv(j, off, limite, a):
    """FLV: cabeçalho de 9 bytes, PreviousTagSize0 = 0 e uma cadeia de tags (tipo 8, 9 ou 18, StreamID 0) em que cada
    PreviousTagSize repete o tamanho da tag. O fim é onde a cadeia acaba; uma tag começada e incompleta deixa parcial."""
    h = j.ler(off, 13)
    if len(h) < 13 or h[:4] != b'FLV\x01' or not h[4] or h[4] & 0xFA or u32(h, 5, False) != 9 or u32(h, 9, False):
        return None
    pos, tags, incompleta = 13, 0, False
    for _ in range(a['tamanho_max'] // 15 + 1):
        if pos >= limite:
            break
        t = j.ler(off + pos, 11)
        if len(t) < 11 or t[0] not in (8, 9, 18) or t[8:11] != b'\0\0\0':
            incompleta = bool(t) and t[0] in (8, 9, 18) and (len(t) < 11 or t[8:11] == b'\0\0\0')
            break
        fim = pos + 11 + int.from_bytes(t[1:4], 'big')
        ps = j.ler(off + fim, 4) if fim + 4 <= limite else b''
        if len(ps) < 4:
            incompleta = True
            break
        if u32(ps, 0, False) != fim - pos:
            incompleta = True                      # parece uma tag, mas não fecha: foi danificada
            break
        pos, tags = fim + 4, tags + 1
        if pos > a['tamanho_max']:
            return None
    if tags < _FLV_MIN_TAGS:
        return None
    extra = {'tipo': 'FLV', 'extensao': 'flv', 'grupo': 'video'}
    if incompleta:
        return res(pos, 'parcial', 50, **extra)
    return res(pos, 'bom', 100, **extra)


# --- MPEG-PS (MPG, VOB, MOD) -----------------------------------------------------------------------------------------
_MPG_MIN_PACOTES = 3
_MPG_SEM_CABECALHO = frozenset((0xBC, 0xBE, 0xBF, 0xF0, 0xF1, 0xF2, 0xF8, 0xFF))


def _mpg_pack(b):
    """Tamanho do pack header em b (começa em 00 00 01 BA) e 1 (MPEG-1) ou 2 (MPEG-2); None se os marcadores falham."""
    if len(b) < 14:
        return None
    if b[4] & 0xC4 == 0x44:                         # MPEG-2: '01', marcadores nos bytes 4, 6, 8, 9 e 12
        if not (b[6] & 4 and b[8] & 4 and b[9] & 1 and b[12] & 3 == 3):
            return None
        return 14 + (b[13] & 7), 2
    if b[4] & 0xF1 == 0x21:                         # MPEG-1: '0010', marcadores nos bytes 4, 6, 8, 9 e 11
        if not (b[6] & 1 and b[8] & 1 and b[9] & 0x80 and b[11] & 1):
            return None
        return 12, 1
    return None


@validador('mpg')
def mpg(j, off, limite, a):
    """MPEG-PS: pack header (000001BA) de marcadores válidos e 3 ou mais pacotes seguidos (system header, PES, packs).
    Termina em 000001B9; um código inválido depois de pacotes inteiros encerra o arquivo; PES maior que o que sobra
    deixa parcial. VOB = system header seguido de private stream 2 (menus de DVD); MPEG-1 e MPEG-2 pelo bit do pack."""
    ini = _mpg_pack(j.ler(off, 4 + 10 + 7)) if j.ler(off, 4) == bytes.fromhex('000001ba') else None
    if not ini:
        return None
    versao, pos, itens, ids, fim_certo, incompleta = ini[1], ini[0], 0, [], False, False
    if pos > limite:
        return None
    for _ in range(a['tamanho_max'] // 6 + 1):
        if pos >= limite:
            break
        c = j.ler(off + pos, 4)
        if len(c) < 4 or c[:3] != bytes.fromhex('000001'):
            incompleta = bool(c) and pos + len(c) >= limite and c == bytes.fromhex('000001')[:len(c)]
            break
        cod = c[3]
        if cod == 0xB9:
            pos, fim_certo = pos + 4, True
            break
        if cod == 0xBA:
            if pos + (12 if versao == 1 else 14) > limite:
                incompleta = True               # a mídia acaba no meio do pack header
                break
            p = _mpg_pack(j.ler(off + pos, 4 + 10 + 7))
            if not p or p[1] != versao:
                break
            if pos + p[0] > limite:
                incompleta = True
                break
            pos, itens = pos + p[0], itens + 1
            continue
        if cod < 0xBB:
            break
        pl = j.ler(off + pos + 4, 3)
        if len(pl) < 2:
            incompleta = True
            break
        tam = u16(pl, 0, False)
        if not tam:
            break
        if pos + 6 + tam > limite:
            incompleta = True
            break
        if versao == 2 and cod not in _MPG_SEM_CABECALHO and cod != 0xBB and len(pl) > 2 and pl[2] & 0xC0 != 0x80:
            break
        ids.append(cod)
        pos, itens = pos + 6 + tam, itens + 1
    ultimo = pos
    if itens < _MPG_MIN_PACOTES:
        return None
    vob = ids[:3] == [0xBB, 0xBF, 0xBF]
    extra = {'tipo': 'VOB' if vob else 'MPG', 'extensao': 'vob' if vob else 'mpg', 'grupo': 'video'}
    if incompleta:
        return res(ultimo, 'parcial', 50, **extra)
    if fim_certo:
        return res(pos, 'bom', 100, **extra)
    if pos >= limite or pos % 2048 == 0:                  # a mídia acabou, ou parou num limite de setor de DVD
        return res(pos, 'bom', 80, **extra)
    return res(pos, 'parcial', 60, **extra)
