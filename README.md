# Groupe D – Plateforme e-learning (MongoDB)

Back-end Python / PyMongo implémentant les 10 fonctionnalités (F1 à F10) de la table de charge
du rapport `GroupeD_Plateforme_e-learning_rapport.pdf`.

**Membres du groupe :** Meriem BENSEIDI, Jonathan COHEN, Sofya EROKHOVA, Fariza FARADJI


## 1. Prérequis

| Outil | Version |
|---|---|
| MongoDB | 7.0 ou plus récent (testé avec **8.3.11**), **en replica set** : les transactions de F7 et F10 l'exigent. Un cluster MongoDB Atlas convient aussi. |
| Python | 3.10 ou plus récent (testé avec **3.13.0**) |
| Paquets | `pymongo` 4.x (driver officiel), `flask` 3.x, `python-dotenv`, `pytest` (voir `requirements.txt`) |

## 2. Installation et lancement

```bash
# 1. Environnement Python
python3 -m venv .venv
source .venv/bin/activate          # Windows : .venv\Scripts\activate
pip install -r requirements.txt

# 2. MongoDB en replica set à un nœud (si vous n'utilisez pas Atlas)
mkdir -p ~/mongo-elearning
mongod --replSet rs0 --port 27017 --dbpath ~/mongo-elearning     # dans un terminal dédié
mongosh --eval 'rs.initiate({_id: "rs0", members: [{_id: 0, host: "127.0.0.1:27017"}]})'

# 3. Configuration (aucun secret dans le dépôt)
cp .env.example .env               # puis adapter MONGODB_URI si besoin

# 4. Jeu de données (≈ 45 s) puis index de l'étape 4
python -m scripts.seed             # demande confirmation : vide puis remplit la base
python -m scripts.create_indexes   # idempotent (le seed crée déjà les index sauf --no-indexes)

# 5. API REST et front-end
python -m elearning.api            # puis ouvrir http://127.0.0.1:5000 dans un navigateur
```

Si vous repartez d'une base déjà initialisée en v1, pensez à relancer `python -m scripts.seed`
(ou à supprimer les deux anciens index remplacés `crs_level_status_subject` et
`cls_teachings_professor`, car `create_indexes` est uniquement additif).

Si un port est déjà pris (27017 par un autre `mongod`, 5000 par le récepteur AirPlay de macOS),
choisissez-en d'autres : `mongod --port 27018 …`, `mongosh --port 27018 …`, puis dans `.env`
`MONGODB_URI=mongodb://127.0.0.1:27018/?replicaSet=rs0` et `FLASK_PORT=5050`.

### Front-end (bonus)

Le front-end est servi par Flask à la racine `/` : aucune installation ni commande supplémentaire.
Il est écrit en HTML, CSS et JavaScript sans framework et permet d'utiliser les 10 fonctionnalités :

- **Élève** : mes cours et catalogue (F2), inscription et désinscription aux options (F1, F10),
  page d'un cours (F3), leçon (F4, F5), quiz (F6, F7), commentaire (F9) ;
- **Professeur** : résultats de ses classes et élèves éligibles au certificat (F8).

Le bandeau « Appels API » en bas de page liste chaque requête avec l'ID de la fonctionnalité,
la route, le code de réponse et la durée.

Autres commandes :

```bash
python -m pytest -q                    # 31 tests sur une base dédiée elearning_test (créée puis supprimée)
python -m scripts.contenu              # met à jour les textes d'une base déjà remplie, sans toucher aux élèves
python -m scripts.explain_indexes      # preuves explain("executionStats") avant/après → results/
python -m scripts.seed --students 400  # petit jeu de données pour essayer rapidement
```

## 3. Contenu du dépôt

| Chemin | Rôle |
|---|---|
| `elearning/features.py` | Les 10 fonctionnalités, une fonction `f1_…` à `f10_…` |
| `elearning/api.py` | Routes REST Flask (une par fonctionnalité) |
| `elearning/ui.py` | Page du front-end et lectures auxiliaires `/api/ui/…` (choix du compte, hors F1–F10) |
| `front/` | Front-end : `index.html`, `style.css`, `app.js` |
| `elearning/schema.py` | Collections, validateurs `$jsonSchema`, définition des index |
| `elearning/db.py` | Connexion (variables `MONGODB_URI`, `MONGODB_DB`) |
| `scripts/seed.py` | Jeu de données réaliste et reproductible (`--seed 42`) |
| `contenu/` | Programmes réels des cours (80 programmes, 560 modules, 1 680 notions définies), modifiables à la main |
| `scripts/contenu.py` | Transforme ces programmes en leçons et en quiz corrigés |
| `scripts/create_indexes.py` | Script des index de l'étape 4 |
| `scripts/explain_indexes.py` | Mesures `explain("executionStats")` avant / après chaque index |
| `results/` | Résultats des mesures : `explain_report.md`, `explain_summary.json`, sorties brutes dans `raw/` |
| `tests/test_features.py` | Tests automatisés des 10 fonctionnalités |

