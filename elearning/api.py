"""API REST (Flask) exposant les 10 fonctionnalités. Lancement : python -m elearning.api

L'authentification est hors périmètre (section 1.4 du rapport) : l'identifiant de
l'élève ou du professeur est passé explicitement. En production, il proviendrait
du jeton du service d'identité.
"""
import os
from datetime import datetime

from bson import ObjectId
from flask import Flask, jsonify, request
from flask.json.provider import DefaultJSONProvider
from werkzeug.exceptions import HTTPException

from . import features as F
from .db import get_db
from .ui import bp as ui_bp


class MongoJSON(DefaultJSONProvider):
    sort_keys = False
    ensure_ascii = False

    @staticmethod
    def default(o):
        if isinstance(o, ObjectId):
            return str(o)
        if isinstance(o, datetime):
            return o.isoformat()
        return DefaultJSONProvider.default(o)


def create_app(db=None):
    app = Flask(__name__)
    app.json = MongoJSON(app)
    app.config["DB"] = db if db is not None else get_db()
    app.register_blueprint(ui_bp)          # front-end (bonus) servi sur /

    def D():
        return app.config["DB"]

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise F.FeatureError("corps JSON attendu")
        return data

    @app.errorhandler(F.FeatureError)
    def feature_error(e):
        return jsonify(error=str(e)), e.status

    @app.errorhandler(Exception)
    def unexpected_error(e):
        if isinstance(e, HTTPException):
            return jsonify(error=e.name), e.code
        app.logger.exception("erreur inattendue")
        return jsonify(error="erreur interne"), 500

    # F1 – inscription à une option
    @app.post("/api/students/<student_id>/enrollments")
    def f1(student_id):
        return jsonify(F.f1_enroll_optional(D(), student_id, body().get("courseId"))), 201

    # F2 – catalogue d'un niveau
    @app.get("/api/courses")
    def f2():
        opt = request.args.get("optional")
        opt = None if opt is None else opt.lower() in ("1", "true", "oui")
        return jsonify(F.f2_catalog(D(), request.args.get("level"), request.args.get("subject"), opt))

    # F3 – sommaire d'un cours (+ progression si studentId)
    @app.get("/api/courses/<course_id>")
    def f3(course_id):
        return jsonify(F.f3_course_overview(D(), course_id, request.args.get("studentId")))

    # F4 – contenu d'une leçon
    @app.get("/api/lessons/<lesson_id>")
    def f4(lesson_id):
        return jsonify(F.f4_lesson(D(), lesson_id))

    # F5 – valider une leçon
    @app.post("/api/students/<student_id>/courses/<course_id>/lessons/<lesson_id>/complete")
    def f5(student_id, course_id, lesson_id):
        return jsonify(F.f5_complete_lesson(D(), student_id, course_id, lesson_id))

    # F6 – afficher un quiz (sans corrigé)
    @app.get("/api/quizzes/<quiz_id>")
    def f6(quiz_id):
        return jsonify(F.f6_quiz(D(), quiz_id))

    # F7 – soumettre une tentative
    @app.post("/api/quizzes/<quiz_id>/attempts")
    def f7(quiz_id):
        b = body()
        return jsonify(F.f7_submit_attempt(D(), b.get("studentId"),
                                           quiz_id, b.get("answers"))), 201

    # F8 – tableau de bord du professeur
    @app.get("/api/professors/<professor_id>/courses/<course_id>/dashboard")
    def f8(professor_id, course_id):
        return jsonify(F.f8_dashboard(D(), professor_id, course_id))

    # F9 – publier un commentaire
    @app.post("/api/courses/<course_id>/comments")
    def f9(course_id):
        b = body()
        return jsonify(F.f9_post_comment(D(), b.get("studentId"), course_id, b.get("text"))), 201

    # F10 – se désinscrire d'une option
    @app.delete("/api/students/<student_id>/enrollments/<course_id>")
    def f10(student_id, course_id):
        return jsonify(F.f10_unenroll(D(), student_id, course_id))

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=int(os.environ.get("FLASK_PORT", 5000)))
