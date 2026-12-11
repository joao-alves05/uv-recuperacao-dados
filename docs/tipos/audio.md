# Tipos: audio

Gerado por `python -m recuperacao.lista_tipos` a partir de `recuperacao/assinaturas/audio.json`. Não edite à mão.

| Tipo | Extensão | Grupo | Cabeçalho (hex) | Offset | Rodapé (hex) | Tamanho máx. (bytes) | Validador | Nota |
|---|---|---|---|---|---|---|---|---|
| WAV | wav | audio | 52494646 | 0 |  | 4294967296 | riff |  |
| MP3 | mp3 | audio | 494433 | 0 |  | 268435456 | mp3 |  |
| MP3 | mp3 | audio | FFFB | 0 |  | 268435456 | mp3_sem_id3 | sem ID3: 12 ou mais quadros seguidos com os mesmos parâmetros |
| MP3 | mp3 | audio | FFFA | 0 |  | 268435456 | mp3_sem_id3 | sem ID3: 12 ou mais quadros seguidos com os mesmos parâmetros |
| MP3 | mp3 | audio | FFF3 | 0 |  | 268435456 | mp3_sem_id3 | sem ID3: 12 ou mais quadros seguidos com os mesmos parâmetros |
| MP3 | mp3 | audio | FFF2 | 0 |  | 268435456 | mp3_sem_id3 | sem ID3: 12 ou mais quadros seguidos com os mesmos parâmetros |
| AAC | aac | audio | FFF1 | 0 |  | 268435456 | aac_adts | ADTS: 10 ou mais quadros seguidos pelo comprimento de 13 bits |
| AAC | aac | audio | FFF9 | 0 |  | 268435456 | aac_adts | ADTS: 10 ou mais quadros seguidos pelo comprimento de 13 bits |
| AAC | aac | audio | FFF0 | 0 |  | 268435456 | aac_adts | ADTS: 10 ou mais quadros seguidos pelo comprimento de 13 bits |
| AAC | aac | audio | FFF8 | 0 |  | 268435456 | aac_adts | ADTS: 10 ou mais quadros seguidos pelo comprimento de 13 bits |
| AMR | amr | audio | 2321414D520A | 0 |  | 134217728 | amr | quadros pela tabela de tamanho do modo (FT) |
| AMR-WB | awb | audio | 2321414D522D57420A | 0 |  | 134217728 | amr | quadros pela tabela de tamanho do modo (FT) |
| AIFF | aiff | audio | 41494646 | 8 |  | 4294967296 | aiff | FORM + tamanho BE + 8; o cabeçalho é a forma AIFF no offset 8 |
| AIFC | aifc | audio | 41494643 | 8 |  | 4294967296 | aiff | FORM + tamanho BE + 8; o cabeçalho é a forma AIFC no offset 8 |
| MIDI | mid | audio | 4D54686400000006 | 0 |  | 33554432 | midi | soma das trilhas MTrk declaradas, cada uma terminando em FF 2F 00 |
| OGG | ogg | audio | 4F676753 | 0 |  | 536870912 | ogg |  |
| FLAC | flac | audio | 664C6143 | 0 |  | 1073741824 | flac |  |
