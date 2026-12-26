"""Native live classes on a disposable Android/API fixture; no outbound calls."""
import time

from acceptance_helpers import APP, api, back, dom, find, predicate, shell, tap


def cases(a):
    course_id = 611
    code = 'WAVETEST611'
    active = 'SELECT id FROM live_sessions WHERE course_id=611 AND status="LIVE"'
    empty = '#tvLiveEmpty=در حال حاضر کلاسی در حال برگزاری نیست.'
    present = {'status': 'Present'}
    absent = {'status': 'Absent', 'excused': True}
    late = {'status': 'Late'}

    def db_wait(sql, expected):
        for _ in range(32):
            result = a.sql(sql)
            if result == expected:
                return
            time.sleep(.4)
        raise AssertionError(f'{sql}: expected {expected!r}, found {result!r}')

    def open_monitor():
        a.scroll_tap('#menu_13_live')
        find('#tvLiveClassesTitle')

    def start_as_owner(key):
        response = api(f'/attendance/{course_id}/start_live', key, {})
        assert response['max_minutes'] == 75
        return response['live_session_id']

    def set_roster(key, live_id, rows):
        api(f'/attendance/{live_id}/live_status', key, {'items': rows})

    def monitor():
        a.login('secretary')
        open_monitor()
        find(empty)
        find('#tvLiveClassesTitle=کلاس‌های در حال برگزاری (0)')
        key = a.token(a.TEACHER)
        live_id = start_as_owner(key)
        tap('#btnLiveClassesRefresh')
        find('#tvLiveClassesTitle=کلاس‌های در حال برگزاری (1)')
        find('#tvLiveClassTitle='+a.COURSE+' (کد: '+code+')')
        find('#tvLiveUndetermined=مشخص نشده: 3')
        png = a.record(1)
        final_rows = {'621': present, '622': absent, '623': late}
        api(f'/attendance/{live_id}/end_live', key, {'items': final_rows})
        tap('#btnLiveClassesRefresh')
        find(empty)
        find('#tvLiveClassesTitle=کلاس‌های در حال برگزاری (0)')
        db_wait('SELECT attendee_count FROM session_logs WHERE course_id=611', [(2,)])
        return png

    def teacher():
        a.login('teacher')
        if any(predicate('دیگر نشان نده')(node) for node in dom()):
            tap('دیگر نشان نده')
        a.scroll_tap('#cardStartLive')
        tap('~'+code)
        find('#btnStartLive', enabled=True)
        assert a.sql(active) == []
        tap('#btnStartLive')
        find('#btnCancelLive', enabled=True)
        cancelled_rows = a.sql(active)
        assert len(cancelled_rows) == 1
        cancelled_id = cancelled_rows[0][0]
        tap('#btnCancelLive')
        find('لغو کلاس زنده')
        tap('#button2')
        assert a.sql(active) == [(cancelled_id,)]
        tap('#btnCancelLive')
        tap('#button1')
        db_wait(f'SELECT status FROM live_sessions WHERE id={cancelled_id}', [('CANCELLED',)])
        assert a.sql('SELECT count(*) FROM session_logs WHERE course_id=611') == [(0,)]
        a.scroll_tap('#cardStartLive')
        tap('~'+code)
        find('#btnStartLive', enabled=True)
        tap('#btnStartLive')
        find('#tvLiveTimeBudget', attempts=10)
        find('~سقف کلاس: 75 دقیقه')
        find('#tvLiveStartedAt')
        active_rows = a.sql(active)
        assert len(active_rows) == 1
        live_id = active_rows[0][0]
        tap('#rbLiveAbsent')
        tap('#rbLiveExcused')
        db_wait(f"SELECT json_extract(live_roster, '$.\"621\".status'), json_extract(live_roster, '$.\"621\".excused') FROM live_sessions WHERE id={live_id}", [('Absent',1)])
        back()
        a.scroll_tap('#cardStartLive')
        find('~سقف کلاس: 75 دقیقه')
        assert find('#rbLiveExcused').get('checked') == 'true'
        png = a.record(2)
        tap('#btnEndLive')
        find('پایان کلاس')
        tap('#button2')
        assert a.sql(active) == [(live_id,)]
        assert a.sql('SELECT count(*) FROM session_logs WHERE course_id=611') == [(0,)]
        tap('#btnEndLive')
        tap('#button1')
        db_wait(f'SELECT status FROM live_sessions WHERE id={live_id}', [('ENDED',)])
        db_wait('SELECT attendee_count FROM session_logs WHERE course_id=611', [(2,)])
        db_wait('SELECT status, excused FROM attendances WHERE student_id=621', [('Absent',1)])
        return png

    def roster():
        key = a.token(a.TEACHER)
        live_id = start_as_owner(key)
        set_roster(key, live_id, {'621': present, '622': absent})
        a.login('admin')
        open_monitor()
        tap('#tvLiveClassTitle='+a.COURSE+' (کد: '+code+')')
        find('#tvRosterElapsed')
        find('#tvRosterSummary=حاضر: 1\nغایب: 1\nنامشخص: 1')
        a.scroll_find('#tvRosterStatus=غیبت موجه', '#rvRoster')
        a.scroll_find('#tvRosterStatus=مشخص نشده', '#rvRoster')
        assert not any(predicate('~بایگانی')(node) for node in dom())
        set_roster(key, live_id, {'621': present, '622': absent, '623': late})
        # Stay on the same screen and wait for foreground polling, without a refresh tap.
        for _ in range(22):
            if any(predicate('#tvRosterSummary=حاضر: 2\nغایب: 1\nنامشخص: 0')(node) for node in dom()):
                break
            time.sleep(1)
        find('#tvRosterSummary=حاضر: 2\nغایب: 1\nنامشخص: 0')
        a.scroll_find('#tvRosterStatus=تأخیر', '#rvRoster')
        png = a.record(3)
        def resumed_activity():
            return next((line for line in shell('dumpsys', 'activity', 'activities').splitlines()
                         if 'ResumedActivity:' in line), '')

        for control, number in (('#btnCallStudent', '09129999621'), ('#btnCallParent', '09129999622')):
            a.scroll_tap(control, '#rvRoster', up=False)
            # Only launch the dialer, never interact with its dial/confirm controls.
            for _ in range(12):
                if 'dialer' in resumed_activity().lower():
                    break
                time.sleep(.5)
            else:
                raise AssertionError(f'{control} did not hand off to the system dialer')
            find(number)
            # Dialer may consume the first Back to dismiss its keypad or search UI.
            for _ in range(4):
                if f'{APP}/.LiveRosterActivity' in resumed_activity():
                    break
                back()
                time.sleep(.5)
            find('#tvRosterElapsed')
        api(f'/attendance/{live_id}/cancel_live', key, {})
        tap('#btnLiveRosterRefresh')
        find('#tvRosterElapsed=کلاس لغو شد؛ حضور و غیاب ثبت نشد')
        find('#tvRosterSummary=حاضر: 0\nغایب: 0\nنامشخص: 3')
        assert a.sql('SELECT count(*) FROM session_logs WHERE course_id=611') == [(0,)]
        back()
        find(empty)
        return png

    return [
        (1, 'Secretary live monitor: refresh, start and end detection, count and empty', monitor),
        (2, 'Teacher live start, explicit cancellation, timer limit, resume and final attendance', teacher),
        (3, 'Admin roster current counts, automatic sync, dialer handoff and cancelled phase', roster),
    ]
