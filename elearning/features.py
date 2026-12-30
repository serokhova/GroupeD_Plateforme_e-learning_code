"""Les 10 fonctionnalités de la table de charge (F1 à F10), une fonction chacune.

Chaque fonction reçoit la base (`db`) et des paramètres déjà typés ; les identifiants
venant de l'extérieur passent par `oid()`, qui rejette toute valeur qui n'est pas un
ObjectId valide (protection contre l'injection d'opérateurs NoSQL : aucune entrée
utilisateur n'est insérée telle quelle dans un filtre).
"""
import math
from datetime import datetime, timezone

from bson import ObjectId
from bson.errors import InvalidId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from .db import TXN_OPTS

LEVELS = ("6e", "5e", "4e", "3e", "2nde", "1re", "Tle")
RECENT_COMMENTS = 5
CURRENT_QUIZ_SCHEMA_VERSION = 2


class FeatureError(Exception):
    status = 400

    def __init__(self, message, status=None):
        super().__init__(message)
        if status:
            self.status = status


class NotFound(FeatureError):
    status = 404


class Conflict(FeatureError):
    status = 409


class Forbidden(FeatureError):
    status = 403


def oid(value, field="id") -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    if not isinstance(value, str):
        raise FeatureError(f"{field} invalide")
    try:
        return ObjectId(value)
    except InvalidId:
        raise FeatureError(f"{field} invalide") from None


def now():
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- F1 (C)
def f1_enroll_optional(db, student_id, course_id):
    """F1 – Inscrire un élève à un cours facultatif de son niveau."""
    sid, cid = oid(student_id, "studentId"), oid(course_id, "courseId")
    student = db.students.find_one({"_id": sid}, {"level": 1, "classId": 1})
    if not student:
        raise NotFound("élève introuvable")
    course = db.courses.find_one({"_id": cid, "status": "published"},
                                 {"isOptional": 1, "level": 1, "lessonCount": 1})
    if not course:
        raise NotFound("cours introuvable")
    if not course["isOptional"]:
        raise FeatureError("cours obligatoire : l'inscription est automatique")
    if course["level"] != student["level"]:
        raise FeatureError("ce cours n'est pas proposé au niveau de l'élève")
    doc = {"studentId": sid, "courseId": cid, "classId": student["classId"],
           "type": "optional", "status": "active", "enrolledAt": now(),
           "lessonCount": course["lessonCount"], "completedLessonIds": [],
           "progressPercent": 0, "quizResults": []}
    try:
        res = db.enrollments.insert_one(doc)  # unicité garantie par enr_student_course_uq
    except DuplicateKeyError:
        raise Conflict("élève déjà inscrit à ce cours") from None
    return {"enrollmentId": res.inserted_id, "courseId": cid, "progressPercent": 0}


# --------------------------------------------------------------------------- F2 (R)
def f2_catalog(db, level, subject=None, optional=None):
    """F2 – Catalogue des cours publiés d'un niveau (filtres matière / type)."""
    if level not in LEVELS:
        raise FeatureError("niveau inconnu")
    flt = {"level": level, "status": "published"}
    if subject is not None:
        if not isinstance(subject, str) or len(subject) > 60:
            raise FeatureError("matière invalide")
        flt["subject"] = subject
    if optional is not None:
        flt["isOptional"] = bool(optional)
    proj = {"title": 1, "subject": 1, "isOptional": 1, "hasCertificate": 1,
            "professors.name": 1, "lessonCount": 1}
    return list(db.courses.find(flt, proj).sort([("isOptional", 1), ("subject", 1)]))


