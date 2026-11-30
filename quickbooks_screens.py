"""Issue #128, step 6b: the owner's questions about a QuickBooks report, on screen (plan v7, step 6).

One question at a time, with its progress ("Question 2 of 5"), the original row and dollar amount, plain
words first and the codes in small print. Nothing is pre-selected. The owner can skip a question, say "Not
sure yet", go back, change any earlier answer, and see what's left. The report's own problems come first and
the money MargenX holds without asking is always shown with its amount.

What is asked and what an answer can change are decided by quickbooks_questions (step 6a); this screen only
shows them and passes the owner's choice on. Answers live in this browser session only, never on disk.

The upload page (pages/1_MargenX_Import.py) shows it for a recognised Profit and Loss Detail, with the results
(quickbooks_results, step 7) below it.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime, timezone

import streamlit as st

import marginx_ui as ui
import quickbooks_figures as qf
import quickbooks_pnl as qp
import quickbooks_questions as qq

DONE_NOTE = ("No questions left doesn't mean every figure is final. Money MargenX holds (listed below) and any "
             "problem in the report itself keep the figures they touch on \"Needs a check\", whatever the answers. "
             "Each figure shows its own status.")


def _md(value) -> str:
    """Text for any Streamlit call that reads Markdown: ui.md_text, and every "$" escaped. Streamlit reads the text
    between two "$" as a math formula, so "$5,500.00 so far ... $3,600.00" would show garbled (found in the browser
    in step 7)."""
    return ui.md_text(value).replace("$", "\\$")


@dataclasses.dataclass(frozen=True)
class _Entry:
    """One saved answer, as the owner gave it."""
    question: qq.Question
    choice: str
    shown: str  # in the owner's words, with the job's name for an outside job (the automated review of a2a7063)


@dataclasses.dataclass
class _State:
    """This report's answers in this session, and where the owner is."""
    answers: qf.OwnerAnswers
    name: str  # this screen and this report: every widget key starts with it (the automated review of ebeb09a)
    skipped: list[str] = dataclasses.field(default_factory=list)  # question keys, in the order skipped
    history: list[_Entry] = dataclasses.field(default_factory=list)  # saved answers, oldest first
    changing: int | None = None  # the history entry being changed, if any
    turn: int = 0  # changes every time a question is saved, so a fresh question never starts with a choice made
    message: str = ""  # what happened to the last answer, shown once
    # The open question the owner chose to answer from "What needs your attention" (Fix it): asked there, inside that
    # item, and not at the top, so it is never on the page twice. Only which question shows where changes.
    fixing: str | None = None
    fix_unskipped: bool = False  # the question being fixed was skipped before: Close puts it back on the skipped list
    # The line it was opened from is gone (another answer cleared it) while it is still open: asked at the top now,
    # first, so an open question is never hidden (the PR #154 review, finding 1).
    fix_top: bool = False


def _state(report: qp.ProfitAndLossDetail, key: str) -> _State:
    fingerprint = qf.report_fingerprint(report)
    name = f"{key}-{fingerprint}"  # another report, or another version of this one, starts afresh
    if name not in st.session_state:
        st.session_state[name] = _State(qf.OwnerAnswers(report=fingerprint), name)
    return st.session_state[name]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _id(question: qq.Question) -> str:
    """What the screen tracks a question by. The no-filter question is about one exact pair of reports, so its
    widgets, skips and saved answer belong to that pair: replacing only the second report asks afresh (the PR #143
    manual review, blocker)."""
    if question.kind == qq.NO_FILTER:
        return f"{question.key}@{question.pair}"
    if question.kind == qq.COVERAGE:
        return f"{question.key}@{question.file}"  # about one exact uploaded file (the PR #148 manual review)
    if question.kind == qq.JOB_COSTS:
        # About one exact file and one exact cost list: a changed list is a new question (the round-3 review).
        return f"{question.key}@{question.file}@{question.costs}"
    return question.key


def _label(question: qq.Question, value: str) -> str:
    return next((c.label for c in question.choices if c.value == value), value)


