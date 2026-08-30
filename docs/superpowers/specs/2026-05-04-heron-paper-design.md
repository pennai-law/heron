# Heron Paper Design Spec
**Date:** 2026-05-04  
**Project:** Academic paper on Heron, the course-bounded AI teaching assistant  
**Venue:** SSRN + *Journal of Legal Education*–style legal-academic publication  
**Target length:** 8,000–10,000 words + appendices  
**Author:** Polk Wagner  
**Status:** Design approved; ready for writing-plan phase

---

## 1. Paper Framing & Arc

### Title
*Heron in the Classroom: A Faculty-Built AI Teaching Assistant for Legal Education*

### Central Argument
General-purpose AI tools are already in students' hands and are being used quietly for course work they were never designed to support. The question is no longer whether AI belongs in the law school classroom but what kind of AI does. This paper describes one answer: Heron, a course-bounded, citation-first AI teaching assistant deployed in a Penn Carey Law Intellectual Property course in spring 2026.

Two arguments run through the paper. First, course-bounded retrieval-augmented generation, paired with a strict cite-or-refuse rule, is a pedagogically defensible model for AI in legal education in a way that general chatbots are not. Second, individual faculty members can now build and run such tools themselves, without engineering teams, on a faculty-affordable budget.

The paper sketches the design philosophy, walks through what it actually took to build, presents one semester's worth of usage data and student-survey results, and ends with a replication path for any faculty member who wants one.

---

## 2. Five-Section Structure

| § | Title | Words | Core Purpose |
|---|---|---|---|
| 1 | The Problem with General-Purpose AI in the Classroom | ~1,200 | Frames the stakes: students *are* using AI for legal reading and outlining; general AI is the wrong tool for it; the question is what to put in its place. Includes brief related-work survey. |
| 2 | Heron's Design Philosophy: Course-Bounded, Cite-or-Refuse | ~2,000 | The normative core. Six design principles, why each matters pedagogically, how each is implemented. Includes architecture figure and sample exchange. |
| 3 | Building It Without an Engineering Team | ~1,800 | The honest build story: stack, AI-assisted development, what stays hard, time and money, skills you actually need. Addresses the faculty-replication question. |
| 4 | One Semester In: What Students Actually Did | ~2,000 | Empirical: usage analytics + post-exam student survey. Tests the §2 claims and reveals surprises. Includes query-topic-distribution figure and temporal-pattern analysis if warranted. |
| 5 | A Replication Path for Any Faculty Member | ~1,000 | Concrete steps; common adaptations across disciplines; the hard parts (institutional/IT/privacy). |

### Section-by-Section Outline

#### §1. The Problem with General-Purpose AI in the Classroom (~1,200 words)

**Argument:**  
General-purpose AI is already in our students' hands and being used quietly for course work it was never built for. The realistic question isn't whether to allow AI; it's what to put in front of students before they default to ChatGPT for their reading and outlining.

**Beats:**
- Open with empirical reality: students use generalist chatbots for case summaries, outlining, exam prep. Cite recent law-student AI-use surveys. [VERIFY: pull 2025-2026 survey numbers on law-student AI adoption]
- Three failure modes when general AI is used for legal reading:
  - Hallucinated cases, holdings, and citations (generalist models operate at scale; law operates at citation-precision)
  - Ungrounded synthesis that bypasses the assigned materials (defeats the reading discipline)
  - Erosion of the reading practice that casebook and Socratic methods depend on
- The wrong frames: "ban it" (futile), "ignore it" (negligent), "let students sort it out" (reckless)
- The right frame: build something better, course-bounded, that students would *prefer* over the generalist alternative because it's actually designed for their work