# --------------------------------------------------------------------------- F3 (R)
def f3_course_overview(db, course_id, student_id=None):
    """F3 – Sommaire d'un cours (modules, leçons, professeurs, derniers avis) + progression."""
    cid = oid(course_id, "courseId")
    course = db.courses.find_one({"_id": cid, "status": "published"},
                                 {"title": 1, "subject": 1, "level": 1, "description": 1,
                                  "isOptional": 1, "hasCertificate": 1, "passingScore": 1,
                                  "professors": 1, "modules": 1, "recentComments": 1})
    if not course:
        raise NotFound("cours introuvable")
    progress = None
    if student_id is not None:
        enr = db.enrollments.find_one({"studentId": oid(student_id, "studentId"), "courseId": cid},
                                      {"completedLessonIds": 1, "progressPercent": 1,
                                       "lastLessonId": 1, "quizResults": 1, "status": 1})
        if enr:
            done = set(enr["completedLessonIds"])
            for m in course["modules"]:
                for lesson in m["lessons"]:
                    lesson["completed"] = lesson["lessonId"] in done
            progress = {k: enr.get(k) for k in ("progressPercent", "lastLessonId", "quizResults", "status")}
    course["progress"] = progress
    return course


# --------------------------------------------------------------------------- F4 (R)
def f4_lesson(db, lesson_id):
    """F4 – Contenu complet d'une leçon."""
    lesson = db.lessons.find_one({"_id": oid(lesson_id, "lessonId")})
    if not lesson:
        raise NotFound("leçon introuvable")
    return lesson


# --------------------------------------------------------------------------- F5 (U)
def f5_complete_lesson(db, student_id, course_id, lesson_id):
    """F5 – Marquer une leçon comme terminée et recalculer la progression (1 document, atomique)."""
    sid, cid, lid = oid(student_id, "studentId"), oid(course_id, "courseId"), oid(lesson_id, "lessonId")
    if not db.lessons.find_one({"_id": lid, "courseId": cid}, {"_id": 1}):
        raise NotFound("leçon introuvable dans ce cours")
    pipeline = [
        {"$set": {"completedLessonIds": {"$setUnion": ["$completedLessonIds", [lid]]},
                  "lastLessonId": lid, "lastAccessAt": "$$NOW"}},
        {"$set": {"progressPercent": {"$toInt": {"$round": [{"$multiply": [
            {"$divide": [{"$size": "$completedLessonIds"}, "$lessonCount"]}, 100]}, 0]}}}},
        {"$set": {"status": {"$cond": [{"$eq": ["$progressPercent", 100]}, "completed", "$status"]}}},
    ]
    enr = db.enrollments.find_one_and_update(
        {"studentId": sid, "courseId": cid, "status": {"$ne": "withdrawn"}}, pipeline,
        projection={"progressPercent": 1, "status": 1, "lastLessonId": 1},
        return_document=ReturnDocument.AFTER)
    if not enr:
        raise NotFound("élève non inscrit à ce cours")
    return enr


# --------------------------------------------------------------------------- F6 (R)
def f6_quiz(db, quiz_id):
    """F6 – Afficher un quiz sans les corrigés (projection d'exclusion, v1 et v2)."""
    quiz = db.quizzes.find_one({"_id": oid(quiz_id, "quizId")},
                               {"questions.choices.isCorrect": 0, "questions.explanation": 0,
                                "questions.correctValue": 0, "questions.tolerance": 0,
                                "questions.partialTolerance": 0})
    if not quiz:
        raise NotFound("quiz introuvable")
    version = quiz.setdefault("schemaVersion", 1)
    if version == 1:
        quiz["questions"] = [q for q in quiz["questions"] if q.get("type") != "numeric"]
    else:
        for q in quiz["questions"]:
            if q.get("type") == "numeric":
                q.pop("choices", None)
    return quiz


