"""Tests des 10 fonctionnalités sur une base de test dédiée (elearning_test).

Prérequis : MongoDB en replica set (transactions F7/F10), MONGODB_URI dans .env.
Lancement : python -m pytest -q
"""
import pytest
from bson import ObjectId
from pymongo.errors import WriteError

from elearning import features as F
from elearning.api import create_app
from elearning.db import get_client, get_db
from scripts import contenu, seed

TEST_DB = "elearning_test"


@pytest.fixture(scope="session")
def db():
    seed.main(["--students", "200", "--db", TEST_DB, "--yes"])
    d = get_db(TEST_DB)
    yield d
    get_client().drop_database(TEST_DB)


@pytest.fixture(scope="session")
def api(db):
    return create_app(db).test_client()


def enrolled(db, **flt):
    return db.enrollments.find_one(flt)


def draft_course(db):
    course = db.courses.find_one({"status": "published"})
    draft = {**course, "_id": ObjectId(), "status": "draft"}
    db.courses.insert_one(draft)
    return draft


# ------------------------------------------------------------------ F1
def test_f1_enroll_option_and_duplicate(db, api):
    st = db.students.find_one({"level": "3e"})
    taken = {e["courseId"] for e in db.enrollments.find({"studentId": st["_id"]})}
    option = db.courses.find_one({"level": "3e", "isOptional": True, "_id": {"$nin": list(taken)}})
    assert option, "jeu de test : une option libre est attendue"
    r = api.post(f"/api/students/{st['_id']}/enrollments", json={"courseId": str(option["_id"])})
    assert r.status_code == 201 and r.json["progressPercent"] == 0
    e = enrolled(db, studentId=st["_id"], courseId=option["_id"])
    assert e["type"] == "optional" and e["classId"] == st["classId"]
    r = api.post(f"/api/students/{st['_id']}/enrollments", json={"courseId": str(option["_id"])})
    assert r.status_code == 409


def test_f1_rejects_mandatory_and_other_level(db):
    st = db.students.find_one({"level": "6e"})
    mandatory = db.courses.find_one({"level": "6e", "isOptional": False})
    with pytest.raises(F.FeatureError):
        F.f1_enroll_optional(db, str(st["_id"]), str(mandatory["_id"]))
    other = db.courses.find_one({"level": "Tle", "isOptional": True})
    with pytest.raises(F.FeatureError, match="niveau"):
        F.f1_enroll_optional(db, str(st["_id"]), str(other["_id"]))


def test_f1_operator_injection_is_rejected(db, api):
    st = db.students.find_one()
    r = api.post(f"/api/students/{st['_id']}/enrollments", json={"courseId": {"$ne": None}})
    assert r.status_code == 400


def test_f1_missing_student_and_course_return_404(db, api):
    st = db.students.find_one()
    course = db.courses.find_one({"status": "published"})
    missing_id = ObjectId()

    r = api.post(f"/api/students/{missing_id}/enrollments",
                 json={"courseId": str(course["_id"])})
    assert r.status_code == 404

    r = api.post(f"/api/students/{st['_id']}/enrollments",
                 json={"courseId": str(missing_id)})
    assert r.status_code == 404


def test_f1_draft_course_and_non_json_body_are_rejected(db, api):
    st = db.students.find_one()
    draft = draft_course(db)
    try:
        r = api.post(f"/api/students/{st['_id']}/enrollments",
                     json={"courseId": str(draft["_id"])})
        assert r.status_code == 404
    finally:
        db.courses.delete_one({"_id": draft["_id"]})

    r = api.post(f"/api/students/{st['_id']}/enrollments",
                 data="not JSON", content_type="text/plain")
    assert r.status_code == 400


# ------------------------------------------------------------------ F2
def test_f2_catalog(api):
    r = api.get("/api/courses?level=2nde")
    assert r.status_code == 200
    rows = r.json
    assert len(rows) >= 10 and all("modules" not in c for c in rows)
    assert {c["isOptional"] for c in rows} == {False, True}
    r = api.get("/api/courses?level=2nde&optional=true")
    assert all(c["isOptional"] for c in r.json)
    assert api.get("/api/courses?level=CP").status_code == 400