**Related-work passage (~300–400 words):**  
Brief, law-pedagogy-focused survey of prior course-bounded AI efforts:
- Khanmigo (Khan Academy, 2023–): GPT-4-based, K–12 and intro-college, education-bounded. The earliest highly visible "general AI but tutor-shaped" effort. [VERIFY: current status]
- CS50 Duck Debugger (Harvard, 2023–): Course-bounded chatbot for an undergrad CS course; well-documented; has run at scale. Note: CS-specific, not law pedagogy
- Cornell course chatbots: Cornell's AI-in-classroom pilots. [VERIFY: specific projects, authors, outcomes]
- Stanford CodeX work on AI in legal education: Roland Vogl, Megan Ma, recent work on generative AI in law. [VERIFY: specific papers and year]
- OpenAI Custom GPTs / "GPTs for class": the no-code populist alternative. Note where it falls short for legal pedagogy: no real corpus binding, no refusal discipline, no audit trail for citation verification
- Recent legal-ed-and-AI scholarship: AALS panels, *JLE* pieces from 2023–2026, *Yale JOLT* and *MIT Computational Law Review* notes. [VERIFY: pull 3-5 key citations]

Frame Heron as one entrant in this space, not a first-mover; the contribution is the *combination* (course-bounded + cite-or-refuse + faculty-built) not any single piece.

**Stays out:**  
- Longstanding debates about AI ethics in higher ed at large
- This section is narrowly about legal pedagogy and legal reading discipline

---

#### §2. Heron's Design Philosophy: Course-Bounded, Cite-or-Refuse (~2,000 words)

**Argument:**  
Six design principles together make a defensible model for course AI. Each is pedagogically motivated; each is implemented in Heron; each fails predictably when omitted.

**Six principles (each ~250–350 words):**

1. **Course-bounded corpus.** Only assigned readings, slides, and class transcripts — nothing from the open web.
   - Why: aligns the bot with the course's actual texts; eliminates the "but my professor said something different" arbitrage; enforces reading discipline
   - Implementation: Google Drive sync into a private vector store; corpus scoped to `provided_materials/` and class recordings only

2. **Cite-or-refuse.** Every doctrinal claim must be backed by a retrieved chunk above a similarity threshold; otherwise the bot refuses.
   - Why: makes hallucination structurally hard rather than asking the model to "be careful"; verifiability is non-negotiable in legal pedagogy
   - Implementation: threshold tuning, refusal templates, retrieval-then-generate flow

3. **Pinpoint citations.** Page numbers for readings, slide numbers for decks, timestamps for transcripts — not "see the casebook."
   - Why: verifiability is the whole point; vague citations are worse than none; allows spot-checking
   - Implementation: page/slide/timestamp metadata preserved through chunking; citations rendered in the answer

4. **Pedagogical alignment.** The bot's voice and the framing of "what counts as an answer" mirror how the course teaches.
   - Why: a bot that explains doctrine differently than the course teaches is teaching a different course; students need consistency
   - Implementation: `course_config.yaml` with persona settings, system prompt tuned to course voice and pedagogy, "Heron" persona

5. **Assessment integrity by design.** Hard cutoff before exams, no answering of graded questions, no end-runs around the design.
   - Why: structural integrity beats adversarial detection; supports honest assessment
   - Implementation: exam cutoff datetime in config; system-prompt rules forbidding answers to exam-adjacent questions

6. **Transparent failure.** When the bot doesn't know, it says so plainly — same confidence calibration as when it does know.
   - Why: students learn faster when uncertainty is visible; builds epistemic discipline
   - Implementation: refusal language templates, "low confidence" markers, no upbeat hedges when refusing

**Architecture figure:**  
Question in Slack → embedding → vector retrieval → cite-or-refuse decision → grounded answer with citations OR transparent refusal. One panel, ~quarter-page.

**Sample exchange:**  
Anonymized real Q&A showing (a) a pinpoint-citation answer exemplifying principles 1–4, and (b) a refusal exemplifying principle 6. Half-page.

**Stays out:**  
- Model-selection debates (covered in §3)
- Broader questions about AI's role in legal education (that's §1)

---

#### §3. Building It Without an Engineering Team (~1,800 words)

