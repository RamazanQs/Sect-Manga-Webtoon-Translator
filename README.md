# Webtoon Ceviri

A simple Windows app for translating webtoon pages and reading them from top to bottom.

English | [Türkçe](README_TR.md) | [简体中文](README_ZH.md) | [Español](README_ES.md) | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | [Português](README_PT.md) | [Indonesia](README_ID.md) | [Tiếng Việt](README_VI.md)

## About this project

This project was made with AI assistance.

It is inspired by, and uses code from, [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator). BallonsTranslator is a separate open-source project. This app is not an official BallonsTranslator release.

The author is not a software developer. This is a simple app made to solve a problem the author ran into, and that other readers run into too: getting a webtoon chapter, translating it, and reading the result without the pages falling apart.

Machine translation can be wrong. If you share translated pages, say that they were machine translated unless a person has checked them.

## Demo

How the app is used. Pages are opened, the selected page is previewed, and a page can be edited:

![Opening pages, previewing a translation, and editing a page](docs/kullanim.gif)

Translation results. The left page is the original. The right page is the machine translation:

![Original pages beside the translated pages](docs/sonuc.gif)

Reading the saved chapter from top to bottom. Press F to switch between the translation and the original:

![Reading the chapter and switching with F](docs/okuma.gif)

These pictures are examples from a machine-translated chapter.

## What it does

- Opens a PDF, images, or a folder of pages.
- Shows the pages so you can reorder or remove them.
- Translates the selected page for preview.
- Translates every page and saves the result.
- Writes a vertical reader, `oku.html`. Press `F` to switch between the original page and the translation.
- Can also save the translated pages as a PDF.
- Includes a small browser extension, Webtoon PDF Downloader, for saving webtoon images as a PDF.

The small package does not include the large engine files. The first time you open the app, it downloads them. After that, the app works on its own. You do not need to install BallonsTranslator separately.

## Requirements

- Windows 10 or Windows 11, 64-bit
- The small package, including the `motor` folder next to the app
- Internet on the first start, so the engine packages and models can be downloaded
- An NVIDIA GPU is optional. If CUDA is not available, translation uses the CPU and is slower.

This Windows package does not run on macOS.

## Start the app

1. Keep `Launch Webtoon Translator.bat`, the `app` folder, the `fonts` folder, and the `motor` folder together.
2. Double-click `Launch Webtoon Translator.bat`.
3. On the first start, leave the window open while the engine packages and models download. This can take a while.
4. The app opens. Later starts do not download the engine again. No separate translation program is required.

The small package stays small because the engine runtime and models are downloaded on the first start. GitHub cannot store those runtime files in the normal repository, because several of them are larger than 100 MB. The source in this repository is the app, the browser extension, the fonts, and the modified engine code. The runnable Windows package is prepared separately and is not published until the repository owner says to publish it.

## Get the chapter as a PDF

You can use any PDF you already have.

To save a webtoon page from the browser, you can use the included extension or any other web-to-PDF or Save as PDF extension.

### Included extension: Webtoon PDF Downloader

1. Open `chrome://extensions` in Chrome, or `edge://extensions` in Edge.
2. Turn on Developer mode.
3. Click Load unpacked.
4. Select the `Webtoon PDF Downloader` folder.
5. Open the webtoon chapter.
6. Click the extension.
7. Click Find images, then Save selected images as PDF.
8. You can also click Save this page as PDF. If webtoon images are found, each PDF page uses that image's own size.

The PDF is saved in Downloads and named after the page title.

### Any other PDF extension

If you prefer, use any web-to-PDF, Save as PDF, or print-to-PDF extension. Save the chapter as a PDF, then open that PDF in Webtoon Ceviri. The included extension is optional.

## Translate

1. Click Choose PDF, or choose images or a folder.
2. Check the page order. Click a page number to change the order. Use the trash button to remove a page.
3. Select a page and click Preview to translate only that page.
4. If the preview looks right, click Translate and save.
5. Wait until the app finishes. The first run can take longer while the engine starts.

Settings:

- Choose the app language and the translation language.
- Choose a font. The sample text updates with the selected font.
- A Yandex API key is optional. If the key is empty, the app uses keyless Yandex translation.
- ChatGPT and Gemini need your own API key.
- A glossary is optional. Write one entry per line: `source->translation`

## Read the result

1. Open the output folder.
2. Open `oku.html` to read the chapter from top to bottom.
3. Press `F`, or use the button, to switch between the translation and the original.
4. If a PDF was requested, the same folder also contains the translated PDF.

If a page looks wrong, open Edit pages, fix it, and save that page again.

## License

BallonsTranslator is licensed under the GNU General Public License v3. Because this app includes and modifies that engine, this project is released under the same license. See [LICENSE](LICENSE).

## Credits

- [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) by dmMaze, for the comic translation engine this app is built on.
- The bundled fonts are included for translation lettering. Keep each font with its original license when you redistribute it.