# ------------------------------------------------------------------ requêtes / index
def _plan_stages(node, acc=None):
    acc = [] if acc is None else acc
    if isinstance(node, dict):
        if "stage" in node:
            acc.append(node["stage"])
        for v in node.values():
            _plan_stages(v, acc)
    elif isinstance(node, list):
        for v in node:
            _plan_stages(v, acc)
    return acc


def test_query_indexes_exist_and_serve_plans(db):
    """Index de la review requêtes : présents, et plans sans SORT/COLLSCAN ciblés."""
    names = {coll: set(db[coll].index_information()) for coll in
             ("courses", "classes", "lessons", "comments")}
    assert "crs_level_status_optional_subject" in names["courses"]
    assert "cls_teachings_professor_course" in names["classes"]
    assert "les_id_course" in names["lessons"]
    assert "com_course_created" in names["comments"]

    raw = db.command("explain", {"find": "courses",
                                 "filter": {"level": "3e", "status": "published"},
                                 "sort": {"isOptional": 1, "subject": 1}},
                     verbosity="executionStats")
    assert "SORT" not in _plan_stages(raw["queryPlanner"]["winningPlan"])

    lesson = db.lessons.find_one({}, {"courseId": 1})
    raw = db.command("explain", {"find": "lessons",
                                 "filter": {"_id": lesson["_id"], "courseId": lesson["courseId"]},
                                 "projection": {"_id": 1}, "limit": 1},
                     verbosity="executionStats")
    assert raw["executionStats"]["totalDocsExamined"] == 0

    course_id = db.comments.find_one({}, {"courseId": 1})["courseId"]
    raw = db.command("explain", {"find": "comments", "filter": {"courseId": course_id},
                                 "sort": {"createdAt": -1}, "limit": 5},
                     verbosity="executionStats")
    stages = _plan_stages(raw["queryPlanner"]["winningPlan"])
    assert "COLLSCAN" not in stages and "SORT" not in stages
    assert raw["executionStats"]["totalDocsExamined"] <= 5


# ------------------------------------------------------------------ F3
def test_f3_overview_with_progress(db, api):
    e = db.enrollments.find_one({"progressPercent": {"$gt": 0, "$lt": 100}})
    r = api.get(f"/api/courses/{e['courseId']}?studentId={e['studentId']}")
    assert r.status_code == 200
    c = r.json
    assert c["progress"]["progressPercent"] == e["progressPercent"]
    flags = [l["completed"] for m in c["modules"] for l in m["lessons"]]
    assert sum(flags) == len(e["completedLessonIds"])
    assert len(c["recentComments"]) <= 5


def test_f3_missing_and_draft_course_return_404(db, api):
    missing_id = ObjectId()
    assert api.get(f"/api/courses/{missing_id}").status_code == 404

    draft = draft_course(db)
    try:
        assert api.get(f"/api/courses/{draft['_id']}").status_code == 404
    finally:
        db.courses.delete_one({"_id": draft["_id"]})


def test_f3_progress_is_none_without_enrollment_or_student_id(db, api):
    course = db.courses.find_one({"isOptional": True, "status": "published"})
    no_enrollments = db.enrollments.distinct("studentId", {"courseId": course["_id"]})
    student = db.students.find_one({
        "level": course["level"],
        "_id": {"$nin": no_enrollments},
    })
    assert student is not None

    without_student = api.get(f"/api/courses/{course['_id']}")
    assert without_student.status_code == 200
    assert without_student.json["progress"] is None

    not_enrolled = api.get(
        f"/api/courses/{course['_id']}?studentId={student['_id']}")
    assert not_enrolled.status_code == 200
    assert not_enrolled.json["progress"] is None


# ------------------------------------------------------------------ F4
def test_f4_lesson(db, api):
    l = db.lessons.find_one()
    r = api.get(f"/api/lessons/{l['_id']}")
    assert r.status_code == 200 and r.json["content"]["body"]
    assert api.get("/api/lessons/pas-un-id").status_code == 400
    assert api.get("/api/lessons/000000000000000000000000").status_code == 404


