# Channel Studio

Công cụ dựng video tiếng Việt bằng AI cho YouTube, Facebook và TikTok: viết kịch bản, đọc giọng, dựng hình, chờ bạn duyệt rồi đăng.

- **Bốn kiểu video:** video dọc ngắn, video giải thích có tranh minh họa, giới thiệu sản phẩm, review phim/anime/manga.
- **Không bắt buộc API key:** dùng được Claude Code hoặc Codex đã đăng nhập trên máy, hay model chạy local.
- **Người duyệt là mặc định:** video chỉ được đăng khi bạn đã duyệt, trừ khi bạn tự bật `AUTO_APPROVE`.

> Dự án đang ở giai đoạn thử nghiệm. Xem [Mức độ đã kiểm thử](#mức-độ-đã-kiểm-thử) trước khi dùng cho kênh thật.

## Mục lục
- [Quy trình](#quy-trình)
- [Bắt đầu nhanh](#bắt-đầu-nhanh)
- [Các kiểu video](#các-kiểu-video)
- [Lệnh](#lệnh)
- [Cấu hình](#cấu-hình)
- [Tự vận hành](#tự-vận-hành)
- [Đăng lên nền tảng](#đăng-lên-nền-tảng)
- [Mức độ đã kiểm thử](#mức-độ-đã-kiểm-thử)
- [Bản quyền, chính sách và doanh thu](#bản-quyền-chính-sách-và-doanh-thu)
- [Cấu trúc mã nguồn](#cấu-trúc-mã-nguồn)

## Quy trình

```mermaid
flowchart LR
    A[Chủ đề hoặc tư liệu] --> B[AI viết kịch bản]
    B --> C[Giọng đọc]
    C --> D[Dựng video]
    D --> E{Bạn duyệt}
    E -->|Duyệt| F[YouTube / Facebook / TikTok]
    E -->|Bỏ| G[Không đăng]
```

## Bắt đầu nhanh

**Yêu cầu:** Python 3.11 trở lên và kết nối mạng. ffmpeg được cài kèm qua `requirements.txt`.

**Windows**
```powershell
git clone https://github.com/QuangTQV/channel-studio.git
cd channel-studio
./setup.ps1
```

**Linux, macOS**
```bash
git clone https://github.com/QuangTQV/channel-studio.git
cd channel-studio
python -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Tạo video thử từ kịch bản mẫu, không cần AI (giọng đọc vẫn cần mạng):
```bash
.venv/Scripts/python -m studio make --script sample-script.json   # Linux, macOS: .venv/bin/python
```

Sau đó điền `NICHE` và chọn nguồn AI trong `.env`, tạo video, rồi xem và duyệt tại http://127.0.0.1:8765:
```bash
.venv/Scripts/python -m studio make "chủ đề của bạn"
.venv/Scripts/python -m studio web
```

Các lệnh bên dưới viết gọn là `python -m studio`; hãy chạy bằng Python trong `.venv`.

## Các kiểu video

| Kiểu (`--style`) | Khung hình | Hình ảnh | Đầu vào |
| --- | --- | --- | --- |
| `short` (mặc định) | Dọc | Cảnh quay Pexels, hoặc biểu tượng trên nền màu | Chủ đề |
| `explainer` | Ngang | Tranh SVG do AI vẽ, hoặc ảnh AI của Agnes | Chủ đề |
| `review` | Dọc | Ảnh, video bạn tự quay | Tên sản phẩm, thư mục tư liệu |
| `recap` | Ngang hoặc dọc | Trang truyện, ảnh phim, hoặc ảnh từ AniList | Tên tác phẩm |

### Video dọc ngắn
```bash
python -m studio make "cách đọc hóa đơn tiền điện"
```
Phụ đề sáng theo từng từ, cảnh quay đổi khoảng mỗi 4 giây. Bỏ trống chủ đề thì lấy dòng tiếp theo trong `topics.txt`, hết thì AI tự chọn.

### Video giải thích
```bash
python -m studio make "Con đường tơ lụa" --style explainer --minutes 3
```
AI viết lời và vẽ từng cảnh thành ba lớp chuyển động. Tranh gốc `art-*.svg` và ảnh bìa `thumbnail.jpg` nằm cạnh video. Một video tốn nhiều lượt gọi AI.

Đặt `AGNES_API_KEY` để dùng ảnh AI thay tranh SVG. Mô tả cảnh khi đó được gửi tới dịch vụ Agnes.

### Giới thiệu sản phẩm
```bash
python -m studio make "Đèn bàn" --style review --media tu-lieu/den-ban
```
Thư mục cần ảnh hoặc video của bạn và `notes.txt` ghi những điều có thật về sản phẩm. Tên trùng với một dòng trong `products.csv` (mẫu: `products.example.csv`) thì link tiếp thị được gắn vào mô tả và ghi rõ trong video.

### Review phim, anime, manga

**Không muốn gõ lệnh?** Chạy `python -m studio web`, mở http://127.0.0.1:8765, chọn file `.cbz`, `.zip` hoặc `.pdf`, nhập tên truyện và bấm **Tạo video**. Trang hiện tiến độ, xong thì video nằm ngay bên dưới để bạn duyệt.

**Âm thanh:** video tự có tiếng vút khi chuyển cảnh (`SFX=0` để tắt). Bỏ file `.mp3` bạn được phép dùng vào `assets/music` để có nhạc nền, nhạc tự nhỏ lại khi có lời đọc.
```bash
python -m studio make "Sousou no Frieren" --style recap                        # ảnh từ AniList
python -m studio make "Tên truyện" --style recap --kind manga --media thu-muc   # trang truyện của bạn
python -m studio make "Tên phim" --style recap --kind movie --media thu-muc     # ảnh phim + notes.txt
python -m studio make "Tên truyện" --style recap --kind manga --media truyen.cbz --notes ghi-chu.txt
python -m studio make "https://anilist.co/manga/118586" --style recap            # đúng tác phẩm theo link
```

`--media` nhận thư mục ảnh, file `.cbz`, `.zip`, `.pdf`, hoặc link tải thẳng tới các file đó (tối đa 400 trang). Công cụ không lấy ảnh từ trang web đọc truyện.

Muốn thử toàn bộ luồng với truyện được phép dùng lại, hãy lấy thẳng một tập [Pepper&Carrot](https://www.peppercarrot.com) của David Revoy (CC BY 4.0, ưu tiên bản tiếng Việt, tự ghi công trong mô tả):
```bash
python -m studio make "Pepper và Carrot: lọ thuốc bay" --style recap --media pepper:1
```

| Tùy chọn | Tác dụng |
| --- | --- |
| `--vertical` | Khung dọc |
| `--ltr` | Truyện đọc trái sang phải (manhwa, comic); mặc định phải sang trái |
| `--minutes` | Độ dài mong muốn (xấp xỉ), mặc định 2 |

- Trang manga được tách thành từng khung theo đường rãnh. Trang xếp khung lệch hoặc tràn viền có thể không tách được.
- Với `claude_cli`, `codex` hoặc `anthropic`, AI xem ảnh và chọn khung khớp với từng câu kể, tối đa 120 ảnh mỗi video. Nguồn khác thì ảnh xếp lần lượt.
- Đặt tên file theo thứ tự đọc. `notes.txt` ghi tình tiết và cảm nhận của bạn.
- Một dòng trong `products.csv` trùng tên tác phẩm (hoặc `AFFILIATE_LINK`) sẽ gắn link mua vào mô tả, kèm thông báo tiếp thị trong video.
- Video recap luôn chờ duyệt.

## Lệnh

| Lệnh | Việc |
| --- | --- |
| `make [chủ đề]` | Tạo một video |
| `web` | Xem và duyệt trên trình duyệt, sao chép mô tả |
| `list` | Danh sách video; file nằm ở `data/videos/<id>/video.mp4` |
| `approve <id>`, `reject <id>` | Duyệt hoặc bỏ |
| `publish` | Đăng video đã duyệt |
| `auto` | Một nhịp tự vận hành |
| `status` | Còn thiếu cấu hình gì để tự chạy |
| `check` | Thử các nguồn AI (tốn một ít hạn mức) |
| `prompt [chủ đề]` | In lời nhắc để dán vào AI bản web |
| `auth-youtube` | Cấp quyền cho kênh YouTube |

Với `short`, `explainer` và `recap`, nếu lỗi giữa chừng thì chạy lại đúng lệnh cũ để làm tiếp.

## Cấu hình

Mọi cấu hình nằm trong `.env`; từng biến được chú thích trong [.env.example](.env.example).

### Nguồn AI
`LLM_CHAIN` là thứ tự thử, ví dụ `LLM_CHAIN=claude_cli,codex`.

| Tên | Cần gì |
| --- | --- |
| `claude_cli` | Claude Code đã đăng nhập (gói trả phí) |
| `codex` | Codex đã đăng nhập bằng tài khoản ChatGPT |
| `gemini_cli` | Gemini CLI đã đăng nhập Google |
| `anthropic` | `ANTHROPIC_API_KEY` |
| `openai`, `gemini`, `groq`, `openrouter`, `mistral`, `deepseek`, `xai` | `<TÊN>_API_KEY` và `<TÊN>_MODEL` |
| `local` | `LOCAL_BASE_URL` và `LOCAL_MODEL` (Ollama, LM Studio) |
| `command` | `AI_COMMAND`: CLI bất kỳ đọc lời nhắc từ stdin |

Claude Code và Codex đi kèm extension VS Code được tìm thấy tự động; có thể chỉ đường dẫn bằng `CLAUDE_BIN`, `CODEX_BIN`. Hạn mức do từng dịch vụ quy định.

**Không muốn cài gì:** chạy `prompt`, dán vào bản web của một trợ lý AI, lưu câu trả lời vào `reply.json`, rồi `make "chủ đề" --script reply.json`. Dự án không tự động hóa trang web chat vì điều khoản các dịch vụ không cho phép.

### Giọng đọc
`TTS_CHAIN` nhận `edge` (miễn phí), `piper`, `openai`, `elevenlabs`, ví dụ `edge,piper`. `edge` dùng thư viện không chính thức `edge-tts`, hay ngắt kết nối và có thể ngừng hoạt động; hãy xem điều khoản trước khi dùng thương mại. Phụ đề sáng từng từ chỉ có với `edge`.

**Giọng dự phòng chạy trên máy (nên cài):** `edge` hay ngắt kết nối; [Piper](https://github.com/OHF-Voice/piper1-gpl) đọc được cả khi mất mạng.
```bash
pip install piper-tts "onnxruntime<1.21"   # bản mới hơn bị sập trên Windows
mkdir -p data/voices && cd data/voices
curl -LO https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx
curl -LO https://huggingface.co/rhasspy/piper-voices/resolve/main/vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx.json
```
Rồi đặt `TTS_CHAIN=edge,piper` và `PIPER_MODEL=data/voices/vi_VN-vais1000-medium.onnx`. Giọng vais1000 theo CC BY 4.0 (cần ghi công khi công bố), piper-tts theo GPL-3.0. Phụ đề của giọng này chia theo cụm.

### Hình và nhạc
| Cấu hình | Tác dụng |
| --- | --- |
| `PEXELS_API_KEY` | Cảnh quay thật cho video ngắn (nên có) |
| `assets/*.jpg`, `*.png` | Ảnh nền riêng khi không có cảnh quay |
| `assets/music/*.mp3` | Nhạc nền cho mọi kiểu video, tự nhỏ khi có lời; chỉ dùng nhạc bạn có quyền |

## Tự vận hành

```powershell
./setup.ps1 -Schedule    # Windows: chạy "auto" mỗi giờ
```

Mỗi nhịp: nhận lệnh duyệt, đăng video đã duyệt, làm video mới nếu hôm nay chưa đủ, dọn file cũ. Hỗ trợ kiểu `short` và `explainer` (biến `STYLE`).

- **Chốt chất lượng:** AI chấm kịch bản và viết lại nếu điểm thấp; sau khi dựng kiểm tra độ dài, âm lượng, đoạn câm, màn hình đen và trùng ý.
- **Duyệt từ điện thoại:** đặt `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Bot gửi video kèm nút Duyệt/Bỏ; lệnh được xử lý ở nhịp kế tiếp.
- **Tự duyệt (tắt mặc định):** `AUTO_APPROVE=1` chỉ đăng video qua hết các chốt. AI chấm AI không thay được việc kiểm chứng sự thật.
- **Khi lỗi:** làm tiếp từ bản nháp; lỗi 3 lần liên tiếp thì nghỉ 6 giờ; đăng lỗi thì giãn dần thời gian thử lại.
- Máy phải đang bật và đã đăng nhập Windows. Nhật ký ở `data/run.log`.

Giới hạn mỗi ngày đặt bằng `PER_DAY`, `PUBLISH_PER_DAY`, `MAX_PENDING`.

## Đăng lên nền tảng

| Nền tảng | Cách nối | Giới hạn |
| --- | --- | --- |
| YouTube | Google Cloud Console → bật YouTube Data API v3 → OAuth client loại Desktop → điền ID, secret → `auth-youtube` | Project chưa kiểm duyệt API thì video bị khóa riêng tư. App ở chế độ "Testing" thì token hết hạn sau 7 ngày |
| Facebook Reels | Tạo app tại developers.facebook.com, lấy Page token dài hạn có quyền `pages_show_list`, `pages_read_engagement`, `pages_manage_posts` | Cần Page |
| TikTok | Tạo app tại developers.tiktok.com, xin scope `video.upload`, tự lấy refresh token | Video vào hộp nháp, bạn bấm đăng trong app |

## Mức độ đã kiểm thử

| Phần | Tình trạng |
| --- | --- |
| `short`, `explainer` | Đã tạo video thật |
| `recap` anime với ảnh AniList | Đã tạo video thật |
| Tách khung truyện | Kiểm thử tự động và trên trang tự tạo, chưa thử trên nhiều bộ truyện |
| AI đọc ảnh (`recap` manga) | Đã tạo video thật bằng Claude Code, trên trang tự tạo |
| `recap` phim, `review` sản phẩm | Kiểm thử tự động với AI giả lập |
| Tự vận hành (`auto`) | Đã chạy thật một nhịp: viết, chấm, dựng, chờ duyệt. Chưa chạy dài ngày theo lịch |
| Giọng Piper | Đã tạo video thật trên Windows |
| Telegram | Kiểm thử tự động, chưa chạy thật |
| Đăng YouTube, Facebook, TikTok | Chưa thử với tài khoản thật |
| Pexels, Agnes, giọng OpenAI và ElevenLabs | Chưa thử với key thật |

Chạy kiểm thử:
```bash
pip install pytest
python -m pytest -q
```

## Bản quyền, chính sách và doanh thu

- **Ảnh phim và trang truyện** thuộc về tác giả, nhà phát hành. Ghi nguồn không thay cho giấy phép; video có thể bị khiếu nại, gỡ hoặc tắt kiếm tiền. Hãy bình luận bằng ý của bạn, dùng ít hình, không đăng lại cả chương hay cảnh phim.
- **AniList:** đọc điều khoản API trước khi dùng cho kênh kiếm tiền.
- **Nội dung hàng loạt:** các nền tảng hạn chế video lặp lại theo khuôn. Chọn ngách hẹp, thêm trải nghiệm của bạn và duyệt trước khi đăng.
- **Nội dung AI:** bật nhãn nội dung AI khi đăng tay.
- **Doanh thu** đến từ chia sẻ quảng cáo (sau khi đạt điều kiện của nền tảng) và link tiếp thị liên kết (`products.csv`, `AFFILIATE_LINK`). Công cụ này không bảo đảm thu nhập.

## Cấu trúc mã nguồn

| File trong `studio/` | Nhiệm vụ |
| --- | --- |
| `__main__.py`, `config.py` | Dòng lệnh, cấu hình |
| `script.py`, `video.py` | Kịch bản và dựng video ngắn |
| `explainer.py`, `images.py` | Video giải thích, ảnh AI |
| `review.py` | Giới thiệu sản phẩm |
| `recap.py`, `panels.py`, `sources.py` | Review phim/anime/manga, tách khung truyện, đọc file truyện |
| `llm.py`, `tts.py` | Nguồn AI, giọng đọc |
| `pipeline.py`, `publish.py`, `youtube_auth.py` | Trạng thái video, đăng lên nền tảng |
| `quality.py`, `autopilot.py`, `notify.py` | Chốt chất lượng, tự vận hành, Telegram |
| `web.py` | Trang duyệt video |

Kiểm thử nằm trong `tests/`.

Tham khảo ý tưởng từ [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo) (phụ đề theo từng từ, đổi cảnh), [agnes-video-generator](https://github.com/lcy362/agnes-video-generator) (ảnh AI), [manga-recap](https://github.com/ai-pix/manga-recap) và [recaper](https://github.com/Quinntas/recaper) (tách khung, gắn lời kể với khung).
