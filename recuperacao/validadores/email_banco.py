# -*- coding: utf-8 -*-
"""Validadores de e-mail e banco de dados: SQLite, PST/OST/PAB, DBF, MDB/ACCDB, KDBX/KDB."""
import datetime
import hashlib
import re
import zlib

from ._base import (_ate_zeros, _data, res, u16, u32, u64)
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


# --- PST / OST / PAB (Outlook) -----------------------------------------------------------------------------------------
# Fonte: [MS-PST] 2.2.2.6 HEADER, 2.2.2.5 ROOT e 2.2.2.7.1 PAGETRAILER. Os deslocamentos do cabeçalho Unicode (ibFileEof em 184,
# ibAMapLast em 192, BREFNBT em 216, BREFBBT em 232) e o CRC parcial foram conferidos em OSTs reais (ibFileEof = tamanho do
# arquivo; CRC bate). Os do ANSI (ibFileEof em 168) e a conferência das páginas raiz vêm da especificação, sem arquivo real.
_PST_CLIENTE = {b'SM': ('PST', 'pst'), b'SO': ('OST', 'ost'), b'AB': ('PAB', 'pab')}


def _crc_pst(dados):
    """CRC-32 do PST: o padrão (polinômio refletido 0xEDB88320) com semente 0 e sem a inversão final."""
    return zlib.crc32(dados, 0xFFFFFFFF) ^ 0xFFFFFFFF