# --------------------------------------------------------------------------- F7 (C + U)
def _parse_answers(answers):
    if not isinstance(answers, list) or not 1 <= len(answers) <= 50:
        raise FeatureError("answers doit être une liste de 1 à 50 réponses")
    parsed = {}
    for a in answers:
        if not isinstance(a, dict):
            raise FeatureError("réponse invalide")
        qid = a.get("questionId")
        if isinstance(qid, bool) or not isinstance(qid, int):
            raise FeatureError("réponse invalide : {questionId: int, selected: [int] | value: number}")
        if qid in parsed:
            raise FeatureError("réponse en double pour une même question")
        has_sel, has_val = "selected" in a, "value" in a
        if has_sel and not has_val:
            sel = a["selected"]
            if not isinstance(sel, list) or \
                    not all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i < 10
                            for i in sel):
                raise FeatureError("réponse invalide : {questionId: int, selected: [int] | value: number}")
            if len(set(sel)) != len(sel):
                raise FeatureError("choix en double dans une même réponse")
            parsed[qid] = ("selected", sorted(sel))
        elif has_val and not has_sel:
            val = a["value"]
            if val is not None and (isinstance(val, bool) or not isinstance(val, (int, float))
                                    or not math.isfinite(val)):
                raise FeatureError("réponse invalide : {questionId: int, selected: [int] | value: number}")
            parsed[qid] = ("value", val)
        else:
            raise FeatureError("réponse invalide : {questionId: int, selected: [int] | value: number}")
    return parsed


def f7_submit_attempt(db, student_id, quiz_id, answers, started_at=None):
    """F7 – Corriger et enregistrer une tentative (v2), mettre à jour le meilleur score.

    Transaction : la tentative (quizAttempts) et le résumé (enrollments.quizResults)
    doivent rester cohérents, et le contrôle du nombre maximal de tentatives ne doit
    pas être contourné par deux soumissions simultanées (conflit d'écriture sur
    l'inscription → la transaction perdante est rejouée par with_transaction).
    """
    sid, qid = oid(student_id, "studentId"), oid(quiz_id, "quizId")
    given = _parse_answers(answers)

    def txn(session):
        quiz = db.quizzes.find_one({"_id": qid}, session=session)
        if not quiz:
            raise NotFound("quiz introuvable")
        enr = db.enrollments.find_one({"studentId": sid, "courseId": quiz["courseId"],
                                       "status": {"$ne": "withdrawn"}},
                                      {"classId": 1, "quizResults": 1}, session=session)
        if not enr:
            raise Forbidden("élève non inscrit au cours de ce quiz")
        previous = next((r for r in enr["quizResults"] if r["quizId"] == qid), None)
        if previous and previous["attempts"] >= quiz["maxAttempts"]:
            raise Conflict("nombre maximal de tentatives atteint")
        q_by_id = {q["questionId"]: q for q in quiz["questions"]}
        quiz_version = quiz.get("schemaVersion", 1)
        for question_id, (kind, payload) in given.items():
            if question_id not in q_by_id:
                raise FeatureError(f"question inconnue dans ce quiz : {question_id}")
            q = q_by_id[question_id]
            if q.get("type") == "numeric":
                if quiz_version < 2:
                    raise FeatureError("question numérique réservée aux quiz v2")
                if kind != "value":
                    raise FeatureError(f"réponse numérique attendue pour la question {question_id}")
            else:
                if kind != "selected":
                    raise FeatureError(f"liste de choix attendue pour la question {question_id}")
                if payload and max(payload) >= len(q["choices"]):
                    raise FeatureError(f"choix hors limites pour la question {question_id}")
        score, max_score, details, stored = 0, 0, [], []
        for q in quiz["questions"]:
            max_score += q["points"]
            if q.get("type") == "numeric":
                val = given[q["questionId"]][1] if q["questionId"] in given else None
                tol = q.get("tolerance", 0)
                ptol = q.get("partialTolerance")
                if val is not None and abs(val - q["correctValue"]) <= tol:
                    earned, ok = q["points"], True
                elif val is not None and ptol is not None and abs(val - q["correctValue"]) <= ptol:
                    earned, ok = round(q["points"] / 2, 2), False
                else:
                    earned, ok = 0, False
                stored.append({"questionId": q["questionId"], "value": val, "points": earned})
            else:
                good = [i for i, c in enumerate(q["choices"]) if c["isCorrect"]]
                sel = given[q["questionId"]][1] if q["questionId"] in given else []
                ok = sel == good
                earned = q["points"] if ok else 0
                stored.append({"questionId": q["questionId"], "selected": sel, "points": earned})
            score += earned
            details.append({"questionId": q["questionId"], "correct": ok, "points": earned,
                            "explanation": q.get("explanation")})
        score = int(score) if float(score).is_integer() else round(score, 2)
        max_score = int(max_score) if float(max_score).is_integer() else round(max_score, 2)
        pct = int(round(100 * score / max_score))
        passed = pct >= quiz["passingScore"]
        ts = now()
        attempt = {"schemaVersion": CURRENT_QUIZ_SCHEMA_VERSION, "quizId": qid, "studentId": sid,
                   "courseId": quiz["courseId"], "classId": enr["classId"],
                   "answers": stored, "score": score, "maxScore": max_score,
                   "scorePercent": pct, "passed": passed,
                   "startedAt": started_at or ts, "submittedAt": ts}
        att_id = db.quizAttempts.insert_one(attempt, session=session).inserted_id
        if previous:
            db.enrollments.update_one(
                {"_id": enr["_id"], "quizResults.quizId": qid},
                {"$max": {"quizResults.$.bestScore": pct, "quizResults.$.passed": passed},
                 "$inc": {"quizResults.$.attempts": 1}}, session=session)
        else:
            db.enrollments.update_one(
                {"_id": enr["_id"]},
                {"$push": {"quizResults": {"quizId": qid, "bestScore": pct,
                                           "attempts": 1, "passed": passed}}}, session=session)
        return {"attemptId": att_id, "score": score, "maxScore": max_score,
                "scorePercent": pct, "passed": passed,
                "bestScore": max(pct, previous["bestScore"]) if previous else pct,
                "details": details}

    with db.client.start_session() as s:
        return s.with_transaction(txn, **TXN_OPTS)


