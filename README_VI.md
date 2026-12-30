# Webtoon Ceviri

Ứng dụng Windows đơn giản để dịch trang webtoon và đọc từ trên xuống dưới.

[English](README.md) | [Türkçe](README_TR.md) | [简体中文](README_ZH.md) | [Español](README_ES.md) | [Français](README_FR.md) | [Русский](README_RU.md) | [日本語](README_JA.md) | [한국어](README_KO.md) | [Português](README_PT.md) | [Indonesia](README_ID.md) | Tiếng Việt

## Về dự án này

Dự án này được làm với sự hỗ trợ của trí tuệ nhân tạo.

Dự án lấy cảm hứng từ [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) và dùng mã của dự án đó. BallonsTranslator là một dự án mã nguồn mở riêng. Ứng dụng này không phải bản phát hành chính thức của BallonsTranslator.

Tác giả không phải lập trình viên. Đây là ứng dụng đơn giản để giải quyết việc mà tác giả và những người đọc khác gặp phải: lấy một chương, dịch chương đó, rồi đọc kết quả mà trang không bị vỡ.

Dịch máy có thể sai. Nếu bạn chia sẻ trang đã dịch và chưa có người kiểm tra, hãy ghi rõ đó là bản dịch máy.

## Minh họa

Cách dùng ứng dụng. Mở trang, xem trước trang đã chọn, và có thể sửa trang:

![Mở trang, xem trước bản dịch và sửa trang](docs/kullanim.gif)

Kết quả dịch. Trang bên trái là bản gốc. Trang bên phải là bản dịch máy:

![Trang gốc cạnh trang đã dịch](docs/sonuc.gif)

Đọc chương đã lưu từ trên xuống. Nhấn F để chuyển giữa bản dịch và bản gốc:

![Đọc chương và chuyển bằng F](docs/okuma.gif)

Các ảnh này là ví dụ từ một chương được dịch máy.

## Ứng dụng làm gì

- Mở PDF, ảnh, hoặc thư mục trang.
- Hiện các trang để đổi thứ tự hoặc xóa trang.
- Xem trước chỉ dịch trang đang chọn.
- Dịch mọi trang và lưu kết quả.
- Tạo trình đọc dọc `oku.html`. Phím `F` chuyển giữa trang gốc và bản dịch.
- Cũng có thể lưu các trang đã dịch thành PDF.
- Có sẵn tiện ích Webtoon PDF Downloader để lưu ảnh webtoon thành PDF.

Gói đầy đủ đã có bộ máy dịch. Không cần cài BallonsTranslator riêng.

## Yêu cầu

- Windows 10 hoặc Windows 11, 64-bit
- Gói đầy đủ, thư mục `motor` nằm cạnh ứng dụng
- GPU NVIDIA là tùy chọn. Nếu không có CUDA, bản dịch chạy bằng CPU và chậm hơn.

Gói Windows này không chạy trên macOS.

## Mở ứng dụng

1. Để `Launch Webtoon Translator.bat`, `app`, `fonts` và `motor` cùng một chỗ.
2. Nhấp đúp `Launch Webtoon Translator.bat`.
3. Lần mở đầu tiên, hãy đợi tải xong bộ máy và mô hình. Các lần sau không tải lại. Không cần chương trình dịch khác.

Gói nhỏ tải bộ máy ở lần mở đầu, nên tệp vẫn nhỏ. GitHub không lưu tệp lớn hơn 100 MB trong kho thông thường. Mã nguồn trong kho này gồm ứng dụng, tiện ích, phông chữ và mã bộ máy đã sửa. Tải gói Windows chạy được từ trang [Releases](https://github.com/RamazanQs/Sect-Manga-Webtoon-Translator/releases).

## Lưu chương thành PDF

Bạn có thể dùng PDF đã có.

Nếu chương đang mở trên trình duyệt, bạn có thể dùng tiện ích đi kèm hoặc bất kỳ tiện ích web sang PDF hay Save as PDF nào.

### Tiện ích đi kèm: Webtoon PDF Downloader

1. Mở `chrome://extensions` trên Chrome, hoặc `edge://extensions` trên Edge.
2. Bật chế độ nhà phát triển.
3. Chọn Tải tiện ích đã giải nén.
4. Chọn thư mục `Webtoon PDF Downloader`.
5. Mở chương webtoon.
6. Nhấp vào tiện ích.
7. Nhấp Tìm ảnh, rồi Lưu ảnh đã chọn thành PDF.
8. Cũng có thể nhấp Lưu trang này thành PDF. Nếu tìm thấy ảnh webtoon, mỗi trang PDF dùng đúng kích thước của ảnh đó.

PDF được lưu vào thư mục Tải xuống, lấy tên theo tiêu đề trang.

### Tiện ích PDF khác

Bạn cũng có thể dùng bất kỳ tiện ích web sang PDF, Save as PDF, hoặc in thành PDF. Lưu chương thành PDF, rồi mở PDF đó trong Webtoon Ceviri. Tiện ích đi kèm không bắt buộc.

## Dịch

1. Nhấp Chọn PDF, hoặc chọn ảnh hay thư mục.
2. Kiểm tra thứ tự trang. Nhấp số trang để đổi thứ tự. Dùng nút thùng rác để xóa trang.
3. Chọn một trang và nhấp Xem trước để chỉ dịch trang đó.
4. Nếu bản xem trước ổn, nhấp Dịch và lưu.
5. Đợi đến khi xong. Lần chạy đầu có thể lâu hơn.

Cài đặt:

- Ngôn ngữ ứng dụng và ngôn ngữ dịch
- Phông chữ, kèm chữ mẫu trực tiếp
- Khóa API Yandex là tùy chọn. Để trống thì ứng dụng dùng Yandex không cần khóa.
- ChatGPT và Gemini cần khóa API của bạn
- Bảng thuật ngữ là tùy chọn. Mỗi dòng một mục: `nguồn->bản dịch`

## Đọc kết quả

1. Mở thư mục đầu ra.
2. Mở `oku.html` để đọc chương từ trên xuống dưới.
3. Nhấn `F`, hoặc dùng nút, để chuyển giữa bản dịch và trang gốc.
4. Nếu đã yêu cầu PDF, PDF đã dịch cũng nằm trong cùng thư mục.

Nếu một trang bị sai, mở Sửa trang, chỉnh lại, rồi lưu lại trang đó.

## Giấy phép

BallonsTranslator dùng GNU General Public License v3. Vì ứng dụng này chứa và sửa bộ máy đó, dự án được phát hành theo cùng giấy phép. Xem [LICENSE](LICENSE).

## Ghi công

- [BallonsTranslator](https://github.com/dmMaze/BallonsTranslator) của dmMaze, bộ máy dịch truyện tranh mà ứng dụng này dựa vào.
- Phông chữ đi kèm dùng để đặt chữ bản dịch. Khi phát hành lại, hãy giữ giấy phép gốc của từng phông chữ.