@validador('pst')
def pst(j, off, limite, a):
    h = j.ler(off, 564)
    if len(h) < 564 or h[:4] != b'!BDN' or h[8:10] not in _PST_CLIENTE or h[14] != 1 or h[15] != 1:
        return None
    tipo, ext = _PST_CLIENTE[h[8:10]]
    versao = u16(h, 10)
    if versao in (14, 15):                                  # ANSI: ponteiros de 32 bits, páginas de 512 bytes
        eof, ultima_amap = u32(h, 168), u32(h, 172)
        refs, pagina, trailer = (u32(h, 188), u32(h, 196)), (512,), 12
    elif versao in (23, 36, 37):                            # Unicode (36 e 37: páginas de 4096 bytes)
        eof, ultima_amap = u64(h, 184), u64(h, 192)
        refs, pagina, trailer = (u64(h, 224), u64(h, 240)), ((512,) if versao == 23 else (4096, 512)), 16
    else:
        return None
    if eof < 0x4600 or eof % 64 or eof > a['tamanho_max'] or ultima_amap % 512 or ultima_amap >= eof:
        return None
    if versao < 36 and (ultima_amap - 0x4400) % 0x3E000:    # os mapas de alocação ficam em 0x4400 + n * 0x3E000
        return None
    crc = u32(h, 4) == _crc_pst(h[8:479])
    for ib, ptype in zip(refs, (0x81, 0x80)):               # raiz da árvore de nós (NBT) e de blocos (BBT)
        if ib % 512 or ib < 0x4400 or ib + 512 > eof:
            return None
        if ib + pagina[0] > limite:
            return res(limite // 512 * 512, 'parcial', 50, tipo=tipo, extensao=ext)   # cortado antes de dar para conferir
        confere = False
        for tp in pagina:
            t = j.ler(off + ib + tp - trailer, 2)
            confere = confere or (len(t) == 2 and t[0] == t[1] == ptype and ib + tp <= eof)
        if not confere:
            return None
    if eof > limite:
        return res(limite // 512 * 512, 'parcial', 50, tipo=tipo, extensao=ext)
    return res(eof, 'bom', 100 if crc else 80, tipo=tipo, extensao=ext)


# --- DBF (dBase, FoxPro, Clipper) ------------------------------------------------------------------------------------------
# O cabeçalho tem 1 byte de versão: por isso a conferência é pesada e rejeita cedo (32 bytes de cabeçalho, depois os campos).
_DBF_CAMPOS = b'CNFDLMGBIYT@+OP0VWQ'                         # tipos de campo (dBase, FoxPro, Visual FoxPro)
_DBF_NOME = re.compile(rb'[A-Za-z_][A-Za-z0-9_]{0,10}')
_DBF_COSTAS = 263                                           # o Visual FoxPro guarda 263 bytes (ligação ao .dbc) depois do 0D


@validador('dbf')
def dbf(j, off, limite, a):
    h = j.ler(off, 32)
    if len(h) < 32 or h[12:14] != b'\x00\x00' or h[30:32] != b'\x00\x00':
        return None
    ano = h[1] + (1900 if h[1] >= 80 else 2000)
    try:
        datetime.date(ano, h[2], h[3])
    except ValueError:
        return None
    n, cab, reg = u32(h, 4), u16(h, 8), u16(h, 10)
    if reg < 2 or not 65 <= cab <= 32 + 32 * 255 + 1 + _DBF_COSTAS or (cab - 33) % 32 not in (0, _DBF_COSTAS % 32):
        return None
    total = cab + n * reg + 1
    if total > a['tamanho_max']:
        return None
    c = j.ler(off, cab)
    if len(c) < cab:
        return None
    pos, soma = 32, 1                                       # 1 byte de marca de apagado por registro
    while pos < cab and c[pos] != 0x0D:
        d = c[pos:pos + 32]
        nome = d[:11].split(b'\x00')[0]
        if len(d) < 32 or pos + 32 >= cab or not _DBF_NOME.fullmatch(nome) or d[11] not in _DBF_CAMPOS or d[16] == 0:
            return None
        soma += d[16]
        pos += 32
    if pos + 1 != cab and pos + 1 + _DBF_COSTAS != cab or soma != reg:
        return None
    ini = off + cab
    inteiro = total - 1 <= limite
    q = n if inteiro else (limite - cab) // reg             # registros inteiros que a mídia traz
    if q <= 0 and n > 0:
        return None
    passo = max(1, q // 64)
    bons = 0
    for i in sorted(set(range(0, q, passo)) | {q - 1}) if q else ():
        f = j.ler(ini + i * reg, 1)
        if not f or f[0] not in (0x20, 0x2A):               # marca de apagado: espaço ou asterisco
            return res(cab + bons * reg, 'parcial', 40, data=_data(ano, h[2], h[3])) if bons else None
        bons = i + 1
    extra = dict(data=_data(ano, h[2], h[3]))
    if not inteiro:
        return res(cab + q * reg, 'parcial', 50, **extra)
    if j.ler(off + total - 1, 1) != b'\x1a':
        return res(cab + n * reg, 'parcial', 40, **extra) if n else None   # sem a marca de fim: tabela não fechada
    return res(total, 'bom', 100, **extra)


# --- MDB / ACCDB (Access: Jet 3, Jet 4 e ACE) --------------------------------------------------------------------------------
# Não há tamanho no cabeçalho: o arquivo é uma fila de páginas (2048 bytes no Jet 3, 4096 do Jet 4 em diante) e toda página
# depois da primeira começa com um tipo (1 a 5: dados, tabela, índice, índice-folha, mapa de uso) e o byte 01.
# O fim é a primeira página que não tem essa marca (zerada, lixo, outro arquivo). Banco criptografado não passa: as
# páginas cifradas perdem o tipo.
@validador('mdb')
def mdb(j, off, limite, a):
    h = j.ler(off, 24)
    nome = a.get('nome_jet', 'Standard Jet DB').encode('latin-1') + b'\x00'
    if len(h) < 24 or h[:4] != b'\x00\x01\x00\x00' or h[4:4 + len(nome)] != nome:
        return None
    versao = h[20]
    ace = b'ACE' in nome
    if versao not in ((2, 3, 4, 5, 6) if ace else (0, 1)):
        return None
    pagina = 2048 if versao == 0 else 4096
    tipo, ext = ('ACCDB', 'accdb') if ace else ('MDB', 'mdb')
    pos, ate = pagina, min(limite, a['tamanho_max'])
    invalida = None                                         # onde está a primeira página sem a marca
    while invalida is None:
        n = min(1 << 20, ate - pos)
        lote = j.ler(off + pos, n) if n > 0 else b''
        for k in range(len(lote) // pagina):
            if lote[k * pagina + 1] != 1 or not 1 <= lote[k * pagina] <= 5:
                invalida = pos + k * pagina
                break
        else:
            pos += len(lote) // pagina * pagina
            if len(lote) < n or len(lote) < pagina or pos >= ate:
                break                                       # a mídia (ou o teto) acaba antes de uma página inválida
    fim = pos if invalida is None else invalida
    if fim < 3 * pagina:
        return None
    if invalida is None:
        return res(fim, 'parcial', 50, tipo=tipo, extensao=ext)
    # O formato não declara o tamanho: um arquivo cortado ou sobrescrito dali em diante acaba do mesmo jeito que um inteiro
    # seguido de outra coisa. Fica `bom` (é o caso comum, e as amostras inteiras têm de sair assim), mas com pontuação menor
    # e a nota dizendo que o fim não pôde ser confirmado.
    return res(fim, 'bom', 60, tipo=tipo, extensao=ext,
               nota='o formato não traz o tamanho: o fim é a primeira página sem a marca e pode ser um arquivo cortado')


# --- KeePass: KDBX 3 e 4 (2.x) e KDB (1.x) ------------------------------------------------------------------------------------
# KDBX 4: campos do cabeçalho (id, tamanho de 4 bytes), SHA-256 do cabeçalho, HMAC e depois blocos [HMAC 32][tamanho 4][dados]
# até um bloco de tamanho 0: o fim é exato. KDBX 3 e KDB têm o corpo todo cifrado e sem tamanho: o fim é o começo da primeira
# corrida de zeros (alinhado a 16 bytes, o bloco do AES) e o achado é sempre parcial, com pontuação baixa.
_KDBX_ASSINATURA = b'\x03\xd9\xa2\x9a\x67\xfb\x4b\xb5'
_KDB_ASSINATURA = b'\x03\xd9\xa2\x9a\x65\xfb\x4b\xb5'
_KDBX_TAMANHOS = {3: {2: (16,), 3: (4,), 4: (32,), 5: (32,), 6: (8,), 7: (16,), 8: (32,), 9: (32,), 10: (4,)},
                  4: {2: (16,), 3: (4,), 4: (32,), 7: (12, 16)}}


@validador('kdbx')
def kdbx(j, off, limite, a):
    c = j.ler(off, 1 << 16)
    if len(c) < 12 or c[:8] != _KDBX_ASSINATURA or u16(c, 10) not in (3, 4) or u16(c, 8) > 9:
        return None
    maior = u16(c, 10)
    tam_campo = 2 if maior == 3 else 4
    obrigatorios = _KDBX_TAMANHOS[maior]
    pos, campos = 12, {}
    while True:
        if pos + 1 + tam_campo > len(c):
            return None
        i, n = c[pos], int.from_bytes(c[pos + 1:pos + 1 + tam_campo], 'little')
        pos += 1 + tam_campo
        if i > 12 or i in campos or pos + n > len(c) or (maior == 4 and i == 11 and n < 20):
            return None
        if i in obrigatorios and n not in obrigatorios[i]:
            return None
        campos[i] = n
        pos += n
        if i == 0:
            break
    if any(i not in campos for i in obrigatorios if i != 3) or (maior == 4 and 11 not in campos):
        return None
    if maior == 3:
        # corpo cifrado em blocos de 16 bytes: os primeiros 32 são a verificação da chave, cifrada (nunca zeros)
        if not any(j.ler(off + pos, 32)) or len(j.ler(off + pos, 32)) < 32:
            return None
        z = _ate_zeros(j, off + pos + 32, off + limite)
        return res(pos + (z - off - pos) // 16 * 16, 'parcial', 40 if z < off + limite else 20)
    hashes = j.ler(off + pos, 64)
    if len(hashes) < 64 or hashlib.sha256(c[:pos]).digest() != hashes[:32]:
        return None
    p, dados = pos + 64, 0
    while True:
        b = j.ler(off + p, 36)
        if len(b) < 36 or not any(b[:32]):                  # o HMAC de um bloco de verdade nunca é zero
            break
        n = u32(b, 32)
        if n == 0:
            return res(p + 36, 'bom', 100) if dados else None
        if n > 1 << 26 or p + 36 + n > limite:
            break
        p += 36 + n
        dados += 1
    return res(p, 'parcial', 40) if dados else None


@validador('kdb')
def kdb(j, off, limite, a):
    h = j.ler(off, 124)
    if len(h) < 124 or h[:8] != _KDB_ASSINATURA:
        return None
    flags, versao = u32(h, 8), u32(h, 12)
    grupos, entradas, voltas = u32(h, 48), u32(h, 52), u32(h, 120)
    if flags & ~0x0F or not flags & 0x0A or versao & 0xFFFFFF00 != 0x00030000:
        return None                                         # algoritmo (AES ou Twofish) e versão 3.x do KeePass 1.x
    if not 1 <= grupos <= 100000 or entradas > 10000000 or not 1 <= voltas < 1 << 31:
        return None
    if len(j.ler(off + 124, 32)) < 32 or not any(j.ler(off + 124, 32)):
        return None
    z = _ate_zeros(j, off + 156, off + limite)
    return res(124 + (z - off - 124) // 16 * 16, 'parcial', 40 if z < off + limite else 20)


# --- texto em linhas (MBOX, VCF, ICS) -----------------------------------------------------------------------------------------
_TEXTO = bytes([9, 12, 13]) + bytes(range(32, 127))
_ALTOS = bytes(range(128, 256))


def _linha_texto(linha):
    """Linha de texto: sem NUL nem controle e com no máximo 10% de bytes acima de 0x7F."""
    ruins = linha.translate(None, _TEXTO)
    return not ruins or (len(ruins) * 10 <= len(linha) and not ruins.translate(None, _ALTOS))


class _Linhas:
    """As linhas de texto a partir de `off`, em ordem: (linha sem o \\r\\n, posição relativa logo depois dela).
    Para na primeira linha que não é texto (NUL, binário, linha enorme): `motivo` = 'binario'; no fim da mídia ou do
    limite: `motivo` = 'midia'. Se quem consome interrompe antes, `motivo` fica None."""

    def __init__(self, j, off, limite, maxlinha=1 << 16, rodape=None):
        """`rodape`: linha final de um formato (sem quebra no fim do arquivo): vale mesmo se vier colada em binário."""
        self.j, self.off, self.limite, self.maxlinha, self.rodape, self.motivo = j, off, limite, maxlinha, rodape, None

    def _ruim(self, linha, base):
        """Linha rejeitada: para; se ela começa pelo rodapé, entrega só o rodapé."""
        self.motivo = 'binario'
        if self.rodape and linha[:len(self.rodape)] == self.rodape:
            yield self.rodape, base + len(self.rodape)

    def __iter__(self):
        resto, lido, base = b'', 0, 0
        while lido < self.limite:
            c = self.j.ler(self.off + lido, min(1 << 20, self.limite - lido))
            if not c:
                break
            lido += len(c)
            *linhas, resto = (resto + c).split(b'\n')
            for l in linhas:
                if len(l) > self.maxlinha or not _linha_texto(l):
                    yield from self._ruim(l, base)
                    return
                base += len(l) + 1
                yield l.rstrip(b'\r'), base
            if len(resto) > self.maxlinha:
                yield from self._ruim(resto, base)
                return
        if resto:                                           # última linha, sem quebra, no fim da mídia
            if not _linha_texto(resto):
                yield from self._ruim(resto, base)
                return
            yield resto.rstrip(b'\r'), base + len(resto)
        self.motivo = 'midia'


# --- MBOX --------------------------------------------------------------------------------------------------------------------
_MBOX_DE = re.compile(rb'From (?:[^\s@]+@[^\s@]+|MAILER-DAEMON) (?:Mon|Tue|Wed|Thu|Fri|Sat|Sun) '
                      rb'(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) [ 0-3]\d [0-2]\d:[0-5]\d:[0-6]\d'
                      rb'(?: [A-Z]{3,4}| [+-]\d{4})? \d{4}')
_MBOX_CAMPO = re.compile(rb'[A-Za-z][A-Za-z0-9-]{1,40}:')


@validador('mbox')
def mbox(j, off, limite, a):
    """Texto puro: o primeiro "From " precisa ser uma linha estrita seguida de um campo de cabeçalho. O fim é a última linha
    de texto antes do primeiro trecho binário ou zerado; não há como saber se foi o fim de verdade: bom só com pontuação 60."""
    # rejeita barato antes de ler o arquivo: o "From " de 5 bytes aparece em qualquer texto (a varredura profunda chega aqui
    # em cada linha que começa por ele) e o leitor de linhas lê e divide 1 MiB por vez
    if off % 512 and j.ler(off - 2, 2) != b'\n\n':          # começo de setor, ou logo depois de uma linha em branco
        return None
    ini = j.ler(off, 1024).split(b'\n', 2)
    if len(ini) < 2 or not _MBOX_DE.fullmatch(ini[0].rstrip(b'\r')) or not _MBOX_CAMPO.match(ini[1]):
        return None
    linhas = _Linhas(j, off, limite)
    fim, mensagens, depois_do_from = 0, 0, False
    for i, (l, pos) in enumerate(linhas):
        if i == 0:
            if not _MBOX_DE.fullmatch(l):
                return None
            depois_do_from = True
        elif depois_do_from:
            depois_do_from = False
            if _MBOX_CAMPO.match(l):
                mensagens += 1
            elif mensagens == 0:
                return None                                 # "From " sem mensagem: texto qualquer
        elif _MBOX_DE.fullmatch(l):
            depois_do_from = True
        fim = pos
    if mensagens == 0:
        return None
    return res(fim, 'parcial', 50) if linhas.motivo == 'midia' else res(fim, 'bom', 60)


# --- VCF (vCard) -------------------------------------------------------------------------------------------------------------
_VCF_NOME = re.compile(rb'(?:FN|N)[:;]', re.I)


@validador('vcf')
def vcf(j, off, limite, a):
    """Cadeia de cartões: BEGIN:VCARD, VERSION logo em seguida (2.1, 3.0 ou 4.0), um nome (N ou FN) e END:VCARD. O fim é o
    último END:VCARD da cadeia. A cadeia quebra em qualquer linha que não seja de cartão (texto qualquer, binário, zeros)."""
    linhas = _Linhas(j, off, limite, 1 << 22)
    dentro, cartoes, fim, quebrou, passo, nome = False, 0, 0, False, 0, False
    for l, pos in linhas:
        if not dentro:
            if not l.strip():
                continue
            if l != b'BEGIN:VCARD':
                quebrou = True
                break
            dentro, passo, nome = True, 0, False
            continue
        passo += 1
        if passo == 1:                                      # a primeira linha de dentro do cartão é a VERSION
            if l not in (b'VERSION:2.1', b'VERSION:3.0', b'VERSION:4.0'):
                quebrou = True
                break
        elif l == b'END:VCARD':
            if not nome:
                quebrou = True
                break
            cartoes, fim, dentro = cartoes + 1, pos, False
        elif l.startswith(b'BEGIN:'):                       # cartão dentro de cartão: não é vCard de arquivo
            quebrou = True
            break
        elif _VCF_NOME.match(l):
            nome = True
    if cartoes == 0:
        return None
    if not dentro and (quebrou or linhas.motivo == 'binario'):
        return res(fim, 'bom', 80)
    return res(fim, 'parcial', 50 if linhas.motivo == 'midia' else 40)


# --- ICS (iCalendar) -------------------------------------------------------------------------------------------------------------
_ICS_PROP = re.compile(rb'[A-Za-z][A-Za-z0-9-]*[:;]')
_ICS_COMP = re.compile(rb'[A-Z][A-Z0-9-]{1,30}')


@validador('ics')
def ics(j, off, limite, a):
    """BEGIN:VCALENDAR, uma propriedade na linha seguinte, componentes BEGIN/END bem aninhados, VERSION:2.0 (ou 1.0) e o
    rodapé END:VCALENDAR (bom, fim exato). Sem rodapé: parcial até o último componente fechado."""
    linhas = _Linhas(j, off, limite, 1 << 22, rodape=b'END:VCALENDAR')
    pilha, fim, versao = [], 0, False
    for i, (l, pos) in enumerate(linhas):
        if i == 0:
            if l != b'BEGIN:VCALENDAR':
                return None
            pilha.append(b'VCALENDAR')
        elif i == 1 and not _ICS_PROP.match(l):
            return None
        elif l.startswith(b'BEGIN:'):
            if not _ICS_COMP.fullmatch(l[6:]) or len(pilha) >= 6:
                break
            pilha.append(l[6:])
        elif l.startswith(b'END:'):
            if l[4:] != pilha[-1]:
                break                                       # fecha o que não abriu
            pilha.pop()
            if not pilha:
                return res(pos, 'bom', 100) if versao else None
            if len(pilha) == 1:
                fim = pos
        elif len(pilha) == 1 and l in (b'VERSION:2.0', b'VERSION:1.0'):
            versao = True
    return res(fim, 'parcial', 40) if fim and versao else None
