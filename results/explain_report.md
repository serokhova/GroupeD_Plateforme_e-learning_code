# Index : explain("executionStats") avant / après

Volumes : courses = 100, classes = 1 000, enrollments = 229 946, quizAttempts = 802 345

| Index | F | Plan avant | Docs exam. avant | Clés avant | ms avant | Plan après | Docs exam. après | Clés après | ms après | Taille index |
|---|---|---|---|---|---|---|---|---|---|---|
| `enr_student_course_uq` | F3, F5 (et F1, F7, F9, F10) | COLLSCAN > PROJECTION_SIMPLE > LIMIT | 114974 | 0 | 72 | IXSCAN(enr_student_course_uq) > FETCH > PROJECTION_SIMPLE > LIMIT | 1 | 1 | 0 | 4 Ko |
| `enr_course_class_completed` | F8 (éligibilité au certificat) | COLLSCAN > PROJECTION_DEFAULT | 229946 | 0 | 135 | IXSCAN(enr_course_class_completed) > FETCH > PROJECTION_DEFAULT | 56 | 93 | 1 | 40 Ko |
| `att_course_class` | F8 (statistiques par classe et par quiz) | COLLSCAN > GROUP | 802345 | 0 | 516 | IXSCAN(att_course_class) > FETCH > GROUP | 311 | 311 | 1 | 7320 Ko |
| `att_student_course` | F10 (suppression des tentatives) | IXSCAN(att_course_class) > FETCH > BATCHED_DELETE | 4196 | 4196 | 7 | IXSCAN(att_student_course) > FETCH > BATCHED_DELETE | 7 | 7 | 0 | 7460 Ko |
| `crs_level_status_optional_subject` | F2 (catalogue d'un niveau) | COLLSCAN > PROJECTION_DEFAULT > SORT | 100 | 0 | 0 | IXSCAN(crs_level_status_optional_subject) > FETCH > PROJECTION_DEFAULT | 14 | 14 | 0 | 20 Ko |
| `cls_teachings_professor_course` | F8 (classes d'un professeur) | COLLSCAN > PROJECTION_SIMPLE | 1000 | 0 | 2 | IXSCAN(cls_teachings_professor_course) > FETCH > PROJECTION_SIMPLE | 3 | 3 | 0 | 124 Ko |
| `les_id_course` | F5 (contrôle leçon/cours, requête couverte) | IXSCAN(_id_) > FETCH > PROJECTION_SIMPLE > LIMIT | 1 | 1 | 0 | IXSCAN(les_id_course) > PROJECTION_COVERED > LIMIT | 0 | 1 | 0 | 124 Ko |
| `com_course_created` | F9 (reconstruction des 5 derniers avis) | COLLSCAN > SORT | 20569 | 0 | 9 | IXSCAN(com_course_created) > FETCH > LIMIT | 5 | 5 | 0 | 368 Ko |

Temps : médiane de 3 exécutions. Sorties complètes : results/raw/.
