# -*- coding: utf-8 -*-
import json

js = json.load(open(r"D:\\代码\\phone-remote\\_prebuild_intent_definition.json", encoding="utf-8"))["intentList"]
missing = """transsion.intent.aitips.AITIPS_DIANPING
transsion.intent.aitips.AITIPS_TRANSSION
transsion.intent.dynamic.AI_WRITING_INTENT
transsion.intent.dynamic.PAYMENT_METHOD
transsion.intent.dynamic.CALENDAR_CLOCK_CLIPBOARD
transsion.intent.dynamic.YANDEX_NAV_CLIPBOARD
transsion.intent.dynamic.PHONE_NUMBER_CLIPBOARD
transsion.intent.dynamic.LIVE_UPDATE_UBEREATS
transsion.intent.dynamic.LIVE_UPDATE_UBER
transsion.intent.dynamic.NOISE_REDUCTION
transsion.intent.dynamic.SATELLITE_NETWORKS
transsion.intent.dynamic.AI_VIDEO_GENERATION
transsion.intent.aitips.PHOENIX_REMIND_SPORTS
transsion.intent.dynamic.FLIGHT_NUMBER_CLIPBOARD
transsion.intent.aitips.MOVIEBOX_POINTS_SPORTS
transsion.intent.dynamic.MB_LIVE_SPORTS
transsion.intent.aitips.MOVIEBOX_REMIND_SPORTS
transsion.intent.aitips.CALENDAR_CLASS_SCHEDULE
transsion.intent.atomiccore.demo.template.render
transsion.intent.atomiccore.demo.template.buddy.island
transsion.intent.dynamic.ELEC_TOKEN
transsion.intent.dynamic.MPESA_CONFIRMED
transsion.intent.aitips.AITIPS_Anti_Peeping_notice
transsion.intent.dynamic.CALL_SEC
transsion.intent.dynamic.PHOTO_EDITING_ELLA
transsion.intent.dynamic.TIPS_FLOATING_WINDOWS
transsion.intent.dynamic.SALAT_MODE
transsion.intent.aitips.AITIPS_Worship_Mode
transsion.intent.dynamic.AIOT_GESTURE
transsion.intent.dynamic.AON_ANTI_PEEK
transsion.intent.aitips.AITIPS_Transfer_Ride
transsion.intent.aitips.AITIPS_Baggage_Carousel
transsion.intent.aitips.AITIPS_Airport_Security
transsion.intent.dynamic.FLIGHT_VARIFLIGHT
transsion.intent.aitips.AITIPS_Train_Reminder_China
transsion.intent.dynamic.TRAIN_VARIFLIGHT
transsion.intent.aitips.AITIPS_video_Recent
transsion.intent.aitips.AITIPS_Unsent_Message_Continue
transsion.intent.dynamic.QRIS_PAYMENT
transsion.intent.dynamic.BOOKING_BOOST""".strip().split("\n")
miss = set(missing)
by_id = {e["intentId"]: e for e in js}
print("== MISSING entries and their filters ==")
for iid in missing:
    e = by_id.get(iid)
    print(" ", iid, "->", json.dumps(e.get("filter"), ensure_ascii=False) if e else "(not in prebuild)")
print()
print("== PRESENT entries with deviceType filter (sample 8) ==")
n = 0
for e in js:
    f = e.get("filter") or {}
    if f.get("deviceType") and e["intentId"] not in miss:
        print(" ", e["intentId"], "->", json.dumps(f, ensure_ascii=False))
        n += 1
        if n >= 8:
            break
cnt_dt_present = sum(1 for e in js if (e.get("filter") or {}).get("deviceType") and e["intentId"] not in miss)
cnt_dt_missing = sum(1 for e in js if (e.get("filter") or {}).get("deviceType") and e["intentId"] in miss)
print()
print("deviceType-filter entries: present=%d missing=%d" % (cnt_dt_present, cnt_dt_missing))
cnt_nofilter_missing = sum(1 for e in js if not (e.get("filter") or {}) and e["intentId"] in miss)
print("no-filter entries missing:", cnt_nofilter_missing)
