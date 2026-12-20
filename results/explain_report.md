# Index : explain("executionStats") avant / après

Volumes : courses = 100, classes = 1 000, enrollments = 229 946, quizAttempts = 802 345

| Index | F | Plan avant | Docs exam. avant | Clés avant | ms avant | Plan après | Docs exam. après | Clés après | ms après | Taille index |
|---|---|---|---|---|---|---|---|---|---|---|
| `enr_student_course_uq` | F3, F5 (et F1, F7, F9, F10) | COLLSCAN > PROJECTION_SIMPLE > LIMIT | 114974 | 0 | 36 | IXSCAN(enr_student_course_uq) > FETCH > PROJECTION_SIMPLE > LIMIT | 1 | 1 | 0 | 2236 Ko |
| `enr_course_class_completed` | F8 (éligibilité au certificat) | COLLSCAN > PROJECTION_DEFAULT | 229946 | 0 | 63 | IXSCAN(enr_course_class_completed) > FETCH > PROJECTION_DEFAULT | 56 | 93 | 0 | 40 Ko |
| `att_course_class` | F8 (statistiques par classe et par quiz) | COLLSCAN > GROUP | 802345 | 0 | 223 | IXSCAN(att_course_class) > FETCH > GROUP | 311 | 311 | 1 | 7312 Ko |
| `att_student_course` | F10 (suppression des tentatives) | IXSCAN(att_course_class) > FETCH > BATCHED_DELETE | 4196 | 4196 | 2 | IXSCAN(att_student_course) > FETCH > BATCHED_DELETE | 7 | 7 | 0 | 7460 Ko |
| `crs_level_status_subject` | F2 (catalogue d'un niveau) | COLLSCAN > PROJECTION_SIMPLE > SORT | 100 | 0 | 0 | IXSCAN(crs_level_status_subject) > FETCH > PROJECTION_SIMPLE > SORT | 14 | 14 | 0 | 20 Ko |
| `cls_teachings_professor` | F8 (classes d'un professeur) | COLLSCAN > PROJECTION_SIMPLE | 1000 | 0 | 1 | IXSCAN(cls_teachings_professor) > FETCH > PROJECTION_SIMPLE | 17 | 17 | 0 | 116 Ko |

Temps : médiane de 3 exécutions. Sorties complètes : results/raw/.
