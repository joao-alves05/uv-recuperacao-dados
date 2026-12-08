# Tipos: email_banco

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/email_banco.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| SQLITE | sqlite | banco | 53514C69746520666F726D6174203300 | 0 |  | 4294967296 | sqlite |  |
| PST | pst | documento | 2142444E | 0 |  | 68719476736 | pst | Outlook PST/OST/PAB (!BDN): o fim vem do ibFileEof do cabeçalho; tipo e extensão pelo wMagicClient |
