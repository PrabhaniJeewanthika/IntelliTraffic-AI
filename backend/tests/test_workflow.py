import json
from datetime import timedelta

import pytest
from sqlalchemy import select, update
from trafficai.config import ViolationType as Kind

from app.core.config import get_settings
from app.core.database import utcnow
from app.core.security import sign_webhook
from app.models import Evidence, Notification, Violation
from app.services import evidence, notifications

REASON = "I was not driving on this road at that time."


def pay(owner, fine_id, outcome="SUCCESSFUL"):
    payment = owner.post("/payments", {"fine_id": fine_id}, status=201)
    return owner.post(f"/payments/{payment['id']}/simulate", {"outcome": outcome})


# Identification --------------------------------------------------------------


@pytest.mark.parametrize(
    ("reading", "status"),
    [
        ({}, "REGISTERED"),
        ({"number": None}, "UNKNOWN"),
        ({"number": "ZZZ-9999"}, "UNREGISTERED"),
        ({"confidence": 0.6}, "SUSPICIOUS"),
        ({"consistent": False}, "SUSPICIOUS"),
        ({"vehicle": "BUS"}, "SUSPICIOUS"),  # plate belongs to a car
    ],
)
def test_identification_status(officer, detect, reading, status):
    item = officer.get(f"/violations/{detect(**reading)}")
    assert item["identification_status"] == status
    # Only a certain match names a vehicle.
    assert (item["vehicle"] is not None) == (status == "REGISTERED")


def test_unidentified_vehicles_cannot_be_fined_without_an_officer(officer, detect):
    path = f"/violations/{detect(number=None)}/review"
    officer.post(path, {"decision": "APPROVE"}, status=422)
    officer.post(path, {"decision": "APPROVE", "registration_number": "ZZZ-9999"}, status=422)
    assert officer.get("/fines")["total"] == 0
    reply = officer.post(path, {"decision": "APPROVE", "registration_number": "wp cab 1234"})
    assert reply["violation"]["vehicle"]["registration_number"] == "WP CAB-1234"
    assert reply["violation"]["plate_text"] is None  # what the AI read stays as it was


# Review ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("speed", "amount"), [(60, "3000.00"), (72, "5000.00"), (85, "10000.00"), (120, "15000.00")]
)
def test_fine_follows_the_speed_band(officer, detect, speed, amount):
    reply = officer.post(f"/violations/{detect(speed=speed)}/review", {"decision": "APPROVE"})
    fine = officer.get(f"/fines/{reply['fine_id']}")
    assert fine["amount"] == amount
    assert fine["reference"].startswith("TF-")


def test_changed_rules_do_not_change_old_fines(admin, officer, fine_id):
    rules = admin.get("/fine-rules")
    rule = next(
        r
        for r in rules
        if r["violation_type"]["code"] == "OVER_SPEEDING" and r["min_excess_kmh"] == 20
    )
    admin.patch(f"/fine-rules/{rule['id']}", {"amount": "9999.00"})
    assert officer.get(f"/fines/{fine_id}")["amount"] == "5000.00"


def test_a_violation_is_reviewed_once(officer, officer2, detect):
    path = f"/violations/{detect()}/review"
    officer.post(path, {"decision": "REJECT"}, status=422)  # needs a reason
    officer.post(path, {"decision": "REJECT", "note": "The plate is not visible."})
    officer2.post(path, {"decision": "APPROVE"}, status=409)
    assert officer.get("/fines")["total"] == 0


def test_failed_approval_leaves_no_trace(admin, officer, detect):
    rules = [r for r in admin.get("/fine-rules") if r["violation_type"]["code"] == "WRONG_WAY"]
    admin.patch(f"/fine-rules/{rules[0]['id']}", {"is_active": False})
    violation = detect(kind=Kind.WRONG_WAY)
    officer.post(f"/violations/{violation}/review", {"decision": "APPROVE"}, status=422)
    assert officer.get(f"/violations/{violation}")["review_status"] == "PENDING"


# What owners can see ---------------------------------------------------------


def test_owner_sees_only_approved_violations(owner, officer, detect):
    violation = detect()
    assert owner.get("/violations")["total"] == 0
    owner.get(f"/violations/{violation}", status=404)
    officer.post(f"/violations/{violation}/review", {"decision": "APPROVE"})
    assert owner.get("/violations")["total"] == 1


