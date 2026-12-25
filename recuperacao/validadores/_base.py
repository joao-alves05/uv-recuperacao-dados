# -*- coding: utf-8 -*-
"""Base dos validadores do carving: dado um possível início de arquivo, descobrem o fim pelo melhor método do tipo
(tamanho no cabeçalho > estrutura interna > rodapé > tamanho máximo) e conferem se o conteúdo faz sentido.

Cada validador é `f(j, off, limite, assin)`, registrado com `@validador('nome')` (veja _registro.py):
  j       Janela de leitura (só leitura) sobre a origem;
  off     onde o arquivo começaria;
  limite  quantos bytes, no máximo, o arquivo pode ter a partir de off (tamanho_max e fim da mídia);
  assin   a linha da tabela de assinaturas.
Devolve None (não é um arquivo desse tipo) ou um dict com `tamanho`, `estado` (bom | parcial | ruim), `pontuacao`
(0 a 100) e, quando houver, `tipo`, `extensao`, `grupo`, `data` (AAAA-MM-DD HH:MM:SS), `largura`, `altura`.

  bom      estrutura inteira e coerente, do cabeçalho ao fim;
  parcial  o começo é válido mas o fim não está lá (cortado, ou o resto foi sobrescrito); `tamanho` é o trecho válido;
  ruim     achou o arquivo inteiro mas o conteúdo falha numa conferência (por exemplo CRC errado).

Tudo aqui lê bytes alheios: nenhum campo é confiável, todo tamanho é conferido contra `limite` antes de ser usado.
Aqui ficam as peças que mais de uma família usa: Janela, res, u16/u32/u64, os helpers de data e EXIF, o RIFF e o genérico."""
import re
import struct

from ._registro import validador

ZEROS = 4096                      # sequência de zeros que marca o fim de um conteúdo sem estrutura (cortado)


class Janela:
    """Leitura com cache sobre o Leitor (os validadores leem pedaços pequenos, muitas vezes, em ordem)."""

    def __init__(self, leitor, bloco=256 * 1024):
        self.leitor = leitor
        self.tamanho = leitor.tamanho
        self.bloco = bloco
        self._ini = 0
        self._buf = b''
        self.erros = 0

    def ler(self, off, n, cache=True):
        """Até n bytes a partir de off (menos no fim da mídia). Setor ilegível devolve vazio, nunca levanta.
        cache=False lê exatamente n bytes e não troca o bloco em cache (tabelas lidas aos saltos, sem amplificar)."""
        if n <= 0 or off < 0 or off >= self.tamanho:
            return b''
        n = min(n, self.tamanho - off)
        if self._ini <= off and off + n <= self._ini + len(self._buf):
            return self._buf[off - self._ini: off - self._ini + n]
        pedido = n if n >= self.bloco or not cache else min(self.bloco, self.tamanho - off)
        try:
            dados = self.leitor.ler(off, pedido)
        except OSError:
            self.erros += 1
            if pedido == n:
                return b''
            try:
                dados = self.leitor.ler(off, n)
            except OSError:
                return b''
        if n < self.bloco and cache:
            self._ini, self._buf = off, dados
        return dados[:n]


def res(tamanho, estado, pontuacao, **extra):
    d = {'tamanho': int(tamanho), 'estado': estado, 'pontuacao': int(pontuacao)}
    d.update({k: v for k, v in extra.items() if v is not None})
    return d


def u16(b, o=0, le=True):
    return struct.unpack_from('<H' if le else '>H', b, o)[0]


def u32(b, o=0, le=True):
    return struct.unpack_from('<I' if le else '>I', b, o)[0]


def u64(b, o=0, le=True):
    return struct.unpack_from('<Q' if le else '>Q', b, o)[0]


def _data(ano, mes, dia, h=0, mi=0, s=0):
    if 1970 <= ano <= 2100 and 1 <= mes <= 12 and 1 <= dia <= 31 and h < 24 and mi < 60 and s < 62:
        return '%04d-%02d-%02d %02d:%02d:%02d' % (ano, mes, dia, h, mi, min(s, 59))
    return None


def _data_exif(txt):
    m = re.fullmatch(rb'(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})', txt[:19])
    return _data(*(int(x) for x in m.groups())) if m else None


def _ate_zeros(j, ini, fim, corrida=ZEROS):
    """Posição onde começa a primeira corrida de `corrida` zeros em [ini, fim), ou `fim` (ou o fim da mídia)."""
    pos = ini
    alvo = bytes(corrida)
    while pos < fim:
        n = min(1 << 20, fim - pos)
        c = j.ler(pos, n)
        if not c:
            return pos
        k = c.find(alvo)
        if k >= 0:
            return pos + k
        if len(c) < n:
            return pos + len(c)
        pos += max(1, len(c) - corrida + 1)
    return fim


