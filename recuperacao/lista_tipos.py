# -*- coding: utf-8 -*-
"""Gera a lista de tipos que o carving reconhece: `docs/tipos/<familia>.md`, a partir de `recuperacao/assinaturas/*.json`.

    python -m recuperacao.lista_tipos             # reescreve os .md
    python -m recuperacao.lista_tipos --conferir  # só confere (sai com 1 se estiverem desatualizados)

Nunca edite os .md à mão: a descrição de cada tipo vai no campo `nota` da linha do JSON."""
import json
import os
import sys

from . import carving
from .validadores import FAMILIAS

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PASTA_DOCS = os.path.join(RAIZ, 'docs', 'tipos')


def _celula(v):
    return str(v).replace('|', '\\|').replace('\n', ' ')


def texto_da_familia(familia, pasta=carving.CAMINHO_PADRAO):
    with open(os.path.join(pasta, familia + '.json'), encoding='utf-8') as f:
        linhas = json.load(f)['assinaturas']
    t = ['# Tipos: %s' % familia, '',
         'Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/%s.json`. Não edite à mão.' % familia,
         '']
    if not linhas:
        t.append('Nenhum tipo ainda.')
    else:
        t += ['| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |',
              '|---|---|---|---|---|---|---|---|---|']
        for l in linhas:
            t.append('| ' + ' | '.join(_celula(x) for x in (
                l.get('tipo'), l.get('extensao'), l.get('grupo'), l.get('cabecalho'), l.get('cabecalho_offset', 0),
                l.get('rodape') or '', l.get('tamanho_max'), l.get('validar') or 'generico', l.get('nota') or '')) + ' |')
    return '\n'.join(t) + '\n'


def textos(pasta=carving.CAMINHO_PADRAO):
    """{nome do .md: conteúdo} de todas as famílias."""
    return {f + '.md': texto_da_familia(f, pasta) for f in FAMILIAS}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    novos = textos()
    if '--conferir' in argv:
        ruins = []
        for nome, conteudo in novos.items():
            try:
                with open(os.path.join(PASTA_DOCS, nome), encoding='utf-8', newline='') as f:
                    atual = f.read().replace('\r\n', '\n')
            except OSError:
                atual = None
            if atual != conteudo:
                ruins.append(nome)
        for nome in ruins:
            print('desatualizado:', nome)
        return 1 if ruins else 0
    os.makedirs(PASTA_DOCS, exist_ok=True)
    for nome, conteudo in novos.items():
        with open(os.path.join(PASTA_DOCS, nome), 'w', encoding='utf-8', newline='\n') as f:
            f.write(conteudo)
        print('escrito:', os.path.join('docs', 'tipos', nome))
    return 0


if __name__ == '__main__':
    sys.exit(main())
