"""Keep the reported Windows verification bounded to observed scenarios."""
from pathlib import Path


def test_upgrade_docs_distinguish_observed_windows_results_from_unverified_cases():
    root = Path(__file__).resolve().parents[2] / 'docs'
    status = (root / 'SAFE_DB_UPGRADE_STATUS.md').read_text(encoding='utf-8')
    guide = (root / 'UPGRADE_TEST_GUIDE.md').read_text(encoding='utf-8')
    customer = (root / 'CUSTOMER_DATABASE_GUIDE.md').read_text(encoding='utf-8')
    assert 'not ready for upgrading real databases' not in status.lower()
    assert 'ba44013' in status and 'ba44013' in guide
    assert '93' in guide and 'migrations applied=0' in guide
    assert 'UNVERIFIED' in guide and 'UNVERIFIED' in status
    assert 'ارتقای خودکار امن هنوز تکمیل و تأیید نشده است' not in customer
