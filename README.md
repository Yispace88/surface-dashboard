# surface-dashboard

Ảnh dashboard để bàn cho Surface Pro 7 (2736×1824): mức dùng Claude, lịch hôm nay,
việc cần làm và chi tiêu tháng.

- `render.py` – đọc JSON từ Google Apps Script, vẽ ảnh bằng Pillow.
- `.github/workflows/render.yml` – chạy theo lịch, đăng ảnh lên GitHub Pages.
- Link Apps Script, token và đoạn đường dẫn bí mật nằm trong **GitHub Secrets**
  (`APPS_SCRIPT_URL`, `APPS_SCRIPT_TOKEN`, `SECRET_PATH`), không có trong code.
- Phông chữ Be Vietnam Pro, giấy phép SIL Open Font License (`fonts/OFL.txt`).

Chạy thử với dữ liệu mẫu:

```
python render.py --data sample_data.json --now 2026-12-06T14:30:00+07:00 --out demo.png
```
