# Channel Studio

Tự viết kịch bản, đọc giọng, dựng video dọc và đăng lên YouTube Shorts, Facebook Reels, TikTok.

## Cài đặt
```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt   # Linux/macOS: .venv/bin/pip
cp .env.example .env                            # điền NICHE và khóa AI
.venv/Scripts/python -m studio make --script sample-script.json   # thử không cần khóa AI
```

Windows: `./setup.ps1` làm các bước trên; `./setup.ps1 -Schedule` đặt lịch 8h hằng ngày.

## Dùng
| Lệnh | Việc |
| --- | --- |
| `python -m studio make "chủ đề"` | Tạo một video |
| `python -m studio list` | Xem danh sách; video nằm trong `data/videos/<id>/video.mp4` |
| `python -m studio approve <id>` / `reject <id>` | Duyệt hoặc bỏ |
| `python -m studio web` | Xem và duyệt video trên trình duyệt, sao chép mô tả để đăng TikTok |
| `python -m studio publish` | Đăng video đã duyệt |
| `python -m studio run` | Tạo `PER_RUN` video và đăng video đã duyệt |

`topics.txt`: mỗi dòng một chủ đề, dùng lần lượt.

Phụ đề khớp theo từng từ, cảnh quay đổi khoảng mỗi 4 giây. Hai cách làm này tham khảo từ [MoneyPrinterTurbo](https://github.com/harry0703/MoneyPrinterTurbo).

## Giọng đọc
`TTS_CHAIN` là thứ tự thử, ví dụ `elevenlabs,openai,edge`. `openai` dùng `OPENAI_API_KEY` (hoặc máy chủ tương thích qua `OPENAI_TTS_URL`). Phụ đề sáng theo từng từ chỉ có với `edge`; dịch vụ khác hiện phụ đề theo cụm.

## Video giải thích (ngang 16:9, thử nghiệm)
```bash
python -m studio make "Con đường tơ lụa" --style explainer
```
AI viết lời và tự vẽ từng cảnh bằng SVG ba lớp, hệ thống cho các lớp chuyển động. Tranh gốc `art-*.svg` nằm cạnh video. Một video tốn nhiều lượt gọi AI. Hãy kiểm tra sự kiện trước khi đăng.

Nếu lỗi giữa chừng, chạy lại đúng lệnh cũ để làm tiếp. Có `AGNES_API_KEY` thì mỗi cảnh dùng một ảnh AI của Agnes thay cho tranh SVG. Nội dung mô tả cảnh được gửi tới dịch vụ này; hãy đọc điều khoản của họ trước khi dùng cho video kiếm tiền.

Video dài: thêm `--minutes 6`. Mỗi phút khoảng 5 cảnh, mỗi cảnh một lượt gọi AI. Ảnh bìa `thumbnail.jpg` được tạo sẵn.

## Video giới thiệu sản phẩm
Tạo thư mục chứa ảnh, video bạn tự quay và `notes.txt` ghi những điều có thật về sản phẩm, rồi chạy:
```bash
python -m studio make "Tên sản phẩm" --style review --media duong-dan-thu-muc
```
Tên trùng với `products.csv` thì link tiếp thị được gắn vào mô tả.

## Dùng AI không cần API key
| Cách | Cấu hình | Ghi chú |
| --- | --- | --- |
| Dán tay vào web (ChatGPT, Claude, Gemini bản free) | Không cần | `python -m studio prompt "chủ đề"`, dán vào web, lưu câu trả lời vào `reply.json`, chạy `python -m studio make "chủ đề" --script reply.json` |
| Codex CLI | `npm i -g @openai/codex`, `codex login`, `LLM_CHAIN=codex` | Đăng nhập bằng tài khoản ChatGPT; gói nào được dùng và hạn mức do OpenAI quy định |
| Claude Code CLI | Cài Claude Code, đăng nhập, `LLM_CHAIN=claude_cli` | Cần gói trả phí (Pro trở lên), gói Claude free không dùng được |
| Model chạy trên máy (Ollama) | `LOCAL_BASE_URL=http://127.0.0.1:11434/v1`, `LOCAL_MODEL=<tên model>` | Miễn phí, chất lượng tùy model và phần cứng |

Ngoài ra:

| Nguồn | Cấu hình trong `.env` |
| --- | --- |
| Gemini CLI | `npm i -g @google/gemini-cli`, đăng nhập Google, `LLM_CHAIN=gemini_cli` |
| OpenAI, Gemini, Groq, OpenRouter, Mistral, DeepSeek, xAI | `<TÊN>_API_KEY`, `<TÊN>_MODEL`, thêm tên vào `LLM_CHAIN` |
| CLI khác | `AI_COMMAND=<lệnh>`, `LLM_CHAIN=command` |

Gói miễn phí và hạn mức do từng dịch vụ quy định. `python -m studio check` cho biết nguồn nào đang chạy được.

Đã cài extension Claude Code hoặc Codex trong VS Code thì không cần cài thêm CLI, hệ thống tự tìm. Có thể chỉ đường dẫn bằng `CLAUDE_BIN`, `CODEX_BIN`.

Dự án không tự động hóa trang web chat: điều khoản của các dịch vụ không cho phép và tài khoản có thể bị khóa.

## Làm video hay hơn và có doanh thu
- `PEXELS_API_KEY` (nên có): cảnh quay thật theo từng đoạn. Không có thì hiện biểu tượng minh họa trên nền màu hoặc ảnh trong `assets/`.
- `assets/music/*.mp3`: nhạc nền (chỉ dùng nhạc bạn có quyền dùng).
- `products.csv` (mẫu: `products.example.csv`): AI gợi ý sản phẩm khi liên quan, gắn link tiếp thị và ghi rõ trong video lẫn mô tả.
- Lượt xem YouTube được lấy về mỗi lần `run`, AI dựa vào đó chọn góc nhìn tiếp theo.

Chạy mỗi ngày trên Windows:
```powershell
schtasks /Create /TN ChannelStudio /SC DAILY /ST 08:00 /TR "cmd /c cd /d D:\channel-studio && .venv\Scripts\python -m studio run >> data\run.log 2>&1"
```

## Nối nền tảng
- **YouTube:** Google Cloud Console → bật YouTube Data API v3 → tạo OAuth client loại Desktop → điền ID và secret → `python -m studio auth-youtube`. Project chưa qua kiểm duyệt API thì video tải lên bị khóa ở chế độ riêng tư. App để chế độ "Testing" thì refresh token hết hạn sau 7 ngày.
- **Facebook:** tạo app ở developers.facebook.com, lấy Page access token dài hạn có quyền `pages_show_list`, `pages_read_engagement`, `pages_manage_posts`.
- **TikTok:** đăng ký app ở developers.tiktok.com, xin scope `video.upload`, tự lấy refresh token. Video vào hộp nháp, bạn bấm đăng trong app.

## Kiếm tiền
Hệ thống không tự tạo ra tiền. Nguồn thu là chia sẻ quảng cáo của nền tảng (sau khi đạt điều kiện từng nơi) và link tiếp thị liên kết (`AFFILIATE_LINK`).
Nền tảng hạn chế nội dung sản xuất hàng loạt, lặp lại: hãy chọn ngách hẹp, sửa kịch bản theo trải nghiệm của bạn và duyệt trước khi đăng. Nhớ bật nhãn nội dung AI khi đăng tay.

## Lưu ý
- Giọng đọc dùng `edge-tts`, một thư viện không chính thức gọi dịch vụ giọng đọc của Microsoft Edge: đôi lúc ngắt kết nối (đã tự thử lại) và có thể ngừng hoạt động hẳn, và cần xem điều khoản trước khi dùng thương mại.
- Phần đăng bài mới kiểm thử bằng phản hồi giả lập.
