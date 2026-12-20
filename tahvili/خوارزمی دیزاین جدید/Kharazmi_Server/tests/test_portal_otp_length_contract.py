"""Both clients must accept the six digits issued by their OTP endpoints."""
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ANDROID = ROOT / "KharazmiAdmin/app/src/main"


def test_android_portal_otp_contract():
    for portal in ("student", "parent"):
        layout = ET.parse(ANDROID / f"res/layout/activity_{portal}_portal.xml")
        ns = "{http://schemas.android.com/apk/res/android}"
        field = next(e for e in layout.iter() if e.get(ns + "id") == "@+id/etOtpCode")
        assert field.get(ns + "maxLength") == "6"
        activity = (ANDROID / f"java/com/example/kharazmiadmin/{portal.title()}PortalActivity.kt").read_text(encoding="utf8")
        # These clients reject short/long strings and non-digits before sending.
        assert "if (otp.length != 6 || !otp.all { it in '0'..'9' })" in activity
    strings = ET.parse(ANDROID / "res/values/strings.xml")
    assert next(e.text for e in strings.getroot() if e.get("name") == "portal_code_length") == "کد تایید باید ۶ رقم باشد"


def test_web_parent_otp_field_accepts_six_digits():
    source = (ROOT / "Kharazmi_Server/routers/parent.py").read_text(encoding="utf8")
    assert 'placeholder="کد ۶ رقمی تایید"' in source
    assert 'maxLength="6"' in source
