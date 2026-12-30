"""Collections, validateurs $jsonSchema (section 6.4 du rapport) et index (étape 4)."""
from pymongo import ASCENDING
from pymongo.errors import CollectionInvalid

COLLECTIONS = ["courses", "lessons", "quizzes", "students", "professors",
               "classes", "enrollments", "quizAttempts", "comments"]

OID = {"bsonType": "objectId"}
INT = {"bsonType": "int"}
DATE = {"bsonType": "date"}
NUM = {"bsonType": ["int", "double"]}

VALIDATORS = {
    # Collections écrites par les fonctionnalités : validation stricte.
    "enrollments": {
        "bsonType": "object",
        "required": ["studentId", "courseId", "classId", "type", "status", "lessonCount",
                     "completedLessonIds", "progressPercent", "quizResults", "enrolledAt"],
        "properties": {
            "studentId": OID, "courseId": OID, "classId": OID,
            "type": {"enum": ["mandatory", "optional"]},
            "status": {"enum": ["active", "completed", "withdrawn"]},
            "lessonCount": {"bsonType": "int", "minimum": 1},
            "completedLessonIds": {"bsonType": "array", "items": OID},
            "progressPercent": {"bsonType": "int", "minimum": 0, "maximum": 100},
            "lastLessonId": OID, "lastAccessAt": DATE, "enrolledAt": DATE,
            "quizResults": {"bsonType": "array", "items": {
                "bsonType": "object", "required": ["quizId", "bestScore", "attempts", "passed"],
                "properties": {"quizId": OID,
                               "bestScore": {"bsonType": "int", "minimum": 0, "maximum": 100},
                               "attempts": {"bsonType": "int", "minimum": 1},
                               "passed": {"bsonType": "bool"}}}},
        },
    },
    "quizAttempts": {
        "bsonType": "object",
        "required": ["schemaVersion", "quizId", "studentId", "courseId", "classId", "answers",
                     "score", "maxScore", "scorePercent", "passed", "submittedAt"],
        "properties": {
            "schemaVersion": {"enum": [1, 2]},          # Schema Versioning (étape 3)
            "quizId": OID, "studentId": OID, "courseId": OID, "classId": OID,
            "answers": {"bsonType": "array", "maxItems": 50},
            "score": NUM, "maxScore": NUM,
            "scorePercent": {"bsonType": "int", "minimum": 0, "maximum": 100},
            "passed": {"bsonType": "bool"}, "startedAt": DATE, "submittedAt": DATE,
        },
    },
    "comments": {
        "bsonType": "object",
        "required": ["courseId", "studentId", "authorName", "text", "createdAt"],
        "properties": {
            "courseId": OID, "studentId": OID,
            "authorName": {"bsonType": "string", "maxLength": 60},
            "text": {"bsonType": "string", "minLength": 3, "maxLength": 1000},
            "createdAt": DATE,
        },
    },
    # Collections de référence (écrites par le chargement) : champs essentiels.
    "courses": {
        "bsonType": "object",
        "required": ["title", "subject", "level", "isOptional", "hasCertificate", "status",
                     "lessonCount", "professors", "modules", "recentComments"],
        "properties": {
            "level": {"enum": ["6e", "5e", "4e", "3e", "2nde", "1re", "Tle"]},
            "status": {"enum": ["draft", "published"]},
            "isOptional": {"bsonType": "bool"}, "hasCertificate": {"bsonType": "bool"},
            "passingScore": {"bsonType": "int", "minimum": 0, "maximum": 100},
            "lessonCount": INT,
            "professors": {"bsonType": "array", "maxItems": 3},
            "recentComments": {"bsonType": "array", "maxItems": 5},   # Subset borné
        },
    },
    "quizzes": {
        "bsonType": "object",
        "required": ["schemaVersion", "courseId", "moduleId", "title", "passingScore",
                     "maxAttempts", "questions"],
        "properties": {
            "schemaVersion": {"enum": [1, 2]},
            "questions": {"bsonType": "array", "minItems": 1, "maxItems": 50},
        },
    },
}

# Index de l'étape 4 : (collection, clés, options, fonctionnalités servies)
INDEXES = [
    ("enrollments", [("studentId", ASCENDING), ("courseId", ASCENDING)],
     {"name": "enr_student_course_uq", "unique": True}, "F1, F3, F5, F7, F9, F10"),
    ("enrollments", [("courseId", ASCENDING), ("classId", ASCENDING)],
     {"name": "enr_course_class_completed",
      "partialFilterExpression": {"progressPercent": 100}}, "F8"),
    ("quizAttempts", [("courseId", ASCENDING), ("classId", ASCENDING)],
     {"name": "att_course_class"}, "F8"),
    ("quizAttempts", [("studentId", ASCENDING), ("courseId", ASCENDING)],
     {"name": "att_student_course"}, "F10"),
    ("courses", [("level", ASCENDING), ("status", ASCENDING),
                 ("isOptional", ASCENDING), ("subject", ASCENDING)],
     {"name": "crs_level_status_optional_subject"}, "F2"),
    ("classes", [("teachings.professorId", ASCENDING), ("teachings.courseId", ASCENDING)],
     {"name": "cls_teachings_professor_course"}, "F8"),
    ("lessons", [("_id", ASCENDING), ("courseId", ASCENDING)],
     {"name": "les_id_course"}, "F5"),
    ("comments", [("courseId", ASCENDING), ("createdAt", -1)],
     {"name": "com_course_created"}, "F9"),
]


def create_collections(db, reset: bool = False) -> None:
    """Crée les 9 collections, avec validateur quand il est défini. Idempotent."""
    existing = set(db.list_collection_names())
    for name in COLLECTIONS:
        if reset and name in existing:
            db.drop_collection(name)
            existing.discard(name)
        validator = VALIDATORS.get(name)
        if name in existing:
            if validator:  # met à jour le validateur d'une collection existante
                db.command("collMod", name, validator={"$jsonSchema": validator},
                           validationLevel="strict", validationAction="error")
            continue
        try:
            opts = {}
            if validator:
                opts = dict(validator={"$jsonSchema": validator},
                            validationLevel="strict", validationAction="error")
            db.create_collection(name, **opts)
        except CollectionInvalid:
            pass


def create_indexes(db) -> list[str]:
    """Crée tous les index de l'étape 4. Idempotent (createIndex ne recrée pas un index identique)."""
    created = []
    for coll, keys, opts, _features in INDEXES:
        created.append(db[coll].create_index(keys, **opts))
    return created


def drop_secondary_indexes(db) -> None:
    for name in COLLECTIONS:
        if name in db.list_collection_names():
            db[name].drop_indexes()  # conserve l'index _id
