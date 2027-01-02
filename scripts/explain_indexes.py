"""Preuve d'utilité des index (étape 4) : explain("executionStats") avant / après chaque index.

Pour chaque index de elearning.schema.INDEXES, le script exécute la requête réelle de la
fonctionnalité concernée (mêmes filtres que elearning/features.py), d'abord sans l'index,
puis après sa création. Les sorties brutes sont enregistrées dans results/raw/ et un
résumé dans results/explain_report.md et results/explain_summary.json.

Usage : python -m scripts.explain_indexes   (sur la base remplie par scripts.seed)
Effet de bord : supprime puis recrée les index secondaires des collections concernées.
"""
import json
import statistics
from pathlib import Path

from bson import json_util

from elearning.db import get_db
from elearning.schema import INDEXES, drop_secondary_indexes

OUT = Path(__file__).resolve().parent.parent / "results"
RUNS = 3


def find_stats(node):
    """Renvoie le premier sous-document executionStats (find, delete ou aggregate)."""
    if isinstance(node, dict):
        if "executionStats" in node and isinstance(node["executionStats"], dict):
            return node["executionStats"]
        for v in node.values():
            r = find_stats(v)
            if r:
                return r
    elif isinstance(node, list):
        for v in node:
            r = find_stats(v)
            if r:
                return r
    return None


def plan_stages(node, acc=None):
    """Liste des étapes du plan gagnant (COLLSCAN, IXSCAN, FETCH…)."""
    acc = [] if acc is None else acc
    if isinstance(node, dict):
        if "winningPlan" in node:
            plan_stages_tree(node["winningPlan"], acc)
            return acc
        for v in node.values():
            plan_stages(v, acc)
    elif isinstance(node, list):
        for v in node:
            plan_stages(v, acc)
    return acc


def plan_stages_tree(node, acc):
    if isinstance(node, dict):
        if "stage" in node:
            label = node["stage"]
            if node.get("indexName"):
                label += f"({node['indexName']})"
            acc.append(label)
        for k in ("queryPlan", "inputStage", "inputStages"):
            if k in node:
                plan_stages_tree(node[k], acc)
    elif isinstance(node, list):
        for v in node:
            plan_stages_tree(v, acc)


def summary(raw, times):
    st = find_stats(raw) or {}
    return {"plan": " > ".join(dict.fromkeys(reversed(plan_stages(raw)))) or "?",
            "nReturned": st.get("nReturned"),
            "totalKeysExamined": st.get("totalKeysExamined"),
            "totalDocsExamined": st.get("totalDocsExamined"),
            "executionTimeMillis": statistics.median(times)}


def explain(db, spec):
    kind, coll = spec["kind"], spec["coll"]
    if kind == "find":
        cmd = {"find": coll, "filter": spec["filter"]}
        for k in ("projection", "sort", "limit"):
            if k in spec:
                cmd[k] = spec[k]
    elif kind == "aggregate":
        cmd = {"aggregate": coll, "pipeline": spec["pipeline"], "cursor": {}}
    elif kind == "delete":   # explain n'exécute pas réellement la suppression
        cmd = {"delete": coll, "deletes": [{"q": spec["filter"], "limit": 0}]}
    else:
        raise ValueError(kind)
    raws, times = [], []
    for _ in range(RUNS):
        raw = db.command("explain", cmd, verbosity="executionStats")
        raws.append(raw)
        times.append((find_stats(raw) or {}).get("executionTimeMillis", 0))
    return raws[-1], times