# --------------------------------------------------------------------------- F8 (R, agrégation)
def f8_dashboard(db, professor_id, course_id):
    """F8 – Résultats par classe et par quiz pour un professeur et un cours,
    plus la liste des élèves éligibles au certificat."""
    pid, cid = oid(professor_id, "professorId"), oid(course_id, "courseId")
    classes = list(db.classes.find(
        {"teachings": {"$elemMatch": {"professorId": pid, "courseId": cid}}}, {"name": 1}))
    if not classes:
        raise Forbidden("ce professeur n'enseigne ce cours dans aucune classe")
    class_ids = [c["_id"] for c in classes]
    course = db.courses.find_one({"_id": cid}, {"title": 1, "hasCertificate": 1, "passingScore": 1,
                                                "modules.position": 1, "modules.title": 1,
                                                "modules.quizId": 1})
    if not course:
        raise NotFound("cours introuvable")
    stats = list(db.quizAttempts.aggregate([
        {"$match": {"courseId": cid, "classId": {"$in": class_ids}}},
        {"$group": {"_id": {"classId": "$classId", "quizId": "$quizId", "studentId": "$studentId"},
                    "best": {"$max": "$scorePercent"}, "passed": {"$max": "$passed"}}},
        {"$group": {"_id": {"classId": "$_id.classId", "quizId": "$_id.quizId"},
                    "avgBestScore": {"$avg": "$best"}, "students": {"$sum": 1},
                    "passedStudents": {"$sum": {"$cond": ["$passed", 1, 0]}}}},
        {"$project": {"_id": 0, "classId": "$_id.classId", "quizId": "$_id.quizId", "students": 1,
                      "avgBestScore": {"$round": ["$avgBestScore", 1]},
                      "passRate": {"$round": [{"$multiply": [
                          {"$divide": ["$passedStudents", "$students"]}, 100]}, 1]}}},
    ]))
    module_of = {m["quizId"]: (m["position"], m["title"]) for m in course["modules"]}
    names = {c["_id"]: c["name"] for c in classes}
    for row in stats:
        row["className"] = names[row["classId"]]
        row["module"] = module_of.get(row["quizId"], (None, None))[1]
    stats.sort(key=lambda r: (r["className"], module_of.get(r["quizId"], (0,))[0]))

    eligible = []
    if course.get("hasCertificate"):
        n_quizzes = len(course["modules"])
        eligible = list(db.enrollments.aggregate([
            {"$match": {"courseId": cid, "classId": {"$in": class_ids}, "progressPercent": 100}},
            {"$project": {"studentId": 1, "classId": 1,
                          "quizzesDone": {"$size": "$quizResults"},
                          "avgQuizScore": {"$avg": "$quizResults.bestScore"}}},
            {"$match": {"quizzesDone": n_quizzes, "avgQuizScore": {"$gte": course["passingScore"]}}},
            {"$project": {"_id": 0, "studentId": 1, "classId": 1,
                          "avgQuizScore": {"$round": ["$avgQuizScore", 1]}}},
        ]))
    return {"course": course["title"], "classes": [names[c] for c in class_ids],
            "quizStats": stats, "certificateEligible": eligible}