def _stored(entry: _Entry, answers: qf.OwnerAnswers) -> bool:
    """Whether the answer is still recorded at all (a later answer to another question can replace it)."""
    question = entry.question
    if question.kind == qq.JOBS:
        return answers.sub_customers_are_jobs is (entry.choice == "yes")
    if question.kind == qq.NO_FILTER:
        return answers.unfiltered_pair == question.pair
    if question.kind == qq.COVERAGE:
        return _coverage_answered(entry, answers)
    if question.kind == qq.JOB_COSTS:
        return _job_costs_answered(entry, answers)
    if question.kind == qq.ACCOUNT:
        stored = answers.accounts.get(question.account)
        return stored is not None and stored.use == entry.choice
    return _own_line_answer(entry, answers) is not None


def _job_costs_answered(entry: _Entry, answers: qf.OwnerAnswers) -> bool:
    """The job-costs answer is recorded exactly as this entry gave it: same choice, file and cost list."""
    given = answers.job_costs
    return (given is not None and given.choice == entry.choice and given.report == entry.question.report
            and given.file == entry.question.file and given.costs == entry.question.costs
            and given.statement in entry.question.statements)


def _coverage_answered(entry: _Entry, answers: qf.OwnerAnswers) -> bool:
    """The coverage answer is recorded exactly as this entry gave it: same choice, same words, same file."""
    given = answers.coverage
    return (given is not None and given.choice == entry.choice and given.statement == entry.question.statement
            and given.report == entry.question.report and given.file == entry.question.file)


def _own_line_answer(entry: _Entry, answers: qf.OwnerAnswers) -> qf.LineAnswer | None:
    """This entry's own line answer: the recorded one, or the owner's classification a job answer builds on."""
    stored = answers.lines.get(entry.question.row)
    if stored is None:
        return None
    if stored.asked == entry.question.key:
        return stored
    if stored.base is not None and stored.base.asked == entry.question.key:
        return stored.base
    return None


def _in_use(entry: _Entry, answers: qf.OwnerAnswers, result: qf.Figures, open_keys: set[str], cross_check,
            file: str = "") -> bool:
    """Whether a saved answer still counts. A later answer can make an earlier one not apply (sub-customers no
    longer jobs, a line answered as something else): it's then kept but shown apart, never counted as done (the
    automated review of a2a7063)."""
    question = entry.question
    if question.kind == qq.JOBS:
        return answers.sub_customers_are_jobs is (entry.choice == "yes")
    if question.kind == qq.NO_FILTER:
        # Counts only while that very pair is the one in use (the PR #143 manual review, warning).
        return (answers.unfiltered_pair == question.pair and _id(question) not in open_keys
                and cross_check is not None and getattr(cross_check, "usable", False)
                and cross_check.pair == question.pair)
    if question.kind == qq.COVERAGE:
        # Counts only for the workbook in use: another workbook's answer is never shown as in use or offered to
        # change (the PR #148 manual review, round 2, blocker 1).
        return _coverage_answered(entry, answers) and _id(question) not in open_keys and question.file == file
    if question.kind == qq.JOB_COSTS:
        # Counts only for the workbook and the cost list in use: the figures decide (Figures.job_costs).
        return (_job_costs_answered(entry, answers) and _id(question) not in open_keys and question.file == file
                and question.costs == result.cost_digest and result.job_costs == entry.choice)
    if question.kind == qq.ACCOUNT:
        stored = answers.accounts.get(question.account)
        return stored is not None and stored.use == entry.choice and _id(question) not in open_keys
    if _own_line_answer(entry, answers) is None:
        return False
    used = next((r.answer for r in result.resolutions if r.row == question.row), None)
    if used != answers.lines.get(question.row):
        return False
    return not question.key.startswith("job:") or entry.choice == qf.OVERHEAD or result.jobs_on


