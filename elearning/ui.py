"""Routes auxiliaires du front-end (hors F1 à F10).

L'authentification étant hors périmètre, ces lectures remplacent la session d'un
utilisateur connecté : choisir un compte, connaître ses inscriptions ou ses cours.
"""
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, send_from_directory

from . import features as F

FRONT = Path(__file__).resolve().parent.parent / "front"
bp = Blueprint("ui", __name__)


def db():
    return current_app.config["DB"]


def level_arg():
    level = request.args.get("level")
    if level not in F.LEVELS:
        raise F.FeatureError("niveau inconnu")
    return level


@bp.get("/")
def index():
    return send_from_directory(FRONT, "index.html")


@bp.get("/front/<path:name>")
def asset(name):
    return send_from_directory(FRONT, name)


@bp.get("/api/ui/students")
def students():
    """Quelques élèves d'un niveau, pour choisir un compte de démonstration."""
    rows = db().students.find({"level": level_arg()}, {"firstName": 1, "lastName": 1}).limit(15)
    return jsonify(list(rows))


@bp.get("/api/ui/students/<student_id>")
def student(student_id):
    """Profil et inscriptions d'un élève (préfixe studentId de enr_student_course_uq)."""
    sid = F.oid(student_id, "studentId")
    st = db().students.find_one({"_id": sid}, {"firstName": 1, "lastName": 1, "level": 1, "classId": 1})
    if not st:
        raise F.NotFound("élève introuvable")
    cls = db().classes.find_one({"_id": st["classId"]}, {"name": 1})
    st["className"] = cls["name"] if cls else None
    st["enrollments"] = list(db().enrollments.find(
        {"studentId": sid}, {"_id": 0, "courseId": 1, "type": 1, "status": 1,
                             "progressPercent": 1, "lastLessonId": 1}))
    return jsonify(st)


@bp.get("/api/ui/students/names")
def student_names():
    """Noms des élèves éligibles renvoyés par F8 (200 identifiants au plus)."""
    ids = [F.oid(i, "ids") for i in request.args.get("ids", "").split(",") if i][:200]
    rows = db().students.find({"_id": {"$in": ids}}, {"firstName": 1, "lastName": 1})
    return jsonify({str(r["_id"]): f"{r['firstName']} {r['lastName']}" for r in rows})


@bp.get("/api/ui/professors")
def professors():
    """Professeurs d'une classe du niveau, avec le cours qu'ils y enseignent."""
    cls = db().classes.find_one({"level": level_arg()}, {"teachings": 1})
    return jsonify(cls["teachings"] if cls else [])


@bp.get("/api/ui/professors/<professor_id>/courses")
def professor_courses(professor_id):
    """Cours enseignés par un professeur (préfixe teachings.professorId de cls_teachings_professor_course)."""
    pid = F.oid(professor_id, "professorId")
    courses = {}
    for cls in db().classes.find({"teachings.professorId": pid}, {"teachings": 1}):
        for t in cls["teachings"]:
            if t["professorId"] == pid:
                c = courses.setdefault(t["courseId"], {"courseId": t["courseId"],
                                                       "title": t["courseTitle"], "classes": 0})
                c["classes"] += 1
    return jsonify(list(courses.values()))
