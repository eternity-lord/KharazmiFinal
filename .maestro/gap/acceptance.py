"""Drive the actual Android UI via UIAutomator/ADB, using only synthetic accounts."""
import json
import os
import re
import shlex
import subprocess
import time
import traceback
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

APP = "com.example.kharazmiadmin"
OUT = Path(os.environ["RUNNER_TEMP"]) / "gap-evidence"
OUT.mkdir(exist_ok=True)
BASE = "http://127.0.0.1:18765"
REPORT = []


def adb(*args, data=None):
    return subprocess.run(["adb", *args], input=data, check=True, stdout=subprocess.PIPE, timeout=26).stdout


def shell(*args):
    return adb("shell", *args).decode(errors="replace")


def dom():
    for _ in range(4):
        shell("rm", "-f", "/sdcard/gap-screen.xml")
        shell("uiautomator", "dump", "/sdcard/gap-screen.xml")
        content = adb("exec-out", "cat", "/sdcard/gap-screen.xml")
        try:
            return list(ET.fromstring(content).iter("node"))
        except ET.ParseError:
            time.sleep(0.4)
    raise AssertionError("The emulator did not return a fresh UI hierarchy")


def predicate(value):
    if value.startswith("#"):
        resource_id, _, label = value[1:].partition("=")
        return lambda n: n.get("resource-id", "").endswith(":id/" + resource_id) and (not label or n.get("text") == label)
    if value.startswith("@"):
        return lambda n: value[1:] in n.get("content-desc", "")
    if value.startswith("~"):
        return lambda n: value[1:] in n.get("text", "")
    return lambda n: n.get("text") == value


def find(value, attempts=5, index=0, enabled=False):
    visible = []
    for _ in range(attempts):
        visible = dom()
        rows = [n for n in visible if predicate(value)(n) and (not enabled or n.get("enabled") == "true")]
        if len(rows) > index:
            return rows[index]
    labels = [n.get("text") or n.get("content-desc") for n in visible if n.get("password") != "true"]
    raise AssertionError(f"UI target not found: {value}; visible: {' | '.join(x for x in labels if x)[:380]}")