Volumes du jeu par défaut : 20 000 élèves, 1 000 classes, 613 professeurs, 100 cours,
4 777 leçons, 787 quiz, 229 946 inscriptions, 802 345 tentatives, 20 569 commentaires
(instantané au 13/12/2026, ≈ 40 % de l'année scolaire).

## 4. Correspondance des fonctionnalités

| ID | Fonctionnalité | CRUD | Route | Fonction | Collection(s) |
|---|---|---|---|---|---|
| F1 | S'inscrire à un cours facultatif | C | `POST /api/students/{studentId}/enrollments` | `f1_enroll_optional` | students, courses, **enrollments** |
| F2 | Catalogue des cours d'un niveau | R | `GET /api/courses?level=&subject=&optional=` | `f2_catalog` | courses |
| F3 | Sommaire d'un cours + progression | R | `GET /api/courses/{courseId}?studentId=` | `f3_course_overview` | courses, enrollments |
| F4 | Contenu d'une leçon | R | `GET /api/lessons/{lessonId}` | `f4_lesson` | lessons |
| F5 | Marquer une leçon terminée | U | `POST /api/students/{studentId}/courses/{courseId}/lessons/{lessonId}/complete` | `f5_complete_lesson` | lessons, **enrollments** |
| F6 | Afficher un quiz (sans corrigé) | R | `GET /api/quizzes/{quizId}` | `f6_quiz` | quizzes |
| F7 | Soumettre une tentative (transaction) | C + U | `POST /api/quizzes/{quizId}/attempts` | `f7_submit_attempt` | quizzes, **quizAttempts**, **enrollments** |
| F8 | Tableau de bord professeur (agrégation) | R | `GET /api/professors/{professorId}/courses/{courseId}/dashboard` | `f8_dashboard` | classes, courses, quizAttempts, enrollments |
| F9 | Publier un commentaire | C | `POST /api/courses/{courseId}/comments` | `f9_post_comment` | enrollments, students, **comments**, **courses** |
| F10 | Se désinscrire d'une option (transaction) | D | `DELETE /api/students/{studentId}/enrollments/{courseId}` | `f10_unenroll` | **enrollments**, **quizAttempts** |

En gras : collections écrites. L'authentification est hors périmètre : l'identifiant de l'élève
ou du professeur est passé dans l'URL ou le corps ; en production il proviendrait du jeton.

Codes d'erreur : `400` entrée invalide (dont tout identifiant qui n'est pas un ObjectId : un objet
comme `{"$ne": null}` est refusé, ce qui empêche l'injection d'opérateurs), `403` action non
autorisée, `404` ressource introuvable, `409` conflit (doublon, nombre maximal de tentatives).

## 5. Exemples d'appel

Les identifiants dépendent du jeu généré ; récupérez-en avec `mongosh`, par exemple
`db.students.findOne({level: "3e"})._id`. Réponses réelles obtenues sur un petit jeu de données,
abrégées (`…`).

**F1 – Inscription à une option**
```bash
curl -X POST http://127.0.0.1:5000/api/students/<studentId>/enrollments \
     -H "Content-Type: application/json" -d '{"courseId": "<optionCourseId>"}'
```
```json
201 {"enrollmentId": "6b1eb6aef863a802e2afe911", "courseId": "6b1eb5cc3b6caa725f994917", "progressPercent": 0}
```
Un second appel renvoie `409 {"error": "élève déjà inscrit à ce cours"}`.

**F2 – Catalogue**
```bash
curl "http://127.0.0.1:5000/api/courses?level=3e&optional=true"
```
```json
200 [{"_id": "6b1eb5cc3b6caa725f994917", "title": "Astronomie 3e", "subject": "Astronomie",
      "isOptional": true, "hasCertificate": false, "lessonCount": 39,
      "professors": [{"name": "R. Moreau"}]}, …]
```

**F3 – Sommaire d'un cours avec la progression de l'élève**
```bash
curl "http://127.0.0.1:5000/api/courses/<courseId>?studentId=<studentId>"
```
```json
200 {"_id": "6b27c9dbddbafeaecfc7617b", "title": "Français 3e", "professors": [{"professorId": "…", "name": "S. Garcia"}],
     "modules": [{"position": 1, "title": "Se raconter", "quizId": "…",
                  "lessons": [{"lessonId": "…", "title": "Découvrir : Se raconter", "type": "video",
                               "durationMin": 10, "completed": true}, …]}, …],
     "recentComments": [{"commentId": "…", "authorName": "Malo D.", "text": "Les vidéos sont très claires, merci.", "createdAt": "2026-12-13T12:37:33+00:00"}, …],
     "progress": {"progressPercent": 34, "lastLessonId": "…", "status": "active",
                  "quizResults": [{"quizId": "…", "bestScore": 75, "attempts": 2, "passed": true}, …]}}
```