**Argument:**  
A faculty member can build, deploy, and run a tool like this without an engineering team. The cost-and-skill barrier has collapsed. This section makes that claim defensible and addresses the replication objection.

**Beats:**
- The stack at altitude: Slack (front-end), Pinecone (vector store), OpenAI embeddings, LiteLLM (model abstraction), Railway (deployment)
  - Why each was chosen
  - What the alternatives look like
  - Trade-offs (vendor lock-in, cost, ease of operation)

- AI-assisted development, plainly described:
  - What Claude Code wrote
  - What I directed it to write
  - What I wrote myself
  - The actual iterative workflow: change a prompt → redeploy → watch logs → adjust
  - Why this matters for the "faculty replicability" claim

- What stayed hard *despite* AI help:
  - Slack's Socket Mode reconnection bugs and debugging
  - Pinecone similarity-threshold tuning
  - Evaluating answer quality (no automated test suite for "is this a good explanation of work-for-hire?")
  - Privacy and data-handling decisions (what to log, how long to keep it, what to show students)

- Time and money (real numbers):
  - Ballpark hours per week during build (development/debug/operation during spring semester)
  - Monthly compute cost: Pinecone tier, OpenAI embeddings, LLM inference calls, Railway hosting
  - One-time licensing / vendor-setup overhead
  - How this scales if you run it over multiple semesters

- Skills a faculty member actually needs (not "coding"):
  - Comfort with markdown and configuration files
  - Understanding environment variables
  - Command-line navigation (no GUI required)
  - Reading error messages and searching Stack Overflow

- Where IT departments help and where they get in the way:
  - Help: single sign-on (Slack app), FERPA review, network policy questions, security audit
  - In the way: Slack app approval cycles, hosting policies that mandate server-class setup for what is a small Python process, data-residency rules that force particular cloud vendors

**Voices/Tone:**  
First-person throughout. Honest about what was hard; don't oversell the "AI wrote it" narrative. Acknowledge the luck of having access to advanced AI tools.

**Stays out:**  
- Detailed code listings (GitHub repo has those)
- Exhaustive technical deep-dives (those go in the repo README)

---

#### §4. One Semester In: What Students Actually Did (~2,000 words)

**Argument:**  
The empirical record from spring 2026 supports the §2 design philosophy in some places, complicates it in others, and reveals one or two surprises worth naming. Calibrated honesty here is what makes the rest of the paper credible.

**Beats:**
- Setup and rollout:
  - How Heron was introduced in the first lecture
  - Opt-in vs. default-on framing in the syllabus
  - How students learned about it (email announcement, Slack channel, class)

- Analytics — what the query log shows:
  - Total queries over the semester
  - Distribution by topic (patent, copyright, trademark, trade secret, right of publicity, IP theory, course logistics)
  - Temporal patterns: assignment-driven? class-driven? exam-driven? Last-minute exam prep? [Pending Railway data pull]
  - Refusal rate: how often did the bot refuse vs. answer?
  - Model selection over time: did students' preferences shift?
  - **Figure:** Query topic distribution (bar or pie chart)
  - **Optional figure:** Temporal pattern if statistically notable (queries per day, around assignment deadlines, before exams)

- Survey results (post-exam, anonymous):
  - Did Heron change how you engaged with the assigned readings? [Q6 data]
  - Did you verify the citations Heron gave? [Q4 data]
  - When you used Heron vs. general AI: what did you use each for? [Q10–11 data]
  - Did you trust Heron? When and why or why not? [Q8 data]
  - Did Heron go wrong? What happened? [Q9 data]
  - [Full survey instrument in §6 below]

- Failure modes observed in the wild:
  - Prompt-injection attempts in shared Slack channels
  - Students testing the exam-cutoff boundary
  - Students treating Heron as a search engine rather than a tutor
  - Any unexpected uses (e.g., students using it for other courses)