def tap(value, index=0, attempts=5):
    node = find(value, attempts, index, enabled=True)
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds")))
    assert x1 < x2 and y1 < y2
    shell("input", "tap", str((x1+x2)//2), str((y1+y2)//2))


def clear_search():
    try:
        tap("@Clear text", attempts=1)
    except AssertionError:
        pass


def search(term):
    clear_search()
    tap("#etGapSearch")
    text(term)
    hide_keyboard()


def scroll_to(container, target):
    for _ in range(5):
        try:
            return find(target, attempts=1)
        except AssertionError:
            view = find(container, attempts=1)
            x1, y1, x2, y2 = map(int, re.findall(r"\d+", view.get("bounds")))
            x = str((x1 + x2) // 2)
            pad = max(2, (y2 - y1) // 8)
            shell("input", "swipe", x, str(y2 - pad), x, str(y1 + pad), "340")
    return find(target)


def back():
    shell("input", "keyevent", "4")


def hide_keyboard():
    # Called immediately after text entry only, never after clearing a search field.
    service = shell("dumpsys", "input_method")
    if any(flag in service for flag in ("mInputShown=true", "mIsInputViewShown=true")):
        back()


def text(value):
    shell("input", "text", value.replace(" ", "%s"))


def shot(label):
    time.sleep(0.45)
    png = adb("exec-out", "screencap", "-p")
    assert png.startswith(b"\x89PNG") and len(png) > 5000
    (OUT / f"{label}.png").write_bytes(png)
    print(f"SCREENSHOT {label}", flush=True)


def run(label, action):
    try:
        action()
        REPORT.append(("PASS", label))
    except (AssertionError, subprocess.SubprocessError, ET.ParseError, OSError, ValueError, StopIteration) as exc:
        detail = traceback.format_exc().strip().splitlines()
        source = next((line.strip() for line in reversed(detail[:-1]) if line.strip().startswith("assert ")), "")
        REPORT.append(("FAIL", f"{label}: {exc or source or type(exc).__name__}"))
        try:
            shot(f"failed-{len(REPORT):02}")
            (OUT / f"failed-{len(REPORT):02}.xml").write_bytes(adb("exec-out", "cat", "/sdcard/gap-screen.xml"))
            errors = shell("logcat", "-d", "-s", "AndroidRuntime:E")
            (OUT / "android-errors.txt").write_text(errors)
            for line in errors.splitlines()[-8:]:
                print(f"::warning title=Android runtime::{line}", flush=True)
        except (AssertionError, subprocess.SubprocessError, OSError) as capture_error:
            print(f"Unable to capture failure diagnostics: {capture_error}", flush=True)
    finally:
        (OUT / "results.txt").write_text("\n".join(f"{status}: {label}" for status, label in REPORT)+"\n")
        print(REPORT[-1], flush=True)


def login(number, role):
    shell("pm", "clear", APP)
    xml = '<map><string name="SERVER_IP">http://10.0.2.2:18765/</string></map>'
    adb("shell", "run-as", APP, "sh", "-c", shlex.quote("mkdir -p shared_prefs && cat > shared_prefs/AppConfig.xml"), data=xml.encode())
    shell("am", "start", "-n", f"{APP}/.LoginActivity")
    tap("#etMobile")
    text(number)
    tap("#etPassword")
    text("GapDemo1405")
    hide_keyboard()
    tap("#btnLogin")
    if role == "admin":
        find("#imgHeaderDashboardIcon")
        shot("01-admin-dashboard")
        tap("#imgHeaderDashboardIcon")
        for _ in range(6):
            try:
                find("خوارزمی‌گپ", 1)
                break
            except AssertionError:
                shell("input", "swipe", "930", "1560", "930", "670", "360")
        find("خوارزمی‌گپ")
        shot("02-admin-gap-entry")
        tap("خوارزمی‌گپ")
    else:
        shot_when_visible()
        tap("#btnTeacherGap")
    find("#btnConversationCreate")
    shot("03-admin-inbox" if role == "admin" else "12-teacher-inbox")


def shot_when_visible():
    for _ in range(9):
        try:
            find("#btnTeacherGap", 1)
            break
        except AssertionError:
            shell("input", "swipe", "515", "1520", "515", "650", "360")
    find("#btnTeacherGap")
    shot("11-teacher-gap-entry")


def admin_chat():
    tap("#btnConversationCreate")
    tap("گفت‌وگوی خصوصی")
    tap("~آزمایشی یک")
    shot("04-admin-private-recipient-review")
    tap("ایجاد گفتگو")
    send("GapAdminHello")
    find("GapAdminHello")
    shot("05-admin-private-sent")


def send(message):
    tap("#etComposeMessage")
    text(message)
    hide_keyboard()
    tap("#btnSendMessage")


def inbox():
    tap("#btnBackToInbox")
    find("#btnConversationCreate")


def group():
    tap("#btnConversationCreate")
    tap("گروه جدید")
    tap("~آزمایشی یک")
    tap("~آزمایشی دو")
    tap("مرحله بعد")
    # The native EditText is auto-focused on dialog open on API 33.
    field = next(n for n in dom() if n.get("class") == "android.widget.EditText" and n.get("enabled") == "true")
    coords = list(map(int, re.findall(r"\d+", field.get("bounds"))))
    shell("input", "tap", str((coords[0]+coords[2])//2), str((coords[1]+coords[3])//2))
    text("GapDemoGroup")
    hide_keyboard()
    tap("مرحله بعد")
    shot("06-admin-group-members-review")
    tap("ایجاد گفتگو")
    send("GapGroupHello")
    find("GapGroupHello")
    shot("07-admin-group-sent")


def attach_png():
    tap("#btnGapAttach")
    try:
        tap("GapFixture.png", attempts=2)
    except AssertionError:
        tap("@Show roots", attempts=3)
        tap("Downloads")
        tap("GapFixture.png")
    find("~GapFixture.png")
    shot("07a-admin-attachment-review")
    tap("ارسال پیام")
    find("#btnGapOpenFile")
    shot("07b-admin-attachment-sent")


def pin_mute_search():
    # Search hits a unique last message, so both actions target the reviewed row.
    search("GapAdminHello")
    find("#tvConvLastMessage=GapAdminHello")
    tap("#btnConversationPin")
    find("برداشتن سنجاق")
    tap("#btnGapMute")
    find("فعال‌کردن اعلان گفتگو")
    shot("08-admin-search-pin-mute")


def admin_broadcast():
    clear_search()
    tap("#btnBroadcastToggle")
    scroll_to("#broadcastScroll", "#etBroadcastBody")
    # ADB can submit keys while the just-opened editor is still taking focus.
    # Never open review until the UI proves that the entire draft arrived.
    for attempt in range(3):
        tap("#etBroadcastBody")
        field = find("#etBroadcastBody")
        if field.get("focused") != "true":
            continue
        if attempt or (field.get("text") or "").startswith("Ga"):
            shell("input", "keyevent", "KEYCODE_MOVE_END")
            shell("input", "keyevent", *(["KEYCODE_DEL"] * 24))
        text("GapSyntheticBroadcast")
        try:
            find("#etBroadcastBody=GapSyntheticBroadcast", attempts=2)
            break
        except AssertionError:
            if attempt == 2:
                raise
    else:
        raise AssertionError("Broadcast editor did not take focus")
    hide_keyboard()
    scroll_to("#broadcastScroll", "#btnSubmitBroadcast")
    tap("#btnSubmitBroadcast")
    find("بازبینی اطلاعیهٔ گروهی")
    find("~GapSyntheticBroadcast")
    shot("09-admin-broadcast-review")
    tap("تأیید و ارسال")
    for _ in range(6):
        visible = dom()
        if any(predicate("~نتیجهٔ عملیات تأیید نشد")(n) for n in visible):
            raise AssertionError("The app reported an unconfirmed broadcast result")
        if not any(predicate("#etBroadcastBody=GapSyntheticBroadcast")(n) for n in visible):
            break
    tap("بستن فرم اطلاعیه")
    search("GapSyntheticBroadcast")
    tap("#tvConvLastMessage=GapSyntheticBroadcast")
    find("#btnBackToInbox")
    find("GapSyntheticBroadcast")
    assert not any(predicate("#btnSendMessage")(n) and n.get("enabled") == "true" for n in dom())
    shot("10-admin-broadcast-history")


def teacher_chat():
    find("~خوانده‌نشده:")
    shot("13-teacher-unread")
    tap("#btnConversationCreate")
    tap("~مدیر آزمایشی")
    shot("14-teacher-contact-admin")
    tap("ایجاد گفتگو")
    find("GapAdminHello")
    tap("#btnGapReply")
    find("~پاسخ به:")
    shot("15-teacher-reply-preview")
    send("GapTeacherReply")
    find("GapTeacherReply")
    shot("16-teacher-reply-sent")
    inbox()
    # The inbox is a RecyclerView; scroll position/viewport can show just the direct thread.
    search("GapDemoGroup")
    tap("#tvConvTitle=GapDemoGroup")
    find("#btnBackToInbox")
    find("GapGroupHello")
    shot("17-teacher-group-received")


def teacher_attachment():
    try:
        find("#btnGapOpenFile", 1)
    except AssertionError:
        shell("input", "swipe", "510", "1290", "510", "700", "300")
    find("#btnGapOpenFile")
    shot("17a-teacher-private-attachment")
    tap("#btnGapOpenFile")
    # Android's approved viewer/chooser is outside the app and device-image dependent.
    for _ in range(5):
        screen = dom()
        if any(n.get("package") in ("android", "com.android.intentresolver", "com.google.android.apps.photos") for n in screen):
            break
    else:
        raise AssertionError("Neither the Android chooser nor the installed Photos viewer opened")
    shot("17b-teacher-attachment-viewer-or-chooser")
    back()
    find("#btnBackToInbox")


def teacher_notifications():
    if any(predicate("#btnBackToInbox")(n) for n in dom()):
        inbox()
    tap("#btnGapNotifications")
    find("#btnGapPush")
    tap("#btnGapPush")
    find("~تحویل اعلان به گوشی را تأیید نمی‌کند")
    shot("18-teacher-push-diagnostics")
    tap("اجازهٔ اعلان گوشی")
    find("Allow")
    shot("19-teacher-native-notification-permission")
    tap("Allow")
    find("وضعیت اعلان گوشی")
    shot("20-teacher-permission-on")
    assert "android.permission.POST_NOTIFICATIONS: granted=true" in shell("dumpsys", "package", APP)
    back()


def api(path, token=None, body=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None, headers=headers)
    with urllib.request.urlopen(req, timeout=12) as response:
        return json.load(response)


def check_state():
    admin = api("/auth/login", body={"mobile": "09129999801", "password": "GapDemo1405"})["token"]
    login_teacher = api("/auth/login", body={"mobile": "09129999901", "password": "GapDemo1405"})
    assert login_teacher["user_id"] == 901 and login_teacher["account_user_id"] == 851
    teacher = login_teacher["token"]
    rows = api("/messages/conversations?gap=true", admin)
    direct, = [x for x in rows if x["type"] == "private"]
    grp, = [x for x in rows if x["type"] == "group"]
    assert direct["is_muted"] and direct["is_pinned"], "Admin pin and mute were not both persisted"
    assert grp["title"] == "GapDemoGroup", f"Unexpected group title: {grp['title']!r}"
    after_read = api("/messages/conversations?gap=true", teacher)
    assert all(x["unread_count"] == 0 for x in after_read if x["id"] in {grp["id"], direct["id"]})
    group_history = api(f"/messages/conversations/{grp['id']}/history?gap=true", teacher)
    attachment, = [x for x in group_history if x["attachment"]]
    with urllib.request.urlopen(urllib.request.Request(BASE + f"/messages/{attachment['id']}/attachment",
            headers={"Authorization": f"Bearer {teacher}"}), timeout=12) as download:
        assert download.headers.get_content_type() == "image/png"
        assert download.read().startswith(b"\x89PNG")
    history = api(f"/messages/conversations/{direct['id']}/history?gap=true", admin)
    assert [m["body"] for m in history] == ["GapAdminHello", "GapTeacherReply"], "Private history did not match the two expected messages"
    assert history[-1]["reply_preview"] == "GapAdminHello"
    teacher_dir = api("/messages/contacts", teacher)
    assert teacher_dir and all(x["role"] == "admin" for x in teacher_dir)
    notif = api("/notifications?gap=true", teacher)
    assert {direct["id"], grp["id"]} <= {n.get("conversation_id") for n in notif}, "One or both conversation links were missing from the teacher account"
    broadcasts = [x for x in rows if x["type"] == "broadcast"]
    assert len(broadcasts) == 1, f"Expected one persisted broadcast, found {len(broadcasts)}"
    assert broadcasts[0]["last_message"] == "GapSyntheticBroadcast", f"Unexpected persisted broadcast text: {broadcasts[0]['last_message']!r}"
    assert any(n["type"] == "announcement" and n["body"] == "GapSyntheticBroadcast" for n in notif), "The synthetic broadcast notification was missing"


def check_retry():
    admin = api("/auth/login", body={"mobile": "09129999801", "password": "GapDemo1405"})["token"]
    rows = api("/messages/conversations?gap=true", admin)
    group_row, = [x for x in rows if x["type"] == "group"]
    chat = f"/messages/conversations/{group_row['id']}"
    request = {"body": "GapSimulatedRetry", "client_id": "gap-ui-retry-fixture"}
    api(chat + "/send", admin, request)
    api(chat + "/send", admin, request)
    history = api(chat + "/history?gap=true", admin)
    assert sum(x["body"] == request["body"] for x in history) == 1


if __name__ == "__main__":
    run("Administrator signs in and opens Gap from the menu", lambda: login("09129999801", "admin"))
    run("Administrator selects a private recipient and sends a message", admin_chat)
    run("Administrator returns to inbox", inbox)
    run("Administrator selects and creates a staff group", group)
    run("Administrator sends a private PNG attachment", attach_png)
    run("Administrator returns from group", inbox)
    run("Inbox search, private pin and mute", pin_mute_search)
    run("Administrator reviews a broadcast and opens its separate history", admin_broadcast)
    run("Teacher signs in and opens Gap from the dashboard", lambda: login("09129999901", "teacher"))
    run("Teacher sees unread, contacts administration, replies and opens group", teacher_chat)
    run("Teacher downloads the attachment and opens an Android viewer or chooser", teacher_attachment)
    run("Teacher checks phone notification status and enables permission", teacher_notifications)
    run("Server confirms user separation, state and notification ownership", check_state)
    run("Server deduplicates a simulated same-client retry", check_retry)
    raise SystemExit(int(any(status != "PASS" for status, _ in REPORT)))