# ------------------------------------------------------------------ F5
def test_f5_complete_lesson_idempotent(db, api):
    e = db.enrollments.find_one({"progressPercent": {"$lt": 90}, "status": "active"})
    course = db.courses.find_one({"_id": e["courseId"]})
    done = set(e["completedLessonIds"])
    lesson = next(l for m in course["modules"] for l in m["lessons"] if l["lessonId"] not in done)
    url = f"/api/students/{e['studentId']}/courses/{e['courseId']}/lessons/{lesson['lessonId']}/complete"
    r1 = api.post(url)
    assert r1.status_code == 200
    expected = round(100 * (len(done) + 1) / e["lessonCount"])
    assert r1.json["progressPercent"] == expected
    r2 = api.post(url)                      # deuxième appel : pas de doublon
    assert r2.json["progressPercent"] == expected
    after = db.enrollments.find_one({"_id": e["_id"]})
    assert after["completedLessonIds"].count(lesson["lessonId"]) == 1


def test_f5_requires_enrollment(db):
    st = db.students.find_one({"level": "6e"})
    course = db.courses.find_one({"level": "Tle"})
    lid = course["modules"][0]["lessons"][0]["lessonId"]
    with pytest.raises(F.NotFound):
        F.f5_complete_lesson(db, str(st["_id"]), str(course["_id"]), str(lid))


# ------------------------------------------------------------------ F6
def test_f6_quiz_hides_answers(db, api):
    q = db.quizzes.find_one()
    r = api.get(f"/api/quizzes/{q['_id']}")
    assert r.status_code == 200
    for question in r.json["questions"]:
        assert "explanation" not in question
        assert all("isCorrect" not in c for c in question["choices"])


# ------------------------------------------------------------------ F7
def test_f7_attempt_transaction_and_max_attempts(db, api):
    e = db.enrollments.find_one({"type": "mandatory", "quizResults": []})
    course = db.courses.find_one({"_id": e["courseId"]})
    quiz = db.quizzes.find_one({"_id": course["modules"][0]["quizId"]})
    perfect = [{"questionId": q["questionId"],
                "selected": [i for i, c in enumerate(q["choices"]) if c["isCorrect"]]}
               for q in quiz["questions"]]
    url = f"/api/quizzes/{quiz['_id']}/attempts"
    r = api.post(url, json={"studentId": str(e["studentId"]), "answers": perfect[:1]})
    assert r.status_code == 201 and r.json["passed"] is False
    r = api.post(url, json={"studentId": str(e["studentId"]), "answers": perfect})
    assert r.status_code == 201 and r.json["scorePercent"] == 100 and r.json["bestScore"] == 100
    res = db.enrollments.find_one({"_id": e["_id"]})["quizResults"]
    assert res == [{"quizId": quiz["_id"], "bestScore": 100, "attempts": 2, "passed": True}]
    assert db.quizAttempts.count_documents({"studentId": e["studentId"], "quizId": quiz["_id"]}) == 2
    api.post(url, json={"studentId": str(e["studentId"]), "answers": perfect[:1]})   # 3e tentative
    r = api.post(url, json={"studentId": str(e["studentId"]), "answers": perfect})
    assert r.status_code == 409
    # la tentative refusée n'a rien écrit (transaction annulée)
    assert db.quizAttempts.count_documents({"studentId": e["studentId"], "quizId": quiz["_id"]}) == 3


def test_f7_rejects_bad_input_and_non_enrolled(db, api):
    q = db.quizzes.find_one({"courseId": db.courses.find_one({"level": "Tle"})["_id"]})
    st = db.students.find_one({"level": "6e"})
    r = api.post(f"/api/quizzes/{q['_id']}/attempts",
                 json={"studentId": str(st["_id"]), "answers": [{"questionId": 1, "selected": [0]}]})
    assert r.status_code == 403
    r = api.post(f"/api/quizzes/{q['_id']}/attempts",
                 json={"studentId": str(st["_id"]), "answers": "tout"})
    assert r.status_code == 400


