"""Same end-to-end UI contract in Original and Redesign."""
import acceptance as a
from acceptance_helpers import back, find, tap


def exercise():
    a.login('admin', compact_form=True)
    a.scroll_tap('#menu_session_counts')
    find('@امروز، ۱۴۰۴/۰۲/۰۳، ۱ جلسه', attempts=10)
    find('@این ماه، اردیبهشت ۱۴۰۴، ۲ جلسه')
    find('@امسال، ۱۴۰۴، ۳ جلسه')
    tap('@امسال، ۱۴۰۴، ۳ جلسه')
    a.scroll_find('@حاضر: ۱ · غایب: ۱ · غیبت موجه: ۱', '#sessionCountsScroll')
    a.scroll_tap('#sessionCountsGroup', '#sessionCountsScroll', up=False)
    tap('معلمان')
    a.scroll_find('@۱ کلاس', '#sessionCountsScroll')
    a.scroll_tap('#sessionCountsGroup', '#sessionCountsScroll', up=False)
    tap('کلاس‌ها')
    a.scroll_tap('@کلاس آزمایشی خوارزمی', '#sessionCountsScroll')
    find('جزئیات جلسات')
    find('۱۴۰۴/۰۲/۰۳')
    back()
    a.scroll_find('#sessionCountsGroup', '#sessionCountsScroll', up=False)
    # Reopen through the real tile so the evidence shows all three counters from the top.
    back()
    a.scroll_tap('#menu_session_counts')
    find('@امسال، ۱۴۰۴، ۳ جلسه')
    return a.record(1)


a.run(1, 'Session totals, all three breakdowns and class details', exercise)
raise SystemExit(any(row.startswith('FAIL') for row in a.RESULTS))