**F4 – Contenu d'une leçon**
```bash
curl http://127.0.0.1:5000/api/lessons/<lessonId>
```
```json
200 {"_id": "6b27c9dbddbafeaecfc7617f", "courseId": "…", "position": 2, "title": "Autobiographie",
     "type": "pdf", "content": {"format": "markdown", "body": "## À retenir\nAutobiographie : récit rétrospectif qu'une personne réelle fait de sa propre vie.…"},
     "resources": [{"kind": "pdf", …}], …}
```

**F5 – Valider une leçon**
```bash
curl -X POST http://127.0.0.1:5000/api/students/<studentId>/courses/<courseId>/lessons/<lessonId>/complete
```
```json
200 {"_id": "6b1eb5cd3b6caa725f9957cd", "status": "active", "progressPercent": 38, "lastLessonId": "6b1eb5cc3b6caa725f993abc"}
```

**F6 – Afficher un quiz** (les champs `isCorrect` et `explanation` ne sont jamais renvoyés)
```bash
curl http://127.0.0.1:5000/api/quizzes/<quizId>
```
```json
200 {"_id": "6b27c9dbddbafeaecfc7617d", "schemaVersion": 1, "title": "Quiz : Se raconter",
     "passingScore": 60, "timeLimitMin": 15, "maxAttempts": 3,
     "questions": [{"questionId": 1, "type": "multiple", "points": 1, "text": "Quelles sont les deux descriptions qui se rapportent au module « Se raconter » ?",
                    "choices": [{"label": "Répétition d'un même mot au début de plusieurs vers ou phrases."},
                                {"label": "Récit rétrospectif qu'une personne réelle fait de sa propre vie."}, …]}, …]}
```

**F7 – Soumettre une tentative**
```bash
curl -X POST http://127.0.0.1:5000/api/quizzes/<quizId>/attempts -H "Content-Type: application/json" \
     -d '{"studentId": "<studentId>", "answers": [{"questionId": 1, "selected": [0, 2]}, {"questionId": 2, "selected": [1]}]}'
```
```json
201 {"attemptId": "6b1eb6aef863a802e2afe912", "score": 8, "maxScore": 8, "scorePercent": 100,
     "passed": true, "bestScore": 100,
     "details": [{"questionId": 1, "correct": true, "explanation": "Autobiographie : récit rétrospectif qu'une personne réelle fait de sa propre vie. …"}, …]}
```
Au-delà de `maxAttempts` : `409 {"error": "nombre maximal de tentatives atteint"}`.

**F8 – Tableau de bord du professeur**
```bash
curl http://127.0.0.1:5000/api/professors/<professorId>/courses/<courseId>/dashboard
```
```json
200 {"course": "Français 3e", "classes": ["3e-001", "3e-060", "3e-119"],
     "quizStats": [{"className": "3e-001", "module": "Se raconter", "students": 20,
                    "avgBestScore": 72.0, "passRate": 70.0, "classId": "…", "quizId": "…"}, …],
     "certificateEligible": []}
```

**F9 – Publier un commentaire**
```bash
curl -X POST http://127.0.0.1:5000/api/courses/<courseId>/comments -H "Content-Type: application/json" \
     -d '{"studentId": "<studentId>", "text": "Cours très clair, merci !"}'
```
```json
201 {"_id": "6b1eb6aef863a802e2afe913", "courseId": "…", "studentId": "…", "authorName": "Alice M.",
     "text": "Cours très clair, merci !", "createdAt": "2026-12-13T15:15:58.805457+00:00"}
```

**F10 – Se désinscrire d'une option**
```bash
curl -X DELETE http://127.0.0.1:5000/api/students/<studentId>/enrollments/<optionCourseId>
```
```json
200 {"deletedEnrollments": 1, "deletedAttempts": 0}
```
Sur un cours obligatoire : `400 {"error": "impossible de se désinscrire d'un cours obligatoire"}`.

## 6. Choix techniques

- **Driver officiel PyMongo**, sans ODM : les documents sont manipulés tels que décrits dans le rapport.
- **Transactions** (F7, F10) via `session.with_transaction`, lecture `snapshot` et écriture `majority` :
  F7 écrit la tentative et met à jour le meilleur score dans l'inscription ; F10 supprime
  l'inscription et ses tentatives. Dans les deux cas, plusieurs documents doivent rester cohérents.
  F5 et F9 n'en ont pas besoin : F5 modifie un seul document (mise à jour atomique par pipeline),
  et la copie faite par F9 (5 derniers avis) est reconstructible.
- **Validation** `$jsonSchema` stricte sur `enrollments`, `quizAttempts`, `comments`, `courses`, `quizzes`.
- **Sécurité** : chaîne de connexion uniquement dans `.env` (non versionné, voir `.env.example`) ;
  tous les identifiants reçus sont convertis en `ObjectId` ou rejetés.