# ------------------------------------------------------------------ F8
def test_f8_dashboard(db, api):
    cls = db.classes.find_one({"level": "4e"})
    t = cls["teachings"][1]
    r = api.get(f"/api/professors/{t['professorId']}/courses/{t['courseId']}/dashboard")
    assert r.status_code == 200
    stats = r.json["quizStats"]
    assert stats and all(0 <= s["avgBestScore"] <= 100 and 0 <= s["passRate"] <= 100 for s in stats)
    # contrôle croisé d'une ligne avec un calcul indépendant
    row = stats[0]
    best = {}
    for a in db.quizAttempts.find({"courseId": t["courseId"], "quizId": F.oid(row["quizId"]),
                                   "classId": F.oid(row["classId"])}):
        best[a["studentId"]] = max(best.get(a["studentId"], 0), a["scorePercent"])
    assert row["students"] == len(best)
    assert row["avgBestScore"] == pytest.approx(sum(best.values()) / len(best), abs=0.06)
    other_prof = db.professors.find_one({"subjects": "Latin"})
    r = api.get(f"/api/professors/{other_prof['_id']}/courses/{t['courseId']}/dashboard")
    assert r.status_code == 403


def test_f8_certificate_eligibility(db):
    course = db.courses.find_one({"hasCertificate": True,
                                  "_id": {"$in": db.enrollments.distinct("courseId", {"progressPercent": 100})}})
    if course is None:
        pytest.skip("aucune option certifiante terminée dans le petit jeu de test")
    e = db.enrollments.find_one({"courseId": course["_id"], "progressPercent": 100})
    cls = db.classes.find_one({"_id": e["classId"]})
    t = next(t for t in cls["teachings"] if t["courseId"] == course["_id"])
    out = F.f8_dashboard(db, str(t["professorId"]), str(course["_id"]))
    for s in out["certificateEligible"]:
        assert s["avgQuizScore"] >= course["passingScore"]


# ------------------------------------------------------------------ F9
def test_f9_comment_and_subset(db, api):
    e = db.enrollments.find_one()
    r = api.post(f"/api/courses/{e['courseId']}/comments",
                 json={"studentId": str(e["studentId"]), "text": "  Très utile, merci !  "})
    assert r.status_code == 201
    course = db.courses.find_one({"_id": e["courseId"]})
    assert len(course["recentComments"]) <= 5
    assert course["recentComments"][0]["text"] == "Très utile, merci !"
    r = api.post(f"/api/courses/{e['courseId']}/comments",
                 json={"studentId": str(e["studentId"]), "text": "ok"})
    assert r.status_code == 400


# ------------------------------------------------------------------ F10
def test_f10_unenroll_option(db, api):
    e = db.enrollments.find_one({"type": "optional", "quizResults.0": {"$exists": True}})
    n_att = db.quizAttempts.count_documents({"studentId": e["studentId"], "courseId": e["courseId"]})
    assert n_att > 0
    r = api.delete(f"/api/students/{e['studentId']}/enrollments/{e['courseId']}")
    assert r.status_code == 200 and r.json["deletedAttempts"] == n_att
    assert db.enrollments.count_documents({"_id": e["_id"]}) == 0
    assert db.quizAttempts.count_documents({"studentId": e["studentId"], "courseId": e["courseId"]}) == 0
    r = api.delete(f"/api/students/{e['studentId']}/enrollments/{e['courseId']}")
    assert r.status_code == 404


def test_f10_refuses_mandatory(db):
    e = db.enrollments.find_one({"type": "mandatory"})
    with pytest.raises(F.FeatureError, match="obligatoire"):
        F.f10_unenroll(db, str(e["studentId"]), str(e["courseId"]))
    assert db.enrollments.count_documents({"_id": e["_id"]}) == 1


def test_f10_unenroll_option_without_attempts(db, api):
    course = db.courses.find_one({"isOptional": True, "status": "published"})
    enrolled_ids = db.enrollments.distinct("studentId", {"courseId": course["_id"]})
    student = db.students.find_one({
        "level": course["level"],
        "_id": {"$nin": enrolled_ids},
    })
    assert student is not None

    enrolled_response = api.post(
        f"/api/students/{student['_id']}/enrollments",
        json={"courseId": str(course["_id"])},
    )
    assert enrolled_response.status_code == 201
    assert db.quizAttempts.count_documents(
        {"studentId": student["_id"], "courseId": course["_id"]}) == 0

    response = api.delete(
        f"/api/students/{student['_id']}/enrollments/{course['_id']}")
    assert response.status_code == 200
    assert response.json["deletedAttempts"] == 0
    assert db.enrollments.count_documents(
        {"studentId": student["_id"], "courseId": course["_id"]}) == 0


