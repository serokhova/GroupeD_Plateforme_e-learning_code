"use strict";
/* Front-end sans dépendance. Tout texte venant de l'API passe par textContent (pas d'innerHTML). */

const LEVELS = ["6e", "5e", "4e", "3e", "2nde", "1re", "Tle"];
const $ = (id) => document.getElementById(id);
const view = $("view");

// ------------------------------------------------------------------ outils
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === false || v == null) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(Infinity).filter((k) => k != null && k !== false));
  return el;
}
const link = (href, text, cls) => h("a", { href, class: cls }, text);
const plural = (n, word) => `${n} ${word}${n > 1 ? "s" : ""}`;
const pct = (n) => `${String(n).replace(".", ",")} %`;
const day = (iso) => new Date(iso).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" });
const TYPES = { text: "Texte", video: "Vidéo", pdf: "PDF", exercise: "Exercice" };

/* Markdown minimal des leçons : titres « ## », listes « - », paragraphes. */
function markdown(src) {
  const out = [];
  for (const line of src.split("\n").map((x) => x.trim()).filter(Boolean)) {
    if (line.startsWith("## ")) out.push(h("h2", {}, line.slice(3)));
    else if (line.startsWith("- ")) {
      if (out.at(-1)?.tagName !== "UL") out.push(h("ul"));
      out.at(-1).append(h("li", {}, line.slice(2)));
    } else out.push(h("p", {}, line));
  }
  return out;
}

let toastTimer;
function toast(text, err = false) {
  $("toast").textContent = text;
  $("toast").className = err ? "on err" : "on";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => ($("toast").className = ""), 4500);
}

function ask(text, action) {
  $("confirm-text").textContent = text;
  $("confirm-yes").textContent = action;
  const dlg = $("confirm");
  return new Promise((resolve) => {
    dlg.returnValue = "";
    $("confirm-yes").onclick = () => dlg.close("yes");
    $("confirm-no").onclick = () => dlg.close("");
    dlg.onclose = () => resolve(dlg.returnValue === "yes");
    dlg.showModal();
  });
}

/* Appel de l'API ; `feature` est l'identifiant F1 à F10 affiché dans le journal. */
let calls = 0;
async function api(feature, method, path, body) {
  const t0 = performance.now();
  let res, data;
  try {
    res = await fetch(path, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body && JSON.stringify(body),
    });
  } catch {
    throw new Error("Le serveur ne répond pas. Vérifiez que l'API est lancée.");
  }
  $("log").prepend(h("li", {}, h("b", {}, feature || "–"), h("span", {}, method), h("code", {}, path),
    h("span", { class: res.ok ? "ok" : "ko" }, res.status), h("span", {}, `${Math.round(performance.now() - t0)} ms`)));
  while ($("log").children.length > 100) $("log").lastChild.remove();
  $("log-count").textContent = ++calls;
  try { data = await res.json(); } catch { data = {}; }
  if (!res.ok) throw new Error(data.error || `Erreur du serveur (${res.status})`);
  return data;
}

/* Exécute une action en bloquant le bouton ; affiche l'erreur éventuelle. */
async function act(btn, fn) {
  btn.disabled = true;
  try { await fn(); } catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
}

// ------------------------------------------------------------------ session
let me = null;
try { me = JSON.parse(sessionStorage.getItem("me")); } catch { /* session illisible : on repart de zéro */ }
function login(user) {
  me = user;
  sessionStorage.setItem("me", JSON.stringify(user));
  go(user.role === "student" ? "#/cours" : `#/classes/${user.courseId}`);
}
function logout() {
  me = null;
  sessionStorage.removeItem("me");
  go("#/");
}
function go(hash) {
  if (location.hash === hash) render(); else location.hash = hash;
}

function header(active) {
  const tabs = !me ? [] : me.role === "student"
    ? [["#/cours", "Mes cours"], ["#/catalogue", "Catalogue"]] : [["#/classes", "Résultats des classes"]];
  $("nav").replaceChildren(...tabs.map(([href, t]) =>
    h("a", { href, "aria-current": href === active ? "page" : null }, t)));
  $("account").replaceChildren(...(me
    ? [h("span", {}, me.name), h("button", { onclick: logout }, "Changer de compte")] : []));
}