- What the data say about the §2 design philosophy:
  - Was the course-bounded corpus sufficient, or did students feel constrained?
  - Did the cite-or-refuse rule make sense to students, or was it frustrating?
  - Did the exam cutoff hold, and did students understand it?
  - Did the pin-point citations actually get used / verified?
  - Did students trust Heron's refusals?

- Limitations (measured, not defensive):
  - Small N (one class, one semester, one instructor)
  - Single-course single-discipline study (law, IP, particular cohort)
  - Self-selection bias (students who used Heron were self-selected; we don't know about non-users)
  - No comparison group or counterfactual (we can't say "it would have been X without Heron")

**Stays out:**  
- Sweeping claims about AI's effect on legal learning broadly (the data won't support them)
- Broader sociological claims about student behavior (that's a different study)

---

#### §5. A Replication Path for Any Faculty Member (~1,000 words)

**Argument:**  
Here's the concrete path, the decisions you'll have to make, and the things that will trip you up that aren't technical.

**Beats:**
- Concrete sequence:
  - Fork repo from GitHub
  - Setup wizard (environment variables, Slack app registration)
  - Create Pinecone index
  - Upload your course materials
  - Deploy to Railway
  - Detailed walkthrough in the repo README; this section points and previews key decisions

- Decisions you must make (non-technical):
  - What counts as your corpus (just readings? slides? transcripts? problem sets? previous semesters?)
  - Voice and persona (how should the bot sound in your course?)
  - Slash command name and help text
  - Which LLM model to use (cost-accuracy tradeoff)
  - Exam cutoff policy (when does the bot stop answering? Hard cutoff? Soft warning?)

- Cross-disciplinary adaptations (brief examples):
  - **STEM:** figures and equations in PDFs; where to set the similarity threshold; problem-set policy
  - **Humanities:** long-form readings; where "cite-or-refuse" fits awkwardly (secondary sources, interpretation)
  - **Graduate seminars:** much narrower corpus; different cutoff logic (no exam, maybe no cutoff at all)
  - **Large surveys:** different question about scale and infrastructure

- The non-technical hard parts (where faculty trip up):
  - Institutional approval and governance (IRB if you're publishing data, dean's office if you're asking students to use a third-party tool)
  - FERPA and privacy review (what data does Heron log? Can you use real student questions in a paper? What's the retention policy?)
  - IT department conversations (is Slack allowed? Is Pinecone allowed? Can you use OpenAI API?)
  - Student-data handling (Who has access? Is it encrypted? What happens when the semester ends?)
  - Syllabus and disclosure (what to tell students about how the bot works, when to use it, when not to)

- Closing:
  - This is one model. The implementation here is one example.
  - The principles (§2) travel to any course and any discipline.
  - Questions to ask: Does your course have a consistent assigned corpus? Are there verifiable truth-conditions in your domain? Do you want to protect reading discipline?

**Stays out:**  
- Anything that reads like a marketing pitch for a particular vendor
- Detailed sysadmin setup (that's in the repo README)

---

## 3. Supporting Materials

### Figures (3 total)

1. **Architecture flow** (§2)
   - Query in Slack → embedding → vector retrieval → similarity threshold check → cite-or-refuse decision → (A) grounded answer with pinpoint citations OR (B) transparent refusal
   - One panel, ~quarter-page
   - Labels: question, retrieval layer, LLM, output decision

2. **Sample exchange** (§2)
   - (A) Annotated real Q&A showing pinpoint citations and pedagogical alignment
   - (B) Example refusal with explanation
   - Half-page total
   - Anonymized; no PII

3. **Query topic distribution** (§4)
   - Bar or pie chart of queries by category: Patent / Copyright / Trademark / Trade Secret / Right of Publicity / IP Theory / Course Logistics
   - One small panel
   - Pending Railway analytics pull for actual numbers

**Optional fourth figure** (§4):  
If analytics reveal a sharp temporal pattern (e.g., spikes around assignments, pre-exam rush), a time-series of queries per day over the semester. Include assignment and exam dates for reference.

---

### Footnotes & Citation Conventions

**Legal sources:**  
Bluebook format (cases, statutes, law-review articles, court rules).

**Technical sources:**  
Bluebook "Internet Sources" rule with retrieval dates for blog posts, vendor docs, GitHub commits. Include commit SHA for code references to ensure stability over time.

**Survey and empirical data:**  
Appendix with full survey instrument; footnote to aggregate results if sharing raw numbers; no individual responses or identifiable data in the paper.

**AI/LLM sources:**  
[VERIFY: check recent *Yale JOLT*, *MIT Computational Law Review*, *SSRN* papers on legal AI for citation format guidance]

**Target footnote density:**  
60–90 footnotes for an 8–10k piece (lighter than flagship law review; appropriate for *JLE* practitioner piece).

---

### Related-Work Shortlist (for §1)

**To research and cite:**
- Khanmigo (Khan Academy): [VERIFY: official docs, Wired or EdSurge coverage, current capabilities]
- CS50 Duck Debugger (Harvard): [VERIFY: authors, GitHub, any published evaluations or papers]
- Cornell AI-in-classroom pilots: [VERIFY: specific courses, instructors, publicly available writeups]
- Stanford CodeX / Vogl & Ma work on generative AI in legal education: [VERIFY: specific papers, publication venues, dates]
- OpenAI GPTs for education / Custom GPTs: official docs and any case studies
- *JLE* and *Yale JOLT* pieces on AI in legal ed published 2023–2026: [VERIFY: pull 3–5 key pieces]
- AALS workshops / panels on AI and legal education, 2024–2026: [VERIFY: published proceedings or summaries if available]

---

### Survey Instrument

**Timing:** Send week of May 11, follow-up reminder May 18, close May 25 (one week after exam, before grades posted).

**Format:** Qualtrics or Google Forms, 5 minutes, anonymous, voluntary, sent via class Slack and class email list.

**IRB:** Faculty surveys of their own students for pedagogical-improvement purposes are typically IRB-exempt at Penn, but **confirm with Penn IRB office before sending**. If you will publish quotes or open-text responses, consent language must reflect that.

---

**SURVEY TEXT: "Heron Student Experience Survey, Spring 2026"**

> *This 5-minute survey asks how you used Heron, the course AI assistant, this semester. Your responses are anonymous and have no effect on your grade, which has already been submitted. Results may be used in academic writing about course AI tools; we will not publish anything that could identify you. Your participation is voluntary.*

**Q0. Year in law school** *(single select)*  
1L / 2L / 3L / LLM / Other

**Part 1 — How you used Heron**

**Q1. How often did you use Heron during the semester?** *(single select)*  
Never / Once or twice / A few times / About weekly / Multiple times per week / Daily during peak weeks

**Q2. When did you typically use Heron?** *(multi-select)*  
Before class to prep / After class to clarify / While working on the class problems / During the assigned reading / Studying for the exam / Other (text)

**Q3. What did you use Heron for most often?** *(multi-select)*  
Clarifying assigned readings / Understanding doctrine generally / Working through hypotheticals / Course logistics or syllabus questions / Practice exam questions / Other (text)

**Part 2 — Citations and refusals**

**Q4. When Heron gave you a citation (e.g., "IPNTA p. 532"), did you go look up the source?** *(single select)*  
Always / Often / Sometimes / Rarely / Never / I don't recall noticing the citations

**Q5. When Heron refused to answer because it couldn't find support in the readings, what did you typically do?** *(multi-select)*  
Looked it up myself in the readings / Asked in class or office hours / Reworded my question and asked Heron again / Asked ChatGPT or another general AI / Gave up on the question / Other (text)

**Part 3 — Reading**

**Q6. How did Heron affect the way you engaged with the assigned readings?** *(single select)*  
Read less because Heron could explain things / Read about the same as I would have / Read more carefully because I wanted to verify Heron / Read more overall because Heron made readings more approachable / Don't know

**Q7. Did you ever use Heron *instead of* doing the assigned readings?** *(single select)*  
Yes, regularly / Sometimes / Rarely / Never

**Part 4 — Trust and accuracy**

**Q8. When Heron gave you a substantive answer, how often did you trust it without verifying?** *(single select)*  
Almost always / Often / Sometimes / Rarely / Never

**Q9. Did you ever notice Heron giving an answer that was wrong, misleading, or off-topic? If yes, briefly describe (no need to be precise — just what you remember).** *(open text, optional)*

**Part 5 — Comparison to general AI**

**Q10. Did you also use general AI tools (ChatGPT, Claude, Gemini, etc.) for this course?** *(single select)*  
Yes, regularly / Sometimes / Rarely / Never

**Q11. If yes, briefly: when did you reach for Heron, and when did you reach for a general AI?** *(open text, optional)*

**Part 6 — Open**

**Q12. Anything else you want me to know about your experience with Heron — what worked, what didn't, what you wish it did?** *(open text, optional)*

---

## 4. Key Decisions & Rationale

| Decision | Choice | Rationale |
|---|---|---|
| **Venue** | SSRN + *Journal of Legal Education* | Reaches law faculty while remaining open-access; SSRN gives immediate reach; *JLE* is the peer-reviewed home for practitioner pieces |
| **Length** | 8–10k words | Fits *JLE* format; long enough for nuance, short enough to hold reader attention |
| **Audience** | Law faculty + cross-disciplinary faculty doing AI-in-teaching | Framed as a legal-pedagogy piece but lessons are portable |
| **Central claim** | Design philosophy (§2) + practical replicability (§3) + empirical support (§4) | Avoids pure how-to; anchors in pedagogy |
| **Meta-narrative** | Footnoted, not centered | §3 gives credit to AI-assisted development; doesn't overshadow the pedagogy argument |
| **Empirical section** | Post-exam survey + analytics, honest limitations | Real data > speculation; honesty about N and generalizability |
| **Title choice** | "Heron in the Classroom: A Faculty-Built AI…" | Narrative, warm, signals the replicability claim in the subtitle |
| **Related work** | Brief ~300–word passage in §1 | Orients reader to the landscape; not exhaustive, not a literature review |

---

## 5. Open Questions & Dependencies

| Item | Owner | Status | Impact |
|---|---|---|---|
| Railway analytics data pull | Polk | Pending | Needed for §4; shapes temporal-pattern analysis and two figures |
| Student survey | Polk | Pending execution (instrument ready) | Needed for §4; survey window May 11–25 |
| IRB confirmation | Polk | Pending | IRB exemption likely but must confirm before survey send; affects consent language |
| Citation research / VERIFY tags | Claude | To do during draft | ~15–20 citations to verify (Stanford CodeX, Cornell pilots, recent *JLE* and *JOLT* pieces) |
| Paper draft | Claude | After writing-plan phase | ~6–8 weeks from start, depending on iteration |

---

## 6. Success Criteria

- [ ] Title, abstract, and arc resonate with Polk's voice and the paper's intended scope
- [ ] Five sections are structurally sound and free of redundancy
- [ ] Related-work passage orients reader without becoming a lit-review digression
- [ ] Survey instrument is clear, incentive-compatible (students will answer honestly), and captures the data needed for §4
- [ ] All VERIFY tags are resolved before final submission
- [ ] Paper lands in *JLE*-appropriate format and tone (footnoted, practitioner-voiced, pedagogically grounded)
- [ ] Figures are simple, clear, and add genuine information
- [ ] Empirical section is honest about limitations and doesn't oversell the findings
- [ ] Replication path (§5) is actionable for a non-technical faculty member

---

## 7. Next Steps

1. **You review this spec** — changes needed before we move to writing plan?
2. **Invoke writing-plans skill** — detailed section-by-section writing breakdown, citation research plan, draft timeline
3. **Execute the plan** — draft §1–5 in parallel or sequence, research citations, pull Railway data, run survey
4. **Revision loop** — Polk's review → edit → submit to venue

