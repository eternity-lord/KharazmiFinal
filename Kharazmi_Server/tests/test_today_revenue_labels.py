"""The two screens label the shared institute-income metric consistently."""
import xml.etree.ElementTree as ET
from pathlib import Path


def test_today_revenue_labels_describe_institute_income_not_cash_only():
    strings = Path(__file__).resolve().parents[2] / "KharazmiAdmin/app/src/main/res/values/strings.xml"
    values = {item.get("name"): item.text for item in ET.parse(strings).getroot().findall("string")}
    assert values["ds_main_kpi_payments"] == "درآمد آموزشگاه امروز (تومان)"
    assert values["dashboard_today_revenue"] == "درآمد آموزشگاه امروز"
    assert values["dashboard_today_revenue_sub"] == "وصولی آموزشگاه امروز"