# --------------------------------------------------------------------------- F9 (C)
def f9_post_comment(db, student_id, course_id, text):
    """F9 – Publier un commentaire et mettre à jour les 5 derniers avis du cours (Subset)."""
    sid, cid = oid(student_id, "studentId"), oid(course_id, "courseId")
    if not isinstance(text, str) or not 3 <= len(text.strip()) <= 1000:
        raise FeatureError("le texte doit contenir entre 3 et 1000 caractères")
    if not db.enrollments.find_one({"studentId": sid, "courseId": cid}, {"_id": 1}):
        raise Forbidden("seul un élève inscrit peut commenter ce cours")
    st = db.students.find_one({"_id": sid}, {"firstName": 1, "lastName": 1})
    if not st:
        raise NotFound("élève introuvable")
    doc = {"courseId": cid, "studentId": sid,
           "authorName": f"{st['firstName']} {st['lastName'][0]}.",
           "text": text.strip(), "createdAt": now()}
    doc["_id"] = db.comments.insert_one(doc).inserted_id
    # Pas de transaction : le sous-ensemble est reconstructible depuis comments.
    db.courses.update_one({"_id": cid}, {"$push": {"recentComments": {
        "$each": [{"commentId": doc["_id"], "authorName": doc["authorName"],
                   "text": doc["text"], "createdAt": doc["createdAt"]}],
        "$position": 0, "$slice": RECENT_COMMENTS}}})
    return doc


# --------------------------------------------------------------------------- F10 (D)
def f10_unenroll(db, student_id, course_id):
    """F10 – Se désinscrire d'un cours facultatif : supprime l'inscription et les tentatives.

    Transaction : on ne doit jamais garder des tentatives sans inscription (elles
    fausseraient les statistiques de la classe, F8) ni l'inverse.
    """
    sid, cid = oid(student_id, "studentId"), oid(course_id, "courseId")

    def txn(session):
        res = db.enrollments.delete_one({"studentId": sid, "courseId": cid, "type": "optional"},
                                        session=session)
        if res.deleted_count == 0:
            if db.enrollments.find_one({"studentId": sid, "courseId": cid}, {"_id": 1}, session=session):
                raise FeatureError("impossible de se désinscrire d'un cours obligatoire")
            raise NotFound("inscription introuvable")
        att = db.quizAttempts.delete_many({"studentId": sid, "courseId": cid}, session=session)
        return {"deletedEnrollments": 1, "deletedAttempts": att.deleted_count}

    with db.client.start_session() as s:
        return s.with_transaction(txn, **TXN_OPTS)