// ------------------------------------------------------------------ accueil
async function home() {
  header();
  const level = h("select", {}, LEVELS.map((l) => h("option", { value: l, selected: l === "3e" }, l)));
  const students = h("select"), profs = h("select");
  const goS = h("button", { class: "btn main" }, "Entrer comme élève");
  const goP = h("button", { class: "btn main" }, "Entrer comme professeur");
  let n = 0;
  async function load() {
    const turn = ++n;
    goS.disabled = goP.disabled = true;
    try {
      const [s, p] = await Promise.all([
        api("", "GET", `/api/ui/students?level=${level.value}`),
        api("", "GET", `/api/ui/professors?level=${level.value}`)]);
      if (turn !== n) return;
      students.replaceChildren(...s.map((x) => h("option", { value: x._id }, `${x.firstName} ${x.lastName}`)));
      profs.replaceChildren(...p.map((t) =>
        h("option", { value: t.professorId, "data-name": t.professorName, "data-course": t.courseId }, `${t.professorName}, ${t.courseTitle}`)));
      goS.disabled = !s.length;
      goP.disabled = !p.length;
      if (!s.length) toast("La base est vide : lancez d'abord python -m scripts.seed", true);
    } catch (e) { toast(e.message, true); }
  }
  level.addEventListener("change", load);
  goS.onclick = () => login({ role: "student", id: students.value, level: level.value,
                              name: students.selectedOptions[0].textContent });
  goP.onclick = () => {
    const { name, course } = profs.selectedOptions[0].dataset;
    login({ role: "prof", id: profs.value, name, courseId: course });
  };
  load();
  return [
    h("div", {}, h("h1", {}, "Choisissez un compte"),
      h("p", { class: "soft" }, "Il n'y a pas de mot de passe : l'authentification est hors du périmètre du projet.")),
    h("div", { class: "row" }, h("label", { class: "field" }, "Niveau", level)),
    h("div", { class: "entry" },
      h("section", { class: "panel" }, h("h2", {}, "Élève"),
        h("p", {}, "Suivre ses cours, passer les quiz, choisir ses options."),
        h("label", { class: "field" }, "Compte", students), goS),
      h("section", { class: "panel" }, h("h2", {}, "Professeur"),
        h("p", {}, "Consulter les résultats de ses classes."),
        h("label", { class: "field" }, "Compte", profs), goP)),
  ];
}

// ------------------------------------------------------------------ élève : cours et catalogue
const progress = (v) => h("div", { class: "prog" },
  h("div", { class: `bar${v === 100 ? " full" : ""}` }, barFill(v)), h("span", {}, pct(v)));
function barFill(v) { const i = h("i"); i.style.width = `${v}%`; return i; }
const profNames = (c) => c.professors.map((p) => p.name).join(", ");
const enrollment = (st, id) => st.enrollments.find((e) => e.courseId === id);

async function myCourses() {
  header("#/cours");
  const [st, courses] = await Promise.all([
    api("", "GET", `/api/ui/students/${me.id}`), api("F2", "GET", `/api/courses?level=${me.level}`)]);
  const mine = courses.filter((c) => enrollment(st, c._id));
  const block = (title, rows) => rows.length > 0 && h("section", {}, h("h2", {}, title), h("br"),
    h("ul", { class: "list" }, rows.map((c) => {
      const e = enrollment(st, c._id);
      return h("li", {},
        h("div", {}, link(`#/cours/${c._id}`, c.subject, "title"), h("div", { class: "soft small" }, profNames(c))),
        progress(e.progressPercent),
        h("div", { class: "act" }, e.lastLessonId && e.progressPercent < 100
          ? link(`#/lecon/${c._id}/${e.lastLessonId}`, "Reprendre", "btn")
          : link(`#/cours/${c._id}`, "Ouvrir", "btn")));
    })));
  return [
    h("div", {}, h("h1", {}, "Mes cours"), h("p", { class: "soft" }, `Classe ${st.className}`)),
    block("Cours obligatoires", mine.filter((c) => !c.isOptional)),
    block("Mes options", mine.filter((c) => c.isOptional)),
    h("p", {}, link("#/catalogue", "Choisir une option dans le catalogue", "btn main")),
  ];
}

