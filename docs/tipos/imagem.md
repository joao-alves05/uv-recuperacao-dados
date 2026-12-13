# Tipos: imagem

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/imagem.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| JPG | jpg | foto | FFD8FF | 0 | FFD9 | 134217728 | jpg |  |
| PNG | png | foto | 89504E470D0A1A0A | 0 | 49454E44AE426082 | 134217728 | png |  |
| GIF | gif | foto | 47494638 | 0 | 003B | 67108864 | gif |  |
| BMP | bmp | foto | 424D | 0 |  | 268435456 | bmp |  |
| WEBP | webp | foto | 52494646 | 0 |  | 268435456 | webp | RIFF com forma WEBP; o fim é o tamanho do RIFF + 8, conferindo os pedaços VP8, VP8L e VP8X |
| ICO | ico | foto | 00000100 | 0 |  | 33554432 | ico | Ícone; cabeçalho curto, então a estrutura é conferida inteira (contagem 1 a 64, primeira imagem após o diretório, cada imagem em PNG ou bitmap); o fim é o maior deslocamento + tamanho |
| CUR | cur | foto | 00000200 | 0 |  | 33554432 | ico | Cursor; mesma estrutura do ícone, com o ponto quente no lugar de planos e bits |
| DICOM | dcm | foto | 4449434D | 128 |  | 2147483648 | dicom | Exame médico; DICM depois de 128 bytes de preâmbulo; percorre os elementos pelo comprimento até o dado da imagem (ou o delimitador FFFE,E0DD); conjunto comprimido (deflate) não é reconhecido |
| PSD | psd | foto | 3842505300010000 | 0 |  | 2147483648 | psd | Photoshop; 8BPS e versão 1; percorre as seções com comprimento e acha o fim pela imagem crua (largura x altura x canais x profundidade) ou pela tabela de contagens do RLE; ZIP sai parcial |
| PSB | psb | foto | 3842505300020000 | 0 |  | 4294967296 | psd | Photoshop documento grande; mesma estrutura do PSD, com comprimentos de 8 bytes nas camadas e contagens de 4 bytes no RLE |
| ICNS | icns | foto | 69636E73 | 0 |  | 67108864 | icns | Ícone do macOS; icns e tamanho total big-endian; confere os elementos encadeados até o fim |
| SVG | svg | foto | 3C737667 | 0 | 3C2F7376673E | 16777216 | svg | Imagem vetorial em texto; <svg com o espaço de nomes do SVG nos primeiros 512 bytes; o fim é o </svg> que fecha o primeiro; sem ele, parcial; teto de 16 MiB |
