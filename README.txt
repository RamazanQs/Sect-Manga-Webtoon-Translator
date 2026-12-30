Webtoon Translator
==================

This file explains the app in English.
The Turkish instructions are in OKUBENI.txt.

What this is
This is a simple Windows app for translating webtoon pages and reading them from top to bottom.
It was made with AI assistance. It is inspired by BallonsTranslator and uses that project's engine code.
The author is not a software developer. The app is meant to solve a reading and translation problem, not to replace a professional translator.

What you need
- Windows 10 or Windows 11, 64-bit
- The small package, with the motor folder next to the app
- Internet on the first start
- A PDF, images, or a folder of webtoon pages

The Windows package does not run on a Mac.

1. Save the chapter as a PDF
You can use a PDF you already have.

If the chapter is open in the browser, you can save it as a PDF in either of these ways:
- Use the included Webtoon PDF Downloader extension.
- Use any other web-to-PDF, Save as PDF, or print-to-PDF extension.

The included extension is optional. Any PDF of the chapter is enough.

Install the included extension
1. Open Chrome and go to chrome://extensions, or open Edge and go to edge://extensions.
2. Turn on Developer mode.
3. Click Load unpacked.
4. Select the Webtoon PDF Downloader folder.
5. Open the webtoon chapter in the browser.
6. Click the extension button.
7. Click Find images. Check the small previews.
8. Click Save selected images as PDF.
   Save this page as PDF also works. If webtoon images are found, each PDF page keeps the image's own size.
9. The PDF is saved in Downloads, using the page title as the file name.

If you use another extension, save the chapter as a PDF and continue with that file.

2. Open the app
1. Keep Launch Webtoon Translator.bat, app, fonts, and motor in the same folder.
2. Double-click Launch Webtoon Translator.bat.
3. On the first start, leave the window open while the engine packages and models download.
4. You do not need to install BallonsTranslator separately.

3. Translate
1. Click Choose PDF and select the chapter PDF.
   You can also choose images or a folder.
2. The pages appear in the window.
3. Click a page number if you need to change the order.
4. Use the trash button to remove a page you do not want.
5. Select one page and click Preview. Only that page is translated.
6. If the preview is acceptable, click Translate and save.
7. Wait until the progress finishes. The first translation can take longer.

Useful settings
- App language and translation language
- Font, with a live sample
- Optional Yandex API key. Leave it empty to use keyless Yandex translation.
- ChatGPT or Gemini, only if you enter your own API key
- Optional glossary, one line per entry: source->translation

4. Read
1. Open the output folder.
2. Open oku.html to read the chapter from top to bottom.
3. Press F to switch between the translation and the original page.
4. If PDF output is enabled, the translated PDF is in the same folder.

If a page is wrong, open Edit pages, correct it, and save that page.

Machine translation can make mistakes. Check important pages before you share them.

License
This project is licensed under the GNU General Public License v3. See LICENSE.