async function enroll(c) {
  await api("F1", "POST", `/api/students/${me.id}/enrollments`, { courseId: c._id });
  toast(`Inscription à « ${c.title} » enregistrée`);
  render();
}
async function unenroll(c) {
  if (!(await ask(`Se désinscrire de « ${c.title} » ? Votre progression et vos tentatives de quiz sur ce cours seront supprimées.`,
    "Se désinscrire"))) return;
  const r = await api("F10", "DELETE", `/api/students/${me.id}/enrollments/${c._id}`);
  toast(`Désinscription enregistrée, ${plural(r.deletedAttempts, "tentative")} supprimée${r.deletedAttempts > 1 ? "s" : ""}`);
  render();
}
const enrollBtn = (c) => h("button", { class: "btn main", onclick: (e) => act(e.target, () => enroll(c)) }, "S'inscrire");
const unenrollBtn = (c) => h("button", { class: "btn danger", onclick: (e) => act(e.target, () => unenroll(c)) }, "Se désinscrire");

const filters = { optional: "", subject: "" };
async function catalog() {
  header("#/catalogue");
  const q = new URLSearchParams({ level: me.level });
  if (filters.optional) q.set("optional", filters.optional);
  if (filters.subject) q.set("subject", filters.subject);
  const filtered = filters.optional || filters.subject;
  const [st, rows, all] = await Promise.all([
    api("", "GET", `/api/ui/students/${me.id}`),
    api("F2", "GET", `/api/courses?${q}`),
    filtered ? api("F2", "GET", `/api/courses?level=${me.level}`) : null]);
  const subjects = (all || rows).map((c) => c.subject).sort((a, b) => a.localeCompare(b, "fr"));
  const pick = (key, label, opts) => h("label", { class: "field" }, label,
    h("select", { onchange: (e) => { filters[key] = e.target.value; render(); } },
      opts.map(([v, t]) => h("option", { value: v, selected: v === filters[key] }, t))));
  return [
    h("div", {}, h("h1", {}, `Catalogue ${me.level}`), h("p", { class: "soft" }, `${rows.length} cours`)),
    h("div", { class: "row" },
      pick("optional", "Type", [["", "Tous"], ["false", "Obligatoires"], ["true", "Options"]]),
      pick("subject", "Matière", [["", "Toutes"], ...subjects.map((s) => [s, s])])),
    rows.length ? h("ul", { class: "list" }, rows.map((c) => {
      const e = enrollment(st, c._id);
      return h("li", {},
        h("div", {}, link(`#/cours/${c._id}`, c.subject, "title"),
          h("div", { class: "soft small" }, `${profNames(c)}, ${plural(c.lessonCount, "leçon")}`)),
        h("div", {}, c.isOptional ? "Option" : "Obligatoire", c.hasCertificate && " avec certificat"),
        h("div", { class: "act" }, !c.isOptional ? h("span", { class: "soft" }, "Inscrit d'office")
          : e ? unenrollBtn(c) : enrollBtn(c)));
    })) : h("p", { class: "note" }, "Aucun cours ne correspond à ces filtres."),
  ];
}