def _still_editable(entry: _Entry, cross_check, file: str = "", costs: str = "") -> bool:
    """Whether a saved answer the owner opened to change is still about the files in use. A no-filter answer is
    about one exact pair of reports: once that pair isn't the one in use, there's nothing left to change."""
    if entry.question.kind == qq.COVERAGE:
        return entry.question.file == file  # about one exact workbook
    if entry.question.kind == qq.JOB_COSTS:
        return entry.question.file == file and entry.question.costs == costs  # one workbook, one cost list
    if entry.question.kind != qq.NO_FILTER:
        return True
    return cross_check is not None and cross_check.pair == entry.question.pair


def question_screen(report: qp.ProfitAndLossDetail, cross_check=None, *, key: str = "qbo") -> qf.OwnerAnswers:
    """Show the open questions about this report and return the owner's answers so far (bound to the report)."""
    state = _state(report, key)
    # Sales the second report has and this file doesn't stay evidence for this file all session, even once the second
    # report is removed (the PR #148 manual review, round 2, blocker 2).
    state.answers = qf.record_contradiction(report, state.answers, cross_check)
    listing = qq.open_questions(report, state.answers, cross_check)
    result = qf.figures(report, state.answers, cross_check=cross_check)
    open_keys = {_id(q) for q in listing.questions}
    in_use = [i for i, e in enumerate(state.history)
              if _in_use(e, state.answers, result, open_keys, cross_check, report.file_digest)]

    for problem in listing.report_problems:
        st.error(_md(f"A problem in the report itself: {problem}"))
    for warning in listing.warnings:
        st.warning(_md(warning))
    if state.message:
        st.info(_md(state.message))
        state.message = ""

    if state.changing is not None and not _still_editable(state.history[state.changing], cross_check,
                                                          report.file_digest, result.cost_digest):
        # The owner was changing a no-filter answer for a pair of reports that is no longer the one in use (the
        # second report was replaced): that edit is dropped, so the old pair's question is never shown or saved as
        # if it were about these files (the PR #143 automated review of 8763ef2, carried to the switch-on PR).
        state.changing = None
        state.turn += 1
        state.message = ("The reports, or how MargenX counts your costs, changed while you were changing an answer, so "
                         "that change was dropped. The "
                         "questions shown now are about the files you uploaded.")
        st.info(_md(state.message))
        state.message = ""
    if state.fixing is not None and (state.fixing not in open_keys or state.fixing in state.skipped):
        state.fixing = None  # answered, skipped or gone: nothing to put back
        state.fix_unskipped = False
        state.fix_top = False
    elif state.fixing is not None and state.changing is not None:
        # An earlier answer is being changed while this one is still open: it goes back to its place in the flow,
        # skipped again if it was skipped before (the PR #154 round-3 review).
        _close_fix(state)
    fixing_question = next((q for q in listing.questions if _id(q) == state.fixing), None)
    if (fixing_question is not None and fixing_question.kind == qq.JOB_COSTS
            and any(q.kind != qq.JOB_COSTS for q in listing.questions)):
        # J1 is asked last: when an earlier question opens again (a report replaced, an answer changed), it goes back
        # to its own place at the end, never ahead of it (the PR #154 round-2 review, warning 1).
        _close_fix(state)
    if state.changing is not None:
        entry = state.history[state.changing]
        _ask(report, state, entry.question, cross_check, previous=entry.shown, in_use=in_use)
    else:
        waiting = [q for q in listing.questions if _id(q) not in state.skipped and _id(q) != state.fixing]
        if state.fixing is not None and state.fix_top:
            waiting = [q for q in listing.questions if _id(q) == state.fixing] + waiting  # first, at the top
        if not waiting and state.fixing is not None:
            st.info("You're answering a question below, in \"What needs your attention\".")
        elif waiting:
            # Progress counts what's answered too: answering can open new questions (jobs, entries), so the
            # total can grow, but the count never goes back to 1.
            done = len(in_use)
            _ask(report, state, waiting[0], cross_check, in_use=in_use,
                 progress=(done + listing.questions.index(waiting[0]) + 1, done + len(listing.questions)))
        elif listing.questions:
            st.info(f"You skipped {_plural(len(listing.questions), 'question')}. They stay on \"Needs a check\" "
                    "until you answer them.")
            if st.button("Go through the skipped questions", key=f"{state.name}-again-{state.turn}"):
                # Only the questions open now come back: a question skipped for another pair of reports stays
                # skipped, so it can't reappear for these files (the PR #143 manual review, warning).
                state.skipped = [k for k in state.skipped if k not in open_keys]
                state.turn += 1
                st.rerun()
        else:
            st.success("No questions left.")
            st.caption(DONE_NOTE)

    _review(state, listing, in_use)
    return state.answers


