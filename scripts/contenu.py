"""Contenu pédagogique réel : titres des modules, leçons et quiz.

Les programmes sont dans contenu/*.md (modifiables à la main) :
    # Matière Niveau      (ou # Option, commune à tous les niveaux)
    ## Titre du module
    Notion : définition.  (3 notions par module)

`apply_content` écrit ce contenu dans la structure générée par scripts.seed sans la
modifier : mêmes identifiants, même nombre de leçons et de questions, mêmes positions
des bonnes réponses. Les tentatives, scores et progressions restent donc valides.

Usage : python -m scripts.contenu   met à jour une base déjà remplie, sans toucher
aux élèves, inscriptions, tentatives et commentaires. Idempotent.
"""
import itertools
import random
from pathlib import Path

from pymongo import UpdateOne

from elearning.db import get_db

SRC = Path(__file__).resolve().parent.parent / "contenu"


def load_programmes() -> dict:
    """{ "Français 6e": [(titre du module, [(notion, définition), …]), …] }"""
    out = {}
    for path in sorted(SRC.glob("*.md")):
        for line in path.read_text(encoding="utf8").splitlines():
            if line.startswith("# "):
                modules = out.setdefault(line[2:].strip(), [])
            elif line.startswith("## "):
                modules.append((line[3:].strip(), []))
            elif line.strip():
                notion, definition = line.split(" : ", 1)
                modules[-1][1].append((notion.strip(), definition.strip()))
    return out


def cap(s):
    return s[:1].upper() + s[1:]


def course_modules(programme, n):
    """n modules : le programme, puis des modules de révision s'il en faut davantage."""
    mods = [(title, notions, False) for title, notions in programme[:n]]
    half = (len(programme) + 1) // 2
    reviews = [("Révisions : première partie", programme[:half]),
               ("Révisions : seconde partie", programme[half:]),
               ("Bilan de l'année", programme)]
    for title, part in reviews[:n - len(mods)]:
        mods.append((title, [x for _, notions in part for x in notions], True))
    return mods


# --------------------------------------------------------------------------- leçons
def lesson_plan(title, notions, n, rng):
    """n leçons (4 à 8) : (titre, type ou None, texte)."""
    trio = notions if len(notions) == 3 else rng.sample(notions, 3)
    names = [x[0] for x in trio]
    items = "\n".join(f"- {a} : {d}" for a, d in trio)
    plan = []
    if n >= 6:
        plan.append((f"Découvrir : {title}", "video",
                     f"## Objectifs\nÀ la fin de ce module, vous saurez expliquer trois notions :\n"
                     + "\n".join(f"- {a}" for a in names)
                     + "\n\n## Pour commencer\nAvant de lire la suite, notez ce que vous savez déjà de chacune. "
                       "Vous comparerez vos réponses avec la fiche de synthèse."))
    for i, (a, d) in enumerate(trio):
        others = [x for x in trio if x[0] != a]
        plan.append((a, None,
                     f"## À retenir\n{a} : {d}\n\n## Dans le même module\n"
                     f"Cette leçon fait partie du module « {title} ». On y étudie aussi :\n"
                     + "\n".join(f"- {b} : {e}" for b, e in others)
                     + f"\n\n## Vérifiez vos connaissances\n- Expliquez « {a} » avec vos propres mots, sans relire la définition.\n"
                       f"- Trouvez un exemple qui ne figure pas dans la leçon.\n"
                       f"- Dites ce qui distingue « {a} » de « {others[i % 2][0]} »."))
    if n >= 7:
        plan.append(("Relier les notions", "text",
                     f"## Consigne\nVoici les trois notions du module « {title} » :\n{items}\n\n"
                     "## À faire\nRédigez un paragraphe de cinq à dix lignes qui les emploie toutes les trois. "
                     "Soulignez chaque notion et vérifiez que votre phrase respecte sa définition."))
    if n >= 8:
        plan.append(("Pour aller plus loin", "text",
                     f"## Recherche\nChoisissez l'une de ces notions : {', '.join(names)}.\n\n"
                     "## Étapes\n- Trouvez deux sources fiables et notez leur auteur et leur date.\n"
                     "- Relevez une information absente de la leçon.\n"
                     "- Présentez votre découverte en deux minutes, à l'oral ou par écrit."))
    if n >= 5:
        shuffled = rng.sample(trio, 3)
        plan.append(("Exercices d'entraînement", "exercise",
                     "## Énoncé\nRetrouvez la notion qui correspond à chaque description :\n"
                     + "\n".join(f"- {k}. {cap(d)}" for k, (_, d) in enumerate(shuffled, 1))
                     + "\n\n## Corrigé\n" + "\n".join(f"- {k}. {a}" for k, (a, _) in enumerate(shuffled, 1))))
    plan.append(("Fiche de synthèse", "pdf",
                 f"## L'essentiel du module\n{items}\n\n## Avant le quiz\n"
                 "Cachez les définitions et récitez-les une par une. Reprenez la leçon de celles que vous avez oubliées."))
    return plan


