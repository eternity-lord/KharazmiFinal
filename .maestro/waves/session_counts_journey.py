"""Same end-to-end UI contract in Original and Redesign."""
import acceptance as a
from acceptance_helpers import back, dom, find, predicate, shell, tap

DASHBOARD = '#dsDashboardScroll'
SCROLL = '#sessionCountsScroll'


def open_report():
    # Use the real scroll region so gestures avoid system bars at every viewport size.
    a.press(a.scroll_find('#menu_session_counts', DASHBOARD, attempts=10, enabled=True))


def exercise():
    a.login('admin', compact_form=True)
    open_report()
    find('@امروز، ۱۴۰۴/۰۲/۰۳، ۱ جلسه', attempts=10)
    find('@این ماه، اردیبهشت ۱۴۰۴، ۲ جلسه')
    find('@امسال، ۱۴۰۴، ۳ جلسه')
    tap('@امسال، ۱۴۰۴، ۳ جلسه')
    a.scroll_find('#sessionCountsGroup=تفکیک: معلمان', SCROLL)
    a.scroll_find('@۱ کلاس', SCROLL)
    a.scroll_tap('#sessionCountsGroup', SCROLL, up=False)
    tap('دانش‌آموزان')
    a.scroll_tap('@حاضر: ۱ · غایب: ۱ · غیبت موجه: ۱', SCROLL)
    find('جزئیات جلسات')
    find('~حاضر با تأخیر')
    back()
    a.scroll_tap('#sessionCountsGroup', '#sessionCountsScroll', up=False)
    tap('کلاس‌ها')
    a.scroll_tap('@کلاس آزمایشی خوارزمی', '#sessionCountsScroll')
    find('جزئیات جلسات')
    find('۱۴۰۴/۰۲/۰۳')
    back()
    a.scroll_find('#sessionCountsGroup', '#sessionCountsScroll', up=False)
    # Reopen through the real tile so the evidence shows all three counters from the top.
    back()
    open_report()
    find('@امسال، ۱۴۰۴، ۳ جلسه')
    return a.record(1)


def states_and_branch():
    scroll = SCROLL
    a.login('admin', compact_form=True)
    fault = a.OUT.parent / 'session-counts-unavailable'
    fault.touch()
    try:
        open_report()
        find('#sessionCountsInitialLoading=در حال دریافت آمار جلسات…', attempts=3)
        a.scroll_find('#sessionCountsMessage=دریافت آمار جلسات ممکن نشد.', scroll)
        assert not any(predicate('@، ۰ جلسه')(node) for node in dom()), 'Outage looked like a valid zero'
    finally:
        fault.unlink(missing_ok=True)
    a.scroll_tap('#sessionCountsRetry', scroll)
    a.scroll_find('#sessionCountsGroup=تفکیک: معلمان', scroll)
    a.scroll_find('@۱ کلاس', scroll)
    a.scroll_tap('#sessionCountsBranch', scroll, up=False)
    tap('شعبهٔ آزمایشی بدون جلسه')
    a.scroll_find('#sessionCountsMessage=در این بازه جلسه‌ای برای این تفکیک ثبت نشده است.', scroll)
    assert not any(predicate('#sessionCountsRetry')(node) or predicate('@۱ کلاس')(node) for node in dom())
    a.scroll_find('@امروز، ۱۴۰۴/۰۲/۰۳، ۰ جلسه', scroll, up=False)
    find('@این ماه، اردیبهشت ۱۴۰۴، ۰ جلسه')
    find('@امسال، ۱۴۰۴، ۰ جلسه')
    return a.record(2)


def narrow_rtl():
    a.login('admin', compact_form=True)
    try:
        # 780px at the fixture's density is under 300dp. The three academic tiles must wrap.
        shell('wm', 'size', '780x1920')
        shell('settings', 'put', 'system', 'font_scale', '1.2')
        find('#imgHeaderDashboardIcon', attempts=8)
        for tile in ('#menu_11_grades', '#menu_12_sessions', '#menu_session_counts'):
            x1, _, x2, _ = a.bounds(a.scroll_find(tile, DASHBOARD, attempts=10))
            assert x2 - x1 > 520, f'Academic tile remained compressed on the narrow screen: {tile}'
        open_report()
        find('@امروز، ۱۴۰۴/۰۲/۰۳، ۱ جلسه')
        a.scroll_tap('#sessionCountsGroup', '#sessionCountsScroll')
        tap('کلاس‌ها')
        a.scroll_find('@کلاس آزمایشی خوارزمی با نام بلند برای بررسی خوانایی گزارش در نمایشگر باریک',
                      '#sessionCountsScroll')
        return a.record(3)
    finally:
        shell('settings', 'put', 'system', 'font_scale', '1.0')
        shell('wm', 'size', '1080x1920')


a.run(1, 'Session totals, all three breakdowns and class details', exercise)
a.run(2, 'Loading, outage and retry, then zero counts and no rows for an empty branch', states_and_branch)
a.run(3, 'Narrow RTL viewport keeps three dashboard tiles and a long class name accessible', narrow_rtl)
raise SystemExit(any(row.startswith('FAIL') for row in a.RESULTS))
