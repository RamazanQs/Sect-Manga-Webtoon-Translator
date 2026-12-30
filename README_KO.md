# Webtoon Ceviri

웹툰 페이지를 번역하고 위에서 아래로 읽기 위한 간단한 Windows 앱입니다.

[English](README.md) | [Türkçe](README_TR.md) | [简体中文](README_ZH.md) | [Español](README_ES.md) | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | 한국어 | [Português](README_PT.md) | [Indonesia](README_ID.md) | [Tiếng Việt](README_VI.md)

## 이 프로젝트에 대해

이 프로젝트는 AI의 도움을 받아 만들어졌습니다.

[BallonsTranslator](https://github.com/dmMaze/BallonsTranslator)에서 영감을 받았고, 그 프로젝트의 코드를 사용합니다. BallonsTranslator는 별도의 오픈 소스 프로젝트입니다. 이 앱은 BallonsTranslator의 공식 버전이 아닙니다.

작성자는 소프트웨어 개발자가 아닙니다. 작성자와 같은 문제를 겪는 독자를 위한 간단한 앱입니다. 웹툰 한 편을 구하고, 번역하고, 페이지가 흐트러지지 않게 읽는 일입니다.

기계 번역은 틀릴 수 있습니다. 번역된 페이지를 공개하고 사람이 확인하지 않았다면 기계 번역이라고 적어 주세요.

## 예시

앱 사용 방법입니다. 페이지를 열고, 선택한 페이지를 미리 보고, 페이지를 편집할 수 있습니다.

![페이지 열기, 번역 미리보기, 페이지 편집](docs/kullanim.gif)

번역 결과입니다. 왼쪽은 원본이고, 오른쪽은 기계 번역입니다.

![원본 페이지와 번역된 페이지](docs/sonuc.gif)

저장한 화를 위에서 아래로 읽습니다. F 키로 번역과 원본을 바꿉니다.

![화를 읽고 F로 전환](docs/okuma.gif)

이 그림은 기계 번역한 한 화의 예시입니다.

## 하는 일

- PDF, 이미지, 페이지 폴더를 엽니다.
- 페이지를 보여 주고, 순서를 바꾸거나 지울 수 있습니다.
- 미리보기는 선택한 페이지만 번역합니다.
- 모든 페이지를 번역하고 결과를 저장합니다.
- 세로 읽기용 `oku.html`을 만듭니다. `F` 키로 원본과 번역을 바꿉니다.
- 번역된 페이지를 PDF로도 저장할 수 있습니다.
- 웹툰 이미지를 PDF로 저장하는 Webtoon PDF Downloader 확장 프로그램이 들어 있습니다.

전체 패키지에는 번역 엔진이 들어 있습니다. BallonsTranslator를 따로 설치할 필요는 없습니다.

## 필요한 것

- Windows 10 또는 Windows 11, 64비트
- 앱 옆에 `motor` 폴더가 있는 전체 패키지
- NVIDIA GPU는 선택 사항입니다. CUDA를 쓸 수 없으면 CPU로 번역하며 더 느립니다.

이 Windows 패키지는 macOS에서 실행되지 않습니다.

## 앱 실행

1. `Launch Webtoon Translator.bat`, `app`, `fonts`, `motor`를 함께 둡니다.
2. `Launch Webtoon Translator.bat`을 두 번 누릅니다.
3. 처음 실행할 때는 엔진과 모델 다운로드가 끝날 때까지 기다리세요. 이후에는 다시 받지 않습니다. 다른 번역 프로그램은 필요 없습니다.

작은 패키지는 첫 실행 때 엔진을 받으므로 파일 자체는 작게 유지됩니다. GitHub의 일반 저장소에는 100MB가 넘는 파일을 둘 수 없습니다. 이 저장소의 소스는 앱, 확장 프로그램, 글꼴, 수정된 엔진 코드입니다. 실행용 Windows 패키지는 [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases) 페이지에서 받을 수 있습니다.

## 화를 PDF로 저장

이미 PDF가 있으면 그것을 쓰면 됩니다.

화가 브라우저에 열려 있으면 포함된 확장 프로그램이나 아무 웹 페이지 PDF 저장, Save as PDF 확장 프로그램을 쓸 수 있습니다.

### 포함된 확장 프로그램: Webtoon PDF Downloader

1. Chrome에서 `chrome://extensions`, Edge에서 `edge://extensions`를 엽니다.
2. 개발자 모드를 켭니다.
3. 압축해제된 확장 프로그램을 로드합니다.
4. `Webtoon PDF Downloader` 폴더를 선택합니다.
5. 웹툰 화를 엽니다.
6. 확장 프로그램을 누릅니다.
7. 이미지 찾기를 누른 뒤 선택한 이미지를 PDF로 저장합니다.
8. 이 페이지를 PDF로 저장도 됩니다. 웹툰 이미지가 있으면 PDF의 각 페이지는 그 이미지 크기를 씁니다.

PDF는 다운로드 폴더에 페이지 제목으로 저장됩니다.

### 다른 PDF 확장 프로그램

웹 페이지를 PDF로 저장하는 확장 프로그램, Save as PDF, PDF로 인쇄하는 확장 프로그램이면 무엇이든 됩니다. 화를 PDF로 저장한 뒤 Webtoon Ceviri에서 여세요. 포함된 확장 프로그램은 필수가 아닙니다.

## 번역

1. PDF 선택을 누르거나 이미지 또는 폴더를 고릅니다.
2. 페이지 순서를 확인합니다. 페이지 번호를 누르면 순서를 바꿀 수 있습니다. 휴지통으로 페이지를 지울 수 있습니다.
3. 페이지를 고르고 미리보기를 누르면 그 페이지만 번역됩니다.
4. 미리보기가 괜찮으면 번역하고 저장을 누릅니다.
5. 끝날 때까지 기다립니다. 처음 실행할 때는 엔진 준비에 시간이 더 걸릴 수 있습니다.

설정:

- 앱 언어와 번역 언어
- 글꼴. 예시 글자가 선택한 글꼴로 바뀝니다.
- Yandex API 키는 선택 사항입니다. 비워 두면 키 없는 Yandex 번역을 씁니다.
- ChatGPT와 Gemini는 자신의 API 키가 필요합니다.
- 용어집은 선택 사항입니다. 한 줄에 하나: `원문->번역`

## 결과 읽기

1. 출력 폴더를 엽니다.
2. `oku.html`을 열어 화를 위에서 아래로 읽습니다.
3. `F` 키나 버튼으로 번역과 원본을 바꿉니다.
4. PDF를 요청했다면 같은 폴더에 번역된 PDF도 있습니다.

페이지가 이상하면 페이지 편집을 열고 고친 뒤 그 페이지를 다시 저장합니다.

## 라이선스

BallonsTranslator는 GNU GPL v3입니다. 이 앱은 그 엔진을 포함하고 수정하므로 같은 라이선스로 공개합니다. [LICENSE](LICENSE)를 보세요.

## 감사

- 이 앱이 바탕으로 삼은 만화 번역 엔진, dmMaze의 [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator)
- 포함된 글꼴은 번역 식자용입니다. 다시 배포할 때는 각 글꼴의 원래 라이선스를 함께 두세요.
