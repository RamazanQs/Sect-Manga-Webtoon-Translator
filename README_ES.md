# Webtoon Ceviri

Una aplicación sencilla de Windows para traducir páginas de webtoon y leerlas de arriba abajo.

[English](README.md) | [Türkçe](README_TR.md) | [简体中文](README_ZH.md) | Español | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | [Português](README_PT.md) | [Indonesia](README_ID.md) | [Tiếng Việt](README_VI.md)

## Sobre este proyecto

Este proyecto se hizo con ayuda de inteligencia artificial.

Está inspirado en [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) y usa código de ese proyecto. BallonsTranslator es un proyecto de código abierto aparte. Esta aplicación no es una versión oficial de BallonsTranslator.

El autor no es desarrollador de software. Es una aplicación sencilla para resolver un problema del autor y de otros lectores: conseguir un capítulo, traducirlo y leer el resultado sin que las páginas se desarmen.

La traducción automática puede equivocarse. Si compartes páginas traducidas y nadie las ha revisado, indica que son traducción automática.

## Demostración

Así se usa la aplicación. Se abren las páginas, se previsualiza la página seleccionada y se puede editar una página:

![Abrir páginas, previsualizar una traducción y editar una página](docs/kullanim.gif)

Resultados de la traducción. La página de la izquierda es el original. La de la derecha es la traducción automática:

![Páginas originales junto a las páginas traducidas](docs/sonuc.gif)

Lectura del capítulo guardado de arriba abajo. Pulsa F para cambiar entre la traducción y el original:

![Leer el capítulo y cambiar con F](docs/okuma.gif)

Estas imágenes son ejemplos de un capítulo traducido automáticamente.

## Qué hace

- Abre un PDF, imágenes o una carpeta de páginas.
- Muestra las páginas para reordenarlas o quitarlas.
- La vista previa traduce solo la página seleccionada.
- Traduce todas las páginas y guarda el resultado.
- Crea un lector vertical, `oku.html`. Pulsa `F` para cambiar entre la página original y la traducción.
- También puede guardar las páginas traducidas como PDF.
- Incluye la extensión Webtoon PDF Downloader para guardar las imágenes del webtoon como PDF.

El paquete completo ya incluye el motor. No hace falta instalar BallonsTranslator por separado.

## Requisitos

- Windows 10 o Windows 11, 64 bits
- El paquete completo, con la carpeta `motor` junto a la aplicación
- Una GPU NVIDIA es opcional. Si no hay CUDA, la traducción usa la CPU y es más lenta.

Este paquete de Windows no funciona en macOS.

## Abrir la aplicación

1. Deja juntos `Launch Webtoon Translator.bat`, `app`, `fonts` y `motor`.
2. Haz doble clic en `Launch Webtoon Translator.bat`.
3. En el primer inicio, espera a que se descarguen el motor y los modelos. Los inicios siguientes no vuelven a descargarlos. No hace falta otro programa de traducción.

El paquete pequeño descarga el motor en el primer inicio, así que el archivo se mantiene pequeño. GitHub no puede guardar en el repositorio normal archivos de más de 100 MB. El código de este repositorio es la aplicación, la extensión, las fuentes y el código modificado del motor. Descarga el paquete ejecutable de Windows desde la página de [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases).

## Guardar el capítulo como PDF

Puedes usar un PDF que ya tengas.

Si el capítulo está abierto en el navegador, puedes usar la extensión incluida o cualquier extensión de web a PDF o Save as PDF.

### Extensión incluida: Webtoon PDF Downloader

1. Abre `chrome://extensions` en Chrome, o `edge://extensions` en Edge.
2. Activa el modo de desarrollador.
3. Pulsa Cargar descomprimida.
4. Selecciona la carpeta `Webtoon PDF Downloader`.
5. Abre el capítulo del webtoon.
6. Pulsa la extensión.
7. Pulsa Buscar imágenes y luego Guardar las imágenes seleccionadas como PDF.
8. También puedes pulsar Guardar esta página como PDF. Si se encuentran imágenes del webtoon, cada página del PDF usa el tamaño de esa imagen.

El PDF se guarda en Descargas con el título de la página.

### Cualquier otra extensión PDF

Si lo prefieres, usa cualquier extensión de web a PDF, Save as PDF o imprimir a PDF. Guarda el capítulo como PDF y ábrelo en Webtoon Ceviri. La extensión incluida es opcional.

## Traducir

1. Pulsa Elegir PDF, o elige imágenes o una carpeta.
2. Revisa el orden. Pulsa un número de página para cambiarlo. Usa la papelera para quitar una página.
3. Selecciona una página y pulsa Vista previa para traducir solo esa página.
4. Si la vista previa está bien, pulsa Traducir y guardar.
5. Espera a que termine. La primera vez puede tardar más mientras arranca el motor.

Ajustes:

- Elige el idioma de la aplicación y el idioma de traducción.
- Elige una fuente. El texto de ejemplo cambia con la fuente.
- La clave API de Yandex es opcional. Si está vacía, se usa Yandex sin clave.
- ChatGPT y Gemini necesitan tu propia clave API.
- El glosario es opcional. Una entrada por línea: `origen->traducción`

## Leer el resultado

1. Abre la carpeta de salida.
2. Abre `oku.html` para leer el capítulo de arriba abajo.
3. Pulsa `F`, o usa el botón, para cambiar entre la traducción y el original.
4. Si se pidió un PDF, la misma carpeta también contiene el PDF traducido.

Si una página se ve mal, abre Editar páginas, corrígela y vuelve a guardar esa página.

## Licencia

BallonsTranslator usa la Licencia Pública General de GNU v3. Como esta aplicación incluye y modifica ese motor, se publica con la misma licencia. Ver [LICENSE](LICENSE).

## Créditos

- [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) de dmMaze, el motor de traducción de cómics en el que se basa esta aplicación.
- Las fuentes incluidas sirven para rotular la traducción. Si las redistribuyes, conserva la licencia original de cada fuente.