def test_f10_invalid_id_returns_400(api):
    response = api.delete(
        "/api/students/not-an-object-id/enrollments/000000000000000000000000")
    assert response.status_code == 400


# ------------------------------------------------------------------ validation
def test_validator_rejects_invalid_enrollment(db):
    with pytest.raises(WriteError):
        db.enrollments.insert_one({"studentId": "pas un ObjectId", "progressPercent": 150})


# ------------------------------------------------------------------ front-end (bonus)
def test_front_is_served(api):
    r = api.get("/")
    assert r.status_code == 200 and "/front/app.js" in r.text
    assert api.get("/front/app.js").status_code == 200
    assert api.get("/front/../.env").status_code == 404


def test_ui_helpers(db, api):
    row = api.get("/api/ui/students?level=3e").json[0]
    st = api.get(f"/api/ui/students/{row['_id']}").json
    assert st["level"] == "3e"
    assert len(st["enrollments"]) == db.enrollments.count_documents({"studentId": F.oid(row["_id"])})
    names = api.get(f"/api/ui/students/names?ids={row['_id']}").json
    assert names == {row["_id"]: f"{row['firstName']} {row['lastName']}"}
    t = api.get("/api/ui/professors?level=3e").json[0]
    courses = api.get(f"/api/ui/professors/{t['professorId']}/courses").json
    assert t["courseId"] in {c["courseId"] for c in courses}
    assert api.get("/api/ui/students?level=CP").status_code == 400


# ------------------------------------------------------------------ contenu pédagogique
def test_real_content(db):
    programmes = contenu.load_programmes()
    assert len(programmes) == 80 and all(len(m) == 7 for m in programmes.values())
    assert all(len(notions) == 3 for m in programmes.values() for _, notions in m)
    for q in db.quizzes.find():
        for x in q["questions"]:
            labels = [c["label"] for c in x["choices"]]
            assert len(set(labels)) == len(labels)
    assert db.lessons.count_documents({"content.body": {"$regex": "^## "}}) == db.lessons.count_documents({})


def test_content_update_keeps_answers(db, monkeypatch):
    monkeypatch.setattr(contenu, "get_db", lambda: db)
    key = lambda: [(q["_id"], [[c["isCorrect"] for c in x["choices"]] for x in q["questions"]])
                   for q in db.quizzes.find().sort("_id")]
    before, attempts = key(), db.quizAttempts.count_documents({})
    contenu.main()
    assert key() == before and db.quizAttempts.count_documents({}) == attempts


# ------------------------------------------------------------------ durcissement
def test_f7_parse_answers_rejects_bool_and_duplicates():
    for bad in ([{"questionId": True, "selected": [0]}],
                [{"questionId": 1, "selected": [True]}],
                [{"questionId": 1, "selected": [0]}, {"questionId": 1, "selected": [1]}],
                [{"questionId": 1, "selected": [0, 0]}]):
        with pytest.raises(F.FeatureError):
            F._parse_answers(bad)


def test_f7_rejects_unknown_question_and_choice_out_of_range(db, api):
    e = db.enrollments.find_one({"type": "mandatory", "quizResults": []})
    course = db.courses.find_one({"_id": e["courseId"]})
    quiz = db.quizzes.find_one({"_id": course["modules"][0]["quizId"]})
    url = f"/api/quizzes/{quiz['_id']}/attempts"
    before = db.quizAttempts.count_documents({"studentId": e["studentId"], "quizId": quiz["_id"]})
    r = api.post(url, json={"studentId": str(e["studentId"]),
                            "answers": [{"questionId": 9999, "selected": [0]}]})
    assert r.status_code == 400
    q0 = quiz["questions"][0]
    r = api.post(url, json={"studentId": str(e["studentId"]),
                            "answers": [{"questionId": q0["questionId"],
                                         "selected": [len(q0["choices"])]}]})
    assert r.status_code == 400
    assert db.quizAttempts.count_documents(
        {"studentId": e["studentId"], "quizId": quiz["_id"]}) == before