def build_specs(db):
    """Paramètres réalistes tirés du jeu de données."""
    enr = db.enrollments.find_one({"type": "optional", "quizResults.2": {"$exists": True}})
    # F3/F5 : inscription située au milieu de l'ordre naturel (coût moyen d'un COLLSCAN avec limit 1)
    mid = db.enrollments.find({}, {"studentId": 1, "courseId": 1}).skip(
        db.enrollments.estimated_document_count() // 2).limit(1).next()
    cert = db.courses.find_one({"hasCertificate": True})
    cls = db.classes.find_one({"teachings.courseId": cert["_id"]})
    t_cert = next(t for t in cls["teachings"] if t["courseId"] == cert["_id"])
    prof_classes = [c["_id"] for c in db.classes.find(
        {"teachings": {"$elemMatch": {"professorId": t_cert["professorId"], "courseId": cert["_id"]}}})]
    math = db.courses.find_one({"subject": "Mathématiques", "level": "4e"})
    cls_m = db.classes.find_one({"teachings.courseId": math["_id"]})
    t_math = next(t for t in cls_m["teachings"] if t["courseId"] == math["_id"])
    math_classes = [c["_id"] for c in db.classes.find(
        {"teachings": {"$elemMatch": {"professorId": t_math["professorId"], "courseId": math["_id"]}}})]
    n_quizzes = len(cert["modules"])
    return {
        "enr_student_course_uq": dict(
            feature="F3, F5 (et F1, F7, F9, F10)", kind="find", coll="enrollments",
            filter={"studentId": mid["studentId"], "courseId": mid["courseId"]},
            projection={"progressPercent": 1, "completedLessonIds": 1}, limit=1),
        "enr_course_class_completed": dict(
            feature="F8 (éligibilité au certificat)", kind="aggregate", coll="enrollments",
            pipeline=[
                {"$match": {"courseId": cert["_id"], "classId": {"$in": prof_classes}, "progressPercent": 100}},
                {"$project": {"studentId": 1, "classId": 1, "quizzesDone": {"$size": "$quizResults"},
                              "avgQuizScore": {"$avg": "$quizResults.bestScore"}}},
                {"$match": {"quizzesDone": n_quizzes, "avgQuizScore": {"$gte": 60}}}]),
        "att_course_class": dict(
            feature="F8 (statistiques par classe et par quiz)", kind="aggregate", coll="quizAttempts",
            pipeline=[
                {"$match": {"courseId": math["_id"], "classId": {"$in": math_classes}}},
                {"$group": {"_id": {"classId": "$classId", "quizId": "$quizId", "studentId": "$studentId"},
                            "best": {"$max": "$scorePercent"}, "passed": {"$max": "$passed"}}},
                {"$group": {"_id": {"classId": "$_id.classId", "quizId": "$_id.quizId"},
                            "avgBestScore": {"$avg": "$best"}, "students": {"$sum": 1},
                            "passedStudents": {"$sum": {"$cond": ["$passed", 1, 0]}}}}]),
        "att_student_course": dict(
            feature="F10 (suppression des tentatives)", kind="delete", coll="quizAttempts",
            filter={"studentId": enr["studentId"], "courseId": enr["courseId"]}),
        "crs_level_status_optional_subject": dict(
            feature="F2 (catalogue d'un niveau)", kind="find", coll="courses",
            filter={"level": "3e", "status": "published"},
            projection={"title": 1, "subject": 1, "isOptional": 1, "hasCertificate": 1,
                        "professors.name": 1, "lessonCount": 1},
            sort={"isOptional": 1, "subject": 1}),
        "cls_teachings_professor_course": dict(
            feature="F8 (classes d'un professeur)", kind="find", coll="classes",
            filter={"teachings": {"$elemMatch": {"professorId": t_math["professorId"],
                                                 "courseId": math["_id"]}}},
            projection={"name": 1}),
        "les_id_course": dict(
            feature="F5 (contrôle leçon/cours, requête couverte)", kind="find", coll="lessons",
            filter=dict((k, db.lessons.find_one({}, {"courseId": 1})[k])
                        for k in ("_id", "courseId")),
            projection={"_id": 1}, limit=1),
        "com_course_created": dict(
            feature="F9 (reconstruction des 5 derniers avis)", kind="find", coll="comments",
            filter={"courseId": db.comments.find_one({}, {"courseId": 1})["courseId"]},
            sort={"createdAt": -1}, limit=5),
    }


def main():
    db = get_db()
    (OUT / "raw").mkdir(parents=True, exist_ok=True)
    counts = {c: db[c].estimated_document_count() for c in
              ("courses", "classes", "enrollments", "quizAttempts", "lessons", "comments")}
    print("Volumes :", counts)
    drop_secondary_indexes(db)
    specs = build_specs(db)
    results = []
    for coll, keys, opts, feats in INDEXES:
        name = opts["name"]
        spec = specs[name]
        before_raw, t_before = explain(db, spec)
        db[coll].create_index(keys, **opts)
        after_raw, t_after = explain(db, spec)
        size = next(db[coll].aggregate([{"$collStats": {"storageStats": {}}}]))["storageStats"]["indexSizes"][name]
        row = {"index": name, "collection": coll, "keys": dict(keys),
               "options": {k: v for k, v in opts.items() if k != "name"},
               "features": spec["feature"], "query": spec.get("filter") or spec.get("pipeline"),
               "collectionCount": db[coll].estimated_document_count(),
               "indexSizeKB": round(size / 1024),
               "before": summary(before_raw, t_before), "after": summary(after_raw, t_after)}
        results.append(row)
        for tag, raw in (("avant", before_raw), ("apres", after_raw)):
            (OUT / "raw" / f"{name}_{tag}.json").write_text(
                json_util.dumps(raw, indent=2, json_options=json_util.RELAXED_JSON_OPTIONS), encoding="utf8")
        b, a = row["before"], row["after"]
        print(f"{name:26s} avant: {b['plan']:40s} docs={b['totalDocsExamined']:>8} keys={b['totalKeysExamined']:>7} "
              f"{b['executionTimeMillis']:>5} ms | après: {a['plan']:45s} docs={a['totalDocsExamined']:>6} "
              f"keys={a['totalKeysExamined']:>6} {a['executionTimeMillis']:>4} ms")

    (OUT / "explain_summary.json").write_text(
        json_util.dumps(results, indent=2, ensure_ascii=False, json_options=json_util.RELAXED_JSON_OPTIONS),
        encoding="utf8")
    lines = ["# Index : explain(\"executionStats\") avant / après", "",
             "Volumes : " + ", ".join(f"{k} = {v:,}".replace(",", " ") for k, v in counts.items()), "",
             "| Index | F | Plan avant | Docs exam. avant | Clés avant | ms avant | Plan après | Docs exam. après | Clés après | ms après | Taille index |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        b, a = r["before"], r["after"]
        lines.append(f"| `{r['index']}` | {r['features']} | {b['plan']} | {b['totalDocsExamined']} | "
                     f"{b['totalKeysExamined']} | {b['executionTimeMillis']} | {a['plan']} | "
                     f"{a['totalDocsExamined']} | {a['totalKeysExamined']} | {a['executionTimeMillis']} | "
                     f"{r['indexSizeKB']} Ko |")
    lines += ["", f"Temps : médiane de {RUNS} exécutions. Sorties complètes : results/raw/."]
    (OUT / "explain_report.md").write_text("\n".join(lines) + "\n", encoding="utf8")
    print("Résultats écrits dans", OUT)


if __name__ == "__main__":
    main()
