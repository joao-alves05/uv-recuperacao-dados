# -*- coding: utf-8 -*-
"""Sistemas de arquivos em Python puro, só leitura (fase 4).

    from recuperacao.sa import detectar
    vol = detectar(leitor, inicio, tamanho)       # Volume ou None
    for e in vol.varrer(): ...                    # Entrada: nome, caminho, apagado, tamanho, estado, runs...
    for pedaco in vol.ler(e): ...
"""
from .base import ErroSA, Entrada, Volume


class ErroLeitura(OSError):
    """Não consegui LER a mídia ao reconhecer o sistema de arquivos (diferente de "não é nenhum formato conhecido")."""


class _Espiao:
    """Passa as leituras ao leitor de verdade e anota as que falharam (OSError), mesmo que o `reconhecer` de cada formato
    engula a exceção para tentar o próximo: assim falha de leitura não vira "não reconheci" em silêncio."""

    def __init__(self, leitor):
        self._leitor, self.falhas, self.ativo = leitor, [], True

    def ler(self, offset, n):
        try:
            return self._leitor.ler(offset, n)
        except OSError as e:
            if self.ativo and len(self.falhas) < 8:
                self.falhas.append((offset, str(e)))
            raise

    def __getattr__(self, nome):
        return getattr(self._leitor, nome)


def detectar(leitor, inicio=0, tamanho=None, todas_sessoes=False):
    """Reconhece o sistema de arquivos que começa em `inicio` e devolve o Volume, ou None. `todas_sessoes` só vale
    para o UDF (procura âncoras no disco inteiro, para achar a última sessão).
    Falha de leitura (OSError) durante o reconhecimento: sem volume, levanta `ErroLeitura`; com volume (por exemplo o UDF
    não abriu por causa de um setor ruim e a ISO "ponte" abriu), o volume sai com AVISO em `limitacao` e conta em
    `ilegiveis`. Só quando a leitura funcionou e nada bateu é que devolve None."""
    from . import exfat, ext, fat, hfs, iso, ntfs, outros, udf
    espiao = _Espiao(leitor)
    vol = None
    try:
        for modulo in (exfat, ntfs, fat, ext, udf, iso, hfs, outros):     # UDF antes da ISO: disco ponte lista o UDF
            vol = (modulo.reconhecer(espiao, inicio, tamanho, todas_sessoes) if modulo is udf
                   else modulo.reconhecer(espiao, inicio, tamanho))
            if vol is not None:
                break
    finally:
        espiao.ativo = False
    if vol is not None:
        vol.leitor = leitor
    if espiao.falhas:
        onde, motivo = espiao.falhas[0]
        texto = 'erro de leitura ao reconhecer o sistema de arquivos (byte %d: %s)' % (onde, motivo)
        if vol is None:
            raise ErroLeitura(texto)
        vol.limitacao = '%s AVISO: %s; a lista pode estar incompleta ou ser de uma versão antiga.' % (vol.limitacao, texto)
        vol.perdeu('reconhecimento do sistema de arquivos')
    return vol