// ------------------------------------------------------------------ F3 : page d'un cours
async function coursePage(id) {
  header();
  const c = await api("F3", "GET", `/api/courses/${id}?studentId=${me.id}`);
  const p = c.progress;
  const best = Object.fromEntries((p?.quizResults || []).map((r) => [r.quizId, r]));
  const text = h("textarea", { id: "avis", minlength: 3, maxlength: 1000, required: true });
  const send = h("button", { class: "btn" }, "Publier");
  const form = h("form", { onsubmit: (ev) => {
    ev.preventDefault();
    act(send, async () => {
      await api("F9", "POST", `/api/courses/${id}/comments`, { studentId: me.id, text: text.value });
      toast("Commentaire publié");
      render();
    });
  } }, h("label", { class: "field", for: "avis" }, "Votre avis sur ce cours"), text, h("div", {}, send));

  return [
    h("div", { class: "row between" },
      h("div", {}, h("h1", {}, c.title),
        h("p", { class: "soft" }, `${profNames(c)}. ${c.isOptional ? "Option" : "Cours obligatoire"}${
          c.hasCertificate ? `, certificat à partir de ${c.passingScore} % de moyenne aux quiz` : ""}`),
        h("p", { class: "about" }, c.description)),
      c.isOptional && (p ? unenrollBtn(c) : enrollBtn(c))),
    p ? progress(p.progressPercent) : h("p", { class: "note" }, "Vous n'êtes pas inscrit à ce cours. Inscrivez-vous pour suivre les leçons et passer les quiz."),
    h("div", { class: "course" },
      h("div", {}, c.modules.map((m) => {
        const r = best[m.quizId];
        return h("section", { class: "module" }, h("h2", {}, `${m.position}. ${m.title}`), h("ol", {},
          m.lessons.map((l) => h("li", {},
            h("span", { class: "tick", "aria-label": l.completed ? "terminée" : null }, l.completed ? "✓" : ""),
            p ? link(`#/lecon/${id}/${l.lessonId}`, l.title) : h("span", {}, l.title),
            h("span", { class: "soft small" }, `${TYPES[l.type]}, ${l.durationMin} min`))),
          h("li", { class: "quiz" },
            h("span", { class: "tick" }, r?.passed ? "✓" : ""),
            p ? link(`#/quiz/${id}/${m.quizId}`, "Quiz du module") : h("span", {}, "Quiz du module"),
            h("span", { class: "small" }, r ? `Meilleur score ${pct(r.bestScore)}` : "Pas encore passé"))));
      })),
      h("aside", {},
        p && form,
        h("section", {}, h("h2", {}, "Derniers avis"),
          c.recentComments.length ? h("ul", { class: "comments" }, c.recentComments.map((k) =>
            h("li", {}, h("p", {}, k.text), h("p", { class: "soft small" }, `${k.authorName}, ${day(k.createdAt)}`))))
            : h("p", { class: "soft" }, "Aucun avis pour l'instant.")))),
  ];
}

// ------------------------------------------------------------------ F4 / F5 : leçon
async function lessonPage(cid, lid) {
  header();
  const [l, c] = await Promise.all([
    api("F4", "GET", `/api/lessons/${lid}`), api("F3", "GET", `/api/courses/${cid}?studentId=${me.id}`)]);
  const flat = c.modules.flatMap((m) => m.lessons.map((x) => ({ ...x, quizId: m.quizId })));
  const i = flat.findIndex((x) => x.lessonId === lid);
  const cur = flat[i], next = flat[i + 1];
  // dernière leçon du module : on enchaîne sur le quiz
  const after = !cur ? `#/cours/${cid}` : !next || next.quizId !== cur.quizId ? `#/quiz/${cid}/${cur.quizId}` : `#/lecon/${cid}/${next.lessonId}`;
  const afterText = after.startsWith("#/quiz") ? "Passer le quiz du module" : "Leçon suivante";
  const done = h("button", { class: "btn main", onclick: (e) => act(e.target, async () => {
    const r = await api("F5", "POST", `/api/students/${me.id}/courses/${cid}/lessons/${lid}/complete`);
    toast(`Leçon terminée, progression du cours : ${pct(r.progressPercent)}`);
    go(after);
  }) }, "Marquer comme terminée");
  const actions = () => h("div", { class: "row" },
    cur?.completed ? h("span", { class: "ok" }, "✓ Leçon terminée") : c.progress && done,
    cur && link(after, afterText, "btn"));
  return [
    h("p", {}, link(`#/cours/${cid}`, c.title)),
    h("article", { class: "sheet" },
      h("div", {}, h("h1", {}, l.title), h("p", { class: "soft" }, `${TYPES[l.type]}, ${l.durationMin} min`)),
      l.resources.map((r) => h("p", { class: "note" },
        `${TYPES[r.kind] || r.kind} de la leçon, ${(r.sizeKb / 1000).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} Mo. Le jeu de démonstration ne contient pas le fichier.`)),
      h("div", { class: "text" }, markdown(l.content.body)),
      actions()),
  ];
}

