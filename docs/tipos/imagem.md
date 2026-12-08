# Tipos: imagem

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/imagem.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| JPG | jpg | foto | FFD8FF | 0 | FFD9 | 134217728 | jpg |  |
| PNG | png | foto | 89504E470D0A1A0A | 0 | 49454E44AE426082 | 134217728 | png |  |
| GIF | gif | foto | 47494638 | 0 | 003B | 67108864 | gif |  |
| BMP | bmp | foto | 424D | 0 |  | 268435456 | bmp |  |
| WEBP | webp | foto | 52494646 | 0 |  | 268435456 | webp | RIFF com forma WEBP; o fim é o tamanho do RIFF + 8, conferindo os pedaços VP8, VP8L e VP8X |