# --------------------------------------------------------------------------- quiz
def fill_quiz(quiz, idx, mods, rng):
    """Écrit énoncés et propositions en conservant type et positions des bonnes réponses."""
    everything = {a: d for _, notions, review in mods if not review for a, d in notions}
    title, notions, review = mods[idx]
    real = [(t, ns) for t, ns, r in mods if not r]
    if review:
        themes = [(t, ns) for t, ns in real if ns[0] in notions]
        later = []
    else:
        themes = [(title, notions)]
        later = real[:idx][::-1] + real[idx + 1:]      # rappels, puis ouverture

    def wrong(theme_notions, n, ban):
        """Distracteurs : d'abord les notions voisines, puis le reste du cours."""
        near = [a for a, _ in theme_notions if a not in ban]
        far = [a for a in everything if a not in ban and a not in near]
        near, far = rng.sample(near, len(near)), rng.sample(far, len(far))
        return (near + far)[:n]

    def singles(theme):
        t, ns = theme
        ab = [(f, a) for f in "AB" for a, _ in ns]
        for form, a in rng.sample(ab, len(ab)):
            bad = wrong(ns, 4, {a})
            if form == "A":
                yield (f"Quelle notion correspond à cette description ? « {cap(everything[a])} »",
                       [a], bad, a)
            else:
                yield (f"Quelle description correspond à « {a} » ?", [cap(everything[a])],
                       [cap(everything[b]) for b in bad], a)

    def belongs(theme):
        t, ns = theme
        for a, _ in rng.sample(ns, len(ns)):
            bad = wrong([], 4, {x for x, _ in ns})
            yield f"Laquelle de ces notions fait partie du module « {t} » ?", [a], bad, a
            break

    def multiples(theme):
        t, ns = theme
        inside = {x for x, _ in ns}
        pairs = [(f, p) for f in "AB" for p in itertools.combinations([a for a, _ in ns], 2)]
        for form, pair in rng.sample(pairs, len(pairs)):
            bad = wrong([], 3, inside)
            if form == "A":
                yield f"Quelles sont les deux notions du module « {t} » ?", list(pair), bad, pair
            else:
                yield (f"Quelles sont les deux descriptions qui se rapportent au module « {t} » ?",
                       [cap(everything[a]) for a in pair], [cap(everything[b]) for b in bad], pair)

    def booleans(theme, truth):
        _, ns = theme
        for a, d in rng.sample(ns, len(ns)):
            for b, e in ns:
                if (a == b) == truth:
                    yield f"Vrai ou faux : « {a} » correspond à cette description. « {cap(e)} »", a

    def chain(fn, *args):
        for th in rng.sample(themes, len(themes)):
            yield from fn(th, *args)
        if fn is singles:
            for th in themes:
                yield from belongs(th)
        for th in later:
            yield from fn(th, *args)

    streams = {"single": chain(singles), "multiple": chain(multiples),
               True: chain(booleans, True), False: chain(booleans, False)}
    used = set()
    quiz["title"] = f"Quiz : {title}"
    for q in quiz["questions"]:
        if q["type"] == "numeric":
            continue
        good = [c["isCorrect"] for c in q["choices"]]
        if q["type"] == "true_false":
            for text, a in streams[good[0]]:
                if text not in used:
                    break
            labels, keys = ["Vrai", "Faux"], [a]
        else:
            for text, right, bad, key in streams[q["type"]]:
                if (text, tuple(right)) not in used:
                    break
            used.add((text, tuple(right)))
            right, bad = iter(right), iter(bad)
            labels = [next(right) if ok else next(bad) for ok in good]
            keys = [key] if isinstance(key, str) else list(key)
        used.add(text)
        q["text"] = text
        q["choices"] = [{"label": lab, "isCorrect": ok} for lab, ok in zip(labels, good)]
        q["explanation"] = " ".join(f"{a} : {everything[a]}" for a in keys)


# --------------------------------------------------------------------------- application
def apply_content(courses, lessons, quizzes):
    programmes = load_programmes()
    lesson_by_id = {l["_id"]: l for l in lessons}
    quiz_by_id = {q["_id"]: q for q in quizzes}
    for c in courses:
        programme = programmes.get(c["title"]) or programmes[c["subject"]]
        rng = random.Random(c["title"])                    # contenu reproductible
        mods = course_modules(programme, len(c["modules"]))
        c["description"] = "Au programme : " + ", ".join(t for t, _, r in mods if not r) + "."
        for i, m in enumerate(c["modules"]):
            m["title"] = mods[i][0]
            for s, (title, ltype, body) in zip(m["lessons"],
                                               lesson_plan(mods[i][0], mods[i][1], len(m["lessons"]), rng)):
                full = lesson_by_id[s["lessonId"]]
                s["title"] = full["title"] = title
                kind = ltype or (s["type"] if s["type"] != "exercise" else "text")
                if kind != s["type"]:
                    s["type"] = full["type"] = kind
                    full["resources"] = [] if kind not in ("video", "pdf") else [{
                        "kind": kind, "url": f"https://cdn.example.org/{c['_id']}/{full['_id']}.{'mp4' if kind == 'video' else 'pdf'}",
                        "sizeKb": rng.randint(20000, 90000) if kind == "video" else rng.randint(100, 900)}]
                full["content"] = {"format": "markdown", "body": body}
            fill_quiz(quiz_by_id[m["quizId"]], i, mods, rng)


def main():
    db = get_db()
    courses = list(db.courses.find({}, {"title": 1, "subject": 1, "modules": 1}))
    if not courses:
        raise SystemExit("Base vide : lancez d'abord python -m scripts.seed")
    lessons = list(db.lessons.find({}, {"title": 1, "type": 1, "resources": 1}))
    quizzes = list(db.quizzes.find({}, {"title": 1, "questions": 1}))
    apply_content(courses, lessons, quizzes)
    for coll, docs, fields in (("lessons", lessons, ("title", "type", "resources", "content")),
                               ("quizzes", quizzes, ("title", "questions")),
                               ("courses", courses, ("description", "modules"))):
        db[coll].bulk_write([UpdateOne({"_id": d["_id"]}, {"$set": {f: d[f] for f in fields}})
                             for d in docs], ordered=False)
        print(f"  {coll:8s} {len(docs):>5} documents mis à jour")
    print("Terminé.")


if __name__ == "__main__":
    main()
