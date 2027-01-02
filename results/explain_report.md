# Index : explain("executionStats") avant / après

Volumes : courses = 100, classes = 20, enrollments = 4 587, quizAttempts = 16 470, lessons = 4 894, comments = 411

| Index | F | Plan avant | Docs exam. avant | Clés avant | ms avant | Plan après | Docs exam. après | Clés après | ms après | Taille index |
|---|---|---|---|---|---|---|---|---|---|---|
| `enr_student_course_uq` | F3, F5 (et F1, F7, F9, F10) | COLLSCAN > PROJECTION_SIMPLE > LIMIT | 2294 | 0 | 2 | IXSCAN(enr_student_course_uq) > FETCH > PROJECTION_SIMPLE > LIMIT | 1 | 1 | 0 | 60 Ko |
| `enr_course_class_completed` | F8 (éligibilité au certificat) | COLLSCAN > PROJECTION_DEFAULT | 4587 | 0 | 5 | IXSCAN(enr_course_class_completed) > FETCH > PROJECTION_DEFAULT | 5 | 7 | 0 | 20 Ko |
| `att_course_class` | F8 (statistiques par classe et par quiz) | COLLSCAN > GROUP | 16470 | 0 | 14 | IXSCAN(att_course_class) > FETCH > GROUP | 115 | 115 | 2 | 124 Ko |
| `att_student_course` | F10 (suppression des tentatives) | IXSCAN(att_course_class) > FETCH > BATCHED_DELETE | 81 | 81 | 0 | IXSCAN(att_student_course) > FETCH > BATCHED_DELETE | 13 | 13 | 0 | 156 Ko |
| `crs_level_status_optional_subject` | F2 (catalogue d'un niveau) | COLLSCAN > PROJECTION_DEFAULT > SORT | 100 | 0 | 0 | IXSCAN(crs_level_status_optional_subject) > FETCH > PROJECTION_DEFAULT | 14 | 14 | 0 | 20 Ko |
| `cls_teachings_professor_course` | F8 (classes d'un professeur) | COLLSCAN > PROJECTION_SIMPLE | 20 | 0 | 0 | IXSCAN(cls_teachings_professor_course) > FETCH > PROJECTION_SIMPLE | 2 | 2 | 0 | 20 Ko |
| `les_id_course` | F5 (contrôle leçon/cours, requête couverte) | IXSCAN(_id_) > FETCH > PROJECTION_SIMPLE > LIMIT | 1 | 1 | 0 | IXSCAN(les_id_course) > PROJECTION_COVERED > LIMIT | 0 | 1 | 0 | 128 Ko |
| `com_course_created` | F9 (reconstruction des 5 derniers avis) | COLLSCAN > SORT | 411 | 0 | 0 | IXSCAN(com_course_created) > FETCH > LIMIT | 5 | 5 | 0 | 24 Ko |

Temps : médiane de 3 exécutions. Sorties complètes : results/raw/.
