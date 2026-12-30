# Webtoon Ceviri

Um aplicativo simples para Windows que traduz páginas de webtoon e permite lê-las de cima para baixo.

[English](README.md) | [Türkçe](README_TR.md) | [简体中文](README_ZH.md) | [Español](README_ES.md) | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | Português | [Indonesia](README_ID.md) | [Tiếng Việt](README_VI.md)

## Sobre este projeto

Este projeto foi feito com ajuda de inteligência artificial.

Ele se inspira no [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) e usa código desse projeto. O BallonsTranslator é um projeto de código aberto separado. Este aplicativo não é uma versão oficial do BallonsTranslator.

O autor não é desenvolvedor de software. É um aplicativo simples para resolver um problema do autor e de outros leitores: obter um capítulo, traduzir e ler o resultado sem as páginas se desfazerem.

A tradução automática pode errar. Se você compartilhar páginas traduzidas e ninguém as tiver revisado, diga que são tradução automática.

## Demonstração

Como o aplicativo é usado. As páginas são abertas, a página selecionada é pré-visualizada e uma página pode ser editada:

![Abrir páginas, pré-visualizar uma tradução e editar uma página](docs/kullanim.gif)

Resultados da tradução. A página da esquerda é o original. A da direita é a tradução automática:

![Páginas originais ao lado das páginas traduzidas](docs/sonuc.gif)

Leitura do capítulo salvo de cima para baixo. Pressione F para alternar entre a tradução e o original:

![Ler o capítulo e alternar com F](docs/okuma.gif)

Estas imagens são exemplos de um capítulo traduzido automaticamente.

## O que faz

- Abre um PDF, imagens ou uma pasta de páginas.
- Mostra as páginas para reordenar ou remover.
- A prévia traduz só a página selecionada.
- Traduz todas as páginas e salva o resultado.
- Cria um leitor vertical, `oku.html`. A tecla `F` alterna entre a página original e a tradução.
- Também pode salvar as páginas traduzidas em PDF.
- Inclui a extensão Webtoon PDF Downloader para salvar as imagens do webtoon em PDF.

O pacote completo já traz o motor. Não é preciso instalar o BallonsTranslator à parte.

## Requisitos

- Windows 10 ou Windows 11, 64 bits
- O pacote completo, com a pasta `motor` ao lado do aplicativo
- Uma GPU NVIDIA é opcional. Sem CUDA, a tradução usa a CPU e fica mais lenta.

Este pacote do Windows não roda no macOS.

## Abrir o aplicativo

1. Mantenha juntos `Launch Webtoon Translator.bat`, `app`, `fonts` e `motor`.
2. Dê dois cliques em `Launch Webtoon Translator.bat`.
3. Na primeira abertura, espere o download do motor e dos modelos. As aberturas seguintes não baixam de novo. Não é preciso outro programa de tradução.

O pacote pequeno baixa o motor na primeira abertura, então o arquivo continua pequeno. O GitHub não guarda no repositório comum arquivos com mais de 100 MB. O código deste repositório é o aplicativo, a extensão, as fontes e o código modificado do motor. Baixe o pacote executável do Windows na página de [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases).

## Salvar o capítulo em PDF

Você pode usar um PDF que já tenha.

Se o capítulo estiver aberto no navegador, use a extensão incluída ou qualquer extensão de página para PDF ou Save as PDF.

### Extensão incluída: Webtoon PDF Downloader

1. Abra `chrome://extensions` no Chrome, ou `edge://extensions` no Edge.
2. Ative o modo do desenvolvedor.
3. Clique em Carregar sem compactação.
4. Selecione a pasta `Webtoon PDF Downloader`.
5. Abra o capítulo do webtoon.
6. Clique na extensão.
7. Clique em Localizar imagens e depois em Salvar as imagens selecionadas como PDF.
8. Também dá para clicar em Salvar esta página como PDF. Se imagens do webtoon forem encontradas, cada página do PDF usa o tamanho daquela imagem.

O PDF é salvo em Downloads com o título da página.

### Qualquer outra extensão de PDF

Se preferir, use qualquer extensão de página para PDF, Save as PDF ou impressão em PDF. Salve o capítulo como PDF e abra esse arquivo no Webtoon Ceviri. A extensão incluída é opcional.

## Traduzir

1. Clique em Escolher PDF, ou escolha imagens ou uma pasta.
2. Confira a ordem. Clique no número da página para mudá-la. Use a lixeira para remover uma página.
3. Selecione uma página e clique em Prévia para traduzir só essa página.
4. Se a prévia estiver boa, clique em Traduzir e salvar.
5. Espere terminar. A primeira execução pode demorar mais.

Configurações:

- Idioma do aplicativo e idioma da tradução
- Fonte, com um exemplo ao vivo
- A chave de API do Yandex é opcional. Se ficar vazia, o aplicativo usa o Yandex sem chave.
- ChatGPT e Gemini precisam da sua própria chave de API
- O glossário é opcional. Uma entrada por linha: `origem->tradução`

## Ler o resultado

1. Abra a pasta de saída.
2. Abra `oku.html` para ler o capítulo de cima para baixo.
3. Pressione `F`, ou use o botão, para alternar entre a tradução e o original.
4. Se um PDF foi pedido, a mesma pasta também tem o PDF traduzido.

Se uma página estiver errada, abra Editar páginas, corrija e salve essa página de novo.

## Licença

O BallonsTranslator usa a Licença Pública Geral GNU v3. Como este aplicativo inclui e modifica esse motor, ele é publicado sob a mesma licença. Veja [LICENSE](LICENSE).

## Créditos

- [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator), de dmMaze, o motor de tradução de quadrinhos em que este aplicativo se baseia.
- As fontes incluídas servem para a diagramação da tradução. Ao redistribuir, mantenha a licença original de cada fonte.