# --- TIFF (e o EXIF dentro do JPEG) ----------------------------------------------------------------------------
TAM_TIPO = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4}


def _ifd_em_memoria(t, le, pos):
    """Entradas (tag, tipo, contagem, campo_valor) de um IFD dentro de `t` (bytes). Lista vazia se não cabe."""
    if pos < 8 or pos + 2 > len(t):
        return []
    n = u16(t, pos, le)
    if n == 0 or n > 2048 or pos + 2 + n * 12 > len(t):
        return []
    return [(u16(t, pos + 2 + k * 12, le), u16(t, pos + 4 + k * 12, le), u32(t, pos + 6 + k * 12, le),
             t[pos + 10 + k * 12: pos + 14 + k * 12]) for k in range(n)]


def _exif_data(t):
    """Data da foto (DateTimeOriginal, senão DateTime) num TIFF/EXIF em memória; None se não achar."""
    if len(t) < 16 or t[:2] not in (b'II', b'MM'):
        return None
    le = t[:2] == b'II'
    if u16(t, 2, le) != 42:
        return None
    ifd0 = _ifd_em_memoria(t, le, u32(t, 4, le))
    candidatos = {}
    for tag, tp, cnt, vf in ifd0:
        if tag == 0x0132 and tp == 2 and cnt == 20:
            candidatos[0x0132] = u32(vf, 0, le)
        if tag == 0x8769:
            for tag2, tp2, cnt2, vf2 in _ifd_em_memoria(t, le, u32(vf, 0, le)):
                if tag2 in (0x9003, 0x9004) and tp2 == 2 and cnt2 == 20:
                    candidatos[tag2] = u32(vf2, 0, le)
    for tag in (0x9003, 0x9004, 0x0132):
        if tag in candidatos:
            d = _data_exif(t[candidatos[tag]: candidatos[tag] + 19])
            if d:
                return d
    return None


# --- RIFF (AVI, WAV) -------------------------------------------------------------------------------------------------
@validador('riff')
def riff(j, off, limite, a):
    forma = a.get('forma', 'WAVE').encode('latin-1')
    h = j.ler(off, 20)
    if len(h) < 20 or h[:4] != b'RIFF' or h[8:12] != forma:
        return None
    esperado = b'fmt ' if forma == b'WAVE' else b'LIST'
    if h[12:16] != esperado:
        return None
    tam = u32(h, 4) + 8
    if tam < 20 or tam > a['tamanho_max']:
        return None
    fim_riff = off + tam
    alcance = min(fim_riff, off + limite)
    # confere o corpo: os pedaços (chunks) têm de se encadear até o fim declarado, sem sair dele
    pos, vistos, inteiro = off + 12, set(), True
    for _ in range(1000000):
        if pos >= alcance - 1:
            break
        c = j.ler(pos, 12)
        if len(c) < 8 or not re.fullmatch(rb'[ -~]{4}', c[:4]):
            inteiro = False
            break
        tam_chunk = u32(c, 4)
        vistos.add(c[:4])
        if c[:4] == b'LIST' and len(c) >= 12:
            vistos.add(c[8:12])
        fim_chunk = pos + 8 + tam_chunk
        if fim_chunk > fim_riff:
            inteiro = False
            break
        pos = fim_chunk + (tam_chunk & 1)
    obrigatorios = (b'fmt ', b'data') if forma == b'WAVE' else (b'hdrl', b'movi')
    if fim_riff > off + limite:
        return res(limite, 'parcial', 50)                    # a mídia acaba antes do fim declarado
    if not inteiro:
        return res(max(20, min(pos, fim_riff) - off), 'parcial', 40)
    if any(o not in vistos for o in obrigatorios):
        return res(tam, 'parcial', 40)
    return res(tam, 'bom', 100)


# --- tabela --------------------------------------------------------------------------------------------------------------
@validador('generico')
def generico(j, off, limite, a):
    """Só com `rodape` na tabela: o arquivo vai até o primeiro rodapé. Sem estrutura para conferir: pontuação baixa."""
    rod = bytes.fromhex(a['rodape'])
    cab = bytes.fromhex(a['cabecalho'])
    pos = off + len(cab)
    fim = off + limite
    while pos < fim:
        n = min(1 << 20, fim - pos)
        c = j.ler(pos, n)
        if not c:
            return None
        i = c.find(rod)
        if i >= 0:
            return res(pos + i + len(rod) - off, 'bom', 60)
        if len(c) < n:
            return None
        pos += max(1, len(c) - len(rod) + 1)
    return None
