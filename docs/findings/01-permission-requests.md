# 01 Permission requests (DRAFTS, NOT SENT)

Nothing in this file has been sent to anyone. Each draft is for the "ask permission" rows of
`01-third-party-terms.md` (rows 1, 2, 4, 7, 10). The sender is left as "[sender]" and the organisation as
"[organisation]". Fill them in, check each draft against the findings file, and have someone with authority decide
whether to send. This is not legal advice; a lawyer may want to review the wording first.

Each request says what we are asking, what the paper and the public repo would do, and offers a yes/no answer that can
be quoted.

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
   company, so we would like the terms to be clear for commercial use as well as research [confirm with the team
   before sending whether the system is or will be offered commercially].
3. The image's name suggests it was built from PropBank (CC BY-SA 4.0). Is it a derivative of PropBank frames, and if
   so does the ShareAlike condition apply to it? How would you like it attributed?
4. Do you ask for a particular citation or acknowledgement? We plan to cite the PyFCG paper (arXiv:2505.12920) and the
   Babel toolkit.
5. Would you object if we kept the download URL and checksum above in the repo? If the URLs or files are expected to
   change, please tell us what to pin to.

We will not redistribute either file unless you say we may. A short written answer to each point is all we need.

Thank you,
[sender], [organisation]

---

## B. benepar_en3 model (row 4)

**To:** The author and maintainer of the Berkeley Neural Parser (benepar), at https://github.com/nikitakit/self-attentive-parser
(the author's address in the PyPI metadata is kitaev@cs.berkeley.edu; a GitHub issue is the other route).
**From:** [sender], [organisation]
**Subject:** Licence of the benepar_en3 model weights

Hello,

We build an open-source Python system (Apache-2.0, [public repo URL]) and are preparing a research paper (arXiv). One
optional component of the system uses the benepar_en3 model, through the `benepar` package (0.2.0), as its syntactic
parser. The repo does not contain the model: the setup command downloads
`https://github.com/nikitakit/self-attentive-parser/releases/download/models/benepar_en3.zip` (sha256
de97297ec17b92f7a40ef2e23fd1b4b8baed02eb8bee3d09b25ac6166ae17996) and checks it. The paper would name the model, and
report results obtained with it.

The code repository has an MIT LICENSE file, but the PyPI page for 0.2.0 says "Apache Software License", and neither the
release page nor the README states a licence for the model files. The README says benepar_en3 is based on T5-small and
trained on the revised Penn Treebank (LDC2015T13). So we are asking:

1. What licence applies to the benepar_en3 model weights? Is it the MIT licence of the repository?
2. Does that licence allow use by a company, including in a commercial product, given that the training data was
   licensed from the LDC? If the weights are subject to restrictions inherited from the LDC data, what are they?
3. May our public repo keep fetching the model from your release page, and may we describe it and report results from
   it in a paper? We do not plan to redistribute the weights.
4. Which of the two licences (MIT in the repo, Apache on PyPI) is intended for the `benepar` code? We currently record
   both in our NOTICE file.
5. How would you like the model and package cited?

A short written answer is all we need. We will treat the model as unavailable for this use until we hear.

Thank you,
[sender], [organisation]

### B2 (optional, send only if the team wants LDC's own view). Linguistic Data Consortium

**To:** LDC licensing / membership office (the address published on LDC's licensing page is ldc@ldc.upenn.edu).
**Subject:** Use of a published parser model that was trained on LDC2015T13

Hello,

We use a published constituency-parser model (benepar_en3, from https://github.com/nikitakit/self-attentive-parser),
whose README says it was trained on Penn Treebank Revised (LDC2015T13). We have not licensed LDC2015T13 ourselves; we
download the author's published model. We are a company, and we will describe the model and report results obtained
with it in a research paper. [confirm with the team before sending: whether a commercial product uses it]

1. Does the LDC User Agreement for Non-Members, which the model's author would have signed, place any condition on
   people who use a model trained on the data? In particular, does the clause on commercial products reach a company
   that uses such a published model without accessing the corpus itself?
2. If it does, what do you require from us?

Thank you,
[sender], [organisation]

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

We understand if the answer is that this cannot be clarified. In that case we will say so in our NOTICE file and
consider replacing the list.

Thank you,
[sender], [organisation]

---

## D. LoCoMo benchmark (row 10)

**To:** The LoCoMo authors and maintainers (Snap Research and collaborators; repo https://github.com/snap-research/locomo;
paper arXiv:2402.17753). Their repository's issue tracker is the published channel.
**From:** [sender], [organisation]
**Subject:** Use of LoCoMo (CC BY-NC 4.0) by a company for an evaluation paper

Hello,

We build an open-source conversational-memory system (Apache-2.0, [public repo URL]) and are preparing a research paper
(arXiv) that reports its accuracy on LoCoMo. LoCoMo is released under CC BY-NC 4.0 (the LICENSE.txt in your repository).
We are a company [confirm with the team before sending: whether the system is or will be part of a commercial
product]. We want to be sure our use fits your licence.

What we plan to do:

- Run the ten conversations in `data/locomo10.json` through our system on our own machines and score its answers on
  the question-answering task (categories 1 to 4).
- Publish the resulting accuracy figures, per-category numbers and a description of the method in the paper, citing your
  paper as the README asks.
- Not include any LoCoMo data in our public repo, and not distribute the data.
- Possibly quote a few short example questions and answers in the paper; please tell us if that is not acceptable.

What we are asking:

1. Does the NonCommercial condition allow a company to evaluate on LoCoMo and publish the scores in a paper, when the
   system evaluated may also be offered commercially?
2. If not, would you grant permission for this specific use? We would accept conditions.
3. May we release anything derived from the conversations (for example a built memory store or per-question results)?
   If not, we will not.
4. Is there a particular citation form, besides the paper, that you want?

A short written answer is all we need. Until we have one, we will release no LoCoMo-derived material.

Thank you,
[sender], [organisation]