def test_strangers_see_nothing(owner, stranger, fine_id):
    fine = owner.get(f"/fines/{fine_id}")
    violation = owner.get(f"/violations/{fine['violation']['id']}")
    payment = pay(owner, fine_id)
    for path in (
        f"/fines/{fine_id}",
        f"/violations/{violation['id']}",
        f"/evidence/{violation['evidence'][0]['id']}/file",
        f"/payments/{payment['id']}",
        f"/payments/{payment['id']}/receipt",
    ):
        stranger.get(path, status=404)
    for path in ("/fines", "/violations", "/payments", "/appeals", "/vehicles", "/notifications"):
        assert stranger.get(path)["total"] == 0
    stranger.post("/payments", {"fine_id": fine_id}, status=404)
    stranger.post("/appeals", {"fine_id": fine_id, "reason": REASON}, status=404)


def test_owner_does_not_get_pictures_of_other_people(owner, officer, fine_id):
    violation = owner.get(f"/fines/{fine_id}")["violation"]["id"]
    assert [e["kind"] for e in owner.get(f"/violations/{violation}")["evidence"]] == ["ANNOTATED"]
    full = officer.get(f"/violations/{violation}")["evidence"]
    frame = next(e for e in full if e["kind"] == "FRAME")
    owner.get(f"/evidence/{frame['id']}/file", status=404)


# Payments --------------------------------------------------------------------


def test_successful_payment(owner, fine_id):
    assert pay(owner, fine_id)["status"] == "SUCCESSFUL"
    fine = owner.get(f"/fines/{fine_id}")
    assert fine["status"] == "PAID"
    receipt = owner.get(f"/payments/{fine['payments'][0]['id']}/receipt")
    assert receipt.startswith(b"%PDF")
    owner.post("/payments", {"fine_id": fine_id}, status=409)


def test_failed_payment_can_be_tried_again(owner, fine_id):
    assert pay(owner, fine_id, "FAILED")["status"] == "FAILED"
    assert owner.get(f"/fines/{fine_id}")["status"] == "ISSUED"
    assert pay(owner, fine_id)["status"] == "SUCCESSFUL"


def test_starting_twice_gives_the_same_payment(owner, fine_id):
    first = owner.post("/payments", {"fine_id": fine_id}, status=201)
    assert owner.post("/payments", {"fine_id": fine_id}, status=201)["id"] == first["id"]


def send_webhook(api, payment, status=200, signature=None, age=0, **changes):
    message = {
        "transaction_reference": payment["transaction_reference"],
        "status": "SUCCESSFUL",
        "amount": payment["amount"],
    }
    body = json.dumps(message | changes).encode()
    timestamp = str(int(utcnow().timestamp()) - age)
    headers = {
        "X-Timestamp": timestamp,
        "X-Signature": signature or sign_webhook(timestamp, body),
        "Content-Type": "application/json",
    }
    return api.post("/payments/webhook", content=body, headers=headers, status=status)


def test_webhook_must_be_signed_recent_and_correct(owner, anonymous, fine_id):
    payment = owner.post("/payments", {"fine_id": fine_id}, status=201)
    send_webhook(anonymous, payment, signature="0" * 64, status=403)
    send_webhook(anonymous, payment, age=3600, status=403)
    send_webhook(anonymous, payment, amount="1.00", status=422)
    assert owner.get(f"/fines/{fine_id}")["status"] == "ISSUED"
    send_webhook(anonymous, payment)
    send_webhook(anonymous, payment)  # gateways repeat messages
    send_webhook(anonymous, payment, status=200)
    assert owner.get(f"/fines/{fine_id}")["status"] == "PAID"


def test_paying_at_the_counter_refunds_a_later_online_payment(owner, officer, anonymous, fine_id):
    payment = owner.post("/payments", {"fine_id": fine_id}, status=201)
    receipt = {"fine_id": fine_id, "receipt_number": "R-100"}
    officer.post("/payments/offline", receipt, status=201)
    assert send_webhook(anonymous, payment)["status"] == "REFUNDED"
    assert owner.get(f"/fines/{fine_id}")["status"] == "PAID"
    officer.post("/payments/offline", receipt, status=409)


# Appeals ---------------------------------------------------------------------


def test_appeal_needs_a_second_officer(owner, officer, officer2, fine_id):
    appeal = owner.post("/appeals", {"fine_id": fine_id, "reason": REASON}, status=201)
    owner.post("/appeals", {"fine_id": fine_id, "reason": REASON}, status=409)
    owner.post("/payments", {"fine_id": fine_id}, status=409)
    path = f"/appeals/{appeal['id']}/decision"
    decision = {"accept": True, "note": "The vehicle was parked elsewhere."}
    officer.post(path, decision, status=403)  # approved the violation
    officer2.post(path, decision)
    officer2.post(path, decision, status=409)
    assert owner.get(f"/fines/{fine_id}")["status"] == "CANCELLED"