def question_id(question: qq.Question) -> str:
    """The id the screen tracks a question by (see _id)."""
    return _id(question)


def fixing(report: qp.ProfitAndLossDetail, key: str) -> str | None:
    """The question being answered from "What needs your attention", if any."""
    return _state(report, key).fixing


def _close_fix(state: _State) -> None:
    """The question being fixed goes back to its place in the flow; one that was skipped before is skipped again."""
    if state.fixing is not None and state.fix_unskipped and state.fixing not in state.skipped:
        state.skipped.append(state.fixing)  # closed without an answer: skipped again, as it was (PR #154, finding 3)
    state.fix_unskipped = False
    state.fix_top = False
    state.fixing = None


def fix(report: qp.ProfitAndLossDetail, key: str, question: qq.Question | None) -> None:
    """Fix it: ask this open question inside its attention item instead of at the top (None closes it). Nothing is
    answered or saved here."""
    state = _state(report, key)
    _close_fix(state)
    state.fixing = None if question is None else _id(question)
    if question is not None and _id(question) in state.skipped:
        # Asked now, so it can be answered here; it is skipped again if this is closed without an answer.
        state.skipped = [k for k in state.skipped if k != _id(question)]
        state.fix_unskipped = True


def fixing_in_a_line(report: qp.ProfitAndLossDetail, key: str) -> str | None:
    """The question being answered inside an attention line (not one moved back to the top)."""
    state = _state(report, key)
    return None if state.fix_top else state.fixing


def back_to_top(report: qp.ProfitAndLossDetail, key: str) -> None:
    """The line a question was opened from is gone while it is still open: ask it at the top, first."""
    state = _state(report, key)
    if state.fixing is not None:
        state.fix_top = True


def ask_here(report: qp.ProfitAndLossDetail, question: qq.Question, cross_check=None, *, key: str = "qbo") -> None:
    """The question being fixed, asked where this is called (inside its attention item): the same widgets, the same
    saving and the same checks as at the top (_ask, _save). Shown only while it is the one being fixed."""
    state = _state(report, key)
    if state.fixing == _id(question) and state.changing is None and not state.fix_top:
        _ask(report, state, question, cross_check)


def _ask(report: qp.ProfitAndLossDetail, state: _State, question: qq.Question, cross_check, *,
         previous: str | None = None, progress: tuple[int, int] | None = None, in_use: list[int] = ()) -> None:
    # Every widget belongs to this screen, this report and this turn: another report, or another screen on the
    # page, never inherits a choice or a typed name (the automated review of ebeb09a).
    widget = f"{state.name}-{_id(question)}-{state.turn}"
    if previous is None:
        number, total = progress or (question.number, question.total)
        st.markdown(f"**Question {number} of {total}**")
    else:
        st.markdown(f"**Changing an earlier answer.** You said: {_md(previous)}")
    st.subheader(_md(question.title))
    if question.row is not None:
        st.markdown(_md(f"Row {question.row} of the report"))
    for line in question.details:
        st.markdown(_md(line))
    if question.small_print:
        st.caption(_md(question.small_print))

    values = [c.value for c in question.choices]
    choice = st.radio("Your answer", values, index=None, format_func=lambda v: _md(_label(question, v)),
                      key=f"choice-{widget}")
    outside = None
    if choice == "outside job":
        outside = st.text_input("The job's name, as you call it", key=f"outside-{widget}")

    save, skip, back = st.columns(3)
    if save.button("Save answer", type="primary", disabled=choice is None, key=f"save-{widget}"):
        _save(report, state, question, choice, outside, cross_check)
        st.rerun()
    if previous is None:
        if skip.button("Skip for now", key=f"skip-{widget}"):
            state.skipped.append(_id(question))
            state.turn += 1
            st.rerun()
        if in_use and back.button("Back", key=f"back-{widget}"):
            state.changing = in_use[-1]
            state.turn += 1
            st.rerun()
    elif skip.button("Keep my answer", key=f"keep-{widget}"):
        state.changing = None
        state.turn += 1
        st.rerun()


