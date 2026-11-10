# 01 Permission requests (DRAFTS, NOT SENT)

Nothing in this file has been sent to anyone. Each draft is for the "ask permission" rows of
`01-third-party-terms.md` (rows 1, 2, 4, 7, 8, 10). The sender is left as "[sender]" and the organisation as
"[organisation]". Fill them in, check each draft against the findings file, and have someone with authority decide
whether to send. This is not legal advice; a lawyer may want to review the wording first.

Each request states the present facts about the public repo, then asks questions about what a paper and the repo may do.
Bodies contain no promises on the team's behalf. Anything the team might choose to promise, and every drafting comment,
is in the "Notes for the sender (not part of the letter)" block after each draft.

---

## A. FCG Go binary and the grammar image (rows 1 and 2)

**To:** The Babel / FCG Go team (Emergent Languages, the maintainers of https://emergent-languages.org/). The contact
address published on that site is ehai@ai.vub.ac.be.
**From:** [sender], [organisation]
**Subject:** Licence terms for the FCG Go binary and the PropBank grammar image, for a research paper and open-source repo

Hello,

We build an open-source Python system (Apache-2.0, [public repo URL]) that uses Fluid Construction Grammar to build
conversational memory. It uses FCG Go through the `pyfcg` package. We are preparing a research paper (arXiv) and want
to be sure we are using your software as you intend.

The repo does not contain your software. Its setup command downloads two files from your site, checks their checksums,
and puts them on the user's machine:

- `https://emergent-languages.org/fcg-go/fcg-go-linux.zip` (the FCG Go executable, sha256 67388f139dbde09b3031edd9bd7f6be5d432b012a32faaf953e740e72f25e6a0)
- `https://emergent-languages.org/fcg-go/resources/pb-en-no-single-role-frames.fci` (sha256 43edceaf1ddbcb52b1df9901ecc67d6773db04f9a8e882ea4829da9feac4f0b7)

Your home page says the Babel toolkit is developed "under an Apache 2.0 license", and `pyfcg` ships an Apache-2.0
licence file. We could not find a licence or terms of use for the compiled FCG Go executable or for the `.fci` image
itself (the `/fcg-go/` pages are not readable to us, and the zip contains only the executable). So we are asking:

1. Under what licence or terms are the FCG Go executable and the `.fci` grammar image made available? Is the Apache
   2.0 statement on your home page meant to cover them?
2. Is it acceptable for our paper and our public repo to (a) name and describe both files, (b) have users download them
   from your site with `pyfcg` or our setup command, and (c) report benchmark results produced with them? We are a
   company, so we would like the terms to be clear for commercial use as well as research.
3. The image's name suggests it was built from PropBank (CC BY-SA 4.0). Is it a derivative of PropBank frames, and if
   so does the ShareAlike condition apply to it? How would you like it attributed?
4. Do you ask for a particular citation or acknowledgement?
5. Would you object if we kept the download URL and checksum above in the repo? If the URLs or files are expected to
   change, please tell us what to pin to.

A short written answer to each point is all we need.

Thank you,
[sender], [organisation]

### Notes for the sender (not part of the letter)

- [confirm with the team before sending: whether the system is or will be offered commercially (item 2).]
- [team decision: whether to say the team will cite the PyFCG paper (arXiv:2505.12920) and the Babel toolkit.]
- [team decision: whether to promise not to redistribute either file unless permitted. The repo does not redistribute
  them today.]

---

## B. benepar_en3 model (row 4)

**To:** The author and maintainer of the Berkeley Neural Parser (benepar), at https://github.com/nikitakit/self-attentive-parser
(the author's address in the PyPI metadata is kitaev@cs.berkeley.edu; a GitHub issue is the other route).
**From:** [sender], [organisation]
**Subject:** Licence of the benepar_en3 model weights

Hello,

We build an open-source Python system (Apache-2.0, [public repo URL]) and are preparing a research paper (arXiv). The
system's default build uses the benepar_en3 model, through the `benepar` package (0.2.0), as the syntactic parser of its
capture stage, the step that parses every message of a conversation. The package is installed through an optional
extra of our package, but the default build's capture stage needs it, so a default build uses the model. The repo
does not contain the model: the setup command downloads
`https://github.com/nikitakit/self-attentive-parser/releases/download/models/benepar_en3.zip` (sha256
de97297ec17b92f7a40ef2e23fd1b4b8baed02eb8bee3d09b25ac6166ae17996) and checks it.

The code repository has an MIT LICENSE file, but the PyPI page for 0.2.0 says "Apache Software License", and neither the
release page nor the README states a licence for the model files. The README says benepar_en3 is based on T5-small and
trained on the revised Penn Treebank (LDC2015T13). So we are asking:

1. What licence applies to the benepar_en3 model weights? Is it the MIT licence of the repository?
2. Does that licence allow a company to use the model as a default part of its system's processing, as described
   above, including in a commercial product, given that the training data, LDC2015T13, is distributed by the LDC? If
   the weights are subject to restrictions inherited from the LDC data, what are they?
3. May our public repo keep fetching the model from your release page for every user's default build, and may a
   research paper describe it and report results obtained with it?
4. Which of the two licences (MIT in the repo, Apache on PyPI) is intended for the `benepar` code? We currently record
   both in our NOTICE file.
5. How would you like the model and package cited?

A short written answer is all we need.

Thank you,
[sender], [organisation]

### Notes for the sender (not part of the letter)

- [team decision: whether to say the model will be treated as unavailable until an answer arrives. Saying so would be
  a commitment; benepar_en3 is in the write path, so holding to it would stall the programme or force a parser
  replacement that invalidates the LoCoMo measurements made with it. Left out of the letter on purpose.]
- [team decision: whether to say the weights will not be redistributed. The repo does not contain them today.]
- [the letter says the default build's capture stage uses the model, as the terms note (row 4) records: "Only with the
  optional `[parser]` extra, but the capture stage uses it". An earlier draft called it "one optional component",
  which undersold the use.]

### B2 (optional, send only if the team wants LDC's own view). Linguistic Data Consortium

**To:** LDC licensing / membership office (the address published on LDC's licensing page is ldc@ldc.upenn.edu).
**Subject:** Use of a published parser model that was trained on LDC2015T13

Hello,

We use a published constituency-parser model (benepar_en3, from https://github.com/nikitakit/self-attentive-parser),
whose README says it was trained on Penn Treebank Revised (LDC2015T13). We have not licensed LDC2015T13 ourselves; the model is
downloaded from the author's published release. We are a company, and we are preparing a research paper that reports results
obtained with it.

1. Under whatever LDC agreement covers access to LDC2015T13, are there conditions on people who use a model trained on
   the data? In particular, does any clause on commercial products reach a company that uses such a published model
   without accessing the corpus itself?
2. If there are, what do you require from us?

Thank you,
[sender], [organisation]

### Notes for the sender (not part of the letter)

- [which LDC agreement the model's author holds (non-member, member, or other) is unknown. The findings file quotes the
  non-member agreement only as the standard one on LDC's catalogue page for this corpus. Do not state or imply the
  author's agreement type when sending.]
- [confirm with the team before sending: whether a commercial product uses the model.]

---

## C. NLTK English stopwords (row 7)

**To:** The maintainers of nltk_data (https://github.com/nltk/nltk_data). The licence overview there says licence
questions are best raised in the repository; a new issue, referring to issue #241, would be the route.
**From:** [sender], [organisation]
**Subject:** Licence of the English stopwords corpus (`stopwords/english`)

Hello,

Our open-source Python project (Apache-2.0, [public repo URL]) includes a JSON snapshot of the English list from the
NLTK stopwords corpus as it was in NLTK 3.9.1 (198 terms, identical to `corpora/stopwords/english` in nltk_data today).
We copy the list into our repository, so we need to know the terms.

`DATASET-LICENSES.md` lists `stopwords` among the packages whose licence is unclarified, and the corpus README says
the lists "were obtained from" the PostgreSQL snowball stopwords directory and that "The English list has been
augmented" (issue #22). We have not been able to establish a licence for the list as distributed. So we are asking:

1. Do you know, or can you establish, the licence of `stopwords/english`? Is it the Snowball 3-clause BSD licence, the
   repository's Apache-2.0 licence, or something else?
2. If it is not clarified, do you object to our redistributing the 198-term English list inside an Apache-2.0
   project, with attribution to nltk_data and Snowball in our NOTICE file?
3. Which of the 39 terms in the NLTK list that are not in the current Snowball English list (for example `ain`, `ll`,
   `ve`, `just`, `will`) were added by NLTK contributors, and under what terms?

We understand if the answer is that this cannot be clarified.

Thank you,
[sender], [organisation]

### Notes for the sender (not part of the letter)

- [team decision: what to do if the answer is that it cannot be clarified, for example record that in NOTICE or replace
  the list. Replacing the list changes behaviour (39 of the 198 terms are not in Snowball's current list), so test it
  first. Nothing is promised in the letter.]

---

## D. LoCoMo benchmark (row 10)

**To:** The LoCoMo authors and maintainers (Snap Research and collaborators; repo https://github.com/snap-research/locomo;
paper arXiv:2402.17753). Their repository's issue tracker is the published channel.
**From:** [sender], [organisation]
**Subject:** Use of LoCoMo (CC BY-NC 4.0) by a company for an evaluation paper

Hello,

We build an open-source conversational-memory system (Apache-2.0, [public repo URL]) and are preparing a research paper
(arXiv) that reports its accuracy on LoCoMo. LoCoMo is released under CC BY-NC 4.0 (the LICENSE.txt in your repository).
We are a company. We want to be sure our use fits your licence.

The public repo does not contain any LoCoMo data. This is what the evaluation runs made so far have done with it:

- The ten conversations in `data/locomo10.json` were built into the system's memory. Building sends the conversation
  text to hosted third-party services for processing: a decision model (reached through a model-routing service), an
  embedding service and, in the builds made so far, general-purpose language models as well.
- Each question was answered from the built memory by a hosted language model, which receives the question and
  passages retrieved from the conversation. A hosted language model also judged each answer, receiving the question,
  the dataset's reference answer and the system's answer.
- Answers were scored in all five question categories. The figures our draft paper reports are for categories 1 to 4.

We are asking about:

1. Does the NonCommercial condition allow a company to evaluate on LoCoMo and publish the accuracy scores, per-category
   numbers and a method description in a paper, when the system evaluated may also be offered commercially?
2. Does that include reporting the accuracy on category 5 (the adversarial questions) separately from categories 1
   to 4?
3. Does the licence allow sending the conversations, the questions and the reference answers to third-party services
   for processing as described above (a decision model, an embedding service, and language models that build, answer
   and judge), each under that service's own terms?
4. If a language model made annotations of LoCoMo conversations (for example, marking the semantic frames of their
   sentences, to help build part of a grammar), would those annotations be Adapted Material, and may a company make
   them and use them internally?
5. If any of these uses is not allowed, would you grant permission for it, and on what conditions?
6. May a paper quote a few short example questions and answers from the dataset?
7. May we release anything derived from the conversations (for example a built memory store or per-question results)?
8. Is there a particular citation form, besides the paper, that you want?

A short written answer is all we need.

Thank you,
[sender], [organisation]

### Notes for the sender (not part of the letter)

- [confirm with the team before sending: whether the system is or will be part of a commercial product.]
- [team decision: whether to say the team would accept conditions; whether to say no LoCoMo-derived material will be
  released until an answer arrives; whether to say the paper will cite the LoCoMo paper as the README asks.]
- [the services are named by kind only. If the authors ask: Jev 1.13 (TypeSafe) through OpenRouter as the decision
  model, Voyage for embeddings (`voyage-3` in the released kernel), and OpenAI models through OpenRouter for answering and judging
  (`gpt-4.1-mini`, `gpt-4o-mini`); the existing builds also called `openai/gpt-4.1-mini` and a second OpenAI chat model
  in build stages (terms note rows 8, 9 and 11; run record, "Model calls in the build"). The released kernel's build
  calls no chat model, so a build made on it would not match the "in the builds made so far" clause.]
- [items 2 and 4 are asked as questions, not as plans. The paper lists category 5 reported separately among its planned
  additions (Section 4.5); it mentions model annotations of LoCoMo conversations only conditionally (Section 7.1: they
  "would be" derived material). Whether either happens is the team's decision.]
- [the "scored in all five categories" sentence: the run record recomputes runs A and B over categories 1 to 5 as well
  (A', B''), and says those figures must not be quoted, because category 5's gold answers are placeholders.]

---

## E. Jev 1.13 (row 8)

**To:** TypeSafe AI, Inc., the contact for customer agreements (section 16.5 of the agreement gives sales@typesafe.ai
for notices and consents; the Acceptable Use Policy gives support@typesafe.ai for support).
**From:** [sender], [organisation]
**Subject:** Publishing evaluation results that include measurements of Jev 1.13

Hello,

We build an open-source Python system (Apache-2.0, [public repo URL]) in which Jev 1.13 makes structured decisions
during memory construction. We call it through OpenRouter (`typesafe/jev-1.13`). We are preparing a research paper
(arXiv) and want to make sure that what we publish is consistent with your terms.

Your Master Customer Agreement (last updated Sep 23, 2026), section 14.1, includes among TypeSafe's Confidential
Information "the terms and conditions of this Agreement, and other non-public information with respect to the
Services", and the Customer's fees and pricing information. We do not know whether that agreement governs calls made
through OpenRouter, and we do not know whether measurements we make ourselves count as such information. So we are
asking:

1. Does the Master Customer Agreement apply to our use through OpenRouter? If not, which terms apply?
2. May we publish, in a paper and in a public repo, results of our own evaluation of Jev 1.13 as one component of our
   system, namely: the accuracy of the end-to-end system, the number of Jev requests and tokens used, the cost we paid,
   request latency, and other measurements of the service's behaviour on our inputs?
3. If any of those is Confidential Information, which may we publish, and would you give written consent for them?
4. Section 16.4 says: "Nothing in this Agreement grants either Party the right to use the name, brand, or logo of the
   other Party, and neither Party may publicly announce that the Parties have entered into the Agreement, except with
   the other Party's prior consent or as required by Laws; provided, however, that TypeSafe may use the name, brand, or
   logo of Customer (or Customer's parent company) for the purpose of identifying Customer as a licensee or customer on
   TypeSafe's website or in other promotional materials, or as part of a list of TypeSafe's customers in a press release
   or other public relations materials announcing Customer's use of the Services." May a paper and the public repo name
   TypeSafe and Jev 1.13 as the source of a component and link to your documentation? If your consent is needed, please
   give it in writing.
5. Is there a form of acknowledgement you want?

A short written answer is all we need.

Thank you,
[sender], [organisation]

### Notes for the sender (not part of the letter)

- [team decision: whether to state that Jev outputs will not be used to train or distil a model. Section 2.3(b) of the
  agreement already bars that if it applies, but a promise in the letter is a commitment the team has not made.]
- [team decision: whether to state that no logo will be used. The letter asks only about naming the company and model.]
- [team may choose to be more specific about "other measurements of the service's behaviour" in item 2; it is neutral
  on purpose so the letter does not disclose analysis findings.]
- [the quoted 14.1 and 16.4 wording was read through an automated fetch on 2026-11-10; check it by eye on
  https://typesafe.ai/legal/mca before sending.]