def test_rejected_appeal_makes_the_fine_payable_again(owner, officer2, fine_id):
    appeal = owner.post("/appeals", {"fine_id": fine_id, "reason": REASON}, status=201)
    body = {"accept": False, "note": "The evidence is clear."}
    officer2.post(f"/appeals/{appeal['id']}/decision", body)
    assert pay(owner, fine_id)["status"] == "SUCCESSFUL"


def test_accepted_appeal_refunds_a_paid_fine(owner, officer2, fine_id):
    payment = pay(owner, fine_id)
    appeal = owner.post("/appeals", {"fine_id": fine_id, "reason": REASON}, status=201)
    body = {"accept": True, "note": "The plate was misread."}
    officer2.post(f"/appeals/{appeal['id']}/decision", body)
    assert owner.get(f"/payments/{payment['id']}")["status"] == "REFUNDED"
    assert owner.get(f"/fines/{fine_id}")["status"] == "CANCELLED"


# Vehicles --------------------------------------------------------------------


def test_claiming_a_vehicle_needs_verification(stranger, owner, officer, detect):
    body = {"registration_number": "WP CAB-1234", "vehicle_type": "CAR"}
    claim = stranger.post("/vehicles", body, status=201)
    assert claim["status"] == "PENDING"
    stranger.post("/vehicles", body, status=409)

    # Until it is verified, fines still go to the real owner.
    reply = officer.post(f"/violations/{detect()}/review", {"decision": "APPROVE"})
    assert owner.get(f"/fines/{reply['fine_id']}")["owner"]["email"] == "owner@demo.example"

    officer.post(f"/vehicles/claims/{claim['id']}/decision", {"approve": True})
    reply = officer.post(f"/violations/{detect()}/review", {"decision": "APPROVE"})
    owner.get(f"/fines/{reply['fine_id']}", status=404)
    assert stranger.get("/fines")["total"] == 1


def test_bad_registration_number(owner):
    body = {"registration_number": "NOT A PLATE", "vehicle_type": "CAR"}
    reply = owner.post("/vehicles", body, status=422)
    assert reply["error"]["fields"][0]["field"] == "registration_number"


# Other -----------------------------------------------------------------------


def test_notifications(db, owner, officer, fine_id):
    inbox = owner.get("/notifications")
    assert inbox["total"] == 1
    assert "WP CAB-1234" in inbox["items"][0]["body"]
    owner.post("/notifications/read", status=204)
    assert owner.get("/notifications")["items"][0]["read_at"]
    officer.post(f"/fines/{fine_id}/notify", status=202)
    assert notifications.deliver_queued(db) == 2
    states = set(db.scalars(select(Notification.status).where(Notification.channel == "EMAIL")))
    assert states == {"SIMULATED"}


def test_summary(officer, detect, fine_id):
    detect(number=None)
    report = officer.get("/reports/summary")
    assert report["violations_total"] == 2
    assert report["reviews"] == {"PENDING": 1, "APPROVED": 1}
    assert report["amount_outstanding"] == "5000.00"
    assert report["by_day"][-1]["count"] + report["by_day"][-2]["count"] == 2


def test_camera_scene_is_checked(admin):
    zone = admin.post("/road-zones", {"name": "Galle Road", "speed_limit_kmh": 50}, status=201)
    camera = {"code": "CAM-2", "location": "Galle Road", "road_zone_id": zone["id"]}
    bad = {"stop_line": [[0, 0], [5, 5]]}
    admin.post("/cameras", {**camera, "scene": bad}, status=422)
    saved = admin.post("/cameras", camera, status=201)
    admin.post("/cameras", camera, status=409)
    changed = admin.put(f"/cameras/{saved['id']}", {**camera, "is_active": False})
    assert changed["is_active"] is False


def test_retention_keeps_evidence_of_open_fines(db, owner, officer, fine_id, detect):
    detect(number=None)
    old = utcnow() - timedelta(days=get_settings().evidence_retention_days + 1)
    db.execute(update(Evidence).values(created_at=old))
    db.commit()
    assert evidence.purge_expired(db) == 2  # only the case without a fine
    pay(owner, fine_id)
    assert evidence.purge_expired(db) == 2
    violation = officer.get(f"/violations/{db.scalars(select(Violation.id)).first()}")
    assert violation["evidence"][0]["file_hash"]
    officer.get(f"/evidence/{violation['evidence'][0]['id']}/file", status=404)