def _save(report: qp.ProfitAndLossDetail, state: _State, question: qq.Question, choice: str, outside: str | None,
          cross_check) -> None:
    new = qq.answer(report, state.answers, question, choice, outside_job=outside, cross_check=cross_check,
                    answered_at=_now())
    if choice == "outside job" and not (outside or "").strip():
        # Kept on screen as it is (same turn), so the owner only has to type the name.
        state.message = "Please type the job's name, or pick another answer."
        return
    state.turn += 1
    if choice == qq.NOT_SURE:
        # "Not sure yet" clears any earlier answer to it (6a) and moves on, like skipping.
        state.answers = new
        if _id(question) not in state.skipped:
            state.skipped.append(_id(question))
        state.history = [e for e in state.history if _id(e.question) != _id(question) and _stored(e, new)]
        state.changing = None
        state.message = "Left on \"Needs a check\". You can come back to it any time."
        return
    shown = _label(question, choice)
    if choice == "outside job":
        shown = f"A job that isn't in this report: \"{outside.strip()}\""
    if new == state.answers and any(_id(e.question) == _id(question) and e.shown == shown and _stored(e, new)
                                    for e in state.history):
        # The same answer saved again (within the same second, so nothing changed): kept, not "changed since"
        # (the automated review of 1a4bc4a).
        state.changing = None
        state.message = "Your answer is unchanged."
        return
    if new == state.answers:
        # The question no longer fits (an earlier answer changed what this line is): nothing was saved.
        state.message = ("That question has changed since, so nothing was saved. The questions shown now are the "
                         "current ones.")
        state.changing = None
        return
    state.answers = new
    state.skipped = [k for k in state.skipped if k != _id(question)]
    state.history = [e for e in state.history if _id(e.question) != _id(question)] + [_Entry(question, choice, shown)]
    state.history = [e for e in state.history if _stored(e, new)]  # answers replaced by this one are gone
    state.changing = None
    state.message = "Saved."


def _review(state: _State, listing: qq.QuestionList, in_use: list[int]) -> None:
    left = len(listing.questions)
    apart = [i for i in range(len(state.history)) if i not in in_use]
    with st.expander(f"Your answers ({len(in_use)}) and what's left ({left})"):
        if not in_use:
            st.caption("No answers yet.")
        for index in in_use:
            entry = state.history[index]
            text, change = st.columns([4, 1])
            text.markdown(_md(f"{entry.question.title} → {entry.shown}"))
            if change.button("Change", key=f"{state.name}-change-{index}-{state.turn}"):
                state.changing = index
                state.turn += 1
                st.rerun()
        if apart:
            st.markdown("**Earlier answers that don't apply now** (because of a later answer; they count again only if "
                        "you change that answer back)")
            for index in apart:
                entry = state.history[index]
                st.markdown(_md(f"{entry.question.title} → {entry.shown}"))
        if listing.questions:
            st.markdown("**Still to answer**")
            for question in listing.questions:
                skipped = " (skipped)" if _id(question) in state.skipped else ""
                st.markdown(_md(f"{question.title}{skipped}"))
    if listing.held_lines:
        total = len(listing.held_lines)
        with st.expander(f"Money MargenX holds without asking ({total})"):
            st.caption("MargenX never counts these lines, so the figures they could change stay on \"Needs a "
                       "check\". Each is shown with its amount.")
            for held in listing.held_lines:
                st.markdown(_md(held.reason))


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")