// ------------------------------------------------------------------ F6 / F7 : quiz
async function quizPage(cid, qid) {
  header();
  const [q, c] = await Promise.all([
    api("F6", "GET", `/api/quizzes/${qid}`), api("F3", "GET", `/api/courses/${cid}?studentId=${me.id}`)]);
  const prev = c.progress?.quizResults.find((r) => r.quizId === qid);
  const left = q.maxAttempts - (prev?.attempts || 0);
  const back = h("p", {}, link(`#/cours/${cid}`, c.title));
  const title = h("div", {}, h("h1", {}, q.title),
    h("p", { class: "soft" }, `${plural(q.questions.length, "question")}, durée conseillée ${q.timeLimitMin} min, réussi à partir de ${q.passingScore} %.`),
    prev && h("p", {}, `Meilleur score : ${pct(prev.bestScore)}.`));
  if (!c.progress || left <= 0) {
    return [back, h("div", { class: "sheet" }, title, h("p", { class: "note" }, c.progress
      ? `Vous avez utilisé vos ${q.maxAttempts} tentatives.` : "Inscrivez-vous au cours pour passer ce quiz."))];
  }
  const fields = q.questions.map((qu, i) => h("fieldset", { class: "q" },
    h("legend", {}, `${i + 1}. ${qu.text}`),
    qu.type === "multiple" && h("p", { class: "soft small" }, "Plusieurs réponses possibles"),
    qu.type === "numeric"
      ? h("label", {}, h("input", { type: "number", step: "any", name: `q${qu.questionId}` }), qu.unit ? ` ${qu.unit}` : "")
      : qu.choices.map((ch, k) => h("label", {},
        h("input", { type: qu.type === "multiple" ? "checkbox" : "radio", name: `q${qu.questionId}`, value: k }), ch.label))));
  const warn = h("p", { class: "note", role: "alert", hidden: true });
  const send = h("button", { class: "btn main" }, "Envoyer mes réponses");
  let sure = false;
  const form = h("form", { class: "sheet", onsubmit: (ev) => {
    ev.preventDefault();
    const answers = q.questions.map((qu, i) => {
      if (qu.type === "numeric") {
        const raw = fields[i].querySelector("input").value.trim();
        return { questionId: qu.questionId, value: raw === "" ? null : Number(raw) };
      }
      return { questionId: qu.questionId,
        selected: [...fields[i].querySelectorAll("input:checked")].map((x) => +x.value) };
    });
    const empty = answers.filter((a) => ("value" in a ? a.value === null : !a.selected.length)).length;
    if (empty && !sure) {
      sure = true;
      warn.hidden = false;
      warn.textContent = `${plural(empty, "question")} sans réponse. Elles compteront comme fausses si vous envoyez maintenant.`;
      send.textContent = "Envoyer quand même";
      return;
    }
    act(send, async () => {
      const r = await api("F7", "POST", `/api/quizzes/${qid}/attempts`, { studentId: me.id, answers });
      result(r, left - 1);
    });
  } }, title, h("p", {}, `${plural(left, "tentative")} restante${left > 1 ? "s" : ""}.`), fields, warn, h("div", {}, send));
  const resetWarn = () => { sure = false; warn.hidden = true; send.textContent = "Envoyer mes réponses"; };
  form.addEventListener("change", resetWarn);
  form.addEventListener("input", resetWarn);

  function result(r, remaining) {
    r.details.forEach((d, i) => {
      fields[i].disabled = true;
      fields[i].querySelector("legend").prepend(h("span", { class: `mark ${d.correct ? "ok" : "ko"}`, "aria-label": d.correct ? "juste" : "faux" }, d.correct ? "✓" : "✗"));
      if (!d.correct && d.explanation) fields[i].append(h("p", { class: "ko small" }, d.explanation));
    });
    form.replaceChildren(
      h("div", {}, h("h1", {}, q.title)),
      h("div", {}, h("p", { class: `score ${r.passed ? "ok" : "ko"}` }, `${r.score}/${r.maxScore}`),
        h("p", {}, `${r.passed ? "Quiz réussi" : "Quiz non réussi"}, ${pct(r.scorePercent)}. Meilleur score : ${pct(r.bestScore)}.`)),
      h("div", { class: "row" },
        remaining > 0 && h("button", { class: "btn main", type: "button", onclick: render },
          `Recommencer (${plural(remaining, "tentative")} restante${remaining > 1 ? "s" : ""})`),
        link(`#/cours/${cid}`, "Retour au cours", "btn")),
      ...fields);
    scrollTo(0, 0);
  }
  return [back, form];
}

