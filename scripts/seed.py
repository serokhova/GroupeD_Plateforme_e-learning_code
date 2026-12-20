"""Remplit la base avec un jeu de données réaliste (hypothèses de la section 2.3 du rapport).

Instantané au 13/12/2026 : ≈ 40 % de l'année scolaire écoulée.
Volumes par défaut : 20 000 élèves, 1 000 classes, ≈ 600 professeurs, 100 cours,
≈ 230 000 inscriptions, ≈ 1 million de tentatives, ≈ 24 000 commentaires.

Usage :
    python -m scripts.seed                    # volumes du rapport (quelques minutes)
    python -m scripts.seed --students 400     # petit jeu (tests)
Le script vide les 9 collections avant de les remplir (--yes pour ne pas demander).
"""
import argparse
import random
import sys
import time
from datetime import datetime, timedelta, timezone

from bson import ObjectId

from elearning.db import get_db
from elearning.schema import COLLECTIONS, create_collections, create_indexes
from scripts.contenu import apply_content

LEVELS = ["6e", "5e", "4e", "3e", "2nde", "1re", "Tle"]
COLLEGE = ["Français", "Mathématiques", "Histoire-Géographie", "Anglais", "Espagnol",
           "Physique-Chimie", "SVT", "Technologie", "Éducation musicale", "Arts plastiques"]
LYCEE = ["Français", "Mathématiques", "Histoire-Géographie", "Anglais", "Espagnol",
         "Physique-Chimie", "SVT", "SES", "Sciences numériques", "EMC"]
OPTIONS = ["Latin", "Grec ancien", "Chinois", "Italien", "Théâtre", "Cinéma-audiovisuel",
           "Programmation Python", "Astronomie", "Débat et éloquence", "Photographie"]
FIRST = ["Léa", "Lucas", "Emma", "Hugo", "Chloé", "Louis", "Inès", "Nathan", "Jade", "Adam",
         "Manon", "Yanis", "Sarah", "Gabriel", "Lina", "Mathis", "Zoé", "Rayan", "Camille", "Noah",
         "Alice", "Ethan", "Lou", "Tom", "Anna", "Sacha", "Mila", "Nolan", "Rose", "Malo"]
LAST = ["Martin", "Bernard", "Dubois", "Thomas", "Robert", "Richard", "Petit", "Durand", "Leroy",
        "Moreau", "Simon", "Laurent", "Lefebvre", "Michel", "Garcia", "David", "Bertrand", "Roux",
        "Vincent", "Fournier", "Morel", "Girard", "Andre", "Mercier", "Dupont", "Lambert", "Bonnet",
        "Francois", "Martinez", "Benali"]
COMMENTS = ["Les vidéos sont très claires, merci.", "Le module est un peu long mais bien expliqué.",
            "Le quiz est plus difficile que les leçons.", "J'aimerais plus d'exercices corrigés.",
            "Très bon cours, j'ai enfin compris ce chapitre.", "La fiche PDF m'aide beaucoup pour réviser.",
            "Certaines questions du quiz sont ambiguës.", "Le rythme du cours me convient bien.",
            "Il manque un exemple dans la deuxième leçon.", "Cours intéressant et bien structuré."]
LESSON_TYPES = ["text", "text", "video", "video", "pdf", "exercise"]

SNAPSHOT = datetime(2026, 12, 13, 18, 0, tzinfo=timezone.utc)
YEAR_START = datetime(2026, 9, 1, 8, 0, tzinfo=timezone.utc)
BATCH = 5000


def chunks(seq, n=BATCH):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def insert(db, name, docs):
    for part in chunks(docs):
        db[name].insert_many(part, ordered=False)
    print(f"  {name:13s} {len(docs):>9,} documents".replace(",", " "))


def rand_date(rng, start, end):
    return start + timedelta(seconds=rng.randint(0, int((end - start).total_seconds())))


