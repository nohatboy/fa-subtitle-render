# fa-subtitle-render — رندر زیرنویس فارسی روی گیت‌هاب اکشنز (رایگان)

ورودی: ویدیو + SRT فارسی + فونت Vazirmatn → خروجی: MP4 با زیرنویس burnشده (artifact)

## استفاده‌ی دستی
```bash
gh workflow run render.yml -f video=ep01.mp4 -f srt=ep01.fa.srt
gh run watch
gh run download            # خروجی در rendered-*/out-ep01.mp4
```

## اتوماسیون (از پایپ‌لاین)
```bash
gh workflow run render.yml -f video=downloads/dramas/XXX/epNN.mp4 -f srt=epNN.fa.srt
# بعد از اتمام: gh run download <run-id>
```

## ظرفیت
- ریپوی خصوصی: ۲۰۰۰ دقیقه رایگان/ماه (GitHub Free) — هر رندر ≈ ۲-۴ دقیقه → ~۵۰۰-۱۰۰۰ قسمت/ماه
- libass + fribidi روی رانر اوبونتو: شکل‌دهی فارسی بی‌نقص

> توجه: مالکیت محتوا خصوصی است؛ ریپو را private نگه دار.
