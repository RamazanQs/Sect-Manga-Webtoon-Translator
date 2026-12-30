# Webtoon Ceviri

一个简单的 Windows 应用，用来翻译条漫页面，并从上往下阅读。

[English](README.md) | [Türkçe](README_TR.md) | 简体中文 | [Español](README_ES.md) | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | [Português](README_PT.md) | [Indonesia](README_ID.md) | [Tiếng Việt](README_VI.md)

## 关于本项目

本项目在人工智能协助下完成。

它受到 [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) 的启发，并使用了该项目的代码。BallonsTranslator 是独立的开源项目。本应用不是 BallonsTranslator 的官方版本。

作者不是软件开发者。这是一个简单的应用，用来解决作者和其他读者都会遇到的问题：拿到一话条漫，翻译它，并在页面不散开的情况下阅读结果。

机器翻译可能出错。如果公开分享译页，且没有人工校对，请注明这是机器翻译。

## 演示

应用的用法。打开页面，预览选中的一页，也可以编辑页面：

![打开页面、预览翻译并编辑页面](docs/kullanim.gif)

翻译结果。左边是原页，右边是机器翻译：

![原页和译页并排](docs/sonuc.gif)

从上往下阅读保存的章节。按 F 可在译文和原图之间切换：

![阅读章节并用 F 切换](docs/okuma.gif)

这些图片来自一章机器翻译的示例。

## 功能

- 打开 PDF、图片或页面文件夹。
- 显示页面，可调整顺序或删除页面。
- 预览只翻译当前选中的页面。
- 翻译全部页面并保存结果。
- 生成竖向阅读页 `oku.html`。按 `F` 可在原图和译文之间切换。
- 也可以把译文保存为 PDF。
- 附带 Webtoon PDF Downloader 扩展，用来把条漫图片保存为 PDF。

完整包已经包含翻译引擎，不必另外安装 BallonsTranslator。

## 要求

- Windows 10 或 Windows 11，64 位
- 完整包，且 `motor` 文件夹与应用放在一起
- NVIDIA 显卡可选。没有 CUDA 时使用 CPU，速度更慢。

这个 Windows 包不能在 macOS 上运行。

## 启动

1. 把 `Launch Webtoon Translator.bat`、`app`、`fonts` 和 `motor` 放在一起。
2. 双击 `Launch Webtoon Translator.bat`。
3. 第一次打开时，请等引擎组件和模型下载完成。以后打开不会再下载。不需要另装翻译程序。

小包装在第一次启动时下载引擎，所以文件本身不大。GitHub 普通仓库不能存放超过 100 MB 的文件。本仓库中的源码包括应用、浏览器扩展、字体和修改过的引擎代码。可运行的 Windows 包可从 [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases) 页面下载。

## 把章节保存为 PDF

已有 PDF 可以直接使用。

如果章节在浏览器里，可以使用自带扩展，也可以使用任何网页转 PDF 或 Save as PDF 扩展。

### 自带扩展：Webtoon PDF Downloader

1. 在 Chrome 打开 `chrome://extensions`，或在 Edge 打开 `edge://extensions`。
2. 打开开发者模式。
3. 选择加载已解压的扩展程序。
4. 选择 `Webtoon PDF Downloader` 文件夹。
5. 打开条漫章节。
6. 点击扩展。
7. 点击查找图片，然后保存所选图片为 PDF。
8. 也可以点击将此页保存为 PDF。如果找到条漫图片，每个 PDF 页面使用该图片自己的尺寸。

PDF 会保存到“下载”文件夹，文件名使用页面标题。

### 其他 PDF 扩展

也可以使用任何网页转 PDF、Save as PDF 或打印为 PDF 的扩展。先把章节保存为 PDF，再在 Webtoon Ceviri 中打开。自带扩展不是必须的。

## 翻译

1. 点击选择 PDF，或选择图片、文件夹。
2. 检查页面顺序。点击页码可调整顺序。用垃圾桶按钮删除页面。
3. 选中一页并点击预览，只翻译这一页。
4. 预览可以接受后，点击翻译并保存。
5. 等待完成。第一次运行时引擎启动可能更久。

设置：

- 选择应用语言和翻译语言。
- 选择字体。示例文字会跟着字体变化。
- Yandex API 密钥可选。留空时使用无需密钥的 Yandex 翻译。
- ChatGPT 和 Gemini 需要你自己的 API 密钥。
- 术语表可选。每行一条：`原文->译文`

## 阅读结果

1. 打开输出文件夹。
2. 打开 `oku.html`，从上往下阅读。
3. 按 `F` 或点击按钮，在译文和原图之间切换。
4. 如果要求生成 PDF，同一文件夹里还有译文 PDF。

如果某一页不对，打开“编辑页面”，修改后重新保存该页。

## 许可证

BallonsTranslator 使用 GNU 通用公共许可证 v3。本应用包含并修改了该引擎，因此以同一许可证发布。见 [LICENSE](LICENSE)。

## 致谢

- dmMaze 的 [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator)，本应用所基于的漫画翻译引擎。
- 附带字体用于嵌字。再次分发时请保留各字体的原始许可证。
