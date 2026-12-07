from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_windows_customer_guide_covers_install_operations_and_safety():
    guide = (ROOT / 'docs/WINDOWS_INSTALLER_CUSTOMER_GUIDE.md').read_text(encoding='utf-8')
    for required in ('ProgramData', 'مدیر نخست', 'گوشی', 'USB', 'به‌روزرسانی', 'بازگشت',
                     'بازنشانی', 'اینترنت', 'HTTP', 'آنتی‌ویروس', 'پشتیبان', '.env', 'نسخهٔ قدیمی'):
        assert required in guide
    assert 'تأیید نشده' in guide