// ------------------------------------------------------------------ F8 : professeur
async function dashboard(cid) {
  header("#/classes");
  const courses = await api("", "GET", `/api/ui/professors/${me.id}/courses`);
  if (!courses.length) return [h("h1", {}, "Résultats des classes"), h("p", { class: "note" }, "Ce professeur n'a aucune classe.")];
  cid = cid || courses[0].courseId;
  const d = await api("F8", "GET", `/api/professors/${me.id}/courses/${cid}/dashboard`);
  const byNum = (a, b) => a.localeCompare(b, "fr", { numeric: true });
  // l'API trie par classe puis par position du module : la classe la plus avancée donne l'ordre
  const byClass = d.classes.map((k) => d.quizStats.filter((s) => s.className === k).map((s) => s.module));
  const modules = [...new Set(byClass.sort((a, b) => b.length - a.length).flat())];
  const cell = Object.fromEntries(d.quizStats.map((s) => [`${s.className}|${s.module}`, s]));
  const tone = (v) => (v < 60 ? "c0" : v < 70 ? "c1" : v < 80 ? "c2" : "c3");
  const ids = d.certificateEligible.map((e) => e.studentId).slice(0, 200);
  const names = ids.length ? await api("", "GET", `/api/ui/students/names?ids=${ids.join(",")}`) : {};
  return [
    h("div", { class: "row between" },
      h("div", {}, h("h1", {}, "Résultats des classes"),
        h("p", { class: "soft" }, `${d.course}, ${plural(d.classes.length, "classe")}`)),
      h("label", { class: "field" }, "Cours", h("select", { onchange: (e) => go(`#/classes/${e.target.value}`) },
        courses.map((c) => h("option", { value: c.courseId, selected: c.courseId === cid }, c.title))))),
    h("section", {}, h("h2", {}, "Moyenne des meilleurs scores par quiz"),
      h("p", { class: "soft small" }, "Sous chaque moyenne : part des élèves ayant réussi, puis nombre d'élèves ayant passé le quiz."),
      h("br"),
      modules.length ? h("div", { class: "scroll", tabindex: 0, role: "region", "aria-label": "Résultats par classe et par module" }, h("table", {},
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Classe"), modules.map((m) => h("th", { scope: "col" }, m)))),
        h("tbody", {}, [...d.classes].sort(byNum).map((k) => h("tr", {}, h("th", { scope: "row" }, k),
          modules.map((m) => {
            const s = cell[`${k}|${m}`];
            return s ? h("td", { class: tone(s.avgBestScore) }, h("b", {}, pct(s.avgBestScore)),
              h("small", {}, `${pct(s.passRate)} de réussite, ${s.students} él.`)) : h("td", { class: "soft" }, "–");
          }))))))
        : h("p", { class: "note" }, "Aucun quiz n'a encore été passé dans ces classes."),
      h("p", { class: "row small soft" }, [["c0", "moins de 60 %"], ["c1", "60 à 70 %"], ["c2", "70 à 80 %"], ["c3", "80 % et plus"]]
        .map(([k, t]) => h("span", {}, h("i", { class: `key ${k}` }), t)))),
    h("section", {}, h("h2", {}, "Élèves éligibles au certificat"),
      ids.length ? h("ul", { class: "names" }, d.certificateEligible.slice(0, 200).map((e) =>
        h("li", {}, `${names[e.studentId] || e.studentId}, ${pct(e.avgQuizScore)}`)))
        : h("p", { class: "soft" }, "Aucun élève pour ce cours. Seules certaines options délivrent un certificat.")),
  ];
}

// ------------------------------------------------------------------ routage
let turn = 0;
async function render() {
  const mine = ++turn;
  const [page, a, b] = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  let job;
  if (!me) job = home;
  else if (me.role === "prof") job = () => dashboard(page === "classes" ? a : undefined);
  else if (page === "cours" && a) job = () => coursePage(a);
  else if (page === "lecon" && b) job = () => lessonPage(a, b);
  else if (page === "quiz" && b) job = () => quizPage(a, b);
  else if (page === "catalogue") job = catalog;
  else job = myCourses;
  try {
    const nodes = await job();
    if (mine === turn) view.replaceChildren(...nodes.filter(Boolean));
  } catch (e) {
    if (mine !== turn) return;
    view.replaceChildren(h("p", { class: "note ko", role: "alert" }, e.message),
      h("div", { class: "row" }, h("button", { class: "btn", onclick: render }, "Réessayer"),
        me && h("button", { class: "btn", onclick: logout }, "Changer de compte")));
  }
}
addEventListener("hashchange", () => { scrollTo(0, 0); render().then(() => view.focus({ preventScroll: true })); });
render();