def test_f8_deleted_course_is_404(db, api):
    from bson import ObjectId
    prof, gone = ObjectId(), ObjectId()
    inserted = db.classes.insert_one({"name": "classe orpheline (test)", "level": "3e",
                                      "teachings": [{"professorId": prof, "courseId": gone}]}).inserted_id
    try:
        r = api.get(f"/api/professors/{prof}/courses/{gone}/dashboard")
        assert r.status_code == 404 and "introuvable" in r.json["error"]
    finally:
        db.classes.delete_one({"_id": inserted})


def test_f9_deleted_student_is_404_and_writes_nothing(db, api):
    from bson import ObjectId
    e = dict(db.enrollments.find_one())
    e["_id"], e["studentId"] = ObjectId(), ObjectId()
    db.enrollments.insert_one(e)
    try:
        before = db.comments.count_documents({"courseId": e["courseId"]})
        r = api.post(f"/api/courses/{e['courseId']}/comments",
                     json={"studentId": str(e["studentId"]), "text": "Commentaire orphelin"})
        assert r.status_code == 404
        assert db.comments.count_documents({"courseId": e["courseId"]}) == before
    finally:
        db.enrollments.delete_one({"_id": e["_id"]})


def test_api_unexpected_error_is_json_500(api, monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("panne simulée")
    monkeypatch.setattr(F, "f2_catalog", boom)
    r = api.get("/api/courses?level=3e")
    assert r.status_code == 500 and r.json == {"error": "erreur interne"}


# ------------------------------------------------------------------ Schema Versioning v2
def _make_v2_quiz(course_id, module_id):
    from bson import ObjectId
    return {
        "_id": ObjectId(),
        "schemaVersion": 2,
        "courseId": course_id,
        "moduleId": module_id,
        "title": "Quiz v2 (test)",
        "passingScore": 60,
        "timeLimitMin": 15,
        "maxAttempts": 3,
        "questions": [
            {
                "questionId": 1,
                "type": "single",
                "points": 1,
                "text": "Choix correct ?",
                "explanation": "Explication Q1",
                "choices": [
                    {"label": "Bonne", "isCorrect": True},
                    {"label": "Mauvaise", "isCorrect": False},
                ],
            },
            {
                "questionId": 2,
                "type": "numeric",
                "points": 1,
                "text": "Combien vaut 3 x 4 ?",
                "unit": "cm",
                "correctValue": 12,
                "tolerance": 0.1,
                "partialTolerance": 0.5,
                "explanation": "3 x 4 = 12",
            },
        ],
    }


def test_f6_v2_hides_numeric_answers(db, api):
    course = db.courses.find_one()
    quiz = _make_v2_quiz(course["_id"], course["modules"][0]["moduleId"])
    db.quizzes.insert_one(quiz)
    try:
        r = api.get(f"/api/quizzes/{quiz['_id']}")
        assert r.status_code == 200
        assert r.json["schemaVersion"] == 2
        q1, q2 = r.json["questions"]
        assert "explanation" not in q1
        assert all("isCorrect" not in c for c in q1["choices"])
        assert q2["type"] == "numeric" and q2["unit"] == "cm"
        assert "choices" not in q2
        for secret in ("explanation", "correctValue", "tolerance", "partialTolerance"):
            assert secret not in q2
    finally:
        db.quizzes.delete_one({"_id": quiz["_id"]})


def test_f7_v2_numeric_scoring_and_coexistence(db, api):
    e = db.enrollments.find_one({"type": "mandatory"})
    course = db.courses.find_one({"_id": e["courseId"]})
    cls = db.classes.find_one({"_id": e["classId"]})
    t = next(t for t in cls["teachings"] if t["courseId"] == e["courseId"])
    quiz = _make_v2_quiz(course["_id"], course["modules"][0]["moduleId"])
    db.quizzes.insert_one(quiz)
    url = f"/api/quizzes/{quiz['_id']}/attempts"
    try:
        r1 = api.post(url, json={"studentId": str(e["studentId"]), "answers": [
            {"questionId": 1, "selected": [0]},
            {"questionId": 2, "value": 12.5},
        ]})
        assert r1.status_code == 201
        assert r1.json["score"] == 1.5 and r1.json["maxScore"] == 2
        assert r1.json["scorePercent"] == 75 and r1.json["passed"] is True
        stored = db.quizAttempts.find_one({"_id": F.oid(r1.json["attemptId"])})
        assert stored["schemaVersion"] == 2
        assert {"questionId": 2, "value": 12.5, "points": 0.5} in stored["answers"]

        r2 = api.post(url, json={"studentId": str(e["studentId"]), "answers": [
            {"questionId": 1, "selected": [0]},
            {"questionId": 2, "value": 12.05},
        ]})
        assert r2.status_code == 201
        assert r2.json["score"] == 2 and r2.json["scorePercent"] == 100
        assert r2.json["bestScore"] == 100

        r3 = api.post(url, json={"studentId": str(e["studentId"]), "answers": [
            {"questionId": 1, "selected": [0]},
            {"questionId": 2, "value": None},
        ]})
        assert r3.status_code == 201
        assert r3.json["score"] == 1 and r3.json["scorePercent"] == 50

        out = F.f8_dashboard(db, str(t["professorId"]), str(e["courseId"]))
        assert quiz["_id"] in {row["quizId"] for row in out["quizStats"]}
    finally:
        db.quizAttempts.delete_many({"quizId": quiz["_id"]})
        db.enrollments.update_many(
            {"quizResults.quizId": quiz["_id"]},
            {"$pull": {"quizResults": {"quizId": quiz["_id"]}}},
        )
        db.quizzes.delete_one({"_id": quiz["_id"]})


def test_f7_v2_rejects_invalid_numeric_inputs(db, api):
    for bad in (
        [{"questionId": 2, "value": True}],
        [{"questionId": 2, "value": "12"}],
        [{"questionId": 2, "value": float("nan")}],
        [{"questionId": 2, "value": float("inf")}],
        [{"questionId": 2, "selected": [0], "value": 12}],
        [{"questionId": 2}],
    ):
        with pytest.raises(F.FeatureError):
            F._parse_answers(bad)

    e = db.enrollments.find_one({"type": "mandatory"})
    course = db.courses.find_one({"_id": e["courseId"]})
    quiz = _make_v2_quiz(course["_id"], course["modules"][0]["moduleId"])
    db.quizzes.insert_one(quiz)
    url = f"/api/quizzes/{quiz['_id']}/attempts"
    try:
        r1 = api.post(url, json={"studentId": str(e["studentId"]),
                                 "answers": [{"questionId": 1, "value": 12}]})
        assert r1.status_code == 400
        r2 = api.post(url, json={"studentId": str(e["studentId"]),
                                 "answers": [{"questionId": 2, "selected": [0]}]})
        assert r2.status_code == 400
        assert db.quizAttempts.count_documents({"quizId": quiz["_id"]}) == 0
    finally:
        db.quizzes.delete_one({"_id": quiz["_id"]})


def test_contenu_preserves_v2_numeric_question():
    import random
    mods = [(
        "Module test",
        [("Notion A", "Déf A"), ("Notion B", "Déf B"), ("Notion C", "Déf C")],
        False,
    )]
    quiz = {
        "schemaVersion": 2,
        "title": "Quiz test",
        "questions": [
            {
                "questionId": 1,
                "type": "single",
                "points": 1,
                "text": "Q1",
                "choices": [
                    {"label": "A", "isCorrect": True},
                    {"label": "B", "isCorrect": False},
                    {"label": "C", "isCorrect": False},
                ],
                "explanation": "exp1",
            },
            {
                "questionId": 2,
                "type": "numeric",
                "points": 1,
                "text": "Combien vaut 6 x 7 ?",
                "correctValue": 42,
                "tolerance": 0.1,
                "explanation": "6 x 7 = 42",
            },
        ],
    }
    contenu.fill_quiz(quiz, 0, mods, random.Random(0))
    q2 = quiz["questions"][1]
    assert q2["text"] == "Combien vaut 6 x 7 ?"
    assert q2["correctValue"] == 42
    assert q2["tolerance"] == 0.1
    assert q2["explanation"] == "6 x 7 = 42"