def build(args, rng):
    n_students = args.students
    n_classes = max(len(LEVELS), n_students // 20)
    per_level_classes = [n_classes // len(LEVELS) + (1 if i < n_classes % len(LEVELS) else 0)
                         for i in range(len(LEVELS))]

    # ---------------------------------------------------------------- professeurs
    professors, prof_pool = [], {}

    def new_prof(subject):
        p = {"_id": ObjectId(), "firstName": rng.choice(FIRST), "lastName": rng.choice(LAST),
             "subjects": [subject]}
        p["email"] = f"{p['firstName'].lower()}.{p['lastName'].lower()}.{str(p['_id'])[-6:]}@prof.example.org"
        professors.append(p)
        return p

    # ≈ 17 classes suivies par professeur (hypothèse de la section 2.3)
    for subject in sorted(set(COLLEGE + LYCEE)):
        n_cls = sum(per_level_classes[i] for i in range(len(LEVELS))
                    if subject in (COLLEGE if i < 4 else LYCEE))
        prof_pool[subject] = [new_prof(subject) for _ in range(max(1, -(-n_cls // 17)))]
    for subject in OPTIONS:
        prof_pool[subject] = [new_prof(subject) for _ in range(2)]

    def pname(p):
        return f"{p['firstName'][0]}. {p['lastName']}"

    # ---------------------------------------------------------------- cours, leçons, quiz
    courses, lessons, quizzes = [], [], []
    course_lessons = {}      # courseId -> [(moduleIndex, lessonId)]
    course_quizzes = {}      # courseId -> [quiz]

    def make_course(level, subject, optional):
        cid = ObjectId()
        cert = optional and rng.random() < 0.5
        profs = rng.sample(prof_pool[subject], k=min(len(prof_pool[subject]), rng.randint(1, 2)))
        modules, all_lessons, qz = [], [], []
        for m in range(1, rng.randint(6, 10) + 1):
            mid, qid = ObjectId(), ObjectId()
            summaries = []
            for l in range(1, rng.randint(4, 8) + 1):
                lid, ltype = ObjectId(), rng.choice(LESSON_TYPES)
                dur = rng.choice([10, 15, 20, 25, 30])
                title = f"{subject} {level} – leçon {m}.{l}"
                summaries.append({"lessonId": lid, "position": l, "title": title,
                                  "type": ltype, "durationMin": dur})
                rng.randint(20, 80)                           # tirage conservé : même jeu pour une graine donnée
                res = []
                if ltype in ("video", "pdf"):
                    res.append({"kind": ltype, "url": f"https://cdn.example.org/{cid}/{lid}.{ 'mp4' if ltype == 'video' else 'pdf'}",
                                "sizeKb": rng.randint(20000, 90000) if ltype == "video" else rng.randint(100, 900)})
                lessons.append({"_id": lid, "courseId": cid, "moduleId": mid, "position": l,
                                "title": title, "type": ltype,
                                "content": None,
                                "resources": res, "durationMin": dur,
                                "updatedAt": rand_date(rng, YEAR_START - timedelta(days=90), YEAR_START)})
                all_lessons.append((m - 1, lid))
            questions = []
            for qn in range(1, rng.randint(6, 14) + 1):
                qtype = rng.choices(["single", "multiple", "true_false"], [0.6, 0.25, 0.15])[0]
                if qtype == "true_false":
                    correct = rng.randint(0, 1)
                    choices = [{"label": "Vrai", "isCorrect": correct == 0},
                               {"label": "Faux", "isCorrect": correct == 1}]
                else:
                    n = rng.randint(3, 5)
                    good = {rng.randrange(n)} if qtype == "single" else set(rng.sample(range(n), 2))
                    choices = [{"label": f"Proposition {chr(65 + i)}", "isCorrect": i in good}
                               for i in range(n)]
                questions.append({"questionId": qn, "type": qtype, "points": 1,
                                  "text": f"Question {qn} sur le module {m}",
                                  "explanation": "Voir la leçon correspondante du module.",
                                  "choices": choices})
            quiz = {"_id": qid, "schemaVersion": 1, "courseId": cid, "moduleId": mid,
                    "title": f"Quiz – {subject} {level}, module {m}",
                    "passingScore": 60, "timeLimitMin": 15, "maxAttempts": 3, "questions": questions}
            quizzes.append(quiz)
            qz.append(quiz)
            modules.append({"moduleId": mid, "position": m, "title": f"Module {m}",
                            "quizId": qid, "lessons": summaries})
        course = {"_id": cid, "title": f"{subject} {level}", "subject": subject, "level": level,
                  "description": f"Cours de {subject} pour le niveau {level}.",
                  "isOptional": optional, "hasCertificate": cert,
                  "passingScore": 60, "status": "published",
                  "lessonCount": len(all_lessons),
                  "professors": [{"professorId": p["_id"], "name": pname(p)} for p in profs],
                  "modules": modules, "recentComments": [],
                  "createdAt": YEAR_START - timedelta(days=80), "updatedAt": YEAR_START - timedelta(days=5)}
        courses.append(course)
        course_lessons[cid] = all_lessons
        course_quizzes[cid] = qz
        return course

    mandatory_by_level, options_by_level = {}, {lv: [] for lv in LEVELS}
    for li, level in enumerate(LEVELS):
        subjects = COLLEGE if li < 4 else LYCEE
        mandatory_by_level[level] = [make_course(level, s, False) for s in subjects]
    # 30 options réparties sur les niveaux
    for k in range(30):
        level = LEVELS[k % len(LEVELS)]
        subject = OPTIONS[k % len(OPTIONS)]
        options_by_level[level].append(make_course(level, subject, True))

    # ---------------------------------------------------------------- classes et élèves
    classes, students = [], []
    student_class = []
    for li, level in enumerate(LEVELS):
        # rotation des professeurs pour répartir ≈ 16-17 classes chacun
        for c in range(per_level_classes[li]):
            kid = ObjectId()
            teachings = []
            for course in mandatory_by_level[level] + options_by_level[level]:
                pool = prof_pool[course["subject"]]
                p = pool[(c + li * 7) % len(pool)]
                teachings.append({"courseId": course["_id"], "courseTitle": course["title"],
                                  "professorId": p["_id"], "professorName": pname(p)})
            classes.append({"_id": kid, "name": f"{level}-{c + 1:03d}", "level": level,
                            "schoolYear": "2026-2027", "teachings": teachings})
            for s in range(20):
                if len(students) >= n_students:
                    break
                sid = ObjectId()
                fn, ln = rng.choice(FIRST), rng.choice(LAST)
                age = 11 + li
                students.append({"_id": sid, "firstName": fn, "lastName": ln,
                                 "email": f"{fn.lower()}.{ln.lower()}.{str(sid)[-6:]}@eleve.example.org",
                                 "birthDate": datetime(2026 - age - 1, rng.randint(1, 12), rng.randint(1, 28), tzinfo=timezone.utc),
                                 "level": level, "classId": kid, "preferredLanguage": "fr",
                                 "createdAt": rand_date(rng, YEAR_START - timedelta(days=60), YEAR_START)})
                student_class.append((sid, kid, level))
    print(f"  plan : {len(students)} élèves, {len(classes)} classes, {len(professors)} professeurs, "
          f"{len(courses)} cours", flush=True)

    # ---------------------------------------------------------------- inscriptions et tentatives
    enrollments, attempts = [], []
    quiz_by_id = {q["_id"]: q for q in quizzes}
    correct_idx = {q["_id"]: [[i for i, c in enumerate(qq["choices"]) if c["isCorrect"]]
                              for qq in q["questions"]] for q in quizzes}
    year_fraction = (SNAPSHOT - YEAR_START) / (datetime(2027, 6, 30, tzinfo=timezone.utc) - YEAR_START)

    for sid, kid, level in student_class:
        ability = min(0.98, max(0.2, rng.gauss(0.68, 0.15)))
        pace = min(1.6, max(0.3, rng.gauss(1.0, 0.25)))
        k = rng.choices([0, 1, 2, 3], [0.15, 0.35, 0.35, 0.15])[0]
        chosen = rng.sample(options_by_level[level], k=min(k, len(options_by_level[level])))
        for course, typ in [(c, "mandatory") for c in mandatory_by_level[level]] + [(c, "optional") for c in chosen]:
            cid = course["_id"]
            all_l = course_lessons[cid]
            enrolled = YEAR_START if typ == "mandatory" else rand_date(rng, YEAR_START, YEAR_START + timedelta(days=20))
            frac = year_fraction * pace * rng.uniform(0.8, 1.2)
            if typ == "optional" and course["hasCertificate"] and rng.random() < 0.15:
                frac = 1.0                                    # quelques élèves ont fini l'option
            n_done = min(len(all_l), int(round(frac * len(all_l))))
            done = [lid for _, lid in all_l[:n_done]]
            done_set = set(done)
            done_modules = {m for m, _ in all_l[:n_done]}
            modules_full = [m for m in done_modules
                            if all(lid in done_set for mm, lid in all_l if mm == m)]
            last_access = rand_date(rng, enrolled, SNAPSHOT) if n_done else None
            results = []
            for m in sorted(modules_full):
                quiz = course_quizzes[cid][m]
                qid = quiz["_id"]
                n_att = rng.choices([1, 2, 3], [0.6, 0.3, 0.1])[0]
                best, passed_any = 0, False
                for a in range(n_att):
                    p_ok = min(0.99, ability + 0.07 * a)
                    answers, score = [], 0
                    for qq, good in zip(quiz["questions"], correct_idx[qid]):
                        if rng.random() < p_ok:
                            sel = list(good)
                        else:
                            wrong = [i for i in range(len(qq["choices"])) if i not in good] or [0]
                            sel = [rng.choice(wrong)]
                        if sorted(sel) == good:
                            score += 1
                        answers.append({"questionId": qq["questionId"], "selected": sel})
                    max_score = len(quiz["questions"])
                    pct = round(100 * score / max_score)
                    passed = pct >= quiz["passingScore"]
                    submitted = rand_date(rng, enrolled, SNAPSHOT)
                    attempts.append({"schemaVersion": 1, "quizId": qid, "studentId": sid,
                                     "courseId": cid, "classId": kid, "answers": answers,
                                     "score": score, "maxScore": max_score, "scorePercent": pct,
                                     "passed": passed,
                                     "startedAt": submitted - timedelta(minutes=rng.randint(3, 15)),
                                     "submittedAt": submitted})
                    best, passed_any = max(best, pct), passed_any or passed
                results.append({"quizId": qid, "bestScore": best, "attempts": n_att, "passed": passed_any})
            progress = round(100 * n_done / len(all_l))
            doc = {"studentId": sid, "courseId": cid, "classId": kid, "type": typ,
                   "status": "completed" if progress == 100 else "active",
                   "enrolledAt": enrolled, "lessonCount": len(all_l),
                   "completedLessonIds": done, "progressPercent": progress,
                   "quizResults": results}
            if n_done:
                doc["lastLessonId"] = done[-1]
                doc["lastAccessAt"] = last_access
            enrollments.append(doc)

    # ---------------------------------------------------------------- commentaires
    comments = []
    n_comments = int(n_students * 3 * year_fraction)
    by_student = {}
    for e in enrollments:
        by_student.setdefault(e["studentId"], []).append(e["courseId"])
    names = {s["_id"]: f"{s['firstName']} {s['lastName'][0]}." for s in students}
    sids = list(by_student)
    for _ in range(n_comments):
        sid = rng.choice(sids)
        comments.append({"_id": ObjectId(), "courseId": rng.choice(by_student[sid]), "studentId": sid,
                         "authorName": names[sid], "text": rng.choice(COMMENTS),
                         "createdAt": rand_date(rng, YEAR_START, SNAPSHOT)})
    latest = {}
    for c in sorted(comments, key=lambda c: c["createdAt"], reverse=True):
        lst = latest.setdefault(c["courseId"], [])
        if len(lst) < 5:
            lst.append({"commentId": c["_id"], "authorName": c["authorName"],
                        "text": c["text"], "createdAt": c["createdAt"]})
    for course in courses:
        course["recentComments"] = latest.get(course["_id"], [])

    apply_content(courses, lessons, quizzes)          # programmes réels (contenu/*.md)

    return dict(professors=professors, courses=courses, lessons=lessons, quizzes=quizzes,
                classes=classes, students=students, enrollments=enrollments,
                quizAttempts=attempts, comments=comments)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--students", type=int, default=20000)
    ap.add_argument("--seed", type=int, default=42, help="graine aléatoire (jeu reproductible)")
    ap.add_argument("--db", default=None, help="nom de la base (défaut : MONGODB_DB)")
    ap.add_argument("--no-indexes", action="store_true", help="ne pas créer les index (mesures explain)")
    ap.add_argument("--yes", action="store_true", help="ne pas demander de confirmation")
    args = ap.parse_args(argv)

    db = get_db(args.db)
    if not args.yes:
        ans = input(f"Vider et remplir la base « {db.name} » ? [o/N] ")
        if ans.strip().lower() not in ("o", "oui", "y", "yes"):
            sys.exit("Abandon.")
    t0 = time.time()
    rng = random.Random(args.seed)
    print("Génération des données…", flush=True)
    data = build(args, rng)
    print(f"Génération : {time.time() - t0:.0f} s. Insertion…", flush=True)
    create_collections(db, reset=True)
    for name in COLLECTIONS:
        insert(db, name, data[name])
    if not args.no_indexes:
        create_indexes(db)
        print("Index créés.")
    print(f"Terminé en {time.time() - t0:.0f} s.")


if __name__ == "__main__":
    main()
