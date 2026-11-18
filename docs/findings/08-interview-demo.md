# Interview demo

This note records the first run of the interviewer end to end: the harness, the template agent and the terminal chat
(`python -m construction_games.interview.chat`), reading with the small demonstration grammar that the chat teaches
until the seed replaces it. Every sentence below was invented for the run. The session's log and the standing ledger
were written under `data/interview/`, which git ignores.

## What ran

The chat started the runtime engine on port 9771 and taught four forms with the kernel's own `teach` and `confirm`:
`{X} is too slow` (a position), `{X} is too slow because of {Y}` (a position and its reason), `{X} means {Y}` (a
meaning) and the answer form `because of {Y}` (a reason, read only when a reason was asked). The kernel accepted all
four as written, so no form had to be replaced by a nearer one. The interviewer was the template agent, which proposes
no fills and asks one fixed question per state. The question budget was the default of four. The script had ten
turns; the interviewer closed after the eighth, so the last two were never used. The engine was stopped at the end
and nothing was left on port 9771.

## What read and what did not

The session made four entries, and the grammar read all four, so four fills were construction-read and none was
agent-read (the template agent never proposes one).

- The meaning read from a sentence of the form "decentralization means …" and was confirmed by a plain "Yes."
- The position read from "Decentralization is too slow." and was confirmed by "Yes, mostly."
- The reason read from the short answer "Because of the handoffs." through the answer form, because a reason had
  just been asked.
- The person corrected that reason with "No, because of …" and longer words. The fold withdrew the first reason, the
  answer form read the new words as a new reason, the interviewer reflected them, and the person confirmed them.

Two turns held a sentence that nothing read. One was a question back to the interviewer ("What do you mean by my
view?"); the reader never plans a sentence that ends in a question mark. The other was the word "mostly" after the
"Yes," in "Yes, mostly."; the reply was counted as a plain yes and the qualification was lost.

While the forms were being tried out before the run, one more sentence did not read: a meaning whose slot began with
"no" ("… means no single owner"). The likely cause is that the kernel takes "no …" as a quantified noun phrase, which
no taught slot accepts. This was not investigated further.

The standing ledger received one grade for each reply to a reflection: three plain yeses (meaning, position and the
corrected reason) and one correction (the first reason). The correction and the second yes fell on the same answer
form, because the same form read both the refused words and the corrected ones.

## What felt wrong

- The interview was over too soon. With a budget of four questions, the meaning, the position and one reason used it
  up, and the second question about the position (asked again after the person's question back) counted against it.
  No objection, example, condition or link was ever asked.
- The template agent repeated its question word for word after the person asked what it meant. The harness allows a
  second question about the same state, but a fixed sentence makes it sound like the interviewer did not listen.
- Reflections quote the slot, not the person. "You said “handoffs”." drops the "the" and the "because of" that the
  person said, and "You said “too slow”." is the form's own wording. Both read as fragments.
- A correction counts against the form even when the person only refined their words. The answer form read "the
  handoffs" correctly; the person wanted to say more, not to say it was misread. The ledger cannot tell a refinement
  from a misreading.
- The fillers that every reading applies (`np-bare`, `np-the`) collect grades too, so their tallies grow with every
  reply whichever form was at fault.
- A qualification after a yes ("Yes, mostly.") is unread and the grade is a plain yes, so the reply looks stronger
  than it was.

## The model run

The run with the model agent was not done. It needs both `OPENROUTER_API_KEY` and `INTERVIEW_MODEL` in the
environment, and neither was set on this machine, so nothing was sent to a model and no fill was proposed or refused.
The model agent is covered by tests that script the model's replies without a network call.
